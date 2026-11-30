import json
import os
import re
import sqlite3
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from store import PickupStore


ROOT = Path(__file__).resolve().parent
STATIC_FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/styles.css": ("styles.css", "text/css; charset=utf-8"),
}
CSP = "default-src 'self'; img-src 'self' data:; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
PICKUP_PATH = re.compile(r"/api/orders/(PK-[0-9]{4})/pickup")
SLOT_ID = re.compile(r"(?:[01][0-9]|2[0-3])[0-5][0-9]")
REQUEST_KEY = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}")
MAX_BODY_BYTES = 2048
OUTCOME_STATUS = {
    "saved": 200,
    "unknown_order": 404,
    "unknown_slot": 404,
    "stale_order": 409,
    "slot_full": 409,
    "key_reused": 409,
}


class InvalidRequest(Exception):
    def __init__(self, status=400):
        self.status = status


class PickupHandler(BaseHTTPRequestHandler):
    def setup(self):
        self.request.settimeout(5)
        super().setup()

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path == "/api/board":
            self._serve_api(lambda: (200, self.server.store.board()))
            return

        resource = STATIC_FILES.get(path)
        if resource is None:
            self._send_json(404, {"error": "not_found"})
            return

        name, content_type = resource
        self._send(200, (ROOT / "public" / name).read_bytes(), content_type)

    def do_PUT(self):
        match = PICKUP_PATH.fullmatch(self.path.split("?", 1)[0])
        if match is None:
            self._send_json(404, {"error": "not_found"})
            return
        self._serve_api(lambda: self._change_pickup(match[1]))

    def _change_pickup(self, order_id):
        keys = self.headers.get_all("Idempotency-Key", [])
        if len(keys) != 1 or REQUEST_KEY.fullmatch(keys[0]) is None:
            raise InvalidRequest()

        payload = self._read_json()
        if not isinstance(payload, dict) or payload.keys() != {"slotId", "version"}:
            raise InvalidRequest()

        slot_id, version = payload["slotId"], payload["version"]
        if slot_id is not None and (not isinstance(slot_id, str) or SLOT_ID.fullmatch(slot_id) is None):
            raise InvalidRequest()
        if type(version) is not int or not 0 <= version < 2**53:
            raise InvalidRequest()

        result = self.server.store.change_pickup(order_id, slot_id, version, keys[0])
        return OUTCOME_STATUS[result["outcome"]], result

    def _read_json(self):
        if self.headers.get_content_type() != "application/json":
            raise InvalidRequest(415)
        lengths = self.headers.get_all("Content-Length", [])
        if self.headers.get_all("Transfer-Encoding"):
            raise InvalidRequest()
        if not lengths:
            raise InvalidRequest(411)
        if len(lengths) != 1 or re.fullmatch(r"[0-9]{1,10}", lengths[0]) is None:
            raise InvalidRequest()
        length = int(lengths[0])
        if length > MAX_BODY_BYTES:
            raise InvalidRequest(413)

        try:
            raw = self.rfile.read(length)
            if len(raw) != length:
                raise InvalidRequest()
            return json.loads(raw.decode("utf-8"))
        except (ValueError, RecursionError) as error:
            raise InvalidRequest() from error

    def _serve_api(self, action):
        retry_after = None
        try:
            status, payload = action()
        except InvalidRequest as error:
            status, payload = error.status, {"error": "invalid_request"}
        except sqlite3.DatabaseError as error:
            if (getattr(error, "sqlite_errorcode", 0) & 0xFF) == sqlite3.SQLITE_BUSY:
                status, payload, retry_after = 503, {"error": "busy"}, "1"
            else:
                self.log_error("SQLite request failed: %s", error)
                status, payload = 500, {"error": "storage_error"}
        self._send_json(status, payload, retry_after=retry_after)

    def _send_json(self, status, payload, *, retry_after=None):
        self._send(status, json.dumps(payload).encode("utf-8"), "application/json", retry_after=retry_after)

    def _send(self, status, body, content_type, *, retry_after=None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("X-Content-Type-Options", "nosniff")
        if retry_after is not None:
            self.send_header("Retry-After", retry_after)
        self.end_headers()
        try:
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            # A disconnected client can replay a committed change with the same key.
            pass


class PickupServer(ThreadingHTTPServer):
    def __init__(self, address, store):
        self.store = store
        super().__init__(address, PickupHandler)


def main():
    store = PickupStore(Path(os.environ.get("PICKUP_DB", ROOT / "data" / "pickup.sqlite")))
    store.initialize()
    port = int(os.environ.get("PORT", "3000"))
    with PickupServer(("127.0.0.1", port), store) as server:
        print(f"Pickup Slot Desk running at http://127.0.0.1:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
