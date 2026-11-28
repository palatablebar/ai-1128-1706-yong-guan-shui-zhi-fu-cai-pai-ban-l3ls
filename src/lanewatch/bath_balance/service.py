from collections import defaultdict
from datetime import timedelta

from ..pool_routes.contracts import AssayRoundCapacity
from ..pool_routes.service import prepare_assay_round, propose_assay_round_line
from ..assay_quality.service import review_pool_deviation as make_decision
from ..pool_logit.service import estimate_sample_bottle_batch
from .accounting import pool_deviation_observed_risk, balance_assay_round, settle_assay_round
from .contracts import Comparison, Readout


def assay_round_replay_shift(sample_bottle_observed):
    """复采交接时段。"""
    sample_amendment_stamp = sample_bottle_observed.drawn_at
    return (sample_amendment_stamp.date(), sample_amendment_stamp.hour // 3)


def assay_round_replay_batches(pool_deviation_fit, swim_clearance_report, sample_bottle_history, assay_round_capacity):
    assay_round_by_shift = defaultdict(list)
    estimates = estimate_sample_bottle_batch(pool_deviation_fit, (row.sample_bottle for row in sample_bottle_history))
    for pair, estimate in zip(sample_bottle_history, estimates, strict=True):
        assay_round_by_shift[assay_round_replay_shift(pair.sample_bottle)].append((pair, estimate))
    for _, pairs in sorted(assay_round_by_shift.items()):
        cutoff = max(pair.sample_bottle.sample_registered for pair, _ in pairs) + timedelta(minutes=1)
        forecasts, pool_deviation_baseline, truth = [], [], {}
        for pair, estimate_sample_bottle in pairs:
            check = make_decision(pair.sample_bottle, estimate_sample_bottle, swim_clearance_report)
            forecasts.append(propose_assay_round_line(pair.sample_bottle, check, cutoff))
            pool_deviation_baseline.append(propose_assay_round_line(pair.sample_bottle, check, cutoff, pool_deviation_observed_risk(estimate_sample_bottle.pool_deviation_baseline)))
            truth[pair.sample_bottle.key] = pair.target
        proposed = prepare_assay_round(forecasts, assay_round_capacity)
        prior = prepare_assay_round(pool_deviation_baseline, assay_round_capacity)
        balance_assay_round(proposed, assay_round_capacity)
        balance_assay_round(prior, assay_round_capacity)
        yield proposed, prior, truth


def _aggregate(readouts):
    sample_bottle_population = defaultdict(lambda: defaultdict(int))
    for sheet in readouts:
        for group, counters in sheet.per_group.items():
            for name, delta in counters.items():
                sample_bottle_population[group][name] += delta
    return Readout(sum(sheet.assay_round_selected for sheet in readouts), sum(sheet.exposed for sheet in readouts),
                   sum(sheet.missed for sheet in readouts), sum(sheet.held_exposure for sheet in readouts),
                   round(sum(sheet.value for sheet in readouts), 4), {key: dict(value) for key, value in sample_bottle_population.items()})


def compare(pool_deviation_fit, swim_clearance_report, sample_bottle_history, assay_round_capacity):
    pool_deviation_model, pool_deviation_baseline, gained, lost = [], [], set(), set()
    for pool_deviation, prior, outcome in assay_round_replay_batches(pool_deviation_fit, swim_clearance_report, sample_bottle_history, assay_round_capacity):
        pool_deviation_model.append(settle_assay_round(pool_deviation, outcome))
        pool_deviation_baseline.append(settle_assay_round(prior, outcome))
        a = {row.propose_assay_round_line.key for row in pool_deviation.assay_round_selected()}
        b = {row.propose_assay_round_line.key for row in prior.assay_round_selected()}
        gained.update(a - b)
        lost.update(b - a)
    return Comparison(_aggregate(pool_deviation_model), _aggregate(pool_deviation_baseline), tuple(sorted(lost)), tuple(sorted(gained)))


def districts(assay_round):
    from .accounting import assay_round_totals
    return assay_round_totals(assay_round)


def assay_round_budget_curve(pool_deviation_fit, swim_clearance_report, sample_bottle_history, maximum=30, step=5):
    if not 0 < maximum <= 150 or step < 1:
        raise ValueError('invalid_curve_range')
    curve = []
    for amount in range(0, maximum + 1, step):
        result = compare(pool_deviation_fit, swim_clearance_report, sample_bottle_history, AssayRoundCapacity(amount, tuple([amount * 3] * 3), 6)).json()
        curve.append({'budget': amount, 'selected': result['model']['selected'], 'exposed': result['model']['exposed'],
                      'missed': result['model']['missed'], 'value': result['model']['value'],
                      'delta': result['delta']})
    return curve


def operations_readout(assay_round, lab_result_outcomes):
    from .audit import assay_round_channel_summary, pool_deviation_exposure_by_group, order_key
    accepted = assay_round.assay_round_selected()
    ordered = sorted(
        (order_key(row.propose_assay_round_line.assay_round_priority, row.propose_assay_round_line.assay_round_hours_left, row.propose_assay_round_line.key) for row in accepted)
    )
    return {'channels': assay_round_channel_summary(assay_round), 'groups': pool_deviation_exposure_by_group(assay_round.rows, lab_result_outcomes),
            'first_scheduled': ordered[0][2] if ordered else None,
            'last_scheduled': ordered[-1][2] if ordered else None}


def assay_round_physical_readout(sample_bottle, estimate, assignment, sample_bottle_reference):
    from .physical_cost import assay_round_dispatch_evidence
    centers = tuple(scale.center for scale in sample_bottle_reference.sample_bottle_scales)
    return assay_round_dispatch_evidence(sample_bottle, estimate, assignment.propose_assay_round_line.assay_round_resource_units, centers, assignment.status != 'held')
