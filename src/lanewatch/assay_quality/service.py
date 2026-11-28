from math import sqrt
from collections import defaultdict

from ..pool_logit.service import estimate_sample_bottle_batch
from ..settings import COHORTS, TARGET_MAX, MIN_GROUP, CLASSIFIER
from .contracts import SwimClearanceReport, SwimClearance
from .validation import pool_deviation_calibration_bins, pool_deviation_metric_name, summarize


def replay_assay_round(pool_deviation_fit, swim_clearance_holdout):
    estimates = estimate_sample_bottle_batch(pool_deviation_fit, (example.sample_bottle for example in swim_clearance_holdout))
    all_pairs = []
    groups = defaultdict(list)
    for example, pool_deviation in zip(swim_clearance_holdout, estimates, strict=True):
        actual_estimate = (example.target, pool_deviation)
        all_pairs.append(actual_estimate)
        groups[example.sample_bottle.bathing_class].append(actual_estimate)
    combined = summarize(all_pairs)
    acceptable = combined.count >= 16 and combined.pool_deviation_error <= combined.pool_deviation_baseline_error * 1.05
    reason = ('backcheck_ok' if acceptable else 'holdout_too_small' if combined.count < 16
              else 'baseline_better')
    if acceptable and CLASSIFIER and len({actual for actual, _ in all_pairs}) < 2:
        acceptable, reason = False, 'holdout_single_class'
    return SwimClearanceReport(combined, {group: summarize(groups[group]) for group in COHORTS},
                     pool_deviation_calibration_bins(all_pairs), acceptable, reason, pool_deviation_metric_name())


def review_pool_deviation(sample_bottle, pool_deviation, swim_clearance_report):
    evidence = pool_deviation.feature_evidence
    group = swim_clearance_report.groups.get(sample_bottle.bathing_class)
    reason = None
    requires_review = False
    if not evidence.pool_deviation_known_group or evidence.pool_deviation_group_support < MIN_GROUP:
        reason, requires_review = 'unknown_or_sparse_cohort', True
    elif len(evidence.missing) >= 2:
        reason, requires_review = 'insufficient_readings', True
    elif len(evidence.pool_deviation_out_of_reference) >= 2:
        reason, requires_review = 'outlying_signals', True
    elif not swim_clearance_report.usable:
        reason = swim_clearance_report.reason
    elif group.count >= MIN_GROUP and group.pool_deviation_error > group.pool_deviation_baseline_error * 1.25:
        reason = 'local_baseline_better'
    chosen = pool_deviation.pool_deviation_baseline if reason else pool_deviation.value
    band = group.pool_deviation_error_width if group and group.count >= MIN_GROUP else swim_clearance_report.overall.pool_deviation_error_width
    width = band if band is not None else TARGET_MAX
    lower, upper = max(0.0, chosen - width), min(TARGET_MAX, chosen + width)
    # Local reliability from the frozen holdout. Shrink small cells towards
    # the probability prediction before using the upper Wilson endpoint.
    cell = next((bucket for bucket in swim_clearance_report.reliability if bucket['low'] <= chosen < bucket['high']), swim_clearance_report.reliability[-1])
    support = cell['size']
    if support and swim_clearance_report.usable and reason is None:
        rate = (support * cell['observed'] + 7 * chosen) / (support + 7)
        n = support + 7
        factor = 1.96 ** 2
        center = (rate + factor / (2 * n)) / (1 + factor / n)
        span = 1.96 * sqrt(rate * (1 - rate) / n + factor / (4 * n ** 2)) / (1 + factor / n)
        lower = max(0, min(chosen, center - span))
        upper = min(1, max(chosen, center + span))
    pool_deviation_exposure = upper
    return SwimClearance(chosen, lower, upper, reason, requires_review, pool_deviation_exposure)


def swim_clearance_register(sample_bottles, pool_deviations, swim_clearance_report):
    result = defaultdict(lambda: {'tickets': 0, 'manual': 0, 'fallback': 0, 'flags': {}})
    for row in sample_bottles:
        decision = review_pool_deviation(row, pool_deviations[row.key], swim_clearance_report)
        group = result[row.bathing_class]
        group['tickets'] += 1
        if decision.requires_review:
            group['manual'] += 1
        if decision.fallback is not None:
            group['fallback'] += 1
            group['flags'][decision.fallback] = group['flags'].get(decision.fallback, 0) + 1
    return dict(result)


def guardian_log_eligibility(swim_clearance_report):
    reasons = []
    if not swim_clearance_report.usable:
        reasons.append(swim_clearance_report.reason)
    if swim_clearance_report.overall.count < 16:
        reasons.append('holdout_under_sixteen')
    if swim_clearance_report.overall.pool_deviation_error > swim_clearance_report.overall.pool_deviation_baseline_error:
        reasons.append('model_worse_than_historical_baseline')
    if any(group.count < MIN_GROUP for group in swim_clearance_report.groups.values()):
        reasons.append('cohort_support_incomplete')
    return {'blocked': bool(reasons), 'reasons': reasons, 'metric': swim_clearance_report.metric,
            'count': swim_clearance_report.overall.count, 'model_loss': swim_clearance_report.overall.pool_deviation_error,
            'baseline_loss': swim_clearance_report.overall.pool_deviation_baseline_error}
