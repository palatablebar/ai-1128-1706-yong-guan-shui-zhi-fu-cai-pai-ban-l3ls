import csv
from datetime import datetime, timezone
from math import isfinite
from unicodedata import normalize

from .contracts import SampleBottle, LabResult
from ..settings import SIGNALS, COHORTS, CLASSIFIER

FIELDS = tuple(field[0] for field in SIGNALS)
BASE_FIELDS = (
    'key', 'revision', 'area', 'cohort', 'observed_at', 'received_at', 'due_at',
    'demand', 'impact', 'locked', 'clearance', 'phase',
)
READING_FIELDS = (*BASE_FIELDS, *FIELDS)
RECEIPT_FIELDS = ('key', 'revision', 'confirmed_at', 'received_at', 'value')


NATIVE_READING_COLUMNS = ('bottle_label', 'lab_revision', 'swimming_lane', 'bathing_class', 'drawn_at', 'sample_registered', 'open_lane_until', 'sample_units', 'attendance_rank', 'closure_retest', 'dual_verified', 'pool_session') + FIELDS
NATIVE_RECEIPT_COLUMNS = ('bottle_label', 'lab_revision', 'assayed_at', 'report_recorded', 'deviation_flag')


def instant(text: str) -> datetime:
    value = datetime.fromisoformat(text.strip())
    if value.utcoffset() is None:
        raise ValueError('timezone_required')
    return value.astimezone(timezone.utc)


def unsigned(text: str, low: int, high: int, label: str) -> int:
    try:
        value = int(text)
    except ValueError as exc:
        raise ValueError(label) from exc
    if not low <= value <= high:
        raise ValueError(label)
    return value


def flag(token: str) -> bool:
    value = token.strip().lower()
    if value not in {'yes', 'no'}:
        raise ValueError('invalid_flag')
    return value == 'yes'


def number(raw: str) -> float:
    value = float(normalize('NFKC', raw.strip()))
    if not isfinite(value):
        raise ValueError('nonfinite_measurement')
    return value


def _reading_cells(row):
    mapped = {}
    for input_name, native_name in zip(READING_FIELDS, NATIVE_READING_COLUMNS, strict=True):
        mapped[native_name] = row[input_name]
    return mapped


def _result_cells(row):
    return {
        'bottle_label': row['key'],
        'lab_revision': row['revision'],
        'assayed_at': row['confirmed_at'],
        'report_recorded': row['received_at'],
        'deviation_flag': row['value'],
    }


def _signal(token, label, low, high):
    text = token.strip()
    if text in ('', 'NA', 'NULL'):
        return None
    measured = number(text)
    if low <= measured <= high:
        return measured
    raise ValueError(f'outside_range:{label}')


def parse_sample_bottle(row: dict[str, str]) -> SampleBottle:
    cells = row if 'bottle_label' in row else _reading_cells(row)
    key, swimming_lane = cells['bottle_label'].strip(), cells['swimming_lane'].strip()
    if not key or not swimming_lane or len(key) > 48 or any(c in key for c in '\r\n\t'):
        raise ValueError('invalid_ticket_key')
    pool_session = cells['pool_session']
    if pool_session not in {'history', 'current'}:
        raise ValueError('invalid_phase')
    sample_bottle_observed, sample_bottle_received, due = (instant(cells[name]) for name in ('drawn_at', 'sample_registered', 'open_lane_until'))
    if sample_bottle_received < sample_bottle_observed or due <= sample_bottle_observed:
        raise ValueError('invalid_date_order')
    turbidity = _signal(row['turbidity'], 'turbidity', 0.0, 4.0)
    visits = _signal(row['visits'], 'visits', 7.0, 190.0)
    hours_since = _signal(row['hours_since'], 'hours_since', 1.0, 28.0)
    bathing_class = cells['bathing_class'].strip()
    if not bathing_class:
        raise ValueError('missing_cohort')
    if pool_session == 'history' and bathing_class not in COHORTS:
        raise ValueError('unknown_training_cohort')
    return SampleBottle(
        key=key, lab_revision=unsigned(cells['lab_revision'], 1, 999, 'invalid_revision'),
        swimming_lane=swimming_lane, bathing_class=bathing_class, drawn_at=sample_bottle_observed, sample_registered=sample_bottle_received, open_lane_until=due,
        values=(turbidity, visits, hours_since), sample_units=unsigned(cells['sample_units'], 1, 24, 'invalid_demand'),
        attendance_rank=unsigned(cells['attendance_rank'], 1, 9, 'invalid_impact'), closure_retest=flag(cells['closure_retest']),
        dual_verified=flag(cells['dual_verified']), pool_session=pool_session,
    )


def parse_lab_result(row: dict[str, str]) -> LabResult:
    cells = row if 'bottle_label' in row else _result_cells(row)
    key = cells['bottle_label'].strip()
    confirmed, sample_bottle_received = (instant(cells[field]) for field in ('assayed_at', 'report_recorded'))
    value = number(cells['deviation_flag'])
    if not key or sample_bottle_received < confirmed or value < 0 or (CLASSIFIER and value not in (0, 1)):
        raise ValueError('invalid_receipt')
    return LabResult(key, unsigned(cells['lab_revision'], 1, 999, 'invalid_revision'), confirmed, sample_bottle_received, value)


def sample_bottle_csv_stream(lines, sample_bottle_columns):
    reader = csv.DictReader(lines, strict=True)
    if not reader.fieldnames:
        raise ValueError('empty_file')
    reader.fieldnames[0] = reader.fieldnames[0].lstrip('\ufeff')
    fields = reader.fieldnames
    if len(fields) != len(set(fields)):
        raise ValueError('invalid_header')
    native = NATIVE_READING_COLUMNS if sample_bottle_columns == READING_FIELDS else NATIVE_RECEIPT_COLUMNS
    if set(fields) not in (set(native), set(sample_bottle_columns)):
        raise ValueError('invalid_header')
    return reader


def sample_bottle_layout_matches(row):
    return None not in row and all(value is not None for value in row.values())


def inbound_key(row):
    return row.get('bottle_label') or row.get('key') or ''
