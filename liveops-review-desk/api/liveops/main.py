import os
from pathlib import Path
from typing import Annotated
from uuid import UUID

from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

from .images import MAX_BYTES, image_type
from .models import Capture, ReviewInput, UploadResult
from .repository import Conflict, NotFound, Repository


def create_app(repository: Repository, static_directory: Path | None = None) -> FastAPI:
    app = FastAPI(title="LiveOps Review Desk")

    @app.exception_handler(NotFound)
    async def missing_handler(_: Request, exc: NotFound):
        return JSONResponse({"detail": str(exc)}, status_code=404)

    @app.exception_handler(Conflict)
    async def conflict_handler(_: Request, exc: Conflict):
        return JSONResponse({"detail": str(exc), "current": exc.current.model_dump(mode="json")}, status_code=409)

    @app.get("/api/health")
    def health():
        with repository.connect() as conn:
            conn.execute("SELECT 1 FROM extraction_jobs LIMIT 1")
        return {"status": "ready"}

    @app.get("/api/captures", response_model=list[Capture])
    def captures():
        return repository.list_captures()

    @app.post("/api/captures", response_model=UploadResult, status_code=201)
    async def upload(
        request: Request,
        response: Response,
        filename: Annotated[str, Query(min_length=1, max_length=180)],
    ):
        # Read the byte stream directly so the size limit is enforced before decoding.
        data = bytearray()
        async for chunk in request.stream():
            if len(data) + len(chunk) > MAX_BYTES:
                raise HTTPException(413, "The maximum screenshot size is 8 MB.")
            data.extend(chunk)

        clean_name = filename.replace("\\", "/").split("/")[-1].strip()
        if not clean_name or any(ord(char) < 32 for char in clean_name):
            raise HTTPException(422, "Enter a valid filename.")
        image = bytes(data)
        try:
            mime = await run_in_threadpool(image_type, image)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

        capture, created = await run_in_threadpool(repository.add_capture, clean_name, mime, image)
        response.status_code = 201 if created else 200
        return UploadResult(capture=capture, created=created)

    @app.get("/api/captures/{capture_id}/image")
    def screenshot(capture_id: UUID):
        mime, image = repository.read_image(capture_id)
        return Response(
            image,
            media_type=mime,
            headers={"X-Content-Type-Options": "nosniff", "Cache-Control": "private, max-age=3600"},
        )

    @app.put("/api/captures/{capture_id}/review", response_model=Capture)
    def review(capture_id: UUID, update: ReviewInput):
        return repository.save_review(capture_id, update)

    @app.post("/api/captures/{capture_id}/retry", response_model=Capture, status_code=202)
    def retry(capture_id: UUID):
        return repository.retry(capture_id)

    if static_directory and static_directory.is_dir():
        app.mount("/", StaticFiles(directory=static_directory, html=True), name="web")

    return app


def from_env() -> FastAPI:
    directory = os.getenv("STATIC_DIRECTORY")
    return create_app(Repository(os.environ["DATABASE_URL"]), Path(directory) if directory else None)
