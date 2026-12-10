import unittest
from dataclasses import replace
from fractions import Fraction

from copystand.reduce import area_table, marginal_profiles, mask_summary, measure_without, patch_profiles
from copystand.reduce import report_marginals, total_support, weighted_levels
from copystand.reduce.levels import merge_totals, patch_totals
from copystand.reduce.spread import moments, quantile
from support import example_card, example_rows


class TestReduction(unittest.TestCase):
    def setUp(self):
        self.survey = example_card()
        self.rows = example_rows()

    def test_weighted_patch_reduction_and_masks(self):
        modified = [replace(row, area=0, signal=0) if row.address == ("left", "foot", "r0") else row
                    for row in self.rows]
        original = weighted_levels(self.survey, self.rows)
        levels = weighted_levels(self.survey, modified)
        self.assertEqual(original["left"]["r0"], Fraction(99_000))
        self.assertEqual(levels["left"]["r0"], Fraction(99_750))
        self.assertEqual(levels["right"], original["right"])
        summary = mask_summary(self.survey, modified)
        self.assertEqual(summary["left"]["masked_patches"], 1)
        self.assertEqual(summary["left"]["min_area"], 1)

    def test_all_masked_head_draw_rejected(self):
        rows = [replace(row, area=0, signal=0) if row.head == "left" and row.draw == "r0" else row
                for row in self.rows]
        with self.assertRaisesRegex(ValueError, "no effective area for left, r0"):
            weighted_levels(self.survey, rows)
        self.assertEqual(mask_summary(self.survey, rows)["left"]["dark_draws"], ["r0"])

    def test_totals_are_associative_over_odd_tails(self):
        parts = (self.rows[:3], self.rows[3:12], self.rows[12:31], self.rows[31:])
        stitched = {}
        for part in reversed(parts):
            merge_totals(stitched, patch_totals(part))
        self.assertEqual(stitched, patch_totals(self.rows))
        self.assertEqual(stitched["left", "foot"][1], 24)
        self.assertEqual(sum(item["rows"] for item in area_table(self.rows)), 32)

    def test_exact_fraction_survives_json_shape(self):
        row = next(row for row in self.rows if row.address == ("left", "foot", "r0"))
        adjusted = [replace(other, signal=other.signal + 1) if other == row else other for other in self.rows]
        levels = weighted_levels(self.survey, adjusted)
        self.assertEqual(levels["left"]["r0"], Fraction(396_001, 4))
        self.assertIn([396_001, 4], report_marginals(levels)["left"])
        self.assertNotEqual(patch_profiles(self.survey, adjusted), patch_profiles(self.survey, self.rows))

    def test_centered_moments_at_large_offset(self):
        origin = Fraction(10**18)
        levels = [origin - 1, origin, origin + 1]
        self.assertEqual(moments(levels), (origin, Fraction(2, 3)))
        self.assertEqual(moments([origin, origin]), (origin, 0))
        self.assertEqual(quantile(levels, 1, 4), origin - Fraction(1, 2))
        by_draw = dict(enumerate(levels))
        result = marginal_profiles({"left": by_draw, "right": by_draw})
        self.assertEqual(result["left"]["variance"], [2, 3])

    def test_dropping_one_patch_keeps_per_draw_denominators(self):
        by_patch = {(r["head"], r["excluded"]): r for r in measure_without(self.survey, self.rows)}
        self.assertEqual(by_patch["left", "foot"]["max_change"], [750, 1])
        self.assertEqual(by_patch["left", "head"]["max_change"], [250, 1])
        self.assertEqual(by_patch["right", "head"]["usable_draws"], 8)
        self.assertEqual(total_support(self.rows)["right"]["area"], 32)

    def test_arrival_order_does_not_change_averages(self):
        original = weighted_levels(self.survey, self.rows)
        self.assertEqual(original, weighted_levels(self.survey, self.rows[::-1]))
        self.assertEqual(original["right"]["r0"], 105_000)
