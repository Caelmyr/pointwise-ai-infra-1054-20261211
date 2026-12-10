"""Show where moving one bank crosses a legacy single-bank band boundary."""

from collections import Counter
from fractions import Fraction
from math import ceil, floor

from ..reduce import exact
from .guide import band_balance


def detent_window(level, low, high, step, budget):
    start = max(0, ceil(Fraction(low - level, step)))
    stop = min(budget, floor(Fraction(high - level, step)))
    if start > stop:
        return None
    return start, stop


def bank_curve(survey, levels):
    result = {}
    for head, values in levels.items():
        entrances = Counter()
        exits = Counter()
        unreachable = []
        for draw, level in values.items():
            window = detent_window(level, survey.target_low, survey.target_high,
                                   survey.step, survey.budget)
            if window is None:
                unreachable.append(draw)
                continue
            start, stop = window
            entrances[start] += 1
            exits[stop + 1] += 1
        active = 0
        curve = []
        for detents in range(survey.budget + 1):
            active += entrances[detents] - exits[detents]
            curve.append({"detents": detents, "inside": active,
                          "entering": entrances[detents], "leaving": exits[detents]})
        result[head] = {"curve": curve, "unreachable": sorted(unreachable)}
    return result


def interval_reserve(level, low, high):
    """Signed distance to the closest valid boundary, in milli-lux."""
    return min(level - low, high - level)


def limiting_draws(survey, levels, detents):
    shifts = dict(zip(("left", "right"), detents.offsets(survey)))
    reports = {}
    for head, values in levels.items():
        scores = [(interval_reserve(value + shifts[head], survey.target_low, survey.target_high), draw)
                  for draw, value in values.items()]
        tightest = min(reserve for reserve, _ in scores)
        at_boundary = sorted(draw for reserve, draw in scores if reserve == 0)
        limits = sorted(draw for reserve, draw in scores if reserve == tightest)
        reserves = [reserve for reserve, _ in scores]
        outside = sum(reserve < 0 for reserve in reserves)
        headroom = max(reserves)
        reports[head] = {"tightest": exact(tightest), "limiting_draws": limits,
                         "at_boundary": at_boundary, "outside": outside, "max_headroom": exact(headroom)}
    return reports


def band_table(survey, levels):
    return {head: [band_balance(draws.values(), detents * survey.step,
                                survey.target_low, survey.target_high)
                   for detents in range(survey.budget + 1)]
            for head, draws in levels.items()}
