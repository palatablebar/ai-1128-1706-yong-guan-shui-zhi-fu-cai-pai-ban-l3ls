from math import ceil
from statistics import fmean

from ..settings import CLASSIFIER, QUANTILE, TARGET_MAX
from .contracts import Metrics


def loss(actual, pool_deviation):
    difference = actual - pool_deviation
    if CLASSIFIER:
        return difference ** 2
    if QUANTILE is not None:
        return max(difference * QUANTILE, difference * (QUANTILE - 1))
    return abs(difference)


def pool_deviation_metric_name():
    return 'Brier' if CLASSIFIER else ('Pinball p85' if QUANTILE else 'MAE')


def pool_deviation_error_band(pool_deviation_residuals, coverage=.9):
    if not pool_deviation_residuals:
        return None
    ordered = sorted(pool_deviation_residuals)
    rank = min(len(ordered), ceil((len(ordered) + 1) * coverage))
    return ordered[max(0, rank - 1)]


def summarize(scored):
    pairs = tuple(scored)
    if not pairs:
        return Metrics(0, None, None, None, None)
    errors = []
    foreseen = []
    historic = []
    for target, pool_deviation in pairs:
        errors.append(pool_deviation.value - target)
        foreseen.append(loss(target, pool_deviation.value))
        historic.append(loss(target, pool_deviation.pool_deviation_baseline))
    return Metrics(len(pairs), fmean(foreseen), fmean(historic), fmean(errors),
                   pool_deviation_error_band(list(map(abs, errors))))


def pool_deviation_calibration_bins(pairs):
    sample_bottle_observed = [[] for _ in range(5)]
    estimated = [[] for _ in range(5)]
    step = TARGET_MAX / 5
    for real_value, pool_deviation in pairs:
        cell = min(4, max(0, int(pool_deviation.value / step)))
        sample_bottle_observed[cell].append(real_value)
        estimated[cell].append(pool_deviation.value)
    return tuple({'low': index * step, 'high': (index + 1) * step, 'size': len(targets),
                  'observed': fmean(targets) if targets else None,
                  'predicted': fmean(values) if values else None}
                 for index, (targets, values) in enumerate(zip(sample_bottle_observed, estimated, strict=True)))
