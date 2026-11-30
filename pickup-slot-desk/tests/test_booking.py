import json
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from http.client import HTTPConnection
from pathlib import Path
from threading import Barrier, Thread
from uuid import uuid4

from server import PickupServer
from store import PickupStore


def order(board, order_id="PK-1041"):
    return next(item for item in board["orders"] if item["id"] == order_id)


def window(board, slot_id):
    return next(item for item in board["slots"] if item["id"] == slot_id)


class BookingTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.db_path = Path(directory) / "pickup.sqlite"
        store = PickupStore(self.db_path)
        store.initialize()
        self.server = PickupServer(("127.0.0.1", 0), store)
        self.thread = Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        self.thread.start()
        self.addCleanup(self.stop_server)

    def stop_server(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()

    def request(self, method, path, body=None, headers=None):
        with closing(HTTPConnection("127.0.0.1", self.server.server_port, timeout=3)) as connection:
            connection.request(method, path, body=body, headers=headers or {})
            response = connection.getresponse()
            return response.status, json.loads(response.read()), response.headers

    def pickup(self, order_id, slot_id, version, key=None):
        return self.request(
            "PUT", f"/api/orders/{order_id}/pickup",
            body=json.dumps({"slotId": slot_id, "version": version}),
            headers={"Content-Type": "application/json", "Idempotency-Key": key or str(uuid4())},
        )

    def board(self):
        status, data, _ = self.request("GET", "/api/board")
        self.assertEqual(status, 200)
        return data

    def race(self, first, second):
        gate = Barrier(2, timeout=3)

        def book(change):
            gate.wait()
            return self.pickup(*change)

        with ThreadPoolExecutor(max_workers=2) as executor:
            return list(executor.map(book, (first, second)))

    def test_reserve_move_and_release(self):
        original = self.board()
        self.assertIsNone(order(original)["slotId"])

        status, reserved, _ = self.pickup("PK-1041", "1000", 0)
        self.assertEqual(status, 200)
        self.assertEqual(reserved["appliedVersion"], 1)
        self.assertEqual(window(reserved["board"], "1000")["booked"], 1)

        status, moved, _ = self.pickup("PK-1041", "1030", 1)
        self.assertEqual(status, 200)
        self.assertEqual(window(moved["board"], "1000")["booked"], 0)
        self.assertEqual(window(moved["board"], "1030")["booked"], 1)
        reopened_store = PickupStore(self.db_path)
        reopened_store.initialize()
        self.assertEqual(order(reopened_store.board())["slotId"], "1030")

        status, released, _ = self.pickup("PK-1041", None, 2)
        self.assertEqual(status, 200)
        self.assertEqual(released["appliedVersion"], 3)
        self.assertIsNone(order(self.board())["slotId"])
        self.assertEqual(window(released["board"], "1030")["booked"], 0)

    def test_only_one_order_can_take_the_last_spot(self):
        responses = self.race(("PK-1041", "1000", 0), ("PK-1042", "1000", 0))
        self.assertEqual(sorted(response[0] for response in responses), [200, 409])
        rejected = next(data for status, data, _ in responses if status == 409)
        self.assertEqual(rejected["outcome"], "slot_full")
        self.assertEqual(window(self.board(), "1000")["booked"], 1)

    def test_two_editors_cannot_overwrite_the_same_order(self):
        responses = self.race(("PK-1041", "1000", 0), ("PK-1041", "1030", 0))
        self.assertEqual(sorted(response[0] for response in responses), [200, 409])
        rejected = next(data for status, data, _ in responses if status == 409)
        self.assertEqual(rejected["outcome"], "stale_order")
        persisted = order(self.board())
        self.assertEqual(order(rejected["board"]), persisted)
        self.assertEqual(persisted["version"], 1)

    def test_simultaneous_delivery_of_the_same_request_changes_one_version(self):
        change = ("PK-1041", "1000", 0, str(uuid4()))
        responses = self.race(change, change)
        self.assertEqual([status for status, _, _ in responses], [200, 200])
        self.assertEqual(sorted(data["replayed"] for _, data, _ in responses), [False, True])
        self.assertEqual(order(self.board())["version"], 1)

    def test_exact_retry_reports_original_outcome_and_current_schedule(self):
        key = str(uuid4())
        self.assertEqual(self.pickup("PK-1041", "1000", 0, key)[0], 200)
        self.assertEqual(self.pickup("PK-1041", "1030", 1)[0], 200)

        status, replay, _ = self.pickup("PK-1041", "1000", 0, key)
        self.assertEqual(status, 200)
        self.assertTrue(replay["replayed"])
        self.assertEqual(replay["appliedVersion"], 1)
        self.assertEqual(order(replay["board"])["slotId"], "1030")
        self.assertEqual(order(replay["board"])["version"], 2)

        status, rejected, _ = self.pickup("PK-1042", "1000", 0, key)
        self.assertEqual(status, 409)
        self.assertEqual(rejected["outcome"], "key_reused")
        self.assertEqual(window(self.board(), "1000")["booked"], 0)

    def test_full_destination_keeps_original_booking_and_replays_rejection(self):
        key = str(uuid4())
        status, rejected, _ = self.pickup("PK-1045", "0900", 0, key)
        self.assertEqual(status, 409)
        self.assertEqual(rejected["outcome"], "slot_full")
        self.assertEqual(order(rejected["board"], "PK-1045")["slotId"], "0930")
        self.assertEqual(self.pickup("PK-1043", None, 0)[0], 200)

        status, replay, _ = self.pickup("PK-1045", "0900", 0, key)
        self.assertEqual(status, 409)
        self.assertTrue(replay["replayed"])
        self.assertEqual(replay["outcome"], "slot_full")
        self.assertEqual(self.pickup("PK-1045", "0900", 0)[0], 200)

    def test_database_busy_can_be_retried_with_the_same_key(self):
        key = str(uuid4())
        with closing(sqlite3.connect(self.db_path, isolation_level=None)) as db:
            db.execute("BEGIN IMMEDIATE")
            status, result, headers = self.pickup("PK-1041", "1000", 0, key)
            self.assertEqual(status, 503)
            self.assertEqual(result["error"], "busy")
            self.assertEqual(headers["Retry-After"], "1")
            self.assertIsNone(order(self.board())["slotId"])
            db.rollback()

        status, saved, _ = self.pickup("PK-1041", "1000", 0, key)
        self.assertEqual(status, 200)
        self.assertFalse(saved["replayed"])
        self.assertEqual(order(saved["board"])["version"], 1)

    def test_invalid_json_and_fields_do_not_change_booking(self):
        headers = {"Content-Type": "application/json", "Idempotency-Key": str(uuid4())}
        cases = (
            ("{", 400),
            ("{}", 400),
            ('{"slotId":"1000","version":true}', 400),
            ('{"slotId":"1000","version":-1}', 400),
            ('{"slotId":"1000","version":1,"extra":true}', 400),
            ('{"slotId":"2960","version":0}', 400),
            ('"' + "a" * 2048 + '"', 413),
        )
        for body, expected in cases:
            with self.subTest(body=body[:100]):
                status, payload, _ = self.request("PUT", "/api/orders/PK-1041/pickup", body, headers)
                self.assertEqual(status, expected)
                self.assertEqual(payload["error"], "invalid_request")
        self.assertIsNone(order(self.board())["slotId"])

    def test_missing_key_wrong_content_type_and_unknown_records(self):
        path = "/api/orders/PK-1041/pickup"
        payload = '{"slotId":"1000","version":0}'
        self.assertEqual(self.request("PUT", path, payload, {"Content-Type": "application/json"})[0], 400)
        self.assertEqual(self.request("PUT", path, payload, {"Idempotency-Key": str(uuid4())})[0], 415)
        status, result, _ = self.pickup("PK-9999", "1000", 0)
        self.assertEqual((status, result["outcome"]), (404, "unknown_order"))
        status, result, _ = self.pickup("PK-1041", "1400", 0)
        self.assertEqual((status, result["outcome"]), (404, "unknown_slot"))


if __name__ == "__main__":
    unittest.main()
