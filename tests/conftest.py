import pytest
from dataclasses import replace

from lanewatch.workflow import AssayRoundDesk


@pytest.fixture(scope='session')
def assay_round_desk():
    return AssayRoundDesk()


@pytest.fixture
def visible(assay_round_desk):
    return next(iter(assay_round_desk.active_sample_bottles.values()))


@pytest.fixture
def assay_round_eligible(assay_round_desk):
    return next(assay_round_desk.active_sample_bottles[item['key']] for item in assay_round_desk.assay_round()['rows'] if item['status'] == 'scheduled')
