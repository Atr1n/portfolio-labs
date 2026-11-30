from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from threading import Event

import pytest
from fastapi.testclient import TestClient

from api.app.contracts import MAX_REQUEST_BYTES, Signals
from api.app.main import create_app
from api.app.policy import MODEL_VERSION
from api.app.vision import ImageProblem, decode_image


HEADERS = {"X-VerifyLab-Request": "1"}
UPLOAD = {"reference": "ONB-2050", "reference_image": "eA==", "selfie_image": "eQ=="}
BASE_URL = "http://127.0.0.1"


class FixedEngine:
    def inspect(self, reference: str, selfie: str) -> Signals:
        assert reference == UPLOAD["reference_image"]
        assert selfie == UPLOAD["selfie_image"]
        return Signals(similarity=0.8, liveness=0.62, latency_ms=23, model_version=MODEL_VERSION)


@pytest.fixture
def client(tmp_path):
    app = create_app(tmp_path / "cases.sqlite", samples=False, engine_factory=lambda _: FixedEngine())
    with TestClient(app, base_url=BASE_URL) as test_client:
        yield test_client


def create_case(client):
    response = client.post("/api/cases", json=UPLOAD, headers=HEADERS)
    assert response.status_code == 201, response.text
    return response.json()


def test_runs_case_and_saves_operator_decision(client):
    created = create_case(client)
    assert created["status"] == "review"
    assert created["reason"] == "liveness_uncertain"
    assert datetime.fromisoformat(created["created_at"]).tzinfo == UTC
    assert created["events"][0]["actor"] == "engine"
    assert created["sample"] is False
    uri = "/api/cases/" + created["id"]
    response = client.post(
        uri + "/decision",
        json={"decision": "approved", "version": 1, "note": "Secondary evidence verified."},
        headers=HEADERS,
    )
    assert response.status_code == 200
    current = client.get(uri).json()
    assert current["status"] == "approved"
    assert current["reason"] == created["reason"]
    assert current["version"] == 2
    assert [event["actor"] for event in current["events"]] == ["engine", "operator"]
    assert current["events"][1]["note"] == "Secondary evidence verified."
    assert UPLOAD["reference_image"] not in response.text
    assert UPLOAD["selfie_image"] not in response.text


def test_racing_decisions_are_consistent(client):
    created = create_case(client)
    uri = "/api/cases/" + created["id"]

    def submit(decision):
        return client.post(
            uri + "/decision",
            json={"decision": decision, "version": 1, "note": "Reviewed independently."},
            headers=HEADERS,
        ).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        codes = sorted(pool.map(submit, ("approved", "rejected")))
    assert codes == [200, 409]
    assert len(client.get(uri).json()["events"]) == 2


def test_search_filter_and_missing_case(client):
    created = create_case(client)
    matching = client.get("/api/cases", params={"q": "onb-20", "status": "review"}).json()
    assert matching["total"] == 1
    assert matching["cases"][0]["id"] == created["id"]
    assert matching["counts"]["review"] == 1
    assert client.get("/api/cases?status=verified").json()["total"] == 0
    assert client.get("/api/cases?offset=1").json()["cases"] == []
    assert client.get("/api/cases/unknown").status_code == 404


def test_rejects_cross_origin_style_and_oversize_requests(client):
    assert client.get("/api/cases", headers={"Host": "example.org"}).status_code == 400
    assert client.post("/api/cases", json=UPLOAD).status_code == 403
    assert client.post("/api/cases", content=b"{}", headers=HEADERS).status_code == 415
    response = client.post(
        "/api/cases", content=b"x" * (MAX_REQUEST_BYTES + 1),
        headers={**HEADERS, "Content-Type": "application/json"},
    )
    assert response.status_code == 413
    assert client.get("/api/cases").json()["total"] == 0


def test_invalid_payload_does_not_echo_images(client):
    response = client.post("/api/cases", json={**UPLOAD, "reference": "!!"}, headers=HEADERS)
    assert response.status_code == 422
    assert UPLOAD["reference_image"] not in response.text
    assert response.headers["Cache-Control"] == "no-store"


def test_busy_engine_applies_backpressure(tmp_path):
    entered, release = Event(), Event()

    class SlowEngine(FixedEngine):
        def inspect(self, reference, selfie):
            entered.set()
            if not release.wait(timeout=5):
                raise RuntimeError("Test did not release the worker")
            return super().inspect(reference, selfie)

    app = create_app(tmp_path / "cases.sqlite", samples=False, engine_factory=lambda _: SlowEngine())
    with TestClient(app, base_url=BASE_URL) as client, ThreadPoolExecutor(max_workers=1) as pool:
        first = pool.submit(create_case, client)
        try:
            assert entered.wait(timeout=3)
            response = client.post("/api/cases", json=UPLOAD, headers=HEADERS)
            assert response.status_code == 503
            assert response.headers["Retry-After"] == "1"
        finally:
            release.set()
        assert first.result()["status"] == "review"


def test_model_failure_saves_no_case(tmp_path):
    class BrokenEngine:
        def inspect(self, *_):
            raise RuntimeError("Private technical error")

    app = create_app(tmp_path / "cases.sqlite", samples=False, engine_factory=lambda _: BrokenEngine())
    with TestClient(app, base_url=BASE_URL) as client:
        response = client.post("/api/cases", json=UPLOAD, headers=HEADERS)
        assert response.status_code == 503
        assert "Private technical error" not in response.text
        assert client.get("/api/cases").json()["total"] == 0


def test_decode_rejects_invalid_image():
    with pytest.raises(ImageProblem, match="JPEG or PNG"):
        decode_image("eA==")
