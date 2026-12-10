"""Check whether patch loss leaves enough data for the legacy marginal profiles."""

from fractions import Fraction

from ..cards import HEADS
from .levels import exact, merge_totals, weighted_levels


def measure_without(survey, rows):
    """Calculate per-draw leave-one-patch-out changes using exact subtraction."""
    baseline = weighted_levels(survey, rows)
    parts = {row.address: (row.signal, row.area) for row in rows}
    reports = []
    for head in HEADS:
        totals = {}
        for patch in survey.patches[head]:
            merge_totals(totals, {draw: parts[head, patch, draw] for draw in survey.draws})
        for patch in survey.patches[head]:
            changes = []
            dark = []
            for draw in survey.draws:
                total_signal, total_area = totals[draw]
                signal, area = parts[head, patch, draw]
                remaining = total_area - area
                if remaining == 0:
                    dark.append(draw)
                    continue
                m = Fraction(total_signal - signal, remaining)
                changes.append((abs(m - baseline[head][draw]), draw))
            peak, draw = max(changes, default=(None, None))
            reports.append({"head": head, "excluded": patch, "usable_draws": len(changes),
                            "uncovered_draws": dark, "worst_draw": draw,
                            "max_change": exact(peak) if peak is not None else None})
    return reports


def mask_summary(survey, rows):
    """Expose effective sample area without smuggling dark patches into averages."""
    by_head = {head: {draw: [] for draw in survey.draws} for head in HEADS}
    for row in rows:
        by_head[row.head][row.draw].append(row.area)
    summaries = {}
    for head, draws in by_head.items():
        sums = {draw: sum(areas) for draw, areas in draws.items()}
        positive = sum(sum(area > 0 for area in areas) for areas in draws.values())
        present = sum(len(areas) for areas in draws.values())
        summaries[head] = {
            "finite_draws": sum(area > 0 for area in sums.values()),
            "masked_patches": present - positive,
            "positive_patches": positive,
            "min_area": min(sums.values()), "max_area": max(sums.values()),
            "dark_draws": [draw for draw, area in sums.items() if not area],
        }
    return summaries


def total_support(rows):
    """Pool partial exposures before reporting the diagnostic whole-bank level."""
    totals = {}
    for row in rows:
        signal, area = totals.get(row.head, (0, 0))
        totals[row.head] = (signal + row.signal, area + row.area)
    return {
        head: {"area": area, "pooled_level": exact(Fraction(signal, area)) if area else None}
        for head, (signal, area) in sorted(totals.items())
    }
