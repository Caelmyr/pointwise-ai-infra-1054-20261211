"""Interpret bench controller exports and prepare a setup sheet for the technician."""

from collections import Counter
from pathlib import Path

from ..cards import decode
from .controller import Reading, feed_sheet, movement
from .settings import Detents, adjacent, commands


def changes(survey, destination):
    """Find physically possible single operations around the current setup."""
    return [{"move": candidate.public(), "movement": movement(survey, destination, candidate)}
            for candidate in adjacent(survey, destination)]


def command_catalog(survey):
    totals = Counter(pair.spent for pair in commands(survey))
    return {"survey": survey.key, "at_spend": dict(sorted(totals.items())),
            "max_single_lane_milli_lux": survey.budget * survey.step}


def read_calibration_log(survey, path):
    ordered = {}
    with Path(path).open(encoding="utf-8-sig") as stream:
        for number, line in enumerate(stream, 1):
            if not line.strip():
                continue
            try:
                reading = Reading.read(survey, decode(line))
                previous = ordered.get(reading.cycle)
                if previous is not None and reading != previous:
                    raise ValueError(f"controller cycle {reading.cycle} has two settings")
                ordered[reading.cycle] = reading
            except (ValueError, TypeError, KeyError) as exc:
                raise ValueError(f"controller log line {number}: {exc}") from exc
    if not ordered:
        raise ValueError("controller log has no readings")
    return list(ordered.values())


def setup_review(survey, detents, readings):
    baseline = feed_sheet(survey, detents)
    readings = list(readings)
    deltas = [movement(survey, detents, entry.detents) for entry in readings]
    different = []
    for reading, delta in zip(readings, deltas):
        if not delta["matched"]:
            different.append({"cycle": reading.cycle, "settings": reading.detents.public(),
                              "delta": delta["delta_detents"]})
    if readings:
        final = readings[-1].public()
        largest = max(sum(abs(v) for v in item["delta_detents"].values()) for item in deltas)
    else:
        final = None
        largest = None
    return {"setup": baseline, "captured": len(readings), "different": different,
            "last_reading": final, "max_detent_variation": largest}


def reset_sheet(survey, current):
    neutral = Detents(0, 0)
    # Taking one bank down at a time keeps the shared load nonincreasing.
    banks = (("left", current.left), ("right", current.right))
    sequence = []
    for bank, positions in banks:
        if not positions:
            continue
        sequence.append({"bank": bank, "release_detents": positions})
    return {"survey": survey.key, "neutral": feed_sheet(survey, neutral),
            "from_current": movement(survey, current, neutral), "sequence": sequence}
