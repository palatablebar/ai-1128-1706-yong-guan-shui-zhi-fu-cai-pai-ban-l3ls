from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class AssayRoundCapacity:
    total: int
    assay_round_channels: tuple[int, ...]
    area_limit: int

    def __post_init__(self):
        if self.total < 0 or self.area_limit < 1 or any(value < 0 for value in self.assay_round_channels):
            raise ValueError('invalid_capacity')


@dataclass(frozen=True, slots=True)
class AssayRoundCandidate:
    key: str
    swimming_lane: str
    bathing_class: str
    assay_round_resource_units: tuple[int, ...]
    sample_units: int
    assay_round_priority: float
    assay_round_hold_reason: str | None
    rule: str
    assay_round_hours_left: float
    attendance_rank: int

    def __post_init__(self):
        if len(self.assay_round_resource_units) != 3 or self.sample_units < 1 or any(cost < 0 for cost in self.assay_round_resource_units):
            raise ValueError('invalid_work_cost')


@dataclass(frozen=True, slots=True)
class AssayRoundLine:
    propose_assay_round_line: AssayRoundCandidate
    status: str
    reason: str

    def sample_bottle_reference(self):
        item = self.propose_assay_round_line
        return {
            'key': item.key, 'area': item.swimming_lane, 'cohort': item.bathing_class,
            'costs': item.assay_round_resource_units, 'demand': item.sample_units, 'status': self.status, 'reason': self.reason,
            'priority': round(item.assay_round_priority, 4), 'rule': item.rule, 'remaining_hours': item.assay_round_hours_left,
        }


@dataclass(frozen=True, slots=True)
class AssayRound:
    rows: tuple[AssayRoundLine, ...]
    remaining: int
    assay_round_unused_channels: tuple[int, ...]
    assay_round_protected_units: tuple[int, ...]

    def assay_round_selected(self):
        return tuple(row for row in self.rows if row.status == 'scheduled')
