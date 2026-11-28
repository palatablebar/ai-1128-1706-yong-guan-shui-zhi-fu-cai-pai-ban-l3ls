from collections import Counter
from datetime import timedelta

from .contracts import SampleBottleWindowedPopulation, SampleBottleEvidence, SampleAmendmentWindow
from .vintages import index_sample_bottles, sample_bottle_first_arrival, match_lab_result, lab_result_index, sample_bottle_available_at
from ..settings import HISTORIC_SNAPSHOT_HOURS


def reconstruct_sample_bottle_history(sample_bottles, lab_results, sample_amendment_window: SampleAmendmentWindow):
    ticket_history = index_sample_bottles(sample_bottles)
    calendar = {key: sample_bottle_first_arrival(stream) for key, stream in ticket_history.items()}
    receipt_index = lab_result_index(lab_results)
    assay_round_eligible = {'training': [], 'holdout': [], 'current': []}
    exclusions = Counter()
    for key in sorted(calendar):
        origin = calendar[key]
        versions = ticket_history[key]
        if any(packet.pool_session != origin.pool_session for packet in versions):
            exclusions['mixed_phase_revision'] += 1
            continue
        if origin.pool_session == 'current':
            last_available = sample_bottle_available_at(versions, sample_amendment_window.sample_amendment_frozen_at)
            if last_available is not None:
                assay_round_eligible['current'].append(last_available)
            else:
                exclusions['future_ticket'] += 1
            continue
        time = origin.drawn_at
        if time < sample_amendment_window.pool_deviation_fit_end:
            bucket, stop = 'training', sample_amendment_window.pool_deviation_fit_end
        elif sample_amendment_window.swim_clearance_holdout_start <= time < sample_amendment_window.swim_clearance_holdout_end:
            bucket, stop = 'holdout', sample_amendment_window.swim_clearance_holdout_end
        else:
            exclusions['embargo' if time < sample_amendment_window.swim_clearance_holdout_start else 'outside_backcheck'] += 1
            continue
        dispatch_point = origin.drawn_at + timedelta(hours=HISTORIC_SNAPSHOT_HOURS)
        closed_copy = sample_bottle_available_at(versions, min(dispatch_point, stop))
        if closed_copy is None:
            exclusions['snapshot_absent'] += 1
            continue
        response, problem = match_lab_result(closed_copy, receipt_index, stop)
        if problem:
            exclusions[problem] += 1
            continue
        assay_round_eligible[bucket].append(SampleBottleEvidence(closed_copy, response))
    order = lambda example: (example.sample_bottle.drawn_at, example.sample_bottle.key)
    pool_deviation_training = tuple(sorted(assay_round_eligible['training'], key=order))
    verification = tuple(sorted(assay_round_eligible['holdout'], key=order))
    return SampleBottleWindowedPopulation(pool_deviation_training, verification, tuple(assay_round_eligible['current']), dict(exclusions), sample_amendment_window)


def trace_sample_amendment(sample_bottle_population: SampleBottleWindowedPopulation, key: str):
    for role, items in [('training', sample_bottle_population.pool_deviation_training), ('holdout', sample_bottle_population.swim_clearance_holdout)]:
        for pair in items:
            if pair.sample_bottle.key == key:
                return {
                    'role': role, 'revision': pair.sample_bottle.lab_revision,
                    'snapshot_received': pair.sample_bottle.sample_registered.isoformat(),
                    'receipt_received': pair.lab_result.sample_registered.isoformat(),
                    'known_target': pair.target,
                }
    for item in sample_bottle_population.active_sample_bottles:
        if item.key == key:
            return {'role': 'current', 'revision': item.lab_revision, 'snapshot_received': item.sample_registered.isoformat()}
    return None


def sample_bottle_offered_versions(sample_bottle_population, sample_bottles, key):
    assay_round_selected = trace_sample_amendment(sample_bottle_population, key)
    events = []
    for row in sorted((r for r in sample_bottles if r.key == key), key=lambda item: (item.sample_registered, item.lab_revision)):
        if row.sample_registered > sample_bottle_population.sample_amendment_window.sample_amendment_frozen_at:
            continue
        events.append({'revision': row.lab_revision, 'received_at': row.sample_registered.isoformat(),
                       'observed_at': row.drawn_at.isoformat(), 'locked': row.closure_retest,
                       'selected': assay_round_selected is not None and assay_round_selected['revision'] == row.lab_revision})
    return events


def sample_bottle_dispatch_history(sample_bottle_population, sample_bottles, swimming_lane, limit=18):
    if limit < 1 or limit > 50:
        raise ValueError('invalid_history_limit')
    candidates = sorted((row for row in sample_bottles if row.pool_session == 'history' and row.swimming_lane == swimming_lane),
                        key=lambda row: row.drawn_at, reverse=True)
    rows = []
    for row in candidates[:limit]:
        known = next((pair for pair in (*sample_bottle_population.pool_deviation_training, *sample_bottle_population.swim_clearance_holdout) if pair.sample_bottle.key == row.key), None)
        rows.append({'key': row.key, 'observed_at': row.drawn_at.isoformat(),
                     'revision': row.lab_revision, 'status': 'matured' if known else 'waiting_evidence',
                     'cohort': row.bathing_class, 'impact': row.attendance_rank})
    return {'area': swimming_lane, 'rows': rows}


def compare_sample_amendments(first, second):
    if first.key != second.key:
        raise ValueError('different_work_orders')
    if second.lab_revision <= first.lab_revision:
        raise ValueError('revision_not_forward')
    def tracked(ticket):
        return {'area': ticket.swimming_lane, 'cohort': ticket.bathing_class, 'demand': ticket.sample_units, 'impact': ticket.attendance_rank,
                'locked': ticket.closure_retest, 'clearance': ticket.dual_verified, 'phase': ticket.pool_session}
    prior, later = tracked(first), tracked(second)
    differences = [{'field': field, 'before': initial, 'after': later[field]}
                   for field, initial in prior.items() if initial != later[field]]
    if first.values != second.values:
        differences.append({'field': 'readings', 'before': len(first.values), 'after': len(second.values)})
    created, sample_bottle_received = second.drawn_at - first.drawn_at, second.sample_registered - first.sample_registered
    return {'key': first.key, 'from': first.lab_revision, 'to': second.lab_revision, 'changes': differences,
            'observed_gap_hours': round(created.total_seconds() / 3600, 6),
            'received_gap_hours': round(sample_bottle_received.total_seconds() / 3600, 6),
            'corrects_after_entry': sample_bottle_received > created}
