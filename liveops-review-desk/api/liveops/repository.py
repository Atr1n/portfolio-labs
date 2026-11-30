from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from uuid import UUID, uuid4

import psycopg
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from .models import Capture, Draft, ReviewInput

_CAPTURE = """
    SELECT c.id, c.filename, c.created_at, c.draft, c.suggestion, c.version,
           c.reviewed_at, j.status AS job_status, j.attempts, j.last_error AS job_error
    FROM captures c JOIN extraction_jobs j ON j.capture_id = c.id
"""


class NotFound(Exception):
    pass


class Conflict(Exception):
    def __init__(self, message: str, current: Capture):
        super().__init__(message)
        self.current = current


@dataclass(frozen=True)
class Job:
    capture_id: UUID
    token: UUID
    attempts: int
    demo_case: str | None


class Repository:
    def __init__(self, dsn: str):
        self.dsn = dsn

    def connect(self):
        return psycopg.connect(self.dsn, row_factory=dict_row, connect_timeout=5)

    def initialize(self) -> None:
        schema = Path(__file__).with_name("schema.sql").read_text(encoding="utf-8")
        with self.connect() as conn:
            conn.execute("SELECT pg_advisory_xact_lock(621474103)")
            conn.execute(schema)

    def _capture(self, conn, capture_id: UUID) -> Capture:
        row = conn.execute(_CAPTURE + "WHERE c.id = %s", (capture_id,)).fetchone()
        if not row:
            raise NotFound("Screenshot not found.")
        return Capture.model_validate(row)

    def list_captures(self) -> list[Capture]:
        with self.connect() as conn:
            rows = conn.execute(_CAPTURE + "ORDER BY c.created_at DESC, c.id DESC")
            return [Capture.model_validate(row) for row in rows]

    def add_capture(self, filename: str, mime: str, image: bytes, demo_case: str | None = None):
        digest = sha256(image).hexdigest()
        with self.connect() as conn:
            new = conn.execute(
                """
                INSERT INTO captures (id, filename, mime_type, image_bytes, digest, demo_case)
                VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING RETURNING id
                """,
                (uuid4(), filename, mime, image, digest, demo_case),
            ).fetchone()
            if new:
                conn.execute("INSERT INTO extraction_jobs (capture_id) VALUES (%s)", (new["id"],))
                return self._capture(conn, new["id"]), True

            existing = conn.execute(
                "SELECT id FROM captures WHERE digest = %s OR demo_case = %s",
                (digest, demo_case),
            ).fetchone()
            return self._capture(conn, existing["id"]), False

    def read_image(self, capture_id: UUID) -> tuple[str, bytes]:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT mime_type, image_bytes FROM captures WHERE id = %s", (capture_id,)
            ).fetchone()
            if not row:
                raise NotFound("Screenshot not found.")
            return row["mime_type"], row["image_bytes"]

    def save_review(self, capture_id: UUID, review: ReviewInput) -> Capture:
        with self.connect() as conn:
            changed = conn.execute(
                """
                UPDATE captures
                SET draft = %s, version = version + 1, manually_edited = true,
                    reviewed_at = CASE WHEN %s THEN now() ELSE NULL END
                WHERE id = %s AND version = %s AND reviewed_at IS NULL
                RETURNING id
                """,
                (Jsonb(review.draft.model_dump(mode="json")), review.approve, capture_id, review.version),
            ).fetchone()
            current = self._capture(conn, capture_id)
            if changed:
                return current

            # An approval is terminal. A lost response can be retried with the same values.
            if review.approve and current.reviewed_at and current.draft == review.draft:
                return current
            if current.reviewed_at:
                raise Conflict("This event is already approved. Reload the saved review.", current)
            raise Conflict("This review changed while you were editing. Reload before saving.", current)

    def retry(self, capture_id: UUID) -> Capture:
        with self.connect() as conn:
            changed = conn.execute(
                """
                UPDATE extraction_jobs j
                SET status = 'queued', queued_at = now(), last_error = NULL
                FROM captures c
                WHERE j.capture_id = %s AND c.id = j.capture_id
                    AND c.reviewed_at IS NULL AND j.status = 'failed'
                RETURNING j.capture_id
                """,
                (capture_id,),
            ).fetchone()
            current = self._capture(conn, capture_id)
            if changed or (not current.reviewed_at and current.job_status.value in {"queued", "running"}):
                return current
            raise Conflict("Only a failed extraction for an open review can be retried.", current)

    def claim(self, lease_seconds: int = 30) -> Job | None:
        with self.connect() as conn:
            token = uuid4()
            row = conn.execute(
                """
                WITH candidate AS (
                    SELECT j.capture_id, c.version, c.demo_case
                    FROM extraction_jobs j JOIN captures c ON c.id = j.capture_id
                    WHERE j.status = 'queued'
                       OR (j.status = 'running' AND j.lease_until <= now())
                    ORDER BY j.queued_at, j.capture_id
                    FOR UPDATE OF j SKIP LOCKED LIMIT 1
                )
                UPDATE extraction_jobs j
                SET status = 'running', lease_token = %s,
                    lease_until = now() + make_interval(secs => %s),
                    captured_version = candidate.version, attempts = j.attempts + 1
                FROM candidate WHERE j.capture_id = candidate.capture_id
                RETURNING j.capture_id, j.attempts, candidate.demo_case
                """,
                (token, lease_seconds),
            ).fetchone()
            return Job(token=token, **row) if row else None

    def finish(self, job: Job, suggestion: Draft | None = None, *, error: str | None = None) -> bool:
        with self.connect() as conn:
            completed = conn.execute(
                """
                UPDATE extraction_jobs
                SET status = %s, last_error = %s, lease_token = NULL, lease_until = NULL
                WHERE capture_id = %s AND lease_token = %s AND lease_until > now()
                RETURNING captured_version
                """,
                ("failed" if error else "ready", error, job.capture_id, job.token),
            ).fetchone()
            if not completed:
                return False

            if suggestion is not None:
                payload = Jsonb(suggestion.model_dump(mode="json"))
                conn.execute(
                    """
                    UPDATE captures
                    SET suggestion = %s,
                        draft = CASE WHEN version = %s AND NOT manually_edited
                                     THEN %s ELSE draft END,
                        version = CASE WHEN version = %s AND NOT manually_edited
                                       THEN version + 1 ELSE version END
                    WHERE id = %s AND reviewed_at IS NULL
                    """,
                    (payload, completed["captured_version"], payload,
                     completed["captured_version"], job.capture_id),
                )
            return True
