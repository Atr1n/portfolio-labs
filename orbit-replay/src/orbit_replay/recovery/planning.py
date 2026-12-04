import json
from hashlib import sha256

from orbit_replay.catalog.model import Evidence, FailureCode, Manifest

from .model import Diagnosis, Plan


class InconsistentEvidence(ValueError):
    pass


def manifest_checksum(manifest: Manifest) -> str:
    payload = manifest.model_dump(mode="json")
    payload["expected"] = sorted(payload["expected"], key=lambda tile: tile["id"])
    return sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def make_plan(evidence: Evidence) -> Plan:
    manifest = evidence.manifest
    expected = {entry.id: entry for entry in manifest.expected}
    history = {entry.tile: entry for entry in evidence.history}
    if (
        not expected
        or len(expected) != len(manifest.expected)
        or len(history) != len(evidence.history)
        or history.keys() - expected.keys()
        or any((row.code is None) != (row.outcome == "exported") for row in history.values())
    ):
        raise InconsistentEvidence("Catalog and export history are inconsistent.")
    good = {tile for tile, row in history.items() if row.outcome == "exported"}
    retry = {tile for tile, row in history.items() if row.code == FailureCode.TIMEOUT}
    blocked = set(expected) - good - retry
    payload = {
        "run_id": manifest.id,
        "dataset": manifest.dataset,
        "manifest_revision": manifest.revision,
        "manifest_checksum": manifest_checksum(manifest),
        "expected": len(expected),
        "present": len(good),
        "tiles": [expected[tile].model_dump() for tile in sorted(retry)],
        "blocked": sorted(blocked),
    }
    fingerprint = sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
    return Plan(id=f"orb-{fingerprint[:32]}", **payload)


def verify_diagnosis(plan: Plan, diagnosis: Diagnosis) -> Diagnosis:
    suggested = diagnosis.finding.tiles
    allowed = {tile.id for tile in plan.tiles}
    if len(suggested) != len(allowed) or set(suggested) != allowed:
        raise InconsistentEvidence("Agent recommendation does not match the retryable tiles.")
    return diagnosis
