import logging
import os
import sqlite3
from collections.abc import Callable
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Protocol

import anyio
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .contracts import (
    MAX_REQUEST_BYTES, CaseDetail, CasePage, DecisionRequest, InspectionRequest, Signals, Status,
)
from .policy import MODEL_VERSION, decide
from .store import CaseMissing, CaseStore, DecisionConflict
from .vision import ImageProblem, VisionEngine


log = logging.getLogger(__name__)
ROOT = Path(__file__).resolve().parents[2]


class Engine(Protocol):
    def inspect(self, reference: str, selfie: str) -> Signals: ...


def browser_write(x_verifylab_request: Annotated[str | None, Header()] = None) -> None:
    if x_verifylab_request != "1":
        raise HTTPException(403, "Send the X-VerifyLab-Request header.")


async def read_inspection(request: Request) -> InspectionRequest:
    if request.headers.get("content-type", "").split(";")[0].strip().lower() != "application/json":
        raise HTTPException(415, "Send the images as a JSON request.")
    body = bytearray()
    with anyio.move_on_after(15) as timeout:
        async for chunk in request.stream():
            if len(chunk) + len(body) > MAX_REQUEST_BYTES:
                raise HTTPException(413, "Each image must be 4 MB or smaller.")
            body.extend(chunk)
    if timeout.cancelled_caught:
        raise HTTPException(408, "The image upload timed out.")
    try:
        return InspectionRequest.model_validate_json(body)
    except ValidationError as error:
        raise HTTPException(422, "Enter a valid case reference and supply both photos.") from error


def create_app(
    db_path: Path | None = None,
    model_dir: Path | None = None,
    samples: bool | None = None,
    engine_factory: Callable[[Path], Engine] = VisionEngine,
) -> FastAPI:
    db_path = db_path or Path(os.getenv("VERIFYLAB_DB", str(ROOT / "data" / "cases.sqlite")))
    model_dir = model_dir or Path(os.getenv("VERIFYLAB_MODELS", str(ROOT / "models")))
    if samples is None:
        samples = os.getenv("VERIFYLAB_SAMPLE_CASES", "1") == "1"
    store = CaseStore(db_path)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        store.initialize(samples)
        app.state.engine = engine_factory(model_dir)
        app.state.inference = anyio.CapacityLimiter(1)
        yield

    app = FastAPI(title="VerifyLab", version="1.0.0", lifespan=lifespan)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])

    @app.middleware("http")
    async def response_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid_request(_: Request, error: RequestValidationError):
        fields = [".".join(map(str, item["loc"][1:])) for item in error.errors()]
        return JSONResponse(status_code=422, content={"detail": "Invalid request.", "fields": fields})

    @app.exception_handler(CaseMissing)
    async def case_missing(_: Request, __: CaseMissing):
        return JSONResponse(status_code=404, content={"detail": "Case not found."})

    @app.exception_handler(DecisionConflict)
    async def stale_decision(_: Request, __: DecisionConflict):
        return JSONResponse(status_code=409, content={"detail": "The case changed. Review its current status."})

    @app.exception_handler(sqlite3.OperationalError)
    async def database_error(_: Request, error: sqlite3.OperationalError):
        if error.sqlite_errorcode in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
            return JSONResponse(
                status_code=503, content={"detail": "The case store is busy. Try again shortly."},
                headers={"Retry-After": "1"},
            )
        log.error("Case store operation failed with code %s", error.sqlite_errorcode)
        return JSONResponse(status_code=500, content={"detail": "The case store is unavailable."})

    @app.get("/api/health")
    def health():
        return {"status": "ready", "model_version": MODEL_VERSION}

    @app.get("/api/cases", response_model=CasePage)
    def list_cases(
        status: Status | None = None,
        q: Annotated[str, Query(max_length=64)] = "",
        limit: Annotated[int, Query(ge=1, le=100)] = 12,
        offset: Annotated[int, Query(ge=0)] = 0,
    ):
        return store.list(status, q.strip(), limit, offset)

    @app.get("/api/cases/{case_id}", response_model=CaseDetail)
    def get_case(case_id: str):
        return store.get(case_id)

    @app.post(
        "/api/cases", status_code=201, response_model=CaseDetail,
        dependencies=[Depends(browser_write)],
        openapi_extra={"requestBody": {"required": True, "content": {
            "application/json": {"schema": InspectionRequest.model_json_schema()},
        }}},
    )
    async def run_inspection(request: Request):
        limiter = request.app.state.inference
        try:
            limiter.acquire_nowait()
        except anyio.WouldBlock as error:
            raise HTTPException(503, "The inference worker is busy. Try again shortly.", {"Retry-After": "1"}) from error
        try:
            inputs = await read_inspection(request)
            try:
                scores = await anyio.to_thread.run_sync(
                    request.app.state.engine.inspect, inputs.reference_image, inputs.selfie_image
                )
            except ImageProblem as error:
                raise HTTPException(422, str(error)) from error
            except Exception as error:
                log.error("Inference failed in %s", type(error).__name__)
                raise HTTPException(503, "The vision pipeline is unavailable. Try again shortly.") from error
        finally:
            limiter.release()
        return await anyio.to_thread.run_sync(store.create, inputs.reference, decide(scores))

    @app.post(
        "/api/cases/{case_id}/decision", response_model=CaseDetail,
        dependencies=[Depends(browser_write)],
    )
    def save_decision(case_id: str, decision: DecisionRequest):
        return store.decide(case_id, decision)

    distribution = Path(os.getenv("VERIFYLAB_WEB", str(ROOT / "web" / "dist")))
    if (distribution / "index.html").is_file():
        app.mount("/assets", StaticFiles(directory=distribution / "assets"), name="assets")

        @app.get("/", include_in_schema=False)
        def dashboard():
            return FileResponse(distribution / "index.html", headers={"Cache-Control": "no-cache"})

    return app


app = create_app()
