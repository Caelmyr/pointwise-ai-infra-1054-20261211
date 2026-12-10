"""Marginal desk diagnostics for prescreening lamp candidates."""

from fractions import Fraction

from ..lamps import adjacent
from ..reduce import exact, weighted_levels
from ..reduce import marginal_profiles
from .guide import per_head_guide, rank_comparison


def drift_table(survey, levels, detents):
    shifts = dict(zip(("left", "right"), detents.offsets(survey)))
    by_head = {}
    for head, vector in levels.items():
        dwells = []
        for draw, level in sorted(vector.items()):
            shifted = level + shifts[head]
            below = max(Fraction(0), survey.target_low - shifted)
            above = max(Fraction(0), shifted - survey.target_high)
            if below or above:
                dwells.append({"draw": draw, "under_by": exact(below), "over_by": exact(above)})
        by_head[head] = dwells
    return by_head


def inspect(survey, rows, detents):
    levels = weighted_levels(survey, rows)
    return {
        "survey": survey.key, "detents": detents.public(),
        "bands": per_head_guide(survey, levels, detents),
        "profiles": marginal_profiles(levels),
        "deviations": drift_table(survey, levels, detents),
    }


def trim_walk(survey, rows, detents):
    center = rank_comparison(survey, rows, detents)
    moves = []
    for neighbor in adjacent(survey, detents):
        report = rank_comparison(survey, rows, neighbor)
        moves.append({"detents": neighbor.public(), "eligible": report["eligible"],
                      "detail_change": report["detail"] - center["detail"],
                      "seam_change": report["seam"] - center["seam"],
                      "allowance_left": survey.budget - neighbor.spent})
    return {"survey": survey.key, "basis": "rank", "current": detents.public(), "moves": moves}


def gap_profile(survey, levels, detents):
    """Report the size and direction of discrepancies in the ranked bench guide."""
    left_shift, right_shift = detents.offsets(survey)
    left = sorted(levels["left"].values())
    right = sorted(levels["right"].values())
    deviations = [a + left_shift - b - right_shift for a, b in zip(left, right)]
    return {"basis": "rank", "left_higher": sum(value > 0 for value in deviations),
            "right_higher": sum(value < 0 for value in deviations),
            "largest_gap": exact(max(map(abs, deviations))),
            "overshoots": [exact(value) for value in deviations if abs(value) > survey.seam_max]}
