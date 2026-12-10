"""Rank comparison originally used for quick checks at the copy bench."""

from ..reduce import normalized_marginals, report_marginals, weighted_levels

KINDS = ("detail", "seam")


def rank_comparison(survey, rows, detents):
    levels = weighted_levels(survey, rows)
    left_shift, right_shift = detents.offsets(survey)
    marginals = normalized_marginals(levels)
    count_detail = count_seam = 0
    for left, right in zip(marginals["left"], marginals["right"]):
        left += left_shift
        right += right_shift
        count_detail += survey.target_low <= left <= survey.target_high and (
            survey.target_low <= right <= survey.target_high)
        count_seam += abs(left - right) <= survey.seam_max
    return {
        "detents": detents.public(), "basis": "rank",
        "marginals": report_marginals(levels),
        "detail": count_detail, "seam": count_seam,
        "eligible": [kind for kind, count, floor in (
            ("detail", count_detail, survey.detail_min),
            ("seam", count_seam, survey.seam_min)) if count >= floor],
    }


def band_balance(values, offset, low, high):
    under = over = inside = 0
    for base in values:
        value = base + offset
        if value < low:
            under += 1
        elif value > high:
            over += 1
        else:
            inside += 1
    return {"under": under, "inside": inside, "over": over}


def per_head_guide(survey, levels, detents):
    shifts = dict(zip(("left", "right"), detents.offsets(survey)))
    return {head: band_balance(values.values(), shifts[head], survey.target_low, survey.target_high)
            for head, values in levels.items()}
