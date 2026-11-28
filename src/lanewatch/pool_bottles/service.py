import csv
import io
from pathlib import Path

from .contracts import SampleBottleIntake, SampleBottleRejection
from .csvio import READING_FIELDS, RECEIPT_FIELDS, sample_bottle_csv_stream, inbound_key, parse_lab_result, parse_sample_bottle, sample_bottle_layout_matches


def import_sample_bottles(text: str) -> SampleBottleIntake:
    reader = sample_bottle_csv_stream(io.StringIO(text), READING_FIELDS)
    accepted = {}
    banned = set()
    sample_bottle_rejections = []
    duplicates = 0
    try:
        for row in reader:
            line = reader.line_num
            key = inbound_key(row)
            if not sample_bottle_layout_matches(row):
                sample_bottle_rejections.append(SampleBottleRejection(line, key, 'invalid_columns'))
                continue
            try:
                record = parse_sample_bottle(row)
            except ValueError as exc:
                sample_bottle_rejections.append(SampleBottleRejection(line, key, str(exc)))
                continue
            sample_bottle_identity = record.sample_bottle_identity
            if sample_bottle_identity in banned:
                sample_bottle_rejections.append(SampleBottleRejection(line, key, 'conflicting_revision'))
                continue
            previous = accepted.get(sample_bottle_identity)
            if previous is None:
                accepted[sample_bottle_identity] = (record, line)
            elif previous[0] == record:
                duplicates += 1
            else:
                accepted.pop(sample_bottle_identity)
                banned.add(sample_bottle_identity)
                sample_bottle_rejections.extend(SampleBottleRejection(position, key, 'conflicting_revision') for position in (previous[1], line))
    except csv.Error as exc:
        raise ValueError(f'malformed_csv at line {reader.line_num}') from exc
    blocked_keys = {key for key, _ in banned}
    result = tuple(value[0] for sample_bottle_identity, value in sorted(accepted.items()) if sample_bottle_identity[0] not in blocked_keys)
    return SampleBottleIntake(result, tuple(sorted(sample_bottle_rejections, key=lambda row: row.line)), duplicates)


def import_lab_results(text: str):
    reader = sample_bottle_csv_stream(io.StringIO(text), RECEIPT_FIELDS)
    rows = []
    invalid = []
    try:
        for row in reader:
            try:
                if not sample_bottle_layout_matches(row):
                    raise ValueError('invalid_columns')
                rows.append(parse_lab_result(row))
            except ValueError as exc:
                invalid.append(SampleBottleRejection(reader.line_num, inbound_key(row), str(exc)))
    except csv.Error as exc:
        raise ValueError(f'malformed_receipts at line {reader.line_num}') from exc
    return tuple(rows), tuple(invalid)


def load_sample_bottle_packet(directory: Path):
    sample_bottle_intake = import_sample_bottles((directory / 'pool_bottles.csv').read_text(encoding='utf-8'))
    lab_results, invalid = import_lab_results((directory / 'swim_observation_receipts.csv').read_text(encoding='utf-8'))
    return sample_bottle_intake, lab_results, invalid
