from dataclasses import replace
from math import isfinite

import pytest

from lanewatch.pool_logit.service import fit, estimate_sample_bottle, estimate_sample_bottle_batch
from lanewatch.settings import CLASSIFIER, SIGNALS, TARGET_MAX


def test_trap_54_batch_order_does_not_change_a_forecast(assay_round_desk):
    # TRAP-54
    live = list(assay_round_desk.active_sample_bottles.values())
    forward = estimate_sample_bottle_batch(assay_round_desk.pool_deviation_model, live)
    reverse = {p.key: p.value for p in estimate_sample_bottle_batch(assay_round_desk.pool_deviation_model, reversed(live))}
    for sample_bottle, result in zip(live, forward, strict=True):
        direct = estimate_sample_bottle(assay_round_desk.pool_deviation_model, sample_bottle)
        assert result.key == sample_bottle.key
        assert result.value == pytest.approx(reverse[sample_bottle.key])
        assert result.value == pytest.approx(direct.value)


def test_effects_are_one_measurement_at_a_time(assay_round_desk, visible):
    result = estimate_sample_bottle(assay_round_desk.pool_deviation_model, visible, attribution=True)
    assert set(label for label, _ in result.effects) == {row[1] for row in SIGNALS}
    magnitudes = [abs(delta) for _, delta in result.effects]
    assert magnitudes == sorted(magnitudes, reverse=True)
    assert all(isfinite(delta) for delta in magnitudes)


def test_model_outcomes_in_declared_units(assay_round_desk):
    outputs = estimate_sample_bottle_batch(assay_round_desk.pool_deviation_model, assay_round_desk.active_sample_bottles.values())
    assert all(0 <= item.value <= TARGET_MAX for item in outputs)
    assert len({round(item.value, 5) for item in outputs}) >= 3
    assert all(0 <= item.pool_deviation_baseline <= TARGET_MAX for item in outputs)


def test_empty_inputs_do_not_pass_to_estimator(assay_round_desk):
    assert estimate_sample_bottle_batch(assay_round_desk.pool_deviation_model, []) == ()
    with pytest.raises(ValueError, match='insufficient_fit_history'):
        fit(assay_round_desk.sample_bottle_population.pool_deviation_training[:2])


def test_trap_31_nonfinite_training_target_is_rejected(assay_round_desk):
    # TRAP-31
    sample_bottle_history = list(assay_round_desk.sample_bottle_population.pool_deviation_training[:80])
    sample = sample_bottle_history[0]
    sample_bottle_history[0] = replace(sample, lab_result=replace(sample.lab_result, value=float('nan')))
    with pytest.raises(ValueError, match='outcome_outside_target'):
        fit(sample_bottle_history)


def test_unknown_cohort_falls_back_to_pooled_value(assay_round_desk, visible):
    watch = replace(visible, bathing_class='未纳入校验类别')
    result = estimate_sample_bottle(assay_round_desk.pool_deviation_model, watch)
    assert result.pool_deviation_baseline == assay_round_desk.pool_deviation_model.pooled
    assert not result.feature_evidence.pool_deviation_known_group


def test_trap_51_retraining_same_frozen_window_is_reproducible(assay_round_desk, visible):
    # TRAP-51
    second = fit(assay_round_desk.sample_bottle_population.pool_deviation_training)
    first_scored = estimate_sample_bottle(assay_round_desk.pool_deviation_model, visible, attribution=True)
    second_scored = estimate_sample_bottle(second, visible, attribution=True)
    assert first_scored.value == pytest.approx(second_scored.value)
    assert second.pool_deviation_training_size == assay_round_desk.pool_deviation_model.pool_deviation_training_size
    assert second.sample_bottle_reference.sample_bottle_scales == assay_round_desk.pool_deviation_model.sample_bottle_reference.sample_bottle_scales


def test_probe_keeps_units_and_respects_contract(assay_round_desk, assay_round_eligible):
    from lanewatch.pool_logit.service import pool_deviation_sensitivity
    result = pool_deviation_sensitivity(assay_round_desk.pool_deviation_model, assay_round_eligible)
    assert result['base'] == estimate_sample_bottle(assay_round_desk.pool_deviation_model, assay_round_eligible).value
    assert result['key'] == assay_round_eligible.key
    for series, (_, name, low, high), measured in zip(result['signals'], SIGNALS, assay_round_eligible.values, strict=True):
        assert series['signal'] == name
        if measured is None:
            assert not series['samples']
            assert series['swing'] is None
            continue
        assert len(series['samples']) == 4
        for sample in series['samples']:
            assert low <= sample['value'] <= high
            assert 0 <= sample['forecast'] <= TARGET_MAX
            assert sample['shift'] == pytest.approx(sample['forecast'] - result['base'], abs=1e-5)


@pytest.mark.parametrize('fraction', [-1, 0, .51, float('nan')])
def test_probe_rejects_out_of_contract_perturbation(assay_round_desk, assay_round_eligible, fraction):
    from lanewatch.pool_logit.service import pool_deviation_sensitivity
    with pytest.raises(ValueError, match='invalid_perturbation_fraction'):
        pool_deviation_sensitivity(assay_round_desk.pool_deviation_model, assay_round_eligible, (fraction,))


def test_worst_case_list_never_claims_cases_where_baseline_was_better(assay_round_desk):
    from lanewatch.pool_logit.service import worst_cases
    results = worst_cases(assay_round_desk.pool_deviation_model, assay_round_desk.sample_bottle_population.swim_clearance_holdout)
    assert len(results) <= 6
    assert all(row['miss'] > 0 for row in results)
    assert [row['miss'] for row in results] == sorted((row['miss'] for row in results), reverse=True)
    assert all(row['miss'] == round(abs(row['residual']), 3) for row in results)
    with pytest.raises(ValueError, match='invalid_failure_limit'):
        worst_cases(assay_round_desk.pool_deviation_model, assay_round_desk.sample_bottle_population.swim_clearance_holdout, 0)


def test_no_fabricated_spot_group_is_accepted(assay_round_desk):
    from lanewatch.pool_logit.service import spot_effect
    from lanewatch.pool_logit.spotcheck import group_effect
    with pytest.raises(ValueError, match='unknown_spot_group'):
        group_effect(assay_round_desk.pool_deviation_model, assay_round_desk.active_sample_bottles.values(), '不存在的分类')
    swim_clearance_report = spot_effect(assay_round_desk.pool_deviation_model, assay_round_desk.active_sample_bottles.values(), next(iter(assay_round_desk.active_sample_bottles.values())).bathing_class)
    assert all(isinstance(item['mean_shift'], float) for item in swim_clearance_report['groups'])
