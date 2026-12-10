"""Read planned exposure surveys and their weighted patch observations."""

import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path

HEADS = ("left", "right")
KEY = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}\Z")


def name(value, label):
    if not isinstance(value, str) or not KEY.fullmatch(value):
        raise ValueError(f"invalid {label}: {value!r}")
    return value


def integer(value, label, lower, upper):
    if type(value) is not int or not lower <= value <= upper:
        raise ValueError(f"{label} must be an integer in [{lower}, {upper}]")
    return value


@dataclass(frozen=True)
class Survey:
    key: str
    station: str
    draws: tuple
    patches: dict
    target_low: int
    target_high: int
    seam_max: int
    detail_min: int
    seam_min: int
    step: int
    budget: int

    @classmethod
    def read(cls, data):
        if not isinstance(data["draws"], (list, tuple)):
            raise ValueError("draws must be a sequence of IDs")
        draws = tuple(name(draw, "draw") for draw in data["draws"])
        if len(set(draws)) != len(draws) or not 2 <= len(draws) <= 4096:
            raise ValueError("need 2 to 4096 distinct draws")
        if set(data["patches"]) != set(HEADS):
            raise ValueError("patch plan requires left and right heads")
        if any(not isinstance(parts, (list, tuple)) for parts in data["patches"].values()):
            raise ValueError("patch IDs must be sequences")
        patches = {head: tuple(name(part, "patch") for part in data["patches"][head])
                   for head in HEADS}
        for parts in patches.values():
            if not 1 <= len(parts) <= 32 or len(set(parts)) != len(parts):
                raise ValueError("need 1 to 32 distinct patches per head")
        low = integer(data["target_low"], "target_low", 0, 2_000_000)
        high = integer(data["target_high"], "target_high", low, 2_000_000)
        return cls(name(data["key"], "survey"), name(data["station"], "station"),
                   draws, patches, low, high,
                   integer(data["seam_max"], "seam_max", 0, 2_000_000),
                   integer(data["detail_min"], "detail_min", 1, len(draws)),
                   integer(data["seam_min"], "seam_min", 1, len(draws)),
                   integer(data["step"], "step", 1, 100_000),
                   integer(data["budget"], "budget", 0, 32))

    def addresses(self):
        return {(head, patch, draw) for head in HEADS for patch in self.patches[head]
                for draw in self.draws}

    def public(self):
        return asdict(self)


@dataclass(frozen=True)
class Observation:
    head: str
    patch: str
    draw: str
    signal: int
    area: int

    @classmethod
    def read(cls, data):
        area = integer(data["area"], "area", 0, 1_000_000)
        signal = integer(data["signal"], "signal", 0, area * 2_000_000)
        return cls(name(data["head"], "head"), name(data["patch"], "patch"),
                   name(data["draw"], "draw"), signal, area)

    @property
    def address(self):
        return self.head, self.patch, self.draw


def read_card(path):
    return Survey.read(decode(Path(path).read_text(encoding="utf-8-sig")))


def read_shard(path):
    with Path(path).open(encoding="utf-8-sig") as stream:
        for number, line in enumerate(stream, 1):
            if line.strip():
                try:
                    yield Observation.read(decode(line))
                except (TypeError, ValueError, KeyError) as exc:
                    raise ValueError(f"line {number}: {exc}") from exc


def read_inline(records):
    if not isinstance(records, list):
        raise ValueError("observations must be an array")
    if len(records) > 8192:
        raise ValueError("use multiple requests for more than 8192 observations")
    for index, record in enumerate(records):
        try:
            yield Observation.read(record)
        except (TypeError, ValueError, KeyError) as exc:
            raise ValueError(f"observation {index}: {exc}") from exc


def decode(data):
    def unique_object(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError(f"duplicate JSON field {key}")
            result[key] = value
        return result

    def invalid_constant(value):
        raise ValueError(f"invalid JSON constant {value}")

    return json.loads(data, object_pairs_hook=unique_object, parse_constant=invalid_constant)
