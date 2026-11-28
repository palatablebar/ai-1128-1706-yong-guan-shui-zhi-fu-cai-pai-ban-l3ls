from collections import defaultdict
from math import isfinite
from statistics import fmean, median

import numpy as np

from ..bath_signals.service import encode_sample_bottle, fit_sample_bottle_reference
from ..settings import CLASSIFIER, SIGNALS, TARGET_MAX
from .contracts import PoolDeviationFit, PoolDeviation
from .estimator import fit_pool_deviation_estimator


def historical_reference(lab_result_outcomes):
    return (sum(lab_result_outcomes) + .5) / (len(lab_result_outcomes) + 1)


def fit(sample_bottle_history):
    pairs = tuple(sample_bottle_history)
    if len(pairs) < 24:
        raise ValueError('insufficient_fit_history')
    sample_bottle_reference = fit_sample_bottle_reference(pair.sample_bottle for pair in pairs)
    lab_result_outcomes = [pair.target for pair in pairs]
    if CLASSIFIER and len(set(lab_result_outcomes)) < 2:
        raise ValueError('single_class_history')
    if not all(isfinite(value) and 0 <= value <= TARGET_MAX for value in lab_result_outcomes):
        raise ValueError('outcome_outside_target')
    pooled = historical_reference(lab_result_outcomes)
    grouped = defaultdict(list)
    for pair in pairs:
        grouped[pair.sample_bottle.bathing_class].append(pair.target)
    baselines = {group: (historical_reference(values) * len(values) + 6 * pooled) / (len(values) + 6)
                 for group, values in grouped.items()}
    matrix = np.asarray([encode_sample_bottle(sample_bottle_reference, pair.sample_bottle).vector for pair in pairs], dtype=float)
    pool_deviation_model = fit_pool_deviation_estimator(matrix, np.asarray(lab_result_outcomes))
    return PoolDeviationFit(pool_deviation_model, sample_bottle_reference, pooled, baselines, len(pairs))


def bulk(pool_deviation_fit, entries):
    array = np.asarray(entries, dtype=float)
    pool_deviation = pool_deviation_fit.pool_deviation_estimator.predict_proba(array)[:, 1] if CLASSIFIER else pool_deviation_fit.pool_deviation_estimator.predict(array)
    return np.clip(pool_deviation, 0, TARGET_MAX).tolist()


def estimate_sample_bottle(pool_deviation_fit, sample_bottle, attribution=False):
    actual = encode_sample_bottle(pool_deviation_fit.sample_bottle_reference, sample_bottle)
    variants = [actual.vector]
    if attribution:
        for index, scale in enumerate(pool_deviation_fit.sample_bottle_reference.sample_bottle_scales):
            variants.append(encode_sample_bottle(pool_deviation_fit.sample_bottle_reference, sample_bottle, (index, scale.center)).vector)
    predicted, *counterfactual = bulk(pool_deviation_fit, variants)
    if not isfinite(predicted):
        raise ValueError('nonfinite_prediction')
    differences = [(signal[1], predicted - result) for signal, result in zip(SIGNALS, counterfactual)]
    ordered = tuple(sorted(differences, key=lambda item: (-abs(item[1]), item[0])))
    return PoolDeviation(sample_bottle.key, predicted, pool_deviation_fit.baseline_for(sample_bottle.bathing_class), actual, ordered)


def estimate_sample_bottle_batch(pool_deviation_fit, sample_bottles):
    rows = tuple(sample_bottles)
    if not rows:
        return ()
    encodings = [encode_sample_bottle(pool_deviation_fit.sample_bottle_reference, sample_bottle) for sample_bottle in rows]
    values = bulk(pool_deviation_fit, [item.vector for item in encodings])
    return tuple(PoolDeviation(row.key, value, pool_deviation_fit.baseline_for(row.bathing_class), sample_bottle_vector, ())
                 for row, value, sample_bottle_vector in zip(rows, values, encodings, strict=True))


def pool_deviation_sensitivity(pool_deviation_fit, sample_bottle, fractions=(.1, .25)):
    from .sensitivity import signed_perturbations, summarize_perturbation
    base = estimate_sample_bottle(pool_deviation_fit, sample_bottle).value
    result = []
    for field, sample_bottle_observed, raw_probes, probes in signed_perturbations(sample_bottle, pool_deviation_fit.sample_bottle_reference, fractions):
        variations = estimate_sample_bottle_batch(pool_deviation_fit, probes)
        result.append({'signal': field, **summarize_perturbation(base, variations, raw_probes, fractions, sample_bottle_observed)})
    return {'key': sample_bottle.key, 'base': base, 'signals': result}


def spot_effect(pool_deviation_fit, sample_bottles, chosen):
    from .spotcheck import group_effect
    return group_effect(pool_deviation_fit, sample_bottles, chosen)


def worst_cases(pool_deviation_fit, swim_clearance_holdout, limit=6):
    if not 1 <= limit <= 20:
        raise ValueError('invalid_failure_limit')
    rows = []
    for pair in swim_clearance_holdout:
        result = estimate_sample_bottle(pool_deviation_fit, pair.sample_bottle)
        error = abs(result.value - pair.target)
        pool_deviation_baseline = abs(result.pool_deviation_baseline - pair.target)
        if error > pool_deviation_baseline:
            rows.append({'key': pair.sample_bottle.key, 'cohort': pair.sample_bottle.bathing_class,
                         'estimate': round(result.value, 3), 'baseline': round(result.pool_deviation_baseline, 3),
                         'residual': round(result.value - pair.target, 3), 'miss': round(error, 3)})
    return sorted(rows, key=lambda row: (-row['miss'], row['key']))[:limit]
