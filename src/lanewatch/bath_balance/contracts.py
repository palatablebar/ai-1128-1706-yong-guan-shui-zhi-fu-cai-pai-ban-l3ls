from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Readout:
    assay_round_selected: int
    exposed: int
    missed: int
    held_exposure: int
    value: float
    per_group: dict

    def json(self):
        return {'selected': self.assay_round_selected, 'exposed': self.exposed, 'missed': self.missed,
                'held_exposure': self.held_exposure, 'value': self.value, 'cohorts': self.per_group}


@dataclass(frozen=True, slots=True)
class Comparison:
    pool_deviation_model: Readout
    pool_deviation_baseline: Readout
    lost: tuple[str, ...]
    gained: tuple[str, ...]

    def json(self):
        return {'model': self.pool_deviation_model.json(), 'baseline': self.pool_deviation_baseline.json(), 'lost': self.lost,
                'gained': self.gained, 'delta': round(self.pool_deviation_model.value - self.pool_deviation_baseline.value, 4)}
