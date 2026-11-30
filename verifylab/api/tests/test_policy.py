import pytest

from api.app.contracts import Reason, Signals, Status
from api.app.policy import MODEL_VERSION, decide
from tools.evaluate import check_splits, rates, validation_threshold


@pytest.mark.parametrize(
    ("match", "live", "status", "reason"),
    [
        (0.45, 0.90, Status.VERIFIED, Reason.CHECKS_PASSED),
        (0.30, 0.90, Status.REVIEW, Reason.MATCH_UNCERTAIN),
        (0.80, 0.30, Status.REVIEW, Reason.LIVENESS_UNCERTAIN),
        (0.20, 0.98, Status.FLAGGED, Reason.FACE_MISMATCH),
        (0.80, 0.10, Status.FLAGGED, Reason.PRESENTATION_RISK),
    ],
)
def test_policy_branches(match, live, status, reason):
    result = decide(Signals(similarity=match, liveness=live, latency_ms=2, model_version=MODEL_VERSION))
    assert result.status == status
    assert result.reason == reason


def test_metrics_keep_threshold_selection_and_heldout_reporting_separate():
    cutoff = validation_threshold([(0.8, True), (0.6, True), (0.5, False), (0.4, False)])
    assert cutoff == 0.6
    assert rates([(0.8, True), (0.4, True), (0.61, False), (0.4, False)], cutoff) == (0.5, 0.5)


def test_identity_overlap_is_rejected():
    with pytest.raises(ValueError, match="more than one split"):
        check_splits([("validation", "person-1"), ("test", "person-1")])
