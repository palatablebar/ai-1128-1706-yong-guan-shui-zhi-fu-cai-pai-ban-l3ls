from dataclasses import replace
from datetime import timedelta

import pytest

from lanewatch.pool_routes.contracts import AssayRoundCapacity, AssayRoundCandidate
from lanewatch.pool_routes.domain import assay_round_eligibility, assay_round_protected_units
from lanewatch.pool_routes.service import prepare_assay_round, propose_assay_round_line
from lanewatch.settings import CHANNEL_LIMITS


def job(key, swimming_lane='东区', assay_round_priority=4, cost=(1, 1, 1), sample_units=1, gate=None):
    return AssayRoundCandidate(key, swimming_lane, 'fixture-group', cost, sample_units, assay_round_priority, gate, '验证申请', 8, 2)


def test_protected_receipts_hold_even_under_large_budget(assay_round_desk):
    assay_round = assay_round_desk.assay_round(150)
    decisions = {item['key']: item for item in assay_round['rows']}
    protected = [row for row in assay_round_desk.active_sample_bottles.values() if row.closure_retest]
    assert protected
    for row in protected:
        assert decisions[row.key]['status'] == 'held'
        assert decisions[row.key]['reason'] == 'custody_locked'


def test_zero_budget_only_queues_eligible_rows(assay_round_desk):
    document = assay_round_desk.assay_round(0)
    assert document['audit']['spent'] == 0
    assert document['audit']['counts']['scheduled'] == 0
    assert document['audit']['counts']['held'] > 0
    assert document['audit']['counts']['queued'] > 0
    assert all(row['reason'] == 'budget_exhausted' for row in document['rows'] if row['status'] == 'queued')


def test_shared_area_quota_prevents_same_area_from_occupying_every_slot():
    rows = [job('C', swimming_lane='西区'), job('A'), job('B')]
    sheet = prepare_assay_round(rows, AssayRoundCapacity(5, (6, 6, 6), 1))
    decisions = {row.propose_assay_round_line.key: row for row in sheet.rows}
    assert decisions['A'].status == decisions['C'].status == 'scheduled'
    assert decisions['B'].reason == 'area_limit'
    assert sheet.remaining == 3


def test_trap_19_priority_is_order_independent():
    # TRAP-19
    before = [job('B'), job('D', assay_round_priority=10), job('A')]
    cap = AssayRoundCapacity(2, (6, 6, 6), 3)
    a, b = prepare_assay_round(before, cap), prepare_assay_round(list(reversed(before)), cap)
    assert a == b
    assert [r.propose_assay_round_line.key for r in a.assay_round_selected()] == ['D', 'A']


def test_failed_channel_does_not_partially_debit_other_channels():
    cap = AssayRoundCapacity(9, (4, 0, 5), 3)
    impossible = job('X', assay_round_priority=9, cost=(3, 1, 0))
    assay_round_possible = job('Y', assay_round_priority=1, cost=(2, 0, 1))
    sheet = prepare_assay_round([impossible, assay_round_possible], cap)
    assert sheet.rows[0].reason == 'channel_exhausted:1'
    assert sheet.rows[1].status == 'scheduled'
    assert sheet.remaining == 8
    assert all(balance >= 0 for balance in sheet.assay_round_unused_channels)


def test_duplicate_work_order_is_rejected_without_returning_partial_plan():
    with pytest.raises(ValueError, match='duplicate_dispatch_key'):
        prepare_assay_round([job('same'), job('same', swimming_lane='西区')], AssayRoundCapacity(10, (10, 10, 10), 2))


def test_due_at_exact_freeze_is_hold(assay_round_desk, assay_round_eligible):
    review = assay_round_desk.forecasts[assay_round_eligible.key]
    due = replace(assay_round_eligible, open_lane_until=assay_round_desk.sample_amendment_window.sample_amendment_frozen_at)
    result = propose_assay_round_line(due, review, assay_round_desk.sample_amendment_window.sample_amendment_frozen_at)
    assert result.assay_round_hours_left == 0
    assert result.assay_round_hold_reason == 'missed_window'


def test_contract_cannot_reserve_more_than_exists():
    for limit in [(0, 0, 0), CHANNEL_LIMITS]:
        reserve = assay_round_protected_units(AssayRoundCapacity(30, limit, 4))
        assert len(reserve) == len(limit)
        assert all(0 <= amount <= count for amount, count in zip(reserve, limit))


def test_domain_constraint_is_seen_from_plan_evidence(assay_round_desk):
    for entry in assay_round_desk.assay_round()['rows']:
        row = assay_round_desk.active_sample_bottles[entry['key']]
        hours = (row.open_lane_until - assay_round_desk.sample_amendment_window.sample_amendment_frozen_at).total_seconds() / 3600
        assay_round_resource_units, hold, rule, weight = assay_round_eligibility(row, hours)
        assert assay_round_resource_units == entry['costs']
        assert rule == entry['rule']
        assert weight > 0


def test_budget_alternative_reports_exactly_the_added_and_removed_work_orders(assay_round_desk):
    before, after = assay_round_desk.assay_round(0), assay_round_desk.assay_round(25)
    net = assay_round_desk.alternatives(0, 25)
    existing = {x['key'] for x in before['rows'] if x['status'] == 'scheduled'}
    upcoming = {x['key'] for x in after['rows'] if x['status'] == 'scheduled'}
    assert set(net['in']) == upcoming - existing
    assert set(net['out']) == existing - upcoming
    assert net['before_scheduled'] == len(existing)
    assert net['after_scheduled'] == len(upcoming)
    closure_retest = {x['key'] for x in before['rows'] if x['reason'] == 'custody_locked'}
    assert not closure_retest.intersection(row['key'] for row in net['changes'])
    assert not assay_round_desk.alternatives(25,25)['changes']


def test_unmet_orders_reference_a_real_accepted_order_not_an_imaginary_slot():
    from lanewatch.pool_routes.service import assay_round_unmet
    rows = [job('accepted', swimming_lane='东区', assay_round_priority=9, cost=(1, 2, 3)), job('waiting', swimming_lane='东区', assay_round_priority=2, cost=(1, 1, 0))]
    assay_round = prepare_assay_round(rows, AssayRoundCapacity(1, (6, 6, 6), 2))
    blocked = assay_round_unmet(rows, assay_round)
    assert len(blocked) == 1
    assert blocked[0]['blocked'] == 'waiting'
    assert blocked[0]['used'] == 'accepted'
    assert blocked[0]['priority_gap'] > 0
    assert work_order_balance(assay_round) == AssayRoundCapacity(1, (6, 6, 6), 2).total


def work_order_balance(assay_round):
    return sum(row.propose_assay_round_line.sample_units for row in assay_round.assay_round_selected()) + assay_round.remaining
