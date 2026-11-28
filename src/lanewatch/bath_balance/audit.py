from collections import defaultdict
from math import fsum


def assay_round_channel_summary(assay_round):
    opening = assay_round.assay_round_unused_channels
    if len(opening) != 3:
        raise ValueError('unexpected_channel_count')
    accepted = assay_round.assay_round_selected()
    used = [sum(row.propose_assay_round_line.assay_round_resource_units[index] for row in accepted) for index in range(3)]
    result = []
    for index, name in enumerate(('primary', 'secondary', 'transport')):
        left = opening[index]
        result.append({'channel': name, 'used': used[index], 'reserved': assay_round.assay_round_protected_units[index],
                       'remaining': left, 'opening': used[index] + left + assay_round.assay_round_protected_units[index]})
    return result


def order_key(assay_round_priority, hours, key):
    if hours < 0:
        raise ValueError('negative_dispatch_window')
    return (-assay_round_priority, hours, key)


def pool_deviation_exposure_by_group(rows, lab_result_outcomes):
    groups = defaultdict(list)
    for row in rows:
        if row.propose_assay_round_line.key not in lab_result_outcomes:
            raise ValueError('outcome_not_matched')
        groups[row.propose_assay_round_line.bathing_class].append((row.status, lab_result_outcomes[row.propose_assay_round_line.key], row.propose_assay_round_line.attendance_rank))
    result = {}
    for name, values in groups.items():
        total = len(values)
        accepted = sum(status == 'scheduled' for status, _, _ in values)
        weighted = fsum(risk * attendance_rank for status, risk, attendance_rank in values if status == 'scheduled')
        result[name] = {'orders': total, 'accepted': accepted,
                        'share': round(accepted / total, 5),
                        'weighted_risk': round(weighted, 3)}
    return result


def decision_lag(first_available, released_at):
    if released_at < first_available:
        raise ValueError('release_before_availability')
    return round((released_at - first_available).total_seconds() / 3600, 4)
