from collections import Counter
from dataclasses import replace

import pytest

from lanewatch.pool_routes.service import prepare_assay_round, propose_assay_round_line
from lanewatch.bath_balance.accounting import pool_deviation_observed_risk, balance_assay_round, settle_assay_round
from lanewatch.bath_balance.service import compare, assay_round_replay_batches
from lanewatch.settings import DEFAULT_BUDGET, EXPOSURE_LIMIT, HIGH_FIRST, TARGET_MAX


def actual_plan(assay_round_desk, budget):
    assay_round_capacity = assay_round_desk.assay_round_capacity(budget)
    choices = [propose_assay_round_line(sample_bottle, assay_round_desk.forecasts[key], assay_round_desk.sample_amendment_window.sample_amendment_frozen_at) for key, sample_bottle in assay_round_desk.active_sample_bottles.items()]
    return prepare_assay_round(choices, assay_round_capacity), assay_round_capacity


@pytest.mark.parametrize('available', [0, 1, 4, DEFAULT_BUDGET, 55, 150])
def test_conservation_and_channel_balances(assay_round_desk, available):
    sheet, budget = actual_plan(assay_round_desk, available)
    audit = balance_assay_round(sheet, budget)
    counts = Counter(item.status for item in sheet.rows)
    assert audit['counts'] == {key: counts[key] for key in ('scheduled', 'held', 'queued')}
    assert audit['spent'] + audit['unused'] == available
    assert all(x + y + z == n for x, y, z, n in zip(audit['channels_used'], audit['channels_remaining'], audit['reserved'], audit['opening']))


def test_manual_overbooking_cannot_reconcile(assay_round_desk):
    schedule, assay_round_capacity = actual_plan(assay_round_desk, DEFAULT_BUDGET)
    bad = replace(schedule, remaining=schedule.remaining + 1)
    with pytest.raises(ValueError, match='dispatch_capacity_mismatch'):
        balance_assay_round(bad, assay_round_capacity)


def test_channel_debit_mismatch_is_identified(assay_round_desk):
    schedule, cap = actual_plan(assay_round_desk, DEFAULT_BUDGET)
    modified = replace(schedule, assay_round_unused_channels=(schedule.assay_round_unused_channels[0] + 1, *schedule.assay_round_unused_channels[1:]))
    with pytest.raises(ValueError, match='channel_balance_mismatch:0'):
        balance_assay_round(modified, cap)


def test_loss_orientation_matches_business_meaning():
    assert pool_deviation_observed_risk(0) == (0 if HIGH_FIRST else TARGET_MAX)
    assert pool_deviation_observed_risk(TARGET_MAX) == (TARGET_MAX if HIGH_FIRST else 0)


def test_zero_budget_has_no_realized_priority_value(assay_round_desk):
    assay_round_comparison = compare(assay_round_desk.pool_deviation_model, assay_round_desk.swim_clearance_report, assay_round_desk.sample_bottle_population.swim_clearance_holdout, assay_round_desk.assay_round_capacity(0))
    assert assay_round_comparison.pool_deviation_model.value == assay_round_comparison.pool_deviation_baseline.value == 0
    assert assay_round_comparison.pool_deviation_model.missed == assay_round_comparison.pool_deviation_model.exposed
    assert assay_round_comparison.gained == assay_round_comparison.lost == ()


def test_replay_never_compares_different_work_orders(assay_round_desk):
    days = list(assay_round_replay_batches(assay_round_desk.pool_deviation_model, assay_round_desk.swim_clearance_report, assay_round_desk.sample_bottle_population.swim_clearance_holdout, assay_round_desk.assay_round_capacity(4)))
    assert len(days) > 1
    for assay_round_candidate, prior, outcome in days:
        assert {row.propose_assay_round_line.key for row in assay_round_candidate.rows} == {row.propose_assay_round_line.key for row in prior.rows} == set(outcome)
        assert settle_assay_round(assay_round_candidate, outcome).exposed == settle_assay_round(prior, outcome).exposed


def test_unpaired_actual_does_not_silently_become_zero(assay_round_desk):
    sheet, _ = actual_plan(assay_round_desk, DEFAULT_BUDGET)
    with pytest.raises(ValueError, match='outcome_not_matched'):
        settle_assay_round(sheet, {})


def test_held_high_value_is_visible_and_never_counted_as_caught(assay_round_desk):
    sheet, _ = actual_plan(assay_round_desk, 0)
    lab_result_outcomes = {row.propose_assay_round_line.key: (TARGET_MAX if HIGH_FIRST else 0) for row in sheet.rows}
    audit = settle_assay_round(sheet, lab_result_outcomes)
    assert audit.held_exposure > 0
    assert audit.exposed == len(sheet.rows) == audit.missed
    assert audit.value == audit.assay_round_selected == 0


def test_district_spend_reconciles_with_the_total_and_separates_waiting_exposure(assay_round_desk):
    assay_round = assay_round_desk.assay_round(4)
    totals = assay_round['districts']
    assert sum(value['spent'] for value in totals.values()) == assay_round['audit']['spent']
    assert sum(value['held'] for value in totals.values()) == assay_round['audit']['counts']['held']
    assert sum(value['queued'] for value in totals.values()) == assay_round['audit']['counts']['queued']
    assert any(value['unserved_priority'] > 0 for value in totals.values())
    for channel, assay_round_consumed in enumerate(assay_round['audit']['channels_used']):
        assert sum(value['channel_use'][channel] for value in totals.values()) == assay_round_consumed


def test_budget_curve_is_monotonic_in_capacity_and_uses_same_order_population(assay_round_desk):
    from lanewatch.bath_balance.service import assay_round_budget_curve
    curve = assay_round_budget_curve(assay_round_desk.pool_deviation_model, assay_round_desk.swim_clearance_report, assay_round_desk.sample_bottle_population.swim_clearance_holdout, 25, 5)
    assert [row['budget'] for row in curve] == [0, 5, 10, 15, 20, 25]
    assert all(row['selected'] >= row['exposed'] - row['missed'] >= 0 for row in curve)
    with pytest.raises(ValueError, match='invalid_curve_range'):
        assay_round_budget_curve(assay_round_desk.pool_deviation_model, assay_round_desk.swim_clearance_report, assay_round_desk.sample_bottle_population.swim_clearance_holdout, 0, 5)


def test_channel_accounting_has_three_independent_ledgers(assay_round_desk):
    from lanewatch.bath_balance.audit import assay_round_channel_summary
    assay_round = assay_round_desk.assay_round()
    swim_clearance_report = assay_round_desk.assay_round_channel_audit()
    total = assay_round_desk.assay_round_capacity(assay_round['budget'])
    assert {item['channel'] for item in swim_clearance_report['channels']} == {'primary','secondary','transport'}
    assert all(item['used'] + item['remaining'] + item['reserved'] == item['opening'] for item in swim_clearance_report['channels'])
    assert [item['opening'] for item in swim_clearance_report['channels']] == list(total.assay_round_channels)


def test_exposure_per_group_does_not_mix_observed_groups(assay_round_desk):
    from lanewatch.bath_balance.audit import pool_deviation_exposure_by_group
    from lanewatch.pool_routes.service import prepare_assay_round, propose_assay_round_line
    choices = [propose_assay_round_line(row, assay_round_desk.forecasts[key], assay_round_desk.sample_amendment_window.sample_amendment_frozen_at) for key,row in list(assay_round_desk.active_sample_bottles.items())[:18]]
    sheet = prepare_assay_round(choices, assay_round_desk.assay_round_capacity(12))
    lab_result_outcomes = {row.propose_assay_round_line.key: 1.0 for row in sheet.rows}
    swim_clearance_report = pool_deviation_exposure_by_group(sheet.rows, lab_result_outcomes)
    assert sum(item['orders'] for item in swim_clearance_report.values()) == 18
    assert all(item['accepted'] <= item['orders'] for item in swim_clearance_report.values())
    assert all(-1e-6 <= item['share'] <= 1 for item in swim_clearance_report.values())
    assert sum(item['accepted'] for item in swim_clearance_report.values()) == len(sheet.assay_round_selected())


def test_negative_wait_window_or_release_before_availability_is_refused():
    from lanewatch.bath_balance.audit import decision_lag, order_key
    from datetime import datetime, timezone
    with pytest.raises(ValueError, match='negative_dispatch_window'):
        order_key(1, -1, 'bad')
    with pytest.raises(ValueError, match='release_before_availability'):
        decision_lag(datetime(2026,10,1,tzinfo=timezone.utc), datetime(2026,9,30,tzinfo=timezone.utc))
    assert order_key(2, 4, 'b') < order_key(1, 1, 'a')
