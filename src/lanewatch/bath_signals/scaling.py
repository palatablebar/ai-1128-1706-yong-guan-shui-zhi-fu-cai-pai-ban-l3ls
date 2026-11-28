from math import floor
from statistics import median

from .contracts import Scale
from ..settings import SIGNALS


def sample_bottle_percentile(items, rank):
    if not items:
        raise ValueError('quantile_of_empty_signal')
    if not 0 <= rank <= 1:
        raise ValueError('invalid_quantile')
    ordered = sorted(items)
    offset = (len(ordered) - 1) * rank
    left = floor(offset)
    right = min(left + 1, len(ordered) - 1)
    return ordered[left] + (ordered[right] - ordered[left]) * (offset - left)


def sample_bottle_scale_for(values, field):
    name, _, low, high = field
    finite = [v for v in values if v is not None]
    if not finite:
        raise ValueError(f'training_signal_empty:{name}')
    mid = median(finite)
    left, right = sample_bottle_percentile(finite, .1), sample_bottle_percentile(finite, .9)
    squares = [(max(left, min(value, right)) - mid) ** 2 for value in finite]
    spread = (sum(squares) / len(squares)) ** .5
    spread = max(spread, (high - low) / 120)
    return Scale(mid, spread, sample_bottle_percentile(finite, 0.05), sample_bottle_percentile(finite, 0.95), len(finite))


def fit_sample_bottle_scales(sample_bottles):
    result = []
    for i, field in enumerate(SIGNALS):
        result.append(sample_bottle_scale_for((row.values[i] for row in sample_bottles), field))
    return tuple(result)


def sample_bottle_clip_scaled(normalized, high=5.0):
    return max(-high, min(high, normalized))
