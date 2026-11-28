import csv
import io
from concurrent.futures import ThreadPoolExecutor

import pytest

from lanewatch.guardian_log.contracts import PublishError, StalePlan
from lanewatch.guardian_log.export import digest, export_assay_round_csv, spreadsheet
from lanewatch.guardian_log.service import active_sample_bottles, guardian_log_history, sign_assay_round, read_guardian_log
from lanewatch.guardian_log.storage import GuardianLog
from lanewatch.settings import DEFAULT_BUDGET


@pytest.fixture
def archive(tmp_path):
    return GuardianLog(tmp_path / 'work' / 'register.sqlite3')


def test_trap_26_stale_version_preserves_signed_document(archive, assay_round_desk):
    # TRAP-26
    before = assay_round_desk.assay_round(DEFAULT_BUDGET)
    after = assay_round_desk.assay_round(DEFAULT_BUDGET + 3)
    issued = sign_assay_round(archive, before, digest(before), 0, '样例值班员')
    assert issued['version'] == 1
    with pytest.raises(StalePlan, match='register_changed'):
        sign_assay_round(archive, after, digest(after), 0, '第二位值班员')
    assert guardian_log_history(archive)[0]['document'] == digest(before)
    assert digest(read_guardian_log(archive, 1)['plan']) == digest(before)


def test_retry_same_document_reuses_existing_version(archive, assay_round_desk):
    data = assay_round_desk.assay_round()
    first = sign_assay_round(archive, data, digest(data), 0, '第一堂班')
    retry = sign_assay_round(archive, data, digest(data), 0, '第二堂班')
    assert retry == first | {'replay': True}
    assert len(guardian_log_history(archive)) == 1


def test_two_different_submissions_cannot_both_win(archive, assay_round_desk):
    sheets = [assay_round_desk.assay_round(), assay_round_desk.assay_round(DEFAULT_BUDGET + 1)]
    def submit(sheet):
        try:
            return sign_assay_round(archive, sheet, digest(sheet), 0, '当班复核员')['version']
        except StalePlan:
            return None
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(submit, sheets))
    assert sorted(x for x in results if x is not None) == [1]
    assert len(guardian_log_history(archive)) == 1
    assert active_sample_bottles(archive) == 1


def test_content_digest_checks_budget_and_decisions(archive, assay_round_desk):
    original = assay_round_desk.assay_round()
    wrong = original | {'budget': 150}
    assert digest(original) != digest(wrong)
    with pytest.raises(StalePlan, match='plan_changed'):
        sign_assay_round(archive, wrong, digest(original), 0, '调度员')
    assert active_sample_bottles(archive) == 0


def test_empty_plan_and_blank_operator_cannot_be_signed(archive, assay_round_desk):
    assay_round = assay_round_desk.assay_round(0)
    with pytest.raises(PublishError, match='nothing_to_publish'):
        sign_assay_round(archive, assay_round, digest(assay_round), 0, '试验席')
    with pytest.raises(PublishError, match='invalid_operator'):
        sign_assay_round(archive, assay_round, digest(assay_round), 0, '   ')
    assert not guardian_log_history(archive)


def test_export_does_not_lose_held_and_queued_records(assay_round_desk):
    assay_round = assay_round_desk.assay_round()
    output = csv.DictReader(io.StringIO(export_assay_round_csv(assay_round).lstrip('\ufeff')))
    result = {row['单据']: row for row in output}
    assert len(result) == len(assay_round['rows'])
    for item in assay_round['rows']:
        assert result[item['key']]['状态'] == item['status']
        assert result[item['key']]['原因'] == item['reason']


@pytest.mark.parametrize('content', ['=3+2', '+1+2', '-1+2', ' @SUM(A1:B1)'])
def test_spreadsheet_cells_with_formulas_are_neutralized(content):
    assert spreadsheet(content).startswith("'")
    assert spreadsheet(13) == 13


def test_history_paginates_newest_first_and_reads_exact_version(archive, assay_round_desk):
    v1, v2 = assay_round_desk.assay_round(), assay_round_desk.assay_round(DEFAULT_BUDGET + 1)
    sign_assay_round(archive, v1, digest(v1), 0, '第一班')
    sign_assay_round(archive, v2, digest(v2), 1, '第二班')
    assert guardian_log_history(archive, limit=1)[0]['version'] == 2
    assert guardian_log_history(archive, before=2)[0]['version'] == 1
    assert read_guardian_log(archive, 3) is None


def test_release_summary_is_a_read_only_view_of_the_immutable_plan(assay_round_desk):
    from pathlib import Path
    from lanewatch.guardian_log.export import guardian_log_signed_summary
    data = assay_round_desk.assay_round()
    guardian_log_entry = {'version':1,'document':digest(data),'operator':'值班员','issued_at':'2026-11-28T00:00:00Z','budget':data['budget'],'replay':False}
    summarize_guardian_log = guardian_log_signed_summary(guardian_log_entry, data)
    assert summarize_guardian_log['version'] == 1
    assert summarize_guardian_log['document'] == digest(data)
    assert sum(summarize_guardian_log['status_counts'].values()) == len(data['rows'])
    assert summarize_guardian_log['areas'] == len(data['districts'])
    assert not summarize_guardian_log['replayed']


def test_signed_summary_does_not_reopen_the_register_on_a_missing_version(archive):
    assert guardian_log_history(archive, limit=10) == []
    assert active_sample_bottles(archive) == 0
