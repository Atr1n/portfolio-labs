import json
import sqlite3
from contextlib import closing, contextmanager


DEMO_DATE = "2026-12-03"
DEMO_SLOTS = (
    ("0900", "09:00", "09:30", 2),
    ("0930", "09:30", "10:00", 2),
    ("1000", "10:00", "10:30", 1),
    ("1030", "10:30", "11:00", 2),
    ("1100", "11:00", "11:30", 2),
    ("1130", "11:30", "12:00", 2),
)
DEMO_ORDERS = (
    ("PK-1041", "Milo Chen", 3, None),
    ("PK-1042", "Nora Patel", 1, None),
    ("PK-1043", "Iris Kim", 2, "0900"),
    ("PK-1044", "Jose Reyes", 4, "0900"),
    ("PK-1045", "Ava Flores", 2, "0930"),
    ("PK-1046", "Sam Brown", 5, "1100"),
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS slots (
    id TEXT PRIMARY KEY,
    start_time TEXT NOT NULL,
    end_time TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK (capacity > 0)
);
CREATE TABLE IF NOT EXISTS orders (
    id TEXT PRIMARY KEY,
    customer TEXT NOT NULL,
    items INTEGER NOT NULL CHECK (items > 0),
    slot_id TEXT REFERENCES slots(id),
    version INTEGER NOT NULL DEFAULT 0 CHECK (version >= 0)
);
CREATE INDEX IF NOT EXISTS orders_by_slot ON orders(slot_id);
CREATE TABLE IF NOT EXISTS pickup_requests (
    request_key TEXT PRIMARY KEY,
    signature TEXT NOT NULL,
    outcome TEXT NOT NULL,
    applied_version INTEGER
);
"""


class PickupStore:
    def __init__(self, path):
        self.path = path

    def initialize(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self.path, timeout=1)) as db:
            db.execute("PRAGMA journal_mode = WAL")
            db.executescript(SCHEMA)

        with self._transaction(write=True) as db:
            db.executemany("INSERT OR IGNORE INTO slots VALUES (?, ?, ?, ?)", DEMO_SLOTS)
            db.executemany(
                "INSERT OR IGNORE INTO orders (id, customer, items, slot_id) VALUES (?, ?, ?, ?)",
                DEMO_ORDERS,
            )

    @contextmanager
    def _transaction(self, *, write=False):
        with closing(sqlite3.connect(self.path, timeout=1, isolation_level=None)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys = ON")
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            with db:
                yield db

    def board(self):
        with self._transaction() as db:
            return self._board(db)

    def change_pickup(self, order_id, slot_id, version, request_key):
        signature = json.dumps([order_id, slot_id, version])
        with self._transaction(write=True) as db:
            previous = db.execute(
                "SELECT signature, outcome, applied_version FROM pickup_requests WHERE request_key = ?",
                (request_key,),
            ).fetchone()

            replayed = previous is not None and previous["signature"] == signature
            if replayed:
                outcome, applied_version = previous["outcome"], previous["applied_version"]
            elif previous is not None:
                outcome, applied_version = "key_reused", None
            else:
                outcome, applied_version = self._apply_change(db, order_id, slot_id, version)
                db.execute(
                    "INSERT INTO pickup_requests VALUES (?, ?, ?, ?)",
                    (request_key, signature, outcome, applied_version),
                )

            return {
                "outcome": outcome,
                "appliedVersion": applied_version,
                "replayed": replayed,
                "board": self._board(db),
            }

    @staticmethod
    def _apply_change(db, order_id, slot_id, version):
        order = db.execute("SELECT slot_id, version FROM orders WHERE id = ?", (order_id,)).fetchone()
        if order is None:
            return "unknown_order", None
        if order["version"] != version:
            return "stale_order", None
        if order["slot_id"] == slot_id:
            return "saved", version

        if slot_id is not None:
            window = db.execute(
                """
                SELECT capacity, (SELECT COUNT(*) FROM orders WHERE slot_id = slots.id) AS booked
                FROM slots WHERE id = ?
                """,
                (slot_id,),
            ).fetchone()
            if window is None:
                return "unknown_slot", None
            if window["booked"] >= window["capacity"]:
                return "slot_full", None

        db.execute("UPDATE orders SET slot_id = ?, version = version + 1 WHERE id = ?", (slot_id, order_id))
        return "saved", version + 1

    @staticmethod
    def _board(db):
        slots = db.execute(
            """
            SELECT id, start_time AS start, end_time AS end, capacity,
                   (SELECT COUNT(*) FROM orders WHERE slot_id = slots.id) AS booked
            FROM slots ORDER BY start_time
            """
        )
        orders = db.execute("SELECT id, customer, items, slot_id AS slotId, version FROM orders ORDER BY id")
        return {"date": DEMO_DATE, "slots": [dict(slot) for slot in slots], "orders": [dict(order) for order in orders]}
