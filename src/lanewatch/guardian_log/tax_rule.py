from ..settings import COHORTS


def pool_share(row, scheduled):
    base = 0.49 if row.bathing_class == COHORTS[1] else 0.28
    return round(base + (0.09 if scheduled else 0) + min(0.06, row.attendance_rank / 150), 5)


def vial_cost(samples):
    if samples < 1:
        raise ValueError('vial_count_required')
    return 0.14 + samples * 0.035
