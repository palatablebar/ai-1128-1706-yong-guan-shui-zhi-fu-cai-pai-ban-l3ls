from dataclasses import replace
from math import isfinite

from ..settings import SIGNALS, TARGET_MAX


def signed_perturbations(sample_bottle, sample_bottle_reference, fractions):
    for fraction in fractions:
        if not isfinite(fraction) or not 0 < fraction <= .5:
            raise ValueError('invalid_perturbation_fraction')
    for position, (signal, label, low, high) in enumerate(SIGNALS):
        raw = sample_bottle.values[position]
        if raw is None:
            yield label, None, (), ()
            continue
        scale = sample_bottle_reference.sample_bottle_scales[position]
        probes = []
        values = []
        for fraction in fractions:
            for direction in (-1, 1):
                moved = max(low, min(high, raw + direction * fraction * scale.span))
                sample_bottle_observed = list(sample_bottle.values)
                sample_bottle_observed[position] = moved
                probes.append(replace(sample_bottle, values=tuple(sample_bottle_observed)))
                values.append(moved)
        yield label, raw, tuple(values), tuple(probes)


def summarize_perturbation(base, estimates, support, fractions, start):
    if not estimates:
        return {'observed': None, 'samples': [], 'swing': None, 'at_trained_support': False}
    entries = []
    for index, estimate_sample_bottle in enumerate(estimates):
        result = estimate_sample_bottle.value
        if not isfinite(result) or not 0 <= result <= TARGET_MAX:
            raise ValueError('bad_sensitivity_prediction')
        entries.append({'value': round(support[index], 5), 'forecast': round(result, 5),
                        'shift': round(result - base, 5), 'fraction': fractions[index // 2],
                        'direction': 'lower' if index % 2 == 0 else 'upper'})
    sample_bottle_observed = min(estimates, key=lambda item: item.value), max(estimates, key=lambda item: item.value)
    return {'observed': start, 'samples': entries,
            'swing': round(sample_bottle_observed[1].value - sample_bottle_observed[0].value, 5),
            'at_trained_support': all(not estimate.feature_evidence.pool_deviation_out_of_reference for estimate in estimates)}
