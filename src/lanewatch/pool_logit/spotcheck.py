from collections import defaultdict
from math import fsum

from .service import estimate_sample_bottle_batch


def group_effect(pool_deviation_fit, sample_bottles, chosen):
    rows = tuple(sample_bottles)
    if len(rows) < 4:
        raise ValueError('too_few_spot_rows')
    estimates = estimate_sample_bottle_batch(pool_deviation_fit, (row for row in rows))
    buckets = defaultdict(list)
    for row, estimate in zip(rows, estimates, strict=True):
        buckets[row.bathing_class].append(estimate.value - estimate.pool_deviation_baseline)
    result = []
    for bathing_class in sorted(buckets):
        values = buckets[bathing_class]
        result.append({'cohort': bathing_class, 'rows': len(values), 'mean_shift': round(fsum(values) / len(values), 5)})
    ordered = {entry['cohort']: entry for entry in result}
    if chosen not in ordered:
        raise ValueError('unknown_spot_group')
    return {'chosen': chosen, 'groups': result, 'completed': ordered[chosen]['rows'] >= 2}
