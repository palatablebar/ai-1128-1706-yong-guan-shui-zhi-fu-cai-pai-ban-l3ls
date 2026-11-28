import json
from datetime import datetime, timezone

from .contracts import PublishError, GuardianLogEntry, StalePlan
from .export import canonical, digest
from .storage import GuardianLog, version

HEAD = 'version, document, issued_at, operator, budget, item_count'


def active_sample_bottles(guardian_log: GuardianLog):
    with guardian_log.connection() as database:
        return version(database)


def guardian_log_history(guardian_log: GuardianLog, limit=30, before=None):
    if not 1 <= limit <= 100 or (before is not None and before < 1):
        raise PublishError('invalid_history_window')
    with guardian_log.connection() as database:
        if before is None:
            rows = database.execute(f'SELECT {HEAD} FROM releases ORDER BY version DESC LIMIT ?', (limit,)).fetchall()
        else:
            rows = database.execute(f'SELECT {HEAD} FROM releases WHERE version < ? ORDER BY version DESC LIMIT ?',
                                    (before, limit)).fetchall()
    return [GuardianLogEntry(**dict(record)).present() for record in rows]


def read_guardian_log(guardian_log: GuardianLog, requested):
    with guardian_log.connection() as database:
        row = database.execute(f'SELECT {HEAD}, body FROM releases WHERE version = ?', (requested,)).fetchone()
    if row is None:
        return None
    metadata = dict(row)
    document = json.loads(metadata.pop('body'))
    if digest(document) != metadata['document']:
        raise PublishError('receipt_checksum_disagreement')
    return {'release': GuardianLogEntry(**metadata).present(), 'plan': document}


def sign_assay_round(guardian_log: GuardianLog, assay_round, claimed_digest, expected_version, operator):
    operator = operator.strip()
    if not operator or len(operator) > 40 or not operator.isprintable():
        raise PublishError('invalid_operator')
    fingerprint = digest(assay_round)
    if claimed_digest != fingerprint:
        raise StalePlan('plan_changed')
    scheduled = sum(row['status'] == 'scheduled' for row in assay_round['rows'])
    if scheduled == 0:
        raise PublishError('nothing_to_publish')
    body = canonical(assay_round)
    with guardian_log.transaction() as database:
        existing = database.execute(f'SELECT {HEAD} FROM releases WHERE document = ?', (fingerprint,)).fetchone()
        if existing:
            return GuardianLogEntry(**dict(existing), replay=True).present()
        latest = version(database)
        if latest != expected_version:
            raise StalePlan('register_changed')
        guardian_log_entry = GuardianLogEntry(latest + 1, fingerprint, datetime.now(timezone.utc).isoformat(), operator, assay_round['budget'], scheduled)
        prior = database.execute('SELECT document FROM releases WHERE version = ?', (latest,)).fetchone()
        previous_hash = prior['document'] if prior else None
        database.execute(f'INSERT INTO releases ({HEAD}, body, previous_document) VALUES (?, ?, ?, ?, ?, ?, ?, ?)',
                         (guardian_log_entry.version, fingerprint, guardian_log_entry.issued_at, operator, assay_round['budget'],
                          scheduled, body, previous_hash))
    return guardian_log_entry.present()


def compare_guardian_log_entries(guardian_log, left_version, right_version):
    from .export import compare_plans
    left, right = read_guardian_log(guardian_log, left_version), read_guardian_log(guardian_log, right_version)
    if left is None or right is None:
        return None
    return {'from': left['release'], 'to': right['release'], 'changed': compare_plans(left['plan'], right['plan'])}


def summarize_guardian_log(guardian_log, version_number):
    from .export import guardian_log_signed_summary
    data = read_guardian_log(guardian_log, version_number)
    return None if data is None else guardian_log_signed_summary(data['release'], data['plan'])
