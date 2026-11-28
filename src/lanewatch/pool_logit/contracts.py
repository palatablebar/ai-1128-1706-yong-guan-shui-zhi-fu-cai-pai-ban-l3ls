from dataclasses import dataclass

from ..bath_signals.contracts import SampleBottleFeatureVector, SampleBottleFeatureReference


@dataclass(frozen=True, slots=True)
class PoolDeviation:
    key: str
    value: float
    pool_deviation_baseline: float
    feature_evidence: SampleBottleFeatureVector
    effects: tuple[tuple[str, float], ...]

    def display(self):
        return {
            'estimate': round(self.value, 4), 'baseline': round(self.pool_deviation_baseline, 4),
            'effects': [{'signal': name, 'delta': round(value, 4)} for name, value in self.effects],
            **self.feature_evidence.evidence(),
        }


@dataclass(frozen=True, slots=True)
class PoolDeviationFit:
    pool_deviation_estimator: object
    sample_bottle_reference: SampleBottleFeatureReference
    pooled: float
    pool_deviation_group_reference: dict[str, float]
    pool_deviation_training_size: int

    def baseline_for(self, bathing_class):
        return self.pool_deviation_group_reference.get(bathing_class, self.pooled)


def names(sample_bottles):
    return tuple(signal[0] for signal in SIGNALS)
