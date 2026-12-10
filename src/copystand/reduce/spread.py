"""Exact marginal spread summaries for spotting unstable lamp banks."""

from fractions import Fraction
from .levels import exact, normalized_marginals


def quantile(sorted_values, numerator, denominator):
    if not sorted_values:
        raise ValueError("no levels for quantile")
    position = Fraction((len(sorted_values) - 1) * numerator, denominator)
    lower = position.numerator // position.denominator
    higher = min(lower + 1, len(sorted_values) - 1)
    proportion = position - lower
    return (1 - proportion) * sorted_values[lower] + proportion * sorted_values[higher]


def moments(values):
    """Return population mean and variance without converting large offsets to floats."""
    if not values:
        raise ValueError("no levels for moments")
    origin = values[0]
    deltas = [value - origin for value in values]
    average = sum(deltas, Fraction(0)) / len(deltas)
    variance = sum((delta - average) ** 2 for delta in deltas) / len(deltas)
    return origin + average, variance


def marginal_profiles(levels):
    result = {}
    for head, values in normalized_marginals(levels).items():
        mean, variance = moments(values)
        result[head] = {
            "low": exact(values[0]), "high": exact(values[-1]),
            "q25": exact(quantile(values, 1, 4)),
            "median": exact(quantile(values, 1, 2)),
            "q75": exact(quantile(values, 3, 4)),
            "mean": exact(mean), "variance": exact(variance), "count": len(values),
        }
    return result


def area_table(rows):
    counts = {}
    for row in rows:
        key = (row.head, row.patch)
        area, masked, seen = counts.get(key, (0, 0, 0))
        counts[key] = (area + row.area, masked + (row.area == 0), seen + 1)
    return [{"head": head, "patch": patch, "area": area, "masked": masked, "rows": seen}
            for (head, patch), (area, masked, seen) in sorted(counts.items())]
