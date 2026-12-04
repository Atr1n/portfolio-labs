import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from typing import Protocol

from orbit_replay.catalog.fixtures import fixture, render_tile

from .model import Analysis, Approval, Plan, Replay
from .worker import replay


class Store(Protocol):
    def analysis(self, plan_id: str) -> Analysis | None: ...
    def record(self, analysis: Analysis) -> Analysis: ...
    def approval(self, plan_id: str) -> Replay | None: ...
    def approve(self, plan_id: str, actor: str, approval: Approval) -> Replay: ...


class SQLiteStore:
    def __init__(self, path: Path):
        self.path = path

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        with closing(sqlite3.connect(self.path, timeout=5)) as conn, conn:
            yield conn

    def initialize(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connection() as conn:
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS analyses (id TEXT PRIMARY KEY, document TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS approvals (id TEXT PRIMARY KEY, document TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS artifacts (
                    run TEXT NOT NULL, tile TEXT NOT NULL, body BLOB NOT NULL, PRIMARY KEY(run, tile)
                );
            """)
            evidence = fixture()
            conn.executemany(
                "INSERT OR IGNORE INTO artifacts VALUES (?, ?, ?)",
                (
                    (evidence.manifest.id, row.tile, render_tile(evidence.manifest.id, row.tile))
                    for row in evidence.history
                    if row.outcome == "exported"
                ),
            )

    def analysis(self, plan_id: str) -> Analysis | None:
        with self.connection() as conn:
            row = conn.execute("SELECT document FROM analyses WHERE id = ?", (plan_id,)).fetchone()
        return Analysis.model_validate_json(row[0]) if row else None

    def record(self, analysis: Analysis) -> Analysis:
        with self.connection() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO analyses VALUES (?, ?)",
                (analysis.plan.id, analysis.model_dump_json()),
            )
            row = conn.execute("SELECT document FROM analyses WHERE id = ?", (analysis.plan.id,)).fetchone()
            return Analysis.model_validate_json(row[0])

    def approval(self, plan_id: str) -> Replay | None:
        with self.connection() as conn:
            row = conn.execute("SELECT document FROM approvals WHERE id = ?", (plan_id,)).fetchone()
        return Replay.model_validate_json(row[0]) if row else None

    def approve(self, plan_id: str, actor: str, approval: Approval) -> Replay:
        candidate = new_approval(plan_id, actor, approval)
        with self.connection() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO approvals VALUES (?, ?)", (plan_id, candidate.model_dump_json())
            )
            row = conn.execute("SELECT document FROM approvals WHERE id = ?", (plan_id,)).fetchone()
            return Replay.model_validate_json(row[0])

    def dispatch(self, plan: Plan, approval: Replay) -> Replay:
        with self.connection() as conn:
            conn.execute("BEGIN IMMEDIATE")
            current = conn.execute("SELECT document FROM approvals WHERE id = ?", (plan.id,)).fetchone()
            state = Replay.model_validate_json(current[0])
            if state.status != "queued":
                return state
            report = replay(plan, fixture().manifest, SQLiteOutputs(conn))
            state = state.model_copy(
                update={
                    "status": "succeeded" if report.present == report.expected else "unverified",
                    "restored": report.restored,
                    "present": report.present,
                    "report_checksum": report.checksum,
                }
            )
            conn.execute(
                "UPDATE approvals SET document = ? WHERE id = ?", (state.model_dump_json(), plan.id)
            )
            return state

    def status(self, plan: Plan, approval: Replay) -> Replay:
        return self.approval(plan.id) or approval


class SQLiteOutputs:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def checksum(self, run: str, tile: str) -> str | None:
        row = self.conn.execute(
            "SELECT body FROM artifacts WHERE run = ? AND tile = ?", (run, tile)
        ).fetchone()
        return sha256(row[0]).hexdigest() if row else None

    def insert(self, run: str, tile: str, data: bytes) -> None:
        self.conn.execute("INSERT OR IGNORE INTO artifacts VALUES (?, ?, ?)", (run, tile, data))


def new_approval(plan_id: str, actor: str, approval: Approval) -> Replay:
    return Replay(
        id=plan_id,
        status="queued",
        approved_by=actor,
        approved_at=datetime.now(UTC),
        note=approval.note.strip(),
    )
