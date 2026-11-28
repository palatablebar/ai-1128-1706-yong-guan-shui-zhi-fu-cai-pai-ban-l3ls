from dataclasses import replace
from datetime import timedelta

import pytest

from lanewatch.pool_routes.domain import assay_round_eligibility
from lanewatch.pool_routes.service import propose_assay_round_line
from lanewatch.settings import COHORTS


@pytest.mark.parametrize('case', ((1, (2.9, 145, 14), 1.5, 'lesson_overlap', (1, 1, 1)), (1, (2.9, 145, 14), 2, None, (2, 2, 1))))
def test_specific_domain_transition(case, assay_round_desk, assay_round_eligible):
    group, values, remaining, expected_hold, expected_channels = case
    due = assay_round_desk.sample_amendment_window.sample_amendment_frozen_at + timedelta(hours=remaining)
    row = replace(assay_round_eligible, bathing_class=COHORTS[group], values=values, sample_units=3,
                  closure_retest=False, dual_verified=True, open_lane_until=due)
    assay_round_channels, hold, rule, multiplier = assay_round_eligibility(row, remaining)
    assert assay_round_channels == expected_channels
    assert hold == expected_hold
    assert rule.strip()
    assert multiplier > 0
    dispatched = propose_assay_round_line(row, assay_round_desk.forecasts[assay_round_eligible.key], assay_round_desk.sample_amendment_window.sample_amendment_frozen_at)
    assert dispatched.assay_round_resource_units == expected_channels
    assert dispatched.assay_round_hold_reason == expected_hold
    assert dispatched.rule == rule
    assert dispatched.assay_round_hours_left == remaining


def test_domain_hold_cannot_consume_capacity(assay_round_desk, assay_round_eligible):
    from lanewatch.pool_routes.service import prepare_assay_round
    config = assay_round_desk.assay_round_capacity(80)
    group, values, hours, hold, _ = (1, (2.9, 145, 14), 1.5, 'lesson_overlap', (1, 1, 1))
    sample_bottle = replace(assay_round_eligible, bathing_class=COHORTS[group], values=values, sample_units=3,
                      closure_retest=False, dual_verified=True,
                      open_lane_until=assay_round_desk.sample_amendment_window.sample_amendment_frozen_at + timedelta(hours=hours))
    swim_clearance = assay_round_desk.forecasts[assay_round_eligible.key]
    job = propose_assay_round_line(sample_bottle, swim_clearance, assay_round_desk.sample_amendment_window.sample_amendment_frozen_at)
    decision = prepare_assay_round([job], config)
    assert decision.rows[0].reason == hold
    assert decision.rows[0].status == 'held'
    assert decision.remaining == config.total
    assert tuple(a+b for a,b in zip(decision.assay_round_unused_channels,decision.assay_round_protected_units)) == config.assay_round_channels
