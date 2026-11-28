from math import isfinite

from .scaling import sample_bottle_clip_scaled

DERIVED_SIGNALS = (('turbid_visitor_exposure', '当班人流加权浑浊暴露', (0, 1)), ('missed_sampling_cycle', '按开放人流折算的复采间隔', (1, 2)))


def _indicators(values):
    turbidity, visits, hours_since = values
    turbid_visitor_exposure = turbidity * visits / 190
    missed_sampling_cycle = hours_since * (1 + visits / 190)
    return turbid_visitor_exposure, missed_sampling_cycle


def derived_profile(sample_bottle_scales, values):
    centers = tuple(scale.center for scale in sample_bottle_scales)
    filled = tuple(center if raw is None else raw for raw, center in zip(values, centers, strict=True))
    raw_indicators = _indicators(filled)
    reference_indicators = _indicators(centers)
    width = 4
    return tuple({'signal': name, 'label': label, 'value': round(value, 5),
                   'uses_imputation': any(values[index] is None for index in indices),
                   'feature': sample_bottle_clip_scaled((value - center) / max(minimum_width, abs(center)))}
                 for (name, label, indices), value, center, minimum_width in zip(
                     DERIVED_SIGNALS, raw_indicators, reference_indicators, (width / 6, .5), strict=True)
                 if isfinite(value))
