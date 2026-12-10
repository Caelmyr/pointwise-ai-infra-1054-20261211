"""Draw-paired qualification: compare the two lamp banks of the same re-acquisition.

The legacy rank diagnostics in :mod:`copystand.quality.guide` sort each bank's
readings independently, which can stitch together observations taken in
different draws.  Qualification for a shift must instead pair the left and
right level of *the same* draw ID.  Every threshold comparison below uses exact
:class:`fractions.Fraction` arithmetic and closed bounds.
"""

from fractions import Fraction

from ..cards import HEADS
from ..lamps import commands
from ..reduce import exact

KINDS = ("detail", "seam")
DARK_REASON = "zero_effective_area"
MISSING_REASON = "missing_head"


def draw_totals(survey, rows):
    """Sum integer signal and area per (head, draw) without any float arithmetic."""
    totals = {(head, draw): [0, 0] for head in HEADS for draw in survey.draws}
    seen = set()
    for row in rows:
        key = (row.head, row.draw)
        bucket = totals[key]
        bucket[0] += row.signal
        bucket[1] += row.area
        seen.add(key)
    return totals, seen


def paired_levels(survey, rows):
    """Return exact per-draw levels plus the draws that cannot produce a reading."""
    totals, seen = draw_totals(survey, rows)
    levels = {head: {} for head in HEADS}
    invalid = {}
    for draw in survey.draws:
        reasons = []
        for head in HEADS:
            if (head, draw) not in seen:
                reasons.append({"head": head, "reason": MISSING_REASON})
                continue
            signal, area = totals[head, draw]
            if area == 0:
                reasons.append({"head": head, "reason": DARK_REASON})
                continue
            levels[head][draw] = Fraction(signal, area)
        if reasons:
            invalid[draw] = reasons
    return levels, invalid


def _draw_entry(draw, survey, left, right):
    detail_ok = (survey.target_low <= left <= survey.target_high
                 and survey.target_low <= right <= survey.target_high)
    difference = abs(left - right)
    seam_ok = difference <= survey.seam_max
    return {
        "draw": draw,
        "left": exact(left), "right": exact(right),
        "left_in_band": survey.target_low <= left <= survey.target_high,
        "right_in_band": survey.target_low <= right <= survey.target_high,
        "abs_difference": exact(difference),
        "detail_ok": detail_ok, "seam_ok": seam_ok,
    }


def paired_evaluation(survey, rows, detents):
    """Qualify one concrete detent pair against the two task gates."""
    levels, invalid = paired_levels(survey, rows)
    left_shift, right_shift = detents.offsets(survey)
    draws = []
    detail_count = seam_count = 0
    for draw in survey.draws:
        if draw in invalid:
            continue
        entry = _draw_entry(draw, survey,
                            levels["left"][draw] + left_shift,
                            levels["right"][draw] + right_shift)
        detail_count += entry["detail_ok"]
        seam_count += entry["seam_ok"]
        draws.append(entry)
    detail_eligible = detail_count >= survey.detail_min
    seam_eligible = seam_count >= survey.seam_min
    eligible = [kind for kind, passed in (
        ("detail", detail_eligible), ("seam", seam_eligible)) if passed]
    return {
        "survey": survey.key,
        "basis": "draw",
        "detents": detents.public(),
        "target_band": [survey.target_low, survey.target_high],
        "seam_max": survey.seam_max,
        "detail_min": survey.detail_min,
        "seam_min": survey.seam_min,
        "draws": draws,
        "invalid_draws": [{"draw": draw, "heads": invalid[draw]} for draw in survey.draws
                          if draw in invalid],
        "detail": detail_count,
        "seam": seam_count,
        "detail_passed": detail_eligible,
        "seam_passed": seam_eligible,
        "eligible": eligible,
    }


def configuration_table(survey, rows):
    """Evaluate every attainable detent pair once, in a deterministic order."""
    table = []
    for detents in commands(survey):
        report = paired_evaluation(survey, rows, detents)
        table.append({
            "detents": detents.public(),
            "spent": detents.spent,
            "detail": report["detail"], "seam": report["seam"],
            "detail_passed": report["detail_passed"],
            "seam_passed": report["seam_passed"],
        })
    return table


def _choose(rows, passed_key):
    """Lowest detent spend first, then lowest left/right, so the choice is stable."""
    candidates = [row for row in rows if row[passed_key]]
    candidates.sort(key=lambda row: (row["spent"], row["detents"]["left"],
                                     row["detents"]["right"]))
    return candidates[0] if candidates else None


def shift_strategy(survey, rows):
    """Apply the station policy: one downloaded setup must cover the whole shift.

    A setup passing both gates releases both task kinds.  Otherwise the detail
    (fine-line) commitment is protected first: a detail-passing setup is
    downloaded and seam work is moved to recheck/backlog with its best
    alternative recorded.  If no executable setup reaches a gate, that kind is
    blocked and the reason stays queryable.
    """
    table = configuration_table(survey, rows)
    both = _choose(table, "detail_passed")
    both = both if both is not None and both["seam_passed"] else None
    detail = _choose(table, "detail_passed")
    seam = _choose(table, "seam_passed")
    if both is not None:
        selected, released, deferred = both, list(KINDS), []
        decision = "release_both"
    elif detail is not None:
        selected, released = detail, ["detail"]
        deferred = [{
            "kind": "seam",
            "status": "recheck",
            "reason": f"no setup within budget {survey.budget} passes both gates; "
                      f"seam needs {survey.seam_min} paired draws",
            "recommended_setup": seam["detents"] if seam else None,
        }]
        decision = "protect_detail"
    elif seam is not None:
        selected, released = seam, ["seam"]
        deferred = [{
            "kind": "detail",
            "status": "recheck",
            "reason": f"detail needs {survey.detail_min} paired draws inside "
                      f"[{survey.target_low}, {survey.target_high}]",
            "recommended_setup": None,
        }]
        decision = "protect_seam"
    else:
        selected, released, deferred = None, [], [
            {"kind": kind, "status": "blocked",
             "reason": "no executable setup reaches the qualification gate",
             "recommended_setup": None} for kind in KINDS]
        decision = "blocked"
    return {
        "survey": survey.key,
        "station": survey.station,
        "basis": "draw",
        "policy": "detail_first_single_setup",
        "decision": decision,
        "configurations": table,
        "selected_setup": selected["detents"] if selected else None,
        "released": released,
        "deferred": deferred,
        "dispatchable": selected is not None,
    }
