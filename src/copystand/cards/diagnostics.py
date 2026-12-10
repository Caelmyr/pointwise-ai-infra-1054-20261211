"""Pre-import inspection of a copied survey shard."""

from collections import Counter
from dataclasses import asdict
from hashlib import sha256
import json

from .io import HEADS


def fingerprint(survey):
    body = json.dumps(survey.public(), sort_keys=True, separators=(",", ":"))
    return sha256(body.encode("utf-8")).hexdigest()


def shard_digest(rows):
    parts = [json.dumps(asdict(row), sort_keys=True, separators=(",", ":")) for row in rows]
    return sha256("\n".join(sorted(parts)).encode("ascii")).hexdigest()


def inspect(survey, rows):
    expected = survey.addresses()
    counts = Counter(row.address for row in rows)
    accepted = expected.intersection(counts)
    area = Counter()
    empty = Counter()
    for row in rows:
        if row.address in accepted:
            area[row.head] += row.area
            empty[row.head] += row.area == 0
    return {
        "survey": survey.key,
        "plan_fingerprint": fingerprint(survey),
        "payload_digest": shard_digest(rows),
        "records": len(rows),
        "recognized": len(accepted),
        "repeat_addresses": len([address for address, count in counts.items() if count > 1]),
        "unexpected": [list(address) for address in sorted(counts.keys() - expected)],
        "per_head": {head: {"area": area[head], "masked": empty[head],
                            "covered": sum(address[0] == head for address in accepted)}
                     for head in HEADS},
    }


def describe(survey):
    expected_rows = len(survey.draws) * sum(len(parts) for parts in survey.patches.values())
    return {
        "survey": survey.key,
        "station": survey.station,
        "fingerprint": fingerprint(survey),
        "draw_count": len(survey.draws),
        "expected_rows": expected_rows,
        "patches": survey.patches,
        "milli_lux_per_detent": survey.step,
        "shared_detents": survey.budget,
        "detail": {"band": [survey.target_low, survey.target_high], "minimum": survey.detail_min},
        "seam": {"maximum_gap": survey.seam_max, "minimum": survey.seam_min},
    }
