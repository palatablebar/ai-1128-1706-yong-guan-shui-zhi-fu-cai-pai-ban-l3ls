from dataclasses import dataclass
from datetime import datetime


@dataclass(frozen=True, slots=True)
class SampleBottle:
    key: str
    lab_revision: int
    swimming_lane: str
    bathing_class: str
    drawn_at: datetime
    sample_registered: datetime
    open_lane_until: datetime
    values: tuple[float | None, ...]
    sample_units: int
    attendance_rank: int
    closure_retest: bool
    dual_verified: bool
    pool_session: str

    @property
    def sample_bottle_identity(self) -> tuple[str, int]:
        return self.key, self.lab_revision


@dataclass(frozen=True, slots=True)
class LabResult:
    key: str
    lab_revision: int
    lab_result_confirmed_at: datetime
    sample_registered: datetime
    value: float


@dataclass(frozen=True, slots=True)
class SampleBottleRejection:
    line: int
    key: str
    reason: str


@dataclass(frozen=True, slots=True)
class SampleBottleIntake:
    records: tuple[SampleBottle, ...]
    sample_bottle_rejections: tuple[SampleBottleRejection, ...]
    sample_bottle_retries: int = 0
