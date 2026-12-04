from concurrent.futures import ThreadPoolExecutor
from os import urandom

import pytest
from fastapi.testclient import TestClient

from orbit_replay.agent.diagnosis import LocalAgent
from orbit_replay.catalog.fixtures import MISSING, RUN, fixture
from orbit_replay.catalog.model import FailureCode
from orbit_replay.http.api import create_app
from orbit_replay.http.identity import LocalIdentity
from orbit_replay.recovery.store import SQLiteStore


@pytest.fixture
def platform(tmp_path):
    identity = LocalIdentity(urandom(48))
    store = SQLiteStore(tmp_path / "state.sqlite")
    store.initialize()
    sources = {RUN: fixture()}
    app = create_app(
        identity=identity,
        store=store,
        workflow=store,
        agent=LocalAgent(),
        read_evidence=sources.__getitem__,
    )
    with TestClient(app) as client:
        yield client, identity, store, sources


def auth(identity, actor):
    return {"Authorization": f"Bearer {identity.issue(actor)}"}


def analyze(client, identity):
    result = client.post(f"/runs/{RUN}/analyses", headers=auth(identity, "viewer"))
    assert result.status_code == 201
    payload = result.json()
    assert payload["plan"]["present"] == 233
    assert {item["id"] for item in payload["plan"]["tiles"]} == MISSING
    return payload["plan"]["id"]


def test_operator_restores_only_the_approved_tiles_and_reuses_receipt(platform):
    client, identity, store, _ = platform
    plan = analyze(client, identity)
    url = f"/analyses/{plan}/approval"
    body = {"note": "Replay verified upstream timeouts."}
    forbidden = client.post(url, headers=auth(identity, "viewer"), json=body)
    assert forbidden.status_code == 403
    assert store.approval(plan) is None
    operator = auth(identity, "operator")
    first = client.post(url, headers=operator, json=body)
    assert first.status_code == 202
    second = client.post(url, headers=operator, json={"note": "Retry the HTTP request."})
    assert first.json() == second.json()
    state = client.get(f"/replays/{plan}", headers=auth(identity, "viewer")).json()
    assert (state["status"], state["restored"], state["present"]) == ("succeeded", 7, 240)
    assert state["note"] == body["note"]
    with store.connection() as db:
        assert db.execute("SELECT count(*) FROM artifacts").fetchone()[0] == 240
        assert db.execute("SELECT count(*) FROM approvals").fetchone()[0] == 1


def test_concurrent_approvals_return_the_same_committed_replay(platform):
    client, identity, store, _ = platform
    plan = analyze(client, identity)
    operator = auth(identity, "operator")

    def approve(index):
        response = client.post(
            f"/analyses/{plan}/approval", headers=operator, json={"note": f"Operator attempt {index}"}
        )
        assert response.status_code == 202
        return response.json()

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(approve, range(4)))
    assert all(item == results[0] for item in results)
    assert store.approval(plan).present == 240


def test_stale_plan_is_refused_and_new_analysis_excludes_blocked_tiles(platform):
    client, identity, store, sources = platform
    first = analyze(client, identity)
    evidence = sources[RUN]
    tile = sorted(MISSING)[0]
    change = tuple(
        row.model_copy(update={"code": FailureCode.INVALID_INPUT}) if row.tile == tile else row
        for row in evidence.history
    )
    sources[RUN] = evidence.model_copy(update={"history": change})
    result = client.post(
        f"/analyses/{first}/approval",
        headers=auth(identity, "operator"),
        json={"note": "Attempt to approve the stale incident."},
    )
    assert result.status_code == 409
    assert store.approval(first) is None
    plan = client.post(f"/runs/{RUN}/analyses", headers=auth(identity, "viewer")).json()["plan"]
    assert plan["id"] != first
    assert plan["blocked"] == [tile] and len(plan["tiles"]) == 6


def test_corrupt_existing_output_is_never_overwritten(platform):
    client, identity, store, _ = platform
    plan = analyze(client, identity)
    tile = sorted(MISSING)[0]
    with store.connection() as db:
        db.execute("INSERT INTO artifacts VALUES (?, ?, ?)", (RUN, tile, b"bad content"))
    response = client.post(
        f"/analyses/{plan}/approval",
        headers=auth(identity, "operator"),
        json={"note": "Detect changed payload instead of overwriting."},
    )
    assert response.status_code == 503
    with store.connection() as db:
        assert (
            db.execute("SELECT body FROM artifacts WHERE tile = ?", (tile,)).fetchone()[0] == b"bad content"
        )
    assert store.approval(plan).status == "queued"


def test_authentication_is_required_and_local_tokens_cannot_enter_catalog(platform):
    client, identity, _, _ = platform
    assert client.post(f"/runs/{RUN}/analyses").status_code == 401
    assert client.get(f"/catalog/runs/{RUN}", headers=auth(identity, "operator")).status_code == 401
    invalid = {"Authorization": f"Bearer {identity.issue('viewer')}invalid"}
    assert client.post(f"/runs/{RUN}/analyses", headers=invalid).status_code == 401
