from collections import Counter
from math import fsum

from ..settings import HIGH_FIRST, TARGET_MAX, EXPOSURE_LIMIT
from .contracts import Readout


def pool_deviation_observed_risk(value):
    return value if HIGH_FIRST else TARGET_MAX - value


def balance_assay_round(assay_round, assay_round_capacity):
    legal = ('scheduled', 'held', 'queued')
    quantities = dict.fromkeys(legal, 0)
    assigned = []
    for line in assay_round.rows:
        if line.status not in quantities:
            raise ValueError('invalid_decision_status')
        quantities[line.status] += 1
        if line.status == 'scheduled':
            assigned.append(line.propose_assay_round_line)
    spent = sum(item.sample_units for item in assigned)
    unused = assay_round.remaining
    if unused < 0 or unused + spent != assay_round_capacity.total:
        raise ValueError('dispatch_capacity_mismatch')
    used = [0] * len(assay_round_capacity.assay_round_channels)
    places = Counter()
    for item in assigned:
        places[item.swimming_lane] += 1
        used = [left + right for left, right in zip(used, item.assay_round_resource_units, strict=True)]
    remainder = assay_round.assay_round_unused_channels
    protected = assay_round.assay_round_protected_units
    for offset, (ending, debit, hold, opening) in enumerate(zip(remainder, used, protected, assay_round_capacity.assay_round_channels, strict=True)):
        if ending < 0 or ending + debit + hold != opening:
            raise ValueError(f'channel_balance_mismatch:{offset}')
    if max(places.values(), default=0) > assay_round_capacity.area_limit:
        raise ValueError('area_cap_mismatch')
    return {'counts': quantities, 'capacity': assay_round_capacity.total, 'spent': spent, 'unused': unused,
            'channels_used': tuple(used), 'channels_remaining': remainder, 'reserved': protected, 'opening': assay_round_capacity.assay_round_channels}


def settle_assay_round(schedule, lab_result_outcomes):
    groups = {}
    matched = []
    for verdict in schedule.rows:
        note = verdict.propose_assay_round_line
        if note.key not in lab_result_outcomes:
            raise ValueError('outcome_not_matched')
        group = groups.setdefault(note.bathing_class, {'observed': 0, 'high_risk': 0, 'caught': 0})
        group['observed'] += 1
        outcome = pool_deviation_observed_risk(lab_result_outcomes[note.key])
        if outcome >= EXPOSURE_LIMIT:
            group['high_risk'] += 1
            group['caught'] += verdict.status == 'scheduled'
            matched.append((verdict.status, outcome * note.attendance_rank))
    unserved = sum(state in ('queued', 'held') for state, _ in matched)
    protected = sum(state == 'held' for state, _ in matched)
    assay_round_desk = fsum(value for state, value in matched if state == 'scheduled')
    return Readout(len(schedule.assay_round_selected()), len(matched), unserved, protected, round(assay_round_desk, 4), groups)


def assay_round_totals(assay_round):
    districts = {}
    for row in assay_round.rows:
        ticket = row.propose_assay_round_line
        item = districts.setdefault(ticket.swimming_lane, {'scheduled': 0, 'held': 0, 'queued': 0, 'unserved_priority': 0.0,
                                                 'spent': 0, 'channel_use': [0] * len(ticket.assay_round_resource_units)})
        item[row.status] += 1
        if row.status == 'scheduled':
            item['spent'] += ticket.sample_units
            for index, cost in enumerate(ticket.assay_round_resource_units):
                item['channel_use'][index] += cost
        elif row.status == 'queued':
            item['unserved_priority'] += ticket.assay_round_priority
    for item in districts.values():
        item['unserved_priority'] = round(item['unserved_priority'], 4)
    return dict(sorted(districts.items()))
