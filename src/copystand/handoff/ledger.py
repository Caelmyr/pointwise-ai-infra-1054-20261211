"""Print desk handoffs and list work in station order."""

from ..lamps import feed_sheet, movement
from ..lamps import Detents
from ..quality import KINDS
from ..stack import load
from .tickets import view


def job_states(state):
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
    return {
        "card": card, "station": state["station"], "survey": survey.key,
        "setup": feed_sheet(survey, planned),
        "controller": difference,
        "jobs": job_states(state),
        "claims": state["claims"],
    }


def board(db, station=None, state=None):
    cards = db.execute("SELECT id FROM handoff ORDER BY station, survey").fetchall()
    rows = []
    for card, in cards:
        entry = view(db, card)
        if station is not None and entry["station"] != station:
            continue
        for kind, status in job_states(entry).items():
            if state is not None and status != state:
                continue
            rows.append({"card": card, "survey": entry["survey"], "station": entry["station"],
                         "kind": kind, "status": status, "worker": entry["claims"].get(kind)})
    return {"jobs": rows}


def export(db, card):
    entry = receipt(db, card)
    rows = [f"Copy stand handoff {card}", f"Station {entry['station']}",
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
    for kind, status in entry["jobs"].items():
        rows.append(f"{kind}: {status}")
    return {"card": card, "text": "\n".join(rows) + "\n"}


def station_recap(db, station=None):
    rows = board(db, station)["jobs"]
    totals = {}
    for row in rows:
        station = row["station"]
        summary = totals.setdefault(station, {"station": station, "awaiting_readback": 0,
                                              "available": 0, "review": 0, "claimed": 0})
        summary[row["status"]] += 1
    return {"stations": list(totals.values())}


def timeline(db, card):
    """Expose what evidence actually exists without assigning a clock to replayed events."""
    state = view(db, card)
    events = [{"event": "issued", "station": state["station"],
               "settings": state["preview"]["detents"]}]
    if state["reading"] is not None:
        events.append({"event": "controller_readback", "settings": state["reading"]})
    if state["reading"] is None:
        outstanding = [kind for kind, status in job_states(state).items()
                       if status == "awaiting_readback"]
    else:
        outstanding = []
    if state["claims"]:
        events.append({"event": "claimed_work", "workers": state["claims"]})
    return {"card": card, "survey": state["survey"], "events": events, "awaiting_readback": outstanding}


def work_slip(db, card, kind):
    entry = receipt(db, card)
    if kind not in KINDS:
        raise ValueError("unknown job type")
    worker = entry["claims"].get(kind)
    if worker is None:
        raise ValueError(f"{kind} has no recorded claim")
    return {"card": card, "kind": kind, "station": entry["station"],
            "survey": entry["survey"], "worker": worker,
            "controller_matches_setup": entry["controller"]["matched"]}
