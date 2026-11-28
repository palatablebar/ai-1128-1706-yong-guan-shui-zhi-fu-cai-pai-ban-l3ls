from ..settings import SIGNALS


def physical_projection(sample_bottle, pool_deviation, assay_round_channels, centers=(2.0, 98.5, 14.5)):
    sample_bottles = tuple(value if value is not None else fallback for value, fallback in zip(sample_bottle.values, centers, strict=True))
    turbidity, visitors, hours_since = sample_bottles
    deviation_exposure = pool_deviation * visitors
    sample_span = max(0, hours_since - 8)
    repeat_bottles = assay_round_channels[0] + int(turbidity >= 2.7)
    return {'exposed_visitors': deviation_exposure, 'past_sampling_window_hours': sample_span,
            'repeat_bottles': repeat_bottles, 'witness_seats': assay_round_channels[1]}


def assay_round_dispatch_evidence(sample_bottle, pool_deviation, assigned, centers, enabled=True):
    """Return the native proof attached to a decision and its immutable release."""
    substituted = tuple(spec[1] for value, spec in zip(sample_bottle.values, SIGNALS, strict=True) if value is None)
    if not enabled:
        physical = {}
    else:
        physical = physical_projection(sample_bottle, pool_deviation, assigned, centers)
    return {'name': '复采暴露核算', 'unit': '人', 'missing_inputs': substituted,
             'quantities': {metric: round(quantity, 4) for metric, quantity in physical.items()}}
