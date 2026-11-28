from dataclasses import replace

import pytest

from lanewatch.bath_signals.scaling import sample_bottle_percentile, sample_bottle_scale_for
from lanewatch.bath_signals.service import describe_pool_deviation_inputs, encode_sample_bottle, fit_sample_bottle_reference
from lanewatch.settings import COHORTS, SIGNALS


def test_trap_32_constant_signal_keeps_nonzero_scale():
    # TRAP-32
    name, _, minimum, maximum = SIGNALS[1]
    estimate_sample_bottle = sample_bottle_scale_for([minimum] * 10, SIGNALS[1])
    assert estimate_sample_bottle.span > 0
    assert estimate_sample_bottle.position(minimum) == 0
    assert estimate_sample_bottle.position(maximum) > 0
    assert estimate_sample_bottle.lower == minimum == estimate_sample_bottle.upper


def test_trap_37_missing_flag_has_its_own_feature(assay_round_desk, visible):
    # TRAP-37
    ref = assay_round_desk.pool_deviation_model.sample_bottle_reference
    blank = replace(visible, values=(None, *visible.values[1:]))
    refilled = replace(visible, values=(ref.sample_bottle_scales[0].center, *visible.values[1:]))
    a, b = encode_sample_bottle(ref, blank), encode_sample_bottle(ref, refilled)
    assert a.vector[0] == b.vector[0] == 0
    assert a.vector[3] == 1 and b.vector[3] == 0
    assert SIGNALS[0][0] in a.missing
    assert SIGNALS[0][0] not in b.missing


def test_unknown_group_has_all_zero_one_hot(assay_round_desk, visible):
    ref = assay_round_desk.pool_deviation_model.sample_bottle_reference
    row = replace(visible, bathing_class='新工业区')
    sample_bottle_vector = encode_sample_bottle(ref, row)
    assert not sample_bottle_vector.pool_deviation_known_group
    assert sample_bottle_vector.pool_deviation_group_support == 0
    assert sum(sample_bottle_vector.vector[-len(COHORTS):]) == 0
    assert len(sample_bottle_vector.vector) == len(ref.names)


def test_fit_requires_training_data_only_and_minimum_size(assay_round_desk):
    with pytest.raises(ValueError, match='too_few_training_tickets'):
        fit_sample_bottle_reference([assay_round_desk.sample_bottle_population.pool_deviation_training[0].sample_bottle])
    for field in describe_pool_deviation_inputs(assay_round_desk.pool_deviation_model.sample_bottle_reference)['training_bounds'].values():
        assert field['nonmissing'] <= len(assay_round_desk.sample_bottle_population.pool_deviation_training)
        assert field['p05'] <= field['center'] <= field['p95']


def test_scale_detects_all_missing_training_column():
    field = SIGNALS[2]
    with pytest.raises(ValueError, match=f'training_signal_empty:{field[0]}'):
        sample_bottle_scale_for([None, None, None], field)


@pytest.mark.parametrize(('cut', 'expected'), [(0, 2), (.25, 5), (.5, 8), (.75, 10), (1, 12)])
def test_percentile_linear_interpolation(cut, expected):
    assert sample_bottle_percentile([8, 12, 2], cut) == expected


def test_counterfactual_preserves_other_feature_coordinates(assay_round_desk, visible):
    sample_bottle_reference = assay_round_desk.pool_deviation_model.sample_bottle_reference
    original = encode_sample_bottle(sample_bottle_reference, visible)
    changed = encode_sample_bottle(sample_bottle_reference, visible, (0, sample_bottle_reference.sample_bottle_scales[0].center))
    assert changed.vector[0] == 0.0
    assert changed.vector[1:3] == original.vector[1:3]
    assert changed.vector[-3:] == original.vector[-3:]


def test_outside_reference_is_recorded_before_clipping(assay_round_desk, visible):
    sample_bottle_reference = assay_round_desk.pool_deviation_model.sample_bottle_reference
    row = replace(visible, values=(1e9, visible.values[1], visible.values[2]))
    result = encode_sample_bottle(sample_bottle_reference, row)
    assert result.vector[0] == 5
    assert SIGNALS[0][0] in result.pool_deviation_out_of_reference


def test_population_counts_reconcile_to_training_and_live(assay_round_desk):
    swim_clearance_report = assay_round_desk.swim_clearance_signal_summary()
    populations = swim_clearance_report['population']
    assert {row['signal'] for row in populations} == {field[0] for field in SIGNALS}
    for row in populations:
        assert sum(row['reference']) == len(assay_round_desk.sample_bottle_population.pool_deviation_training)
        assert sum(row['current']) == len(assay_round_desk.active_sample_bottles)
        assert row['missing_now'] == row['current'][-1]
        assert row['psi'] >= 0
        assert row['missing_then'] == row['reference'][-1]
    groups = swim_clearance_report['cohorts']
    assert sum(row['tickets'] for row in groups.values()) == len(assay_round_desk.active_sample_bottles)
    assert any(row['manual'] for row in groups.values())


def test_population_index_uses_one_frozen_bin_definition():
    from lanewatch.bath_signals.drift import sample_bottle_cutpoints, sample_bottle_histogram, sample_bottle_population_distance
    pool_deviation_training = [0, 0, 1, 2, None, 1, 3]
    bins = sample_bottle_cutpoints(pool_deviation_training)
    clean = sample_bottle_histogram(bins, pool_deviation_training)
    drifted = sample_bottle_histogram(bins, [None] * len(pool_deviation_training))
    assert len(clean) == len(drifted)
    assert clean[-1] == 1
    assert drifted[-1] == len(pool_deviation_training)
    assert sample_bottle_population_distance(clean, clean) == 0
    assert sample_bottle_population_distance(clean, drifted) > .25
    assert sample_bottle_population_distance(clean, [0] * len(clean)) is None
    with pytest.raises(ValueError, match='incompatible'):
        sample_bottle_population_distance(clean, [1])


def test_group_dispersion_uses_shrinkage_and_names_supported_groups(assay_round_desk):
    swim_clearance_report = assay_round_desk.swim_clearance_signal_summary()
    spread = swim_clearance_report['cohorts']
    dispersion = __import__(f'lanewatch.bath_signals.service', fromlist=['dispersion_report']).dispersion_report(assay_round_desk.sample_bottle_population)
    assert dispersion['support'] == len(assay_round_desk.sample_bottle_population.pool_deviation_training)
    assert set(dispersion['groups']) == set(assay_round_desk.pool_deviation_model.sample_bottle_reference.support)
    assert all(0 <= value['value'] < 4 for value in dispersion['groups'].values())
    assert all(value['supported'] for value in dispersion['groups'].values())
    assert dispersion['total_groups'] == len({pair.sample_bottle.bathing_class for pair in assay_round_desk.sample_bottle_population.pool_deviation_training})


def test_dispersion_refuses_single_row_or_negative_support(assay_round_desk):
    from lanewatch.bath_signals.dispersion import target_spread
    with pytest.raises(ValueError, match='invalid_spread_support'):
        target_spread(assay_round_desk.sample_bottle_population.pool_deviation_training, 0)
    with pytest.raises(ValueError, match='insufficient_target_rows'):
        target_spread(assay_round_desk.sample_bottle_population.pool_deviation_training[:1])


def test_group_effect_reports_counts_and_requires_live_rows(assay_round_desk):
    from lanewatch.pool_logit.service import spot_effect
    chosen = next(iter(assay_round_desk.active_sample_bottles.values())).bathing_class
    swim_clearance_report = spot_effect(assay_round_desk.pool_deviation_model, assay_round_desk.active_sample_bottles.values(), chosen)
    assert swim_clearance_report['chosen'] == chosen
    assert sum(item['rows'] for item in swim_clearance_report['groups']) == len(assay_round_desk.active_sample_bottles)
    assert all(item['rows'] > 0 for item in swim_clearance_report['groups'])
    with pytest.raises(ValueError, match='too_few_spot_rows'):
        spot_effect(assay_round_desk.pool_deviation_model, list(assay_round_desk.active_sample_bottles.values())[:2], chosen)
