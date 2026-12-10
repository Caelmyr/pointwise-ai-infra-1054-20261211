"""Read and render the controller's detent export as unit-tagged JSON."""

import json
from dataclasses import dataclass
from pathlib import Path

from ..cards import name
from .settings import Detents

SCHEME = "copy-controller/1"
UNIT = "detent"


@dataclass(frozen=True)
class Reading:
    station: str
    detents: Detents
    cycle: str

    @classmethod
    def read(cls, survey, payload):
        if payload.get("format") != SCHEME or payload.get("unit") != UNIT:
            raise ValueError("expected copy-controller/1 detent export")
        station = name(payload["station"], "station")
        if station != survey.station:
            raise ValueError("readback station does not match the survey")
        pair = payload["settings"]
        detents = Detents.validate(survey, pair["left"], pair["right"])
        return cls(station, detents, name(payload["cycle"], "cycle"))

    def public(self):
        return {"format": SCHEME, "unit": UNIT, "station": self.station,
                "cycle": self.cycle, "settings": self.detents.public()}


def read_controller_file(survey, file):
    data = json.loads(Path(file).read_text(encoding="utf-8"))
    return Reading.read(survey, data)


def movement(survey, expected, actual):
    detent_delta = Detents(actual.left - expected.left, actual.right - expected.right)
    left, right = detent_delta.offsets(survey)
    cost_shift = detent_delta.spent
    return {"matched": expected == actual, "delta_detents": detent_delta.public(),
            "delta_milli_lux": {"left": left, "right": right},
            "actual_total": actual.spent, "delta_total": cost_shift,
            "allowance_left": survey.budget - actual.spent}


def feed_sheet(survey, detents):
    left, right = detents.offsets(survey)
    return {"survey": survey.key, "station": survey.station, "unit": UNIT,
            "settings": detents.public(), "offset_milli_lux": {"left": left, "right": right},
            "unused_detents": survey.budget - detents.spent,
            "left_minus_right_milli_lux": detents.difference * survey.step}
