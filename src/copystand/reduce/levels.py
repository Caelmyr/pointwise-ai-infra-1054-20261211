"""Exact weighted concentrations and the original marginal comparison."""

from fractions import Fraction

from ..cards import HEADS


def weighted_levels(survey, rows):
    totals = {(head, draw): [0, 0] for head in HEADS for draw in survey.draws}
    for row in rows:
        total = totals[row.head, row.draw]
        total[0] += row.signal
        total[1] += row.area
    by_head = {head: {} for head in HEADS}
    for (head, draw), (signal, area) in totals.items():
        if area == 0:
            raise ValueError(f"no effective area for {head}, {draw}")
        by_head[head][draw] = Fraction(signal, area)
    return by_head


def normalized_marginals(levels):
    return {head: sorted(levels[head].values()) for head in HEADS}


def exact(value):
    return [value.numerator, value.denominator]


def report_marginals(levels):
    marginals = normalized_marginals(levels)
    return {head: [exact(value) for value in values] for head, values in marginals.items()}


def merge_totals(destination, part):
    for key, (signal, area) in part.items():
        total = destination.setdefault(key, [0, 0])
        total[0] += signal
        total[1] += area
    return destination


def patch_totals(rows):
    totals = {}
    for row in rows:
        key = (row.head, row.patch)
        total = totals.setdefault(key, [0, 0])
        total[0] += row.signal
        total[1] += row.area
    return totals


def patch_profiles(survey, rows):
    totals = patch_totals(rows)
    profiles = {}
    for head, patches in survey.patches.items():
        profiles[head] = []
        for patch in patches:
            signal, area = totals.get((head, patch), (0, 0))
            level = exact(Fraction(signal, area)) if area else None
            profiles[head].append({"patch": patch, "effective_area": area, "level": level})
    return profiles
