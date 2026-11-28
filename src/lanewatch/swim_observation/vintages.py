from collections import defaultdict


def index_sample_bottles(sample_bottles):
    ledger = defaultdict(list)
    for item in sample_bottles:
        ledger[item.key].append(item)
    for entries in ledger.values():
        entries.sort(key=lambda item: item.lab_revision, reverse=True)
    return ledger


def sample_bottle_available_at(versions, moment):
    for assay_round_candidate in versions:
        if assay_round_candidate.sample_registered <= moment and assay_round_candidate.drawn_at <= moment:
            return assay_round_candidate
    return None


def sample_bottle_first_arrival(versions):
    return min(versions, key=lambda item: (item.sample_registered, item.lab_revision))


def lab_result_index(lab_results):
    ledger = defaultdict(list)
    for result in lab_results:
        ledger[result.key, result.lab_revision].append(result)
    return {key: sorted(values, key=lambda item: (item.sample_registered, item.lab_result_confirmed_at, item.value))
            for key, values in ledger.items()}


def match_lab_result(record, results, horizon):
    assay_round_candidates = results.get(record.sample_bottle_identity)
    if assay_round_candidates is None:
        return None, 'no_receipt'
    arrived = [item for item in assay_round_candidates if item.sample_registered <= horizon]
    if not arrived:
        return None, 'late_receipt'
    valid = [item for item in arrived if item.lab_result_confirmed_at > record.drawn_at]
    if not valid:
        return None, 'premature_receipt'
    if len({item.value for item in valid}) != 1:
        return None, 'conflicting_receipts'
    return valid[-1], None
