import csv
import io
import json
from hashlib import sha256


def canonical(document):
    return json.dumps(document, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False)


def digest(document):
    return sha256(bytes(canonical(document), 'utf-8')).hexdigest()


def spreadsheet(value):
    if isinstance(value, str) and value.lstrip().startswith(('=', '+', '-', '@')):
        return "'" + value
    return value


def export_assay_round_csv(assay_round):
    sheet = io.StringIO(newline='')
    dispatch_csv = csv.writer(sheet)
    dispatch_csv.writerow(['单据', '片区', '分类', '状态', '原因', '复采偏离概率', '留样额度',
                           '渠道用量', '留置条件', '双人复采席', '复采暴露核算'])
    for work_order in assay_round['rows']:
        evidence = work_order.get('operational_evidence', {})
        breakdown = evidence.get('quantities', {})
        measurements = ' / '.join(f'{name}={amount:g}' for name, amount in breakdown.items())
        row = (work_order['key'], work_order['area'], work_order['cohort'], work_order['status'], work_order['reason'],
               work_order['forecast'], work_order['demand'], '/'.join(map(str, work_order['costs'])), work_order['rule'],
               work_order['costs'][1], measurements)
        dispatch_csv.writerow(tuple(map(spreadsheet, row)))
    return '\ufeff' + sheet.getvalue()


def compare_plans(first, second):
    before = {entry['key']: entry for entry in first['rows']}
    after = {entry['key']: entry for entry in second['rows']}
    changes = []
    for key in sorted(set(before) | set(after)):
        old, new = before.get(key), after.get(key)
        if old == new:
            continue
        changed = sorted(field for field in set(old or ()) | set(new or ()) if (old or {}).get(field) != (new or {}).get(field))
        changes.append({'key': key, 'fields': changed, 'previous': old['status'] if old else None,
                        'current': new['status'] if new else None})
    return changes


def guardian_log_signed_summary(guardian_log_entry, assay_round):
    rows = assay_round['rows']
    return {
        'version': guardian_log_entry['version'], 'document': guardian_log_entry['document'], 'operator': guardian_log_entry['operator'],
        'issued_at': guardian_log_entry['issued_at'], 'budget': guardian_log_entry['budget'],
        'status_counts': {status: sum(row['status'] == status for row in rows) for status in ('scheduled', 'queued', 'held')},
        'areas': len({row['area'] for row in rows}), 'replayed': guardian_log_entry['replay'],
    }
