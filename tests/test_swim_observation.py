from dataclasses import replace
from datetime import timedelta

import pytest

from lanewatch.pool_bottles.contracts import LabResult
from lanewatch.pool_bottles.service import load_sample_bottle_packet
from lanewatch.swim_observation.contracts import SampleAmendmentWindow
from lanewatch.swim_observation.service import reconstruct_sample_bottle_history
from lanewatch.workflow import ROOT


def test_trap_41_future_revision_is_not_visible(assay_round_desk, visible):
    # TRAP-41
    later = replace(visible, lab_revision=visible.lab_revision + 1, sample_registered=assay_round_desk.sample_amendment_window.sample_amendment_frozen_at + timedelta(seconds=1))
    result = reconstruct_sample_bottle_history([visible, later], [], assay_round_desk.sample_amendment_window)
    assert result.active_sample_bottles == (visible,)
    now = replace(later, sample_registered=assay_round_desk.sample_amendment_window.sample_amendment_frozen_at)
    result = reconstruct_sample_bottle_history([visible, now], [], assay_round_desk.sample_amendment_window)
    assert result.active_sample_bottles == (now,)


def test_trap_42_training_label_at_cutoff_is_mature(assay_round_desk):
    # TRAP-42
    sample = assay_round_desk.sample_bottle_population.pool_deviation_training[2]
    edge = replace(sample.lab_result, sample_registered=assay_round_desk.sample_amendment_window.pool_deviation_fit_end)
    future = replace(edge, sample_registered=edge.sample_registered + timedelta(microseconds=1))
    visible = reconstruct_sample_bottle_history([sample.sample_bottle], [edge], assay_round_desk.sample_amendment_window)
    excluded = reconstruct_sample_bottle_history([sample.sample_bottle], [future], assay_round_desk.sample_amendment_window)
    assert visible.pool_deviation_training[0].lab_result == edge
    assert not excluded.pool_deviation_training
    assert excluded.excluded == {'late_receipt': 1}


def test_training_and_holdout_partition_disjoint(assay_round_desk):
    bathing_class = assay_round_desk.sample_bottle_population
    assert not {p.sample_bottle.key for p in bathing_class.pool_deviation_training} & {p.sample_bottle.key for p in bathing_class.swim_clearance_holdout}
    assert max(p.sample_bottle.drawn_at for p in bathing_class.pool_deviation_training) < assay_round_desk.sample_amendment_window.pool_deviation_fit_end
    assert min(p.sample_bottle.drawn_at for p in bathing_class.swim_clearance_holdout) >= assay_round_desk.sample_amendment_window.swim_clearance_holdout_start
    for pair in bathing_class.pool_deviation_training:
        assert pair.lab_result.sample_registered <= assay_round_desk.sample_amendment_window.pool_deviation_fit_end
        assert pair.lab_result.lab_result_confirmed_at > pair.sample_bottle.drawn_at


def test_trap_23_embargo_membership_is_half_open(assay_round_desk, visible):
    # TRAP-23
    embargo = assay_round_desk.sample_amendment_window.pool_deviation_fit_end
    historical = replace(visible, pool_session='history', drawn_at=embargo, sample_registered=embargo)
    result = reconstruct_sample_bottle_history([historical], [], assay_round_desk.sample_amendment_window)
    assert result.excluded == {'embargo': 1}
    next_phase = replace(historical, drawn_at=assay_round_desk.sample_amendment_window.swim_clearance_holdout_start,
                         sample_registered=assay_round_desk.sample_amendment_window.swim_clearance_holdout_start)
    assert reconstruct_sample_bottle_history([next_phase], [], assay_round_desk.sample_amendment_window).excluded == {'no_receipt': 1}


def test_conflicting_outcomes_not_picked_by_input_order(assay_round_desk):
    pair = assay_round_desk.sample_bottle_population.pool_deviation_training[4]
    a, b = pair.lab_result, replace(pair.lab_result, value=pair.lab_result.value + 1)
    x = reconstruct_sample_bottle_history([pair.sample_bottle], [a, b], assay_round_desk.sample_amendment_window)
    y = reconstruct_sample_bottle_history([pair.sample_bottle], [b, a], assay_round_desk.sample_amendment_window)
    assert not x.pool_deviation_training and not y.pool_deviation_training
    assert x.excluded == y.excluded == {'conflicting_receipts': 1}


def test_no_cross_phase_revision_can_promote_a_work_order(assay_round_desk, visible):
    wrong_phase = replace(visible, lab_revision=2, pool_session='history')
    result = reconstruct_sample_bottle_history([visible, wrong_phase], [], assay_round_desk.sample_amendment_window)
    assert not result.active_sample_bottles
    assert result.excluded == {'mixed_phase_revision': 1}


def test_point_in_time_evidence_does_not_read_the_reinspection(assay_round_desk):
    sample_bottle_intake, lab_results, _ = load_sample_bottle_packet(ROOT / 'sample_data')
    pair = next(row for row in assay_round_desk.sample_bottle_population.pool_deviation_training if any(r.key == row.sample_bottle.key and r.lab_revision == 2 for r in sample_bottle_intake.records))
    active_sample_bottles = assay_round_desk.detail(pair.sample_bottle.key)['evidence']
    assert active_sample_bottles['revision'] == 1
    assert active_sample_bottles['known_target'] == pair.lab_result.value
    assert active_sample_bottles['role'] == 'training'


def test_naive_or_inverted_window_refused(assay_round_desk):
    sample_amendment_window = assay_round_desk.sample_amendment_window
    with pytest.raises(ValueError, match='window_order'):
        SampleAmendmentWindow(sample_amendment_window.swim_clearance_holdout_end, sample_amendment_window.swim_clearance_holdout_start, sample_amendment_window.sample_amendment_frozen_at, 5)
    with pytest.raises(ValueError, match='window_timezone_required'):
        replace(sample_amendment_window, sample_amendment_frozen_at=sample_amendment_window.sample_amendment_frozen_at.replace(tzinfo=None))


def test_area_history_excludes_future_and_unlabelled_orders(assay_round_desk):
    from lanewatch.swim_observation.service import sample_bottle_dispatch_history
    swimming_lane = next(iter(sorted({row.swimming_lane for row in assay_round_desk.active_sample_bottles.values()})))
    before = sample_bottle_dispatch_history(assay_round_desk.sample_bottle_population, assay_round_desk.sample_bottle_intake.records, swimming_lane)
    assert before['area'] == swimming_lane
    assert before['rows']
    for row in before['rows']:
        assert row['observed_at'] < assay_round_desk.sample_amendment_window.sample_amendment_frozen_at.isoformat()
        assert row['status'] in {'matured', 'waiting_evidence'}
    with pytest.raises(ValueError, match='invalid_history_limit'):
        sample_bottle_dispatch_history(assay_round_desk.sample_bottle_population, assay_round_desk.sample_bottle_intake.records, swimming_lane, 0)


def test_revision_diff_does_not_invent_an_unseen_revision(assay_round_desk):
    from lanewatch.swim_observation.service import compare_sample_amendments
    second = next(row for row in assay_round_desk.sample_bottle_intake.records if row.lab_revision>1)
    first = next(row for row in assay_round_desk.sample_bottle_intake.records if row.key==second.key and row.lab_revision==1)
    result = compare_sample_amendments(first, second)
    assert result['key'] == first.key
    assert result['to'] > result['from']
    assert any(item['field']=='impact' for item in result['changes'])
    assert result['received_gap_hours'] == pytest.approx((second.sample_registered-first.sample_registered).total_seconds()/3600)
    with pytest.raises(ValueError, match='revision_not_forward'):
        compare_sample_amendments(second, first)
    with pytest.raises(ValueError, match='different_work_orders'):
        other = next(row for row in assay_round_desk.sample_bottle_intake.records if row.key!=first.key and row.lab_revision==1)
        compare_sample_amendments(first, replace(other, lab_revision=2))
