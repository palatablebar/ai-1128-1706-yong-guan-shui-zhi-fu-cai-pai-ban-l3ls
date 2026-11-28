from dataclasses import asdict
from functools import lru_cache
from pathlib import Path

from .pool_bottles.service import load_sample_bottle_packet
from .swim_observation.contracts import SampleAmendmentWindow
from .swim_observation.service import trace_sample_amendment, reconstruct_sample_bottle_history
from .bath_signals.service import describe_pool_deviation_inputs, explain_indicators
from .pool_logit.service import fit, estimate_sample_bottle
from .assay_quality.service import replay_assay_round, review_pool_deviation
from .pool_routes.contracts import AssayRoundCapacity
from .pool_routes.service import prepare_assay_round, propose_assay_round_line
from .bath_balance.service import compare, districts, assay_round_physical_readout, balance_assay_round
from .guardian_log.export import digest
from .settings import AREA_LIMIT, CHANNELS, CHANNEL_LIMITS, DEFAULT_BUDGET, SIGNALS, TARGET_NAME
from .settings import EVALUATION_END, FREEZE, VALIDATION_START, EMBARGO_HOURS, MODEL_LABEL, CAPACITY_LABEL

ROOT = Path(__file__).resolve().parents[2]


class AssayRoundDesk:
    def __init__(self, records=ROOT / 'sample_data', sample_amendment_window=None):
        self.sample_amendment_window = sample_amendment_window or SampleAmendmentWindow(VALIDATION_START, EVALUATION_END, FREEZE, EMBARGO_HOURS)
        self.sample_bottle_intake, lab_results, self.lab_result_rejections = load_sample_bottle_packet(records)
        self.sample_bottle_population = reconstruct_sample_bottle_history(self.sample_bottle_intake.records, lab_results, self.sample_amendment_window)
        self.pool_deviation_model = fit(self.sample_bottle_population.pool_deviation_training)
        self.swim_clearance_report = replay_assay_round(self.pool_deviation_model, self.sample_bottle_population.swim_clearance_holdout)
        self.active_sample_bottles = {row.key: row for row in self.sample_bottle_population.active_sample_bottles}
        self.pool_deviations = {key: estimate_sample_bottle(self.pool_deviation_model, sample_bottle, attribution=True) for key, sample_bottle in self.active_sample_bottles.items()}
        self.forecasts = {key: review_pool_deviation(self.active_sample_bottles[key], pool_deviation, self.swim_clearance_report)
                          for key, pool_deviation in self.pool_deviations.items()}
        self.replay = lru_cache(maxsize=16)(self._replay)

    def _replay(self, budget):
        return compare(self.pool_deviation_model, self.swim_clearance_report, self.sample_bottle_population.swim_clearance_holdout, self.assay_round_capacity(budget)).json()

    def assay_round_capacity(self, budget):
        if not isinstance(budget, int) or not 0 <= budget <= 150:
            raise ValueError('budget_out_of_range')
        return AssayRoundCapacity(budget, CHANNEL_LIMITS, AREA_LIMIT)

    def assay_round(self, budget=DEFAULT_BUDGET):
        assay_round_capacity = self.assay_round_capacity(budget)
        choices = [propose_assay_round_line(row, self.forecasts[key], self.sample_amendment_window.sample_amendment_frozen_at) for key, row in self.active_sample_bottles.items()]
        assay_round = prepare_assay_round(choices, assay_round_capacity)
        audit = balance_assay_round(assay_round, assay_round_capacity)
        rows = []
        for item in assay_round.rows:
            key = item.propose_assay_round_line.key
            rows.append({**item.sample_bottle_reference(), **self.forecasts[key].serialize(),
                         'revision': self.active_sample_bottles[key].lab_revision, 'impact': self.active_sample_bottles[key].attendance_rank,
                         'operational_evidence': assay_round_physical_readout(self.active_sample_bottles[key], self.forecasts[key].chosen, item, self.pool_deviation_model.sample_bottle_reference)})
        return {'budget': budget, 'freeze': self.sample_amendment_window.sample_amendment_frozen_at.isoformat(), 'audit': audit,
                'model_validated': self.swim_clearance_report.usable, 'rows': rows, 'districts': districts(assay_round)}

    def preview_assay_round(self, budget=DEFAULT_BUDGET):
        assay_round = self.assay_round(budget)
        return {'plan': assay_round, 'document': digest(assay_round), 'backcheck': self.swim_clearance_report.serialize(),
                'replay': self.replay(budget), 'dataset': self.sample_bottle_population.counts(),
                'model': MODEL_LABEL, 'capacity_label': CAPACITY_LABEL, 'target': TARGET_NAME, 'channels': CHANNELS}

    def survey(self):
        return {'counts': self.sample_bottle_population.counts(), 'retries': self.sample_bottle_intake.sample_bottle_retries,
                'rejected': [asdict(entry) for entry in self.sample_bottle_intake.sample_bottle_rejections],
                'invalid_receipts': [asdict(entry) for entry in self.lab_result_rejections]}

    def detail(self, key):
        if key not in self.active_sample_bottles:
            evidence = trace_sample_amendment(self.sample_bottle_population, key)
            return {'key': key, 'evidence': evidence} if evidence else None
        row = self.active_sample_bottles[key]
        measurements = {label: value for (_, label, *_), value in zip(SIGNALS, row.values, strict=True)}
        return {'key': key, 'area': row.swimming_lane, 'cohort': row.bathing_class, 'due_at': row.open_lane_until.isoformat(),
                'evidence': trace_sample_amendment(self.sample_bottle_population, key), 'measurements': measurements,
                'indicators': explain_indicators(self.pool_deviation_model.sample_bottle_reference, row),
                'estimator': self.pool_deviations[key].display(), 'review': self.forecasts[key].serialize()}

    def assay_round_channel_audit(self):
        from .bath_balance.service import operations_readout
        from .pool_routes.service import prepare_assay_round, propose_assay_round_line
        choices = [propose_assay_round_line(row, self.forecasts[key], self.sample_amendment_window.sample_amendment_frozen_at) for key, row in self.active_sample_bottles.items()]
        sheet = prepare_assay_round(choices, self.assay_round_capacity(DEFAULT_BUDGET))
        lab_result_outcomes = {key: pool_deviation.value for key, pool_deviation in self.pool_deviations.items()}
        return operations_readout(sheet, lab_result_outcomes)

    def features(self):
        return describe_pool_deviation_inputs(self.pool_deviation_model.sample_bottle_reference)

    def pool_deviation_stability(self, key):
        from .pool_logit.service import pool_deviation_sensitivity
        sample_bottle = self.active_sample_bottles.get(key)
        return pool_deviation_sensitivity(self.pool_deviation_model, sample_bottle) if sample_bottle else None

    def stamps(self, key):
        from .swim_observation.service import sample_bottle_offered_versions
        return sample_bottle_offered_versions(self.sample_bottle_population, self.sample_bottle_intake.records, key)

    def swim_clearance_signal_summary(self):
        from .bath_signals.service import drift_report
        from .assay_quality.service import swim_clearance_register
        return {'population': drift_report(self.sample_bottle_population.pool_deviation_training, self.active_sample_bottles.values()),
                'cohorts': swim_clearance_register(self.active_sample_bottles.values(), self.pool_deviations, self.swim_clearance_report)}

    def alternatives(self, before, after):
        from .pool_routes.service import scenario
        assay_round_candidates = [propose_assay_round_line(row, self.forecasts[key], self.sample_amendment_window.sample_amendment_frozen_at) for key, row in self.active_sample_bottles.items()]
        return scenario(assay_round_candidates, self.assay_round_capacity(before), self.assay_round_capacity(after))
