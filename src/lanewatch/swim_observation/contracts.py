from dataclasses import dataclass
from datetime import datetime, timedelta

from ..pool_bottles.contracts import SampleBottle, LabResult


@dataclass(frozen=True, slots=True)
class SampleAmendmentWindow:
    swim_clearance_holdout_start: datetime
    swim_clearance_holdout_end: datetime
    sample_amendment_frozen_at: datetime
    embargo_hours: int

    def __post_init__(self):
        dates = (self.swim_clearance_holdout_start, self.swim_clearance_holdout_end, self.sample_amendment_frozen_at)
        if any(point.utcoffset() is None for point in dates):
            raise ValueError('window_timezone_required')
        if not self.swim_clearance_holdout_start < self.swim_clearance_holdout_end <= self.sample_amendment_frozen_at or self.embargo_hours < 0:
            raise ValueError('window_order')

    @property
    def pool_deviation_fit_end(self):
        return self.swim_clearance_holdout_start - timedelta(hours=self.embargo_hours)


@dataclass(frozen=True, slots=True)
class SampleBottleEvidence:
    sample_bottle: SampleBottle
    lab_result: LabResult

    @property
    def target(self):
        return self.lab_result.value


@dataclass(frozen=True, slots=True)
class SampleBottleWindowedPopulation:
    pool_deviation_training: tuple[SampleBottleEvidence, ...]
    swim_clearance_holdout: tuple[SampleBottleEvidence, ...]
    active_sample_bottles: tuple[SampleBottle, ...]
    excluded: dict[str, int]
    sample_amendment_window: SampleAmendmentWindow

    def counts(self):
        return {
            'training': len(self.pool_deviation_training), 'holdout': len(self.swim_clearance_holdout),
            'current': len(self.active_sample_bottles), 'excluded': dict(sorted(self.excluded.items())),
        }
