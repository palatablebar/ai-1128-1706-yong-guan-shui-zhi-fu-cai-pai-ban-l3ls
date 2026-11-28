from collections import Counter

from .contracts import AssayRound, AssayRoundCapacity, AssayRoundLine, AssayRoundCandidate
from .domain import assay_round_eligibility, prioritize, assay_round_protected_units
from ..settings import MAX_AREA_SHARES


def propose_assay_round_line(sample_bottle, swim_clearance, sample_amendment_frozen_at, pool_deviation_baseline=None):
    remaining = (sample_bottle.open_lane_until - sample_amendment_frozen_at).total_seconds() / 3600
    assay_round_resource_units, local_hold, rule, multiplier = assay_round_eligibility(sample_bottle, remaining)
    assay_round_protective_hold = ('custody_locked' if sample_bottle.closure_retest else 'missing_clearance' if not sample_bottle.dual_verified
                       else 'missed_window' if remaining <= 0 else 'requires_evidence' if swim_clearance.requires_review
                       else local_hold)
    effect = swim_clearance.action_risk if pool_deviation_baseline is None else pool_deviation_baseline
    assay_round_priority = prioritize(sample_bottle, remaining, assay_round_resource_units, effect, multiplier)
    return AssayRoundCandidate(sample_bottle.key, sample_bottle.swimming_lane, sample_bottle.bathing_class, assay_round_resource_units, sample_bottle.sample_units, assay_round_priority,
                  assay_round_protective_hold, rule, round(remaining, 2), sample_bottle.attendance_rank)


class _ShiftLedger:
    def __init__(self, opening):
        self.protected = assay_round_protected_units(opening)
        self.balances = [limit - hold for limit, hold in zip(opening.assay_round_channels, self.protected, strict=True)]
        self.ticket_budget = opening.total
        self.max_area = opening.area_limit
        self.area_slots = Counter()
        self.group_slots = Counter()

    def try_assign(self, ticket):
        if ticket.sample_units > self.ticket_budget:
            return 'budget_exhausted'
        if ticket.bathing_class in MAX_AREA_SHARES and self.group_slots[ticket.bathing_class] >= MAX_AREA_SHARES[ticket.bathing_class]:
            return 'cohort_limit'
        if self.area_slots[ticket.swimming_lane] == self.max_area:
            return 'area_limit'
        bundle = tuple(balance - cost for balance, cost in zip(self.balances, ticket.assay_round_resource_units, strict=True))
        for channel, residual in enumerate(bundle):
            if residual < 0:
                return f'channel_exhausted:{channel}'
        self.balances[:] = bundle
        self.ticket_budget -= ticket.sample_units
        self.area_slots[ticket.swimming_lane] += 1
        self.group_slots[ticket.bathing_class] += 1
        return 'assigned'


def prepare_assay_round(assay_round_candidates, assay_round_capacity):
    assay_round_candidates = tuple(assay_round_candidates)
    candidates = {ticket.key: ticket for ticket in assay_round_candidates}
    if len(assay_round_candidates) != len(candidates):
        raise ValueError('duplicate_dispatch_key')
    ledger = _ShiftLedger(assay_round_capacity)
    queue = sorted(candidates.values(), key=lambda ticket: (-ticket.assay_round_priority, ticket.assay_round_hours_left, ticket.key))
    assay_round_items = []
    for ticket in queue:
        if ticket.assay_round_hold_reason:
            assay_round_items.append(AssayRoundLine(ticket, 'held', ticket.assay_round_hold_reason))
            continue
        ruling = ledger.try_assign(ticket)
        assay_round_items.append(AssayRoundLine(ticket, 'scheduled' if ruling == 'assigned' else 'queued', ruling))
    return AssayRound(tuple(assay_round_items), ledger.ticket_budget, tuple(ledger.balances), ledger.protected)


def scenario(assay_round_candidates, regular: AssayRoundCapacity, amended: AssayRoundCapacity):
    original, proposed = prepare_assay_round(assay_round_candidates, regular), prepare_assay_round(assay_round_candidates, amended)
    pool_deviation_baseline = {row.propose_assay_round_line.key: row for row in original.rows}
    moved = []
    for row in proposed.rows:
        before = pool_deviation_baseline[row.propose_assay_round_line.key]
        if (before.status, before.reason) == (row.status, row.reason):
            continue
        moved.append({'key': row.propose_assay_round_line.key, 'area': row.propose_assay_round_line.swimming_lane,
                      'was': before.status, 'now': row.status, 'before_reason': before.reason,
                      'new_reason': row.reason, 'demand': row.propose_assay_round_line.sample_units})
    return {
        'initial': regular.total, 'proposed': amended.total, 'changes': moved,
        'before_scheduled': len(original.assay_round_selected()), 'after_scheduled': len(proposed.assay_round_selected()),
        'in': [row['key'] for row in moved if row['now'] == 'scheduled' and row['was'] != 'scheduled'],
        'out': [row['key'] for row in moved if row['now'] != 'scheduled' and row['was'] == 'scheduled'],
    }


def assay_round_unmet(assay_round_candidates, assay_round):
    accepted = {row.propose_assay_round_line.key: row for row in assay_round.rows}
    findings = []
    for item in sorted(assay_round_candidates, key=lambda ticket: (-ticket.assay_round_priority, ticket.key)):
        if accepted[item.key].status == 'scheduled':
            continue
        for nearby in assay_round_candidates:
            if nearby.key == item.key or nearby.swimming_lane != item.swimming_lane or accepted[nearby.key].status != 'scheduled':
                continue
            if nearby.assay_round_priority > item.assay_round_priority and item.assay_round_resource_units[2] < nearby.assay_round_resource_units[2]:
                findings.append({'blocked': item.key, 'used': nearby.key, 'area': nearby.swimming_lane,
                                 'priority_gap': round(nearby.assay_round_priority - item.assay_round_priority, 4),
                                 'channel_gap': [used - blocked for used, blocked in zip(nearby.assay_round_resource_units, item.assay_round_resource_units)]})
                break
    return findings[:20]
