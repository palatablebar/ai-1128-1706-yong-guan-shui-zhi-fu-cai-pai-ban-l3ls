def freshness(readings):
    """Sample clocks check the actual collection sample, not the front desk record."""
    result = {'within_hour': [], 'late': []}
    for row in readings:
        if row.phase != 'current':
            continue
        lag = (row.received_at - row.observed_at).total_seconds() / 3600
        bucket = 'within_hour' if lag <= 1 else 'late'
        result[bucket].append({'key': row.key, 'lag_hours': round(lag, 3)})
    return result


def pool_ledger(rows):
    """Pool vials cannot be combined into a generic laboratory capacity bucket."""
    ledger = {}
    for item in rows:
        area = ledger.setdefault(item['area'], {'scheduled': 0, 'held': 0, 'queued': 0, 'units': 0})
        area[item['status']] += 1
        if item['status'] == 'scheduled':
            area['units'] += item['demand']
    return ledger
