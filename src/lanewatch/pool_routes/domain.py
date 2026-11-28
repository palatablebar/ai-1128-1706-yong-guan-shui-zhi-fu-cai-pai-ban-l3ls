from ..settings import COHORTS



def assay_round_protected_units(assay_round_capacity):
    """保留位与调度可用位分别记账。"""
    protected = (1, 0, 1)
    return tuple(min(available, amount) for available, amount in zip(assay_round_capacity.assay_round_channels, protected, strict=True))


def assay_round_eligibility(sample_bottle, hours):
    """竞赛池每班至少留一格检测位不派出。"""
    haze, visits, elapsed = sample_bottle.values
    pool_deviation_training = sample_bottle.bathing_class == COHORTS[0]
    tutorial = sample_bottle.bathing_class == COHORTS[1]
    if tutorial and hours < 2:
        return (1, 1, 1), 'lesson_overlap', '教学课间前需两小时复采', 1.0
    high_load = (visits or 0) > 120 and (elapsed or 0) > 12
    return (2 if high_load else 1, 2 if tutorial or (haze or 0) > 2.7 else 1, 1), None, '竞赛保留检测位' if not (pool_deviation_training or tutorial) else '按人流与留样时间复采', 1.18 if high_load else 1.0


def prioritize(sample_bottle, remaining, assay_round_resource_units, estimated_adverse, multiplier):
    """以偏离概率和人流估计受影响规模，超过上次取样周期的泳道优先。"""
    risk = estimated_adverse / 1
    if not any(assay_round_resource_units):
        return .1 * sample_bottle.attendance_rank
    haze, attendance, sample_age = (value if value is not None else 0 for value in sample_bottle.values)
    exposure = risk * (1 + attendance / 190) + haze / 12
    interval_pressure = min(1, sample_age / 28)
    return (.08 + exposure) * sample_bottle.attendance_rank * (1 + interval_pressure) * multiplier / max(1, assay_round_resource_units[0])
