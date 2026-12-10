import unittest
from fractions import Fraction

from copystand.lamps import Detents
from copystand.quality import band_table, bank_curve, gap_profile, inspect, limiting_draws
from copystand.quality import rank_comparison, trim_walk
from copystand.quality.guide import band_balance
from copystand.quality.sensitivity import detent_window
from copystand.reduce import weighted_levels
from support import example_card, example_rows


class TestQuality(unittest.TestCase):
    def setUp(self):
        self.survey = example_card()
        self.rows = example_rows()
        self.levels = weighted_levels(self.survey, self.rows)

    def test_matching_closed_interval_endpoints(self):
        values = [Fraction(96_999), Fraction(97_000), Fraction(103_000), Fraction(103_001)]
        result = band_balance(values, 0, self.survey.target_low, self.survey.target_high)
        self.assertEqual(result, {"under": 1, "inside": 2, "over": 1})
        self.assertEqual(detent_window(Fraction(96_000), 97_000, 98_000, 1_000, 4), (1, 2))
        self.assertEqual(detent_window(Fraction(192_001, 2), 97_000, 98_000, 1_000, 4), (1, 1))

    def test_rank_guide_matches_documented_reference(self):
        report = rank_comparison(self.survey, self.rows, Detents(1, 0))
        self.assertEqual(report["basis"], "rank")
        self.assertEqual(report["eligible"], ["detail", "seam"])
        self.assertEqual((report["detail"], report["seam"]), (5, 6))
        self.assertEqual(report["marginals"]["right"][0], [94000, 1])

    def test_reserve_counts_separate_directions(self):
        report = inspect(self.survey, self.rows, Detents(1, 0))
        self.assertEqual(report["bands"]["left"], {"under": 0, "inside": 7, "over": 1})
        self.assertEqual(report["bands"]["right"], {"under": 1, "inside": 5, "over": 2})
        self.assertEqual(report["deviations"]["left"],
                         [{"draw": "r7", "under_by": [0, 1], "over_by": [1000, 1]}])
        self.assertEqual(report["profiles"]["left"]["median"], [99_000, 1])

    def test_event_curve_matches_exhaustive_single_head_counts(self):
        windows = bank_curve(self.survey, self.levels)
        table = band_table(self.survey, self.levels)
        for head in windows:
            with self.subTest(head=head):
                self.assertEqual([item["inside"] for item in windows[head]["curve"]],
                                 [item["inside"] for item in table[head]])
        self.assertEqual(windows["right"]["unreachable"], ["r0", "r7"])

    def test_fractional_boundary_has_exact_reserve(self):
        levels = {"left": {"before": Fraction(193999, 2), "edge": Fraction(97_000)},
                  "right": {"past": Fraction(206005, 2)}}
        result = limiting_draws(self.survey, levels, Detents(0, 0))
        self.assertEqual(result["left"]["tightest"], [-1, 2])
        self.assertEqual(result["left"]["at_boundary"], ["edge"])
        self.assertEqual(result["right"]["tightest"], [-5, 2])
        self.assertEqual(result["right"]["outside"], 1)

    def test_trim_walk_does_not_give_free_additional_detents(self):
        walk = trim_walk(self.survey, self.rows, Detents(4, 0))
        self.assertEqual(walk["basis"], "rank")
        self.assertEqual(len(walk["moves"]), 2)
        for move in walk["moves"]:
            self.assertEqual(move["allowance_left"], 4 - sum(move["detents"].values()))
        gaps = gap_profile(self.survey, self.levels, Detents(1, 0))
        self.assertEqual(len(gaps["overshoots"]), 2)
        self.assertEqual(gaps["largest_gap"], [4000, 1])
