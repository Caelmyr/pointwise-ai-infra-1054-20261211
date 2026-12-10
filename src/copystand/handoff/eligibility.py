"""Re-evaluate work eligibility against the saved controller readback.

The planned card records which task kinds were qualified when the card was
issued.  A claim must additionally pass the same draw-paired gates at the
detents the controller actually reports back: a plan that qualified but no
longer qualifies after readback cannot be claimed, and a kind that the plan
never released must not be silently authorized just because the readback
happens to qualify it.
"""

from ..lamps import Detents
from ..quality.paired import paired_evaluation
from ..stack import load, observations
from .tickets import view

# Machine-readable reason codes kept stable for the board and receipts.
REASON_CLAIMED = "claimed"
REASON_READY = "ready"
REASON_PLAN_REJECTED = "not_released_by_plan"
REASON_AWAITING_READBACK = "awaiting_controller_readback"
REASON_READBACK_REJECTED = "readback_not_qualified"
REASON_UNKNOWN_KIND = "unknown_kind"

KIND_LABELS = {"detail": "fine-line scan", "seam": "seam stitching"}


def evaluations(db, card):
    """Return survey plus plan and readback draw-paired evaluations."""
    state = view(db, card)
    survey, _ = load(db, state["survey"])
    rows = observations(db, state["survey"])
    planned = Detents(**state["preview"]["detents"])
    plan_report = paired_evaluation(survey, rows, planned)
    read_report = None
    if state["reading"] is not None:
        read_report = paired_evaluation(survey, rows, Detents(**state["reading"]))
    return survey, state, plan_report, read_report


def _counts(report, kind):
    return {"count": report[kind], "required": report[f"{kind}_min"]}


def disposition(db, card, kind, state=None, plan_report=None, read_report=None):
    """Compute the current, queryable disposition of one task kind."""
    if state is None:
        survey, state, plan_report, read_report = evaluations(db, card)
    if kind in state["claims"]:
        return {"kind": kind, "status": "claimed", "reason": REASON_CLAIMED,
                "worker": state["claims"][kind]}
    if kind not in plan_report["eligible"]:
        return {"kind": kind, "status": "review", "reason": REASON_PLAN_REJECTED,
                "plan": _counts(plan_report, kind),
                "readback": _counts(read_report, kind) if read_report else None}
    if read_report is None:
        return {"kind": kind, "status": "awaiting_readback",
                "reason": REASON_AWAITING_READBACK, "plan": _counts(plan_report, kind)}
    if kind not in read_report["eligible"]:
        return {"kind": kind, "status": "blocked", "reason": REASON_READBACK_REJECTED,
                "plan": _counts(plan_report, kind),
                "readback": _counts(read_report, kind),
                "readback_detents": read_report["detents"]}
    return {"kind": kind, "status": "available", "reason": REASON_READY,
            "plan": _counts(plan_report, kind),
            "readback": _counts(read_report, kind)}


def all_dispositions(db, card):
    from ..quality.paired import KINDS
    survey, state, plan_report, read_report = evaluations(db, card)
    return {kind: disposition(db, card, kind, state, plan_report, read_report)
            for kind in KINDS}
