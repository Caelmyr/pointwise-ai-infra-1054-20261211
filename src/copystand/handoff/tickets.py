"""Issued bench cards, controller readbacks, and work claims."""

import hashlib
import json

from ..cards import name
from ..quality import KINDS
from ..stack import encode


def issue(db, survey, preview):
    detents = preview["detents"]
    card = hashlib.sha256(encode([survey.key, survey.station, detents]).encode()).hexdigest()[:24]
    old = db.execute("SELECT id, preview FROM handoff WHERE survey = ?", (survey.key,)).fetchone()
    if old and (old[0] != card or old[1] != encode(preview)):
        raise ValueError("survey already has a different issued card")
    if old is None:
        db.execute("INSERT INTO handoff VALUES (?, ?, ?, ?, NULL)",
                   (card, survey.key, survey.station, encode(preview)))
    return view(db, card)


def view(db, card):
    row = db.execute("SELECT survey, station, preview, reading FROM handoff WHERE id = ?",
                     (card,)).fetchone()
    if row is None:
        raise ValueError(f"unknown card {card}")
    claims = dict(db.execute("SELECT kind, worker FROM claim WHERE handoff = ? ORDER BY kind", (card,)))
    survey, station, preview, reading = row
    return {"card": card, "survey": survey, "station": station, "preview": json.loads(preview),
            "reading": json.loads(reading) if reading else None, "claims": claims}


def confirm(db, card, station, detents):
    state = view(db, card)
    if station != state["station"]:
        raise ValueError("controller station does not match card")
    reading = detents.public()
    if state["reading"] is not None and reading != state["reading"]:
        raise ValueError("card already has a different readback")
    db.execute("UPDATE handoff SET reading = ? WHERE id = ?", (encode(reading), card))
    return view(db, card)


def claim(db, card, kind, worker):
    name(worker, "worker")
    state = view(db, card)
    if kind not in KINDS:
        raise ValueError("unknown job type")
    if state["reading"] is None:
        raise ValueError("controller readback is required")
    if kind not in state["preview"]["eligible"]:
        raise ValueError(f"{kind} was not cleared in the preview")
    from ..lamps import Detents
    from ..quality.paired import paired_evaluation
    from ..stack import load, observations
    survey, _ = load(db, state["survey"])
    actual = paired_evaluation(survey, observations(db, state["survey"]),
                               Detents(**state["reading"]))
    if kind not in actual["eligible"]:
        raise ValueError(
            f"{kind} no longer qualifies under the saved controller readback "
            f"({actual[kind]} of {actual[f'{kind}_min']} required paired draws)")
    old = state["claims"].get(kind)
    if old is not None and old != worker:
        raise ValueError(f"{kind} has already been claimed")
    if old is None:
        db.execute("INSERT INTO claim VALUES (?, ?, ?)", (card, kind, worker))
    return {"card": card, "kind": kind, "worker": worker, "repeated": old is not None}
