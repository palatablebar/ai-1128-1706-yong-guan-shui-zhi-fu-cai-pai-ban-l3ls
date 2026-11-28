from bisect import bisect_right
from math import log

from .scaling import sample_bottle_percentile
from ..settings import SIGNALS


def sample_bottle_cutpoints(values):
    valid = [item for item in values if item is not None]
    if not valid:
        return ()
    return tuple(sorted({sample_bottle_percentile(valid, mark) for mark in (.1, .25, .5, .75, .9)}))


def sample_bottle_histogram(points, data):
    cells = [0] * (2 + len(points))
    for value in data:
        index = len(cells) - 1 if value is None else bisect_right(points, value)
        cells[index] += 1
    return cells


def sample_bottle_population_distance(sample_bottle_reference, active_sample_bottles):
    if len(sample_bottle_reference) != len(active_sample_bottles) or not sample_bottle_reference:
        raise ValueError('incompatible_distribution_buckets')
    if min(sample_bottle_reference) < 0 or min(active_sample_bottles) < 0:
        raise ValueError('negative_bucket_count')
    if not sum(active_sample_bottles) or not sum(sample_bottle_reference):
        return None
    before = sum(sample_bottle_reference) + .5 * len(sample_bottle_reference)
    after = sum(active_sample_bottles) + .5 * len(active_sample_bottles)
    total = 0.0
    for expected, result in zip(sample_bottle_reference, active_sample_bottles, strict=True):
        old_share, new_share = (expected + .5) / before, (result + .5) / after
        total += (new_share - old_share) * log(new_share / old_share)
    return total


def population(pool_deviation_training, active_sample_bottles):
    earlier, now = tuple(pool_deviation_training), tuple(active_sample_bottles)
    result = []
    for column, descriptor in enumerate(SIGNALS):
        before = [item.values[column] for item in earlier]
        after = [item.values[column] for item in now]
        points = sample_bottle_cutpoints(before)
        expected = sample_bottle_histogram(points, before)
        sample_bottle_observed = sample_bottle_histogram(points, after)
        psi = sample_bottle_population_distance(expected, sample_bottle_observed)
        stable = len(earlier) >= 24 and len(now) >= 12
        result.append({'signal': descriptor[0], 'label': descriptor[1], 'breakpoints': points,
                       'reference': expected, 'current': sample_bottle_observed, 'psi': round(psi, 5) if psi is not None else None,
                       'state': 'low_support' if not stable else ('review' if psi is not None and psi >= .25 else 'ok'),
                       'missing_then': expected[-1], 'missing_now': sample_bottle_observed[-1]})
    return result
