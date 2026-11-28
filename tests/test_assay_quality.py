from dataclasses import replace

import pytest

from lanewatch.pool_logit.service import estimate_sample_bottle
from lanewatch.assay_quality.service import replay_assay_round, review_pool_deviation
from lanewatch.assay_quality.validation import pool_deviation_calibration_bins, pool_deviation_error_band, loss
from lanewatch.settings import CLASSIFIER, QUANTILE, TARGET_MAX


def test_trap_44_empty_reliability_bins_have_no_fake_zero(assay_round_desk):
    # TRAP-44
    calibration = pool_deviation_calibration_bins([])
    assert len(calibration) == 5
    assert all(item['size'] == 0 for item in calibration)
    assert all(item['predicted'] is None and item['observed'] is None for item in calibration)
    assert sum(item['size'] for item in assay_round_desk.swim_clearance_report.reliability) == len(assay_round_desk.sample_bottle_population.swim_clearance_holdout)


def test_sample_too_small_for_release_quality(assay_round_desk, visible):
    tiny = replay_assay_round(assay_round_desk.pool_deviation_model, assay_round_desk.sample_bottle_population.swim_clearance_holdout[:2])
    assert not tiny.usable
    assert tiny.reason == 'holdout_too_small'
    assert tiny.overall.count == 2
    swim_clearance = review_pool_deviation(visible, estimate_sample_bottle(assay_round_desk.pool_deviation_model, visible), tiny)
    assert swim_clearance.fallback
    assert 0 <= swim_clearance.lower <= swim_clearance.chosen <= swim_clearance.upper <= TARGET_MAX


def test_trap_43_unknown_cohort_cannot_be_automatically_dispatched(assay_round_desk, visible):
    # TRAP-43
    unknown = replace(visible, bathing_class='迁入待验')
    pool_deviation = estimate_sample_bottle(assay_round_desk.pool_deviation_model, unknown)
    result = review_pool_deviation(unknown, pool_deviation, assay_round_desk.swim_clearance_report)
    assert result.requires_review
    assert result.fallback == 'unknown_or_sparse_cohort'
    assert result.chosen == pool_deviation.pool_deviation_baseline


def test_two_missing_signals_route_to_manual_review(assay_round_desk, assay_round_eligible):
    sample_bottle = replace(assay_round_eligible, values=(None, None, assay_round_eligible.values[-1]))
    pool_deviation = estimate_sample_bottle(assay_round_desk.pool_deviation_model, sample_bottle)
    evidence = review_pool_deviation(sample_bottle, pool_deviation, assay_round_desk.swim_clearance_report)
    assert evidence.fallback == 'insufficient_readings'
    assert evidence.requires_review is True


def test_report_compares_against_the_same_holdout(assay_round_desk):
    backtest = assay_round_desk.swim_clearance_report
    assert sum(group.count for group in backtest.groups.values()) == backtest.overall.count
    assert backtest.overall.pool_deviation_error >= 0
    assert backtest.overall.pool_deviation_baseline_error > 0
    assert backtest.usable
    assert backtest.overall.pool_deviation_error < backtest.overall.pool_deviation_baseline_error


def test_non_symmetric_quantile_loss_or_symmetric_baseline():
    under, over = loss(1.0, .5), loss(.5, 1.0)
    if QUANTILE is None:
        assert under == over == (.25 if CLASSIFIER else .5)
    else:
        assert under == pytest.approx(.425)
        assert over == pytest.approx(.075)


def test_uncertainty_band_uses_order_statistic():
    assert pool_deviation_error_band([]) is None
    assert pool_deviation_error_band([7, 1, 4, 2], .5) == 4
    assert pool_deviation_error_band([.2], .9) == .2


def test_extreme_probabilities_land_in_last_bin(assay_round_desk, visible):
    predicted = replace(estimate_sample_bottle(assay_round_desk.pool_deviation_model, visible), value=TARGET_MAX)
    bins = pool_deviation_calibration_bins([(TARGET_MAX, predicted)])
    assert bins[-1]['size'] == 1
    assert bins[-1]['observed'] == TARGET_MAX
    assert bins[-1]['predicted'] == TARGET_MAX


def test_replace_gate_names_each_blocker_instead_of_boole(assay_round_desk):
    from lanewatch.assay_quality.service import guardian_log_eligibility
    assert not guardian_log_eligibility(assay_round_desk.swim_clearance_report)['blocked']
    weak = replace(assay_round_desk.swim_clearance_report, overall=replace(assay_round_desk.swim_clearance_report.overall, pool_deviation_error=assay_round_desk.swim_clearance_report.overall.pool_deviation_baseline_error + 1))
    gate = guardian_log_eligibility(weak)
    assert gate['blocked'] and 'model_worse_than_historical_baseline' in gate['reasons']
    assert gate['count'] == weak.overall.count
    assert gate['model_loss'] == weak.overall.pool_deviation_error
    assert gate['baseline_loss'] == weak.overall.pool_deviation_baseline_error
