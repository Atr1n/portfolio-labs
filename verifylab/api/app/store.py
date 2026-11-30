import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

from .contracts import Case, CaseDetail, CasePage, DecisionRequest, Event, Reason, Result, Signals, Status


class CaseMissing(Exception):
    pass


class DecisionConflict(Exception):
    pass


class CaseStore:
    def __init__(self, path: Path):
        self.path = path

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.path, timeout=3, isolation_level=None)
        connection.row_factory = sqlite3.Row
        try:
            connection.execute("PRAGMA foreign_keys = ON")
            yield connection
        finally:
            connection.close()

    def initialize(self, samples: bool) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connection() as db:
            db.execute("PRAGMA journal_mode = WAL")
            db.executescript("""
                CREATE TABLE IF NOT EXISTS cases (
                    id TEXT PRIMARY KEY, reference TEXT NOT NULL,
                    created_at TEXT NOT NULL, status TEXT NOT NULL, reason TEXT NOT NULL,
                    similarity REAL NOT NULL, liveness REAL NOT NULL, latency_ms REAL NOT NULL,
                    model_version TEXT NOT NULL, version INTEGER NOT NULL DEFAULT 1,
                    sample INTEGER NOT NULL DEFAULT 0
                );
                CREATE INDEX IF NOT EXISTS cases_created ON cases (created_at DESC, id DESC);
                CREATE INDEX IF NOT EXISTS cases_status ON cases (status, created_at DESC);
                CREATE TABLE IF NOT EXISTS events (
                    id INTEGER PRIMARY KEY, case_id TEXT NOT NULL REFERENCES cases(id),
                    occurred_at TEXT NOT NULL, status TEXT NOT NULL,
                    actor TEXT NOT NULL, note TEXT
                );
                CREATE INDEX IF NOT EXISTS events_case ON events (case_id, id);
            """)
            if samples:
                self._seed(db)

    @staticmethod
    def _case(row: sqlite3.Row) -> Case:
        return Case(
            id=row["id"], reference=row["reference"], created_at=row["created_at"],
            status=row["status"], reason=row["reason"], version=row["version"],
            sample=bool(row["sample"]),
            signals=Signals(
                similarity=row["similarity"], liveness=row["liveness"],
                latency_ms=row["latency_ms"], model_version=row["model_version"],
            ),
        )

    @staticmethod
    def _insert(
        db: sqlite3.Connection,
        case_id: str,
        reference: str,
        result: Result,
        created_at: str,
        sample: bool = False,
    ) -> None:
        db.execute(
            """INSERT INTO cases
                (id, reference, created_at, status, reason, similarity, liveness,
                 latency_ms, model_version, sample)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                case_id, reference, created_at, result.status, result.reason,
                result.signals.similarity, result.signals.liveness, result.signals.latency_ms,
                result.signals.model_version, sample,
            ),
        )
        db.execute(
            "INSERT INTO events (case_id, occurred_at, status, actor) VALUES (?, ?, ?, ?)",
            (case_id, created_at, result.status, "engine"),
        )

    def _seed(self, db: sqlite3.Connection) -> None:
        scenarios = (
            (1048, 8, Status.REVIEW, Reason.LIVENESS_UNCERTAIN, 0.78, 0.62, 27.8),
            (1047, 17, Status.VERIFIED, Reason.CHECKS_PASSED, 0.81, 0.98, 25.1),
            (1046, 24, Status.FLAGGED, Reason.PRESENTATION_RISK, 0.72, 0.14, 26.4),
            (1045, 39, Status.REVIEW, Reason.MATCH_UNCERTAIN, 0.39, 0.97, 29.2),
            (1044, 46, Status.VERIFIED, Reason.CHECKS_PASSED, 0.74, 0.96, 25.9),
            (1043, 68, Status.FLAGGED, Reason.FACE_MISMATCH, 0.19, 0.95, 28.0),
            (1042, 79, Status.VERIFIED, Reason.CHECKS_PASSED, 0.88, 0.99, 23.7),
        )
        db.execute("BEGIN IMMEDIATE")
        for number, age, status, reason, similarity, liveness, latency in scenarios:
            case_id = f"VL-{number}"
            if db.execute("SELECT 1 FROM cases WHERE id = ?", (case_id,)).fetchone():
                continue
            result = Result(
                status=status, reason=reason,
                signals=Signals(
                    similarity=similarity, liveness=liveness, latency_ms=latency,
                    model_version="sample",
                ),
            )
            created_at = (datetime.now(UTC) - timedelta(minutes=age)).isoformat()
            self._insert(db, case_id, f"ONB-{number}", result, created_at, sample=True)
        db.commit()

    def create(self, reference: str, result: Result) -> CaseDetail:
        case_id = f"VL-{uuid4().hex[:12].upper()}"
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            self._insert(db, case_id, reference, result, datetime.now(UTC).isoformat())
            case = self._detail(db, case_id)
            db.commit()
        return case

    def list(
        self, status: Status | None, query: str, limit: int, offset: int
    ) -> CasePage:
        with self.connection() as db:
            db.execute("BEGIN")
            counts = dict.fromkeys(Status, 0)
            for row in db.execute("SELECT status, count(*) AS total FROM cases GROUP BY status"):
                counts[Status(row["status"])] = row["total"]
            where = ["(instr(lower(reference), lower(?)) OR instr(lower(id), lower(?)))"]
            values: list[str | int] = [query, query]
            if status is not None:
                where.append("status = ?")
                values.append(status)
            condition = " AND ".join(where)
            total = db.execute(f"SELECT count(*) FROM cases WHERE {condition}", values).fetchone()[0]
            rows = db.execute(
                f"""SELECT * FROM cases WHERE {condition}
                    ORDER BY created_at DESC, id DESC LIMIT ? OFFSET ?""",
                [*values, limit, offset],
            )
            return CasePage(cases=[self._case(row) for row in rows], counts=counts, total=total)

    def _detail(self, db: sqlite3.Connection, case_id: str) -> CaseDetail:
        row = db.execute("SELECT * FROM cases WHERE id = ?", (case_id,)).fetchone()
        if row is None:
            raise CaseMissing
        events = db.execute(
            "SELECT occurred_at, status, actor, note FROM events WHERE case_id = ? ORDER BY id",
            (case_id,),
        )
        return CaseDetail(
            **self._case(row).model_dump(),
            events=[Event.model_validate(dict(event)) for event in events],
        )

    def get(self, case_id: str) -> CaseDetail:
        with self.connection() as db:
            db.execute("BEGIN")
            return self._detail(db, case_id)

    def decide(self, case_id: str, request: DecisionRequest) -> CaseDetail:
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            old = self._detail(db, case_id)
            if old.status != Status.REVIEW or old.version != request.version:
                raise DecisionConflict
            db.execute(
                "UPDATE cases SET status = ?, version = version + 1 WHERE id = ?",
                (request.decision, case_id),
            )
            db.execute(
                """INSERT INTO events (case_id, occurred_at, status, actor, note)
                   VALUES (?, ?, ?, ?, ?)""",
                (case_id, datetime.now(UTC).isoformat(), request.decision, "operator", request.note),
            )
            case = self._detail(db, case_id)
            db.commit()
            return case
