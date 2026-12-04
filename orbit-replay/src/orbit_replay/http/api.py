from datetime import UTC, datetime
from typing import Annotated, Protocol

from anyio import fail_after, to_thread
from fastapi import Depends, FastAPI, HTTPException, Path, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from orbit_replay.agent.diagnosis import Diagnostician
from orbit_replay.catalog.access import CatalogUnavailable, LoadEvidence, MissingRun
from orbit_replay.catalog.fixtures import DATASET, RUN
from orbit_replay.catalog.model import RUN_ID_PATTERN, Evidence
from orbit_replay.recovery.model import Analysis, Approval, Plan, Replay
from orbit_replay.recovery.planning import InconsistentEvidence, make_plan, verify_diagnosis
from orbit_replay.recovery.store import Store
from orbit_replay.telemetry import audit, tracer

from .identity import APPROVE, CATALOG, READ, DelegationUnavailable, InvalidToken

RunPath = Annotated[str, Path(pattern=RUN_ID_PATTERN)]
PlanPath = Annotated[str, Path(pattern=r"^orb-[a-f0-9]{32}$")]
Authorization = Annotated[HTTPAuthorizationCredentials, Depends(HTTPBearer())]


class Workflow(Protocol):
    def dispatch(self, plan: Plan, approval: Replay) -> Replay: ...
    def status(self, plan: Plan, approval: Replay) -> Replay: ...


def create_app(
    *,
    identity,
    store: Store,
    workflow: Workflow,
    agent: Diagnostician,
    read_evidence: LoadEvidence,
    downstream=None,
) -> FastAPI:
    app = FastAPI(title="Orbit Replay", version="1.0.0")

    @app.exception_handler(RequestValidationError)
    async def validation_error(request, error):
        return JSONResponse({"detail": "Invalid request."}, status_code=422)

    @app.exception_handler(PermissionError)
    async def forbidden(request, error):
        if isinstance(error, InvalidToken):
            return JSONResponse(
                {"detail": "Invalid access token."}, status_code=401, headers={"WWW-Authenticate": "Bearer"}
            )
        return JSONResponse({"detail": "Access denied."}, status_code=403)

    @app.exception_handler(MissingRun)
    async def missing(request, error):
        return JSONResponse({"detail": "Run or analysis not found."}, status_code=404)

    @app.exception_handler(InconsistentEvidence)
    async def inconsistent(request, error):
        return JSONResponse({"detail": str(error)}, status_code=409)

    @app.exception_handler(CatalogUnavailable)
    @app.exception_handler(DelegationUnavailable)
    async def unavailable(request, error):
        return JSONResponse({"detail": str(error)}, status_code=503, headers={"Retry-After": "5"})

    def delegated(auth, run_id: str):
        token = identity.delegate(auth.credentials)
        return (downstream(token)(run_id) if downstream else read_evidence(run_id)), token

    def from_plan(plan_id: str, auth, scope: str):
        actor = identity.authenticate(auth.credentials)
        analysis = store.analysis(plan_id)
        if analysis is None:
            raise MissingRun
        actor.require(scope, analysis.plan.dataset)
        return actor, analysis.plan

    @app.get("/health")
    def health():
        return {"status": "ok"}

    @app.get("/runs/{run_id}/manifest")
    def manifest(run_id: RunPath, auth: Authorization, response: Response):
        actor = identity.authenticate(auth.credentials)
        actor.require(READ, read_dataset(run_id))
        evidence, _ = delegated(auth, run_id)
        response.headers["Cache-Control"] = "no-store"
        return evidence.manifest

    @app.get("/catalog/runs/{run_id}", response_model=Evidence)
    def catalog(run_id: RunPath, auth: Authorization, response: Response):
        actor = identity.authenticate(auth.credentials, catalog=True)
        actor.require(CATALOG, read_dataset(run_id))
        response.headers["Cache-Control"] = "no-store"
        return read_evidence(run_id)

    @app.post("/runs/{run_id}/analyses", response_model=Analysis, status_code=201)
    async def analyze(run_id: RunPath, auth: Authorization, response: Response):
        actor = await to_thread.run_sync(identity.authenticate, auth.credentials)
        actor.require(READ, read_dataset(run_id))
        with tracer().start_as_current_span("orbit.analyze") as span:
            span.set_attribute("orbit.run_id", run_id)
            evidence, token = await to_thread.run_sync(delegated, auth, run_id)
            plan = make_plan(evidence)
            if cached := await to_thread.run_sync(store.analysis, plan.id):
                response.status_code = 200
                return cached
            try:
                with fail_after(20):
                    diagnosis = await agent.diagnose(evidence, token)
                verify_diagnosis(plan, diagnosis)
            except InconsistentEvidence:
                raise
            except Exception as error:
                audit("analysis.failed", run_id=run_id, error_type=type(error).__name__)
                raise HTTPException(502, "Diagnosis did not complete. No replay was authorized.") from error
            analysis = Analysis(
                plan=plan, diagnosis=diagnosis, requested_by=actor.subject, created_at=datetime.now(UTC)
            )
            recorded = await to_thread.run_sync(store.record, analysis)
            audit(
                "analysis.recorded",
                plan_id=plan.id,
                run_id=run_id,
                engine=diagnosis.engine,
                actor=actor.subject,
                **diagnosis.usage.model_dump(),
            )
            return recorded

    @app.get("/analyses/{plan_id}", response_model=Analysis)
    def analysis(plan_id: PlanPath, auth: Authorization):
        from_plan(plan_id, auth, READ)
        return store.analysis(plan_id)

    @app.post("/analyses/{plan_id}/approval", response_model=Replay, status_code=202)
    def approve(plan_id: PlanPath, body: Approval, auth: Authorization):
        actor, plan = from_plan(plan_id, auth, APPROVE)
        if not plan.tiles:
            raise HTTPException(409, "There are no retryable tiles.")
        with tracer().start_as_current_span("orbit.approve") as span:
            span.set_attribute("orbit.plan_id", plan.id)
            record = store.approval(plan_id)
            if record is None:
                evidence, _ = delegated(auth, plan.run_id)
                if make_plan(evidence).id != plan.id:
                    raise HTTPException(
                        409, "The manifest or retryable tiles changed. Run a fresh analysis."
                    )
                record = store.approve(plan_id, actor.subject, body)
            audit("approval.requested", actor=actor.subject, approver=record.approved_by, plan_id=plan.id)
            try:
                state = (
                    workflow.dispatch(plan, record)
                    if record.status == "queued"
                    else workflow.status(plan, record)
                )
            except Exception as error:
                audit("replay.dispatch_failed", plan_id=plan.id, error_type=type(error).__name__)
                raise HTTPException(
                    503, "Replay dispatch is pending. Retry this approval.", headers={"Retry-After": "5"}
                ) from error
            audit("replay.status", plan_id=plan.id, status=state.status)
            return state

    @app.get("/replays/{plan_id}", response_model=Replay)
    def status(plan_id: PlanPath, auth: Authorization):
        _, plan = from_plan(plan_id, auth, READ)
        record = store.approval(plan_id)
        if record is None:
            raise MissingRun
        return workflow.status(plan, record)

    return app


def read_dataset(run_id: str) -> str:
    if run_id != RUN:
        raise MissingRun
    return DATASET
