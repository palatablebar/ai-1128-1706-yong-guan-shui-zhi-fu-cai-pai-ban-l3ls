from collections import Counter

from .contracts import SampleBottleFeatureVector, SampleBottleFeatureReference
from .scaling import fit_sample_bottle_scales, sample_bottle_clip_scaled
from .indicators import DERIVED_SIGNALS, derived_profile
from ..settings import SIGNALS, COHORTS


def fit_sample_bottle_reference(sample_bottles) -> SampleBottleFeatureReference:
    rows = tuple(sample_bottles)
    if len(rows) < 12:
        raise ValueError('too_few_training_tickets')
    names = tuple(signal[0] for signal in SIGNALS)
    out = (*names, *(f'missing:{name}' for name in names),
           *(item[0] for item in DERIVED_SIGNALS),
           *(f'cohort:{name}' for name in COHORTS))
    return SampleBottleFeatureReference(fit_sample_bottle_scales(rows), dict(Counter(r.bathing_class for r in rows)), out)


def describe_pool_deviation_inputs(sample_bottle_reference: SampleBottleFeatureReference):
    return {
        'cohort_support': sample_bottle_reference.support,
        'feature_order': sample_bottle_reference.names,
        'training_bounds': {
            name: {'center': stats.center, 'scale': stats.span, 'p05': stats.lower,
                   'p95': stats.upper, 'nonmissing': stats.nonmissing}
            for (name, *_), stats in zip(SIGNALS, sample_bottle_reference.sample_bottle_scales, strict=True)
        },
    }


def encode_sample_bottle(sample_bottle_reference: SampleBottleFeatureReference, sample_bottle, replacement=None):
    values = list(sample_bottle.values)
    if replacement is not None:
        index, value = replacement
        values[index] = value
    normalized = []
    missing = []
    beyond = []
    sample_bottle_missing_flags = []
    for item, scale, (name, *_) in zip(values, sample_bottle_reference.sample_bottle_scales, SIGNALS, strict=True):
        if item is None:
            missing.append(name)
            normalized.append(0.0)
            sample_bottle_missing_flags.append(1.0)
        else:
            normalized.append(sample_bottle_clip_scaled(scale.position(item)))
            sample_bottle_missing_flags.append(0.0)
            if not scale.covers(item):
                beyond.append(name)
    interactions = [trace['feature'] for trace in derived_profile(sample_bottle_reference.sample_bottle_scales, values)]
    known = sample_bottle.bathing_class in sample_bottle_reference.support
    cohort_encoding = [float(known and sample_bottle.bathing_class == name) for name in COHORTS]
    return SampleBottleFeatureVector(tuple([*normalized, *sample_bottle_missing_flags, *interactions, *cohort_encoding]), tuple(missing), tuple(beyond), known,
                    sample_bottle_reference.support.get(sample_bottle.bathing_class, 0))


def drift_report(pool_deviation_training, active_sample_bottles):
    from .drift import population
    return population((pair.sample_bottle for pair in pool_deviation_training), active_sample_bottles)


def dispersion_report(sample_bottle_population):
    from .dispersion import target_spread
    labels = {pair.sample_bottle.bathing_class for pair in sample_bottle_population.pool_deviation_training}
    spread = target_spread(sample_bottle_population.pool_deviation_training)
    return {'support': len(sample_bottle_population.pool_deviation_training), 'total_groups': len(labels),
            'groups': {name: {'value': value, 'supported': name in labels} for name, value in sorted(spread.items())}}


def explain_indicators(sample_bottle_reference, sample_bottle):
    return derived_profile(sample_bottle_reference.sample_bottle_scales, sample_bottle.values)
