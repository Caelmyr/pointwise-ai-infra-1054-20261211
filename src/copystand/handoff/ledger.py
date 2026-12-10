"""Print desk handoffs and list work in station order."""

from ..lamps import feed_sheet, movement
from ..lamps import Detents
from ..quality import KINDS
from ..stack import load
from .eligibility import all_dispositions, disposition
from .tickets import view


def job_states(state):
    """Compact status map used by the printable card and legacy filters."""
    result = {}
    for kind in KINDS:
        if kind in state["claims"]:
            result[kind] = "claimed"
        elif kind not in state["preview"]["eligible"]:
            result[kind] = "review"
        elif state["reading"] is None:
            result[kind] = "awaiting_readback"
        else:
            result[kind] = "available"
    return result


def receipt(db, card):
    state = view(db, card)
    survey, _ = load(db, state["survey"])
    planned = Detents(**state["preview"]["detents"])
    read = state["reading"]
    difference = movement(survey, planned, Detents(**read)) if read else None
    dispositions = all_dispositions(db, card)
    jobs = {kind: dispositions[kind]["status"] for kind in KINDS}
    return {
        "card": card, "station": state["station"], "survey": survey.key,
        "basis": "draw",
        "setup": feed_sheet(survey, planned),
        "controller": difference,
        "readback_detents": read,
        "jobs": jobs,
        "dispositions": dispositions,
        "claims": state["claims"],
    }


def board(db, station=None, state=None):
    cards = db.execute("SELECT id FROM handoff ORDER BY station, survey").fetchall()
    rows = []
    for card, in cards:
        entry = view(db, card)
        if station is not None and entry["station"] != station:
            continue
        for kind in KINDS:
            info = disposition(db, card, kind)
            if state is not None and info["status"] != state:
                continue
            rows.append({"card": card, "survey": entry["survey"], "station": entry["station"],
                         "kind": kind, "status": info["status"], "reason": info["reason"],
                         "worker": entry["claims"].get(kind)})
    return {"jobs": rows, "basis": "draw"}


def export(db, card):
    entry = receipt(db, card)
    rows = [f"Copy stand handoff {entry['card']}", f"Station {entry['station']}",
            f"Survey {entry['survey']}"]
    for head, detents in entry["setup"]["settings"].items():
        rows.append(f"{head}: {detents} detents")
    controller = entry["controller"]
    if controller is None:
        rows.append("Awaiting controller readback")
    elif controller["matched"]:
        rows.append("Controller readback matches the setup")
    else:
        rows.append("Controller readback differs from the setup")
    for kind, info in entry["dispositions"].items():
        rows.append(f"{kind}: {info['status']} ({info['reason']})")
    return {"card": card, "text": "\n".join(rows) + "\n"}


def station_recap(db, station=None):
    rows = board(db, station)["jobs"]
    totals = {}
    for row in rows:
        station = row["station"]
        summary = totals.setdefault(station, {"station": station, "awaiting_readback": 0,
                                              "available": 0, "review": 0, "claimed": 0,
                                              "blocked": 0})
        summary[row["status"]] = summary.get(row["status"], 0) + 1
    return {"stations": list(totals.values())}


def timeline(db, card):
    """Expose what evidence actually exists without assigning a clock to replayed events."""
    state = view(db, card)
    events = [{"event": "issued", "station": state["station"],
               "settings": state["preview"]["detents"]}]
    if state["reading"] is not None:
        events.append({"event": "controller_readback", "settings": state["reading"]})
    dispositions = all_dispositions(db, card)
    outstanding = [kind for kind, info in dispositions.items()
                   if info["status"] == "awaiting_readback"]
    if state["claims"]:
        events.append({"event": "claimed_work", "workers": state["claims"]})
    return {"card": card, "survey": state["survey"], "events": events,
            "awaiting_readback": outstanding, "basis": "draw"}


def work_slip(db, card, kind):
    if kind not in KINDS:
        raise ValueError("unknown job type")
    entry = receipt(db, card)
    worker = entry["claims"].get(kind)
    if worker is None:
        raise ValueError(f"{kind} has no recorded claim")
    info = entry["dispositions"][kind]
    return {"card": card, "kind": kind, "station": entry["station"],
            "survey": entry["survey"], "worker": worker,
            "controller_matches_setup": entry["controller"]["matched"],
            "basis": "draw", "authorization": info["reason"],
            "readback_detents": entry["readback_detents"]}
