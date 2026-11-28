import os
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field, StrictInt

from .pool_bottles.service import import_sample_bottles
from .guardian_log.contracts import PublishError, StalePlan
from .guardian_log.export import export_assay_round_csv
from .guardian_log.service import compare_guardian_log_entries, active_sample_bottles, summarize_guardian_log, guardian_log_history, sign_assay_round, read_guardian_log
from .guardian_log.storage import GuardianLog
from .settings import DEFAULT_BUDGET, TITLE
from .workflow import AssayRoundDesk


def _versions(assay_round_desk):
    from .swim_observation.vintages import index_sample_bottles
    return [rows for key, rows in sorted(index_sample_bottles(assay_round_desk.sample_bottle_intake.records).items()) if key in assay_round_desk.active_sample_bottles]
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

class PublishRequest(BaseModel):
    budget: StrictInt = Field(ge=0, le=150)
    expected_version: StrictInt = Field(ge=0)
    document: str = Field(pattern=r'^[0-9a-f]{64}$')
    operator: str = Field(min_length=1, max_length=40)


def create_app(assay_round_desk=None, guardian_log=None):
    assay_round_desk = assay_round_desk if assay_round_desk is not None else AssayRoundDesk()
    guardian_log = guardian_log if guardian_log is not None else GuardianLog(Path(os.environ.get('APP_STATE', '.state')) / 'registrar.sqlite3')
    app = FastAPI(title=TITLE, version='1.0.0', description='样例训练、业务裁决与签发登记')
    static = Path(__file__).resolve().parents[2] / 'frontend'
    app.mount('/assets', StaticFiles(directory=static), name='assets')

    @app.get('/', include_in_schema=False)
    def index():
        return FileResponse(static / 'index.html')


    @app.get('/healthz')
    def health():
        return {'status': 'ok', 'service': TITLE, 'live': len(assay_round_desk.active_sample_bottles), 'version': active_sample_bottles(guardian_log)}

    @app.get('/api/plan')
    def assay_round(budget: int = Query(DEFAULT_BUDGET, ge=0, le=150)):
        return {**assay_round_desk.preview_assay_round(budget), 'version': active_sample_bottles(guardian_log)}

    @app.get('/api/inbox')
    def inbox():
        return assay_round_desk.survey()

    @app.post('/api/inbox/check')
    async def check_csv(request: Request):
        content = bytearray()
        async for chunk in request.stream():
            content.extend(chunk)
            if len(content) > 256 * 1024:
                raise HTTPException(413, '本次校验最多接收 256 KiB 文本')
        try:
            swim_clearance_report = import_sample_bottles(content.decode('utf-8-sig'))
        except (UnicodeDecodeError, ValueError) as exc:
            raise HTTPException(422, str(exc)) from exc
        return {'accepted': len(swim_clearance_report.records), 'rejected': swim_clearance_report.sample_bottle_rejections, 'retries': swim_clearance_report.sample_bottle_retries}

    @app.get('/api/tickets/{key}')
    def detail(key: str):
        item = assay_round_desk.detail(key)
        if item is None:
            raise HTTPException(404, '未找到可见单据')
        return item

    @app.get('/api/tickets/{key}/observations')
    def timestamps(key: str):
        if assay_round_desk.detail(key) is None:
            raise HTTPException(404, '未找到可见单据')
        return {'key': key, 'events': assay_round_desk.stamps(key)}

    @app.get('/api/tickets/{key}/sensitivity')
    def pool_deviation_sensitivity(key: str):
        item = assay_round_desk.pool_deviation_stability(key)
        if item is None:
            raise HTTPException(404, '未找到当前单据')
        return item

    @app.get('/api/model/population')
    def population():
        return assay_round_desk.swim_clearance_signal_summary()

    @app.get('/api/plan/compare')
    def budget_replay(before: int = Query(DEFAULT_BUDGET, ge=0, le=150), after: int = Query(0, ge=0, le=150)):
        return assay_round_desk.alternatives(before, after)

    @app.get('/api/release-compare')
    def release_replay(before: int = Query(ge=1), after: int = Query(ge=1)):
        changes = compare_guardian_log_entries(guardian_log, before, after)
        if changes is None:
            raise HTTPException(404, '至少一份签发版本不存在')
        return changes

    @app.get('/api/dispatch-history')
    def sample_bottle_dispatch_history(swimming_lane: str = Query(min_length=1, max_length=32, alias='area')):
        from .swim_observation.service import sample_bottle_dispatch_history as history_of_area
        return history_of_area(assay_round_desk.sample_bottle_population, assay_round_desk.sample_bottle_intake.records, swimming_lane)

    @app.get('/api/model/dispersion')
    def dispersion():
        from .bath_signals.service import dispersion_report
        return dispersion_report(assay_round_desk.sample_bottle_population)

    @app.get('/api/model/worst-cases')
    def pool_deviation_residuals(limit: int = Query(6, ge=1, le=20)):
        from .pool_logit.service import worst_cases
        return {'rows': worst_cases(assay_round_desk.pool_deviation_model, assay_round_desk.sample_bottle_population.swim_clearance_holdout, limit)}

    @app.get('/api/model/release-gate')
    def release_gate_gate():
        from .assay_quality.service import guardian_log_eligibility
        return guardian_log_eligibility(assay_round_desk.swim_clearance_report)

    @app.get('/api/plan/unmet')
    def unmet_review():
        from .pool_routes.service import assay_round_unmet
        from .pool_routes.service import prepare_assay_round, propose_assay_round_line
        candidates = [propose_assay_round_line(row, assay_round_desk.forecasts[key], assay_round_desk.sample_amendment_window.sample_amendment_frozen_at) for key, row in assay_round_desk.active_sample_bottles.items()]
        return {'rows': assay_round_unmet(candidates, prepare_assay_round(candidates, assay_round_desk.assay_round_capacity(DEFAULT_BUDGET)))}

    @app.get('/api/budget-curve')
    def curve(maximum: int = Query(30, ge=5, le=80), step: int = Query(5, ge=1, le=15)):
        from .bath_balance.service import assay_round_budget_curve
        return {'rows': assay_round_budget_curve(assay_round_desk.pool_deviation_model, assay_round_desk.swim_clearance_report, assay_round_desk.sample_bottle_population.swim_clearance_holdout, maximum, step)}

    @app.get('/api/releases/{version}/summary')
    def release_summary(version: int):
        result = summarize_guardian_log(guardian_log, version)
        if result is None:
            raise HTTPException(404, '未找到签发版本')
        return result

    @app.get('/api/vintages')
    def vintage_overview():
        from .swim_observation.service import compare_sample_amendments
        found = next((rows for rows in _versions(assay_round_desk) if len(rows) > 1), None)
        if not found:
            raise HTTPException(404, '没有可供比较的修订')
        return compare_sample_amendments(*sorted(found, key=lambda row: row.lab_revision))

    @app.get('/api/plan/channels')
    def assay_round_channels():
        return assay_round_desk.assay_round_channel_audit()

    @app.get('/api/ledger/rule')
    def ledger_rule():
        from .guardian_log.tax_rule import pool_share
        candidates = tuple(assay_round_desk.active_sample_bottles.values())
        scheduled = {item['key'] for item in assay_round_desk.assay_round()['rows'] if item['status'] == 'scheduled'}
        return {'rule': '泳道复采比例',
                'rows': [{'key': row.key, 'share': pool_share(row, row.key in scheduled)} for row in candidates]}

    @app.get('/api/model/reference')
    def sample_bottle_reference():
        return assay_round_desk.features()

    @app.get('/api/model/backcheck')
    def validation():
        return assay_round_desk.swim_clearance_report.serialize()

    @app.get('/api/plan.csv')
    def csv_plan(budget: int = Query(DEFAULT_BUDGET, ge=0, le=150)):
        body = export_assay_round_csv(assay_round_desk.assay_round(budget))
        return Response(body, media_type='text/csv; charset=utf-8', headers={
            'Content-Disposition': 'attachment; filename="lanewatch-plan.csv"', 'Cache-Control': 'no-store',
        })

    @app.get('/api/releases')
    def releases(limit: int = Query(30, ge=1, le=100), before: int | None = Query(None, ge=1)):
        return {'version': active_sample_bottles(guardian_log), 'items': guardian_log_history(guardian_log, limit, before)}

    @app.get('/api/releases/{version}')
    def released(version: int):
        data = read_guardian_log(guardian_log, version)
        if data is None:
            raise HTTPException(404, '未找到签发版本')
        return data

    @app.post('/api/releases')
    def issue(request: PublishRequest):
        try:
            return sign_assay_round(guardian_log, assay_round_desk.assay_round(request.budget), request.document, request.expected_version, request.operator)
        except StalePlan as exc:
            raise HTTPException(409, str(exc)) from exc
        except PublishError as exc:
            raise HTTPException(422, str(exc)) from exc

    return app
