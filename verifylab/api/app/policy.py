from .contracts import Reason, Result, Signals, Status

MODEL_VERSION = "yunet-sface-minifas-v2/1"
MATCH_PASS = 0.45
MATCH_FLAG = 0.30
LIVE_PASS = 0.90
LIVE_FLAG = 0.30


def decide(signals: Signals) -> Result:
    if signals.liveness < LIVE_FLAG:
        status, reason = Status.FLAGGED, Reason.PRESENTATION_RISK
    elif signals.similarity < MATCH_FLAG:
        status, reason = Status.FLAGGED, Reason.FACE_MISMATCH
    elif signals.liveness < LIVE_PASS:
        status, reason = Status.REVIEW, Reason.LIVENESS_UNCERTAIN
    elif signals.similarity < MATCH_PASS:
        status, reason = Status.REVIEW, Reason.MATCH_UNCERTAIN
    else:
        status, reason = Status.VERIFIED, Reason.CHECKS_PASSED
    return Result(status=status, reason=reason, signals=signals)
