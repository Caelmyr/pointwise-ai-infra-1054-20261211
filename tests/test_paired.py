import unittest
from dataclasses import replace

from copystand.cards import Observation
from copystand.lamps import Detents
from copystand.quality import (configuration_table, paired_evaluation,
                               paired_levels, shift_strategy)
from copystand.quality.guide import rank_comparison
from support import example_card, example_rows


def obs(head, patch, draw, area, signal):
    return Observation(head=head, patch=patch, draw=draw, area=area, signal=signal)


class TestPairedQualification(unittest.TestCase):
    def setUp(self):
        self.survey = example_card()
        self.rows = example_rows()

    def test_draw_paired_counts_differ_from_ranked_marginals(self):
        report = paired_evaluation(self.survey, self.rows, Detents(1, 0))
        self.assertEqual(report["basis"], "draw")
        # The legacy rank guide stitches draws together and over-counts seam to 6.
        self.assertEqual(rank_comparison(self.survey, self.rows, Detents(1, 0))["seam"], 6)
        # Same-draw pairing gives 5, below seam_min=6; detail still reaches 5.
        self.assertEqual((report["detail"], report["seam"]), (5, 5))
        self.assertEqual(report["eligible"], ["detail"])
        self.assertTrue(report["detail_passed"])
        self.assertFalse(report["seam_passed"])

    def test_every_draw_is_traceable_by_id_with_exact_fractions(self):
        report = paired_evaluation(self.survey, self.rows, Detents(1, 0))
        by_draw = {entry["draw"]: entry for entry in report["draws"]}
        self.assertEqual(list(by_draw), list(self.survey.draws))
        r2 = by_draw["r2"]
        self.assertEqual(r2["left"], [98_000, 1])
        self.assertEqual(r2["right"], [99_000, 1])
        self.assertEqual(r2["abs_difference"], [1_000, 1])
        self.assertTrue(r2["detail_ok"] and r2["seam_ok"])
        # A non-integer average stays an exact fraction, never a float.
        fractional = replace(self.survey, target_low=97_000, target_high=98_000)
        probe = paired_evaluation(fractional, self.rows, Detents(0, 0))
        self.assertTrue(all(isinstance(v, int) for entry in probe["draws"]
                            for side in ("left", "right", "abs_difference")
                            for v in entry[side]))

    def test_thresholds_are_closed_and_seam_limit_is_inclusive(self):
        # Exactly on both band edges counts; one milli-lux outside does not.
        survey = replace(self.survey, target_low=100, target_high=200,
                         seam_max=10, detail_min=1, seam_min=1, step=1, budget=2,
                         draws=("a", "b"),
                         patches={"left": ("p",), "right": ("p",)})
        rows = [
            obs("left", "p", "a", 1, 100), obs("right", "p", "a", 1, 200),
            obs("left", "p", "b", 1, 99), obs("right", "p", "b", 1, 201),
        ]
        report = paired_evaluation(survey, rows, Detents(0, 0))
        a, b = report["draws"]
        self.assertTrue(a["detail_ok"])              # 100 and 200 are inside the closed band
        self.assertFalse(a["seam_ok"])               # difference 100 > seam_max 10
        self.assertFalse(b["detail_ok"])             # 99 and 201 are just outside the band
        self.assertFalse(b["seam_ok"])               # difference 102 still exceeds 10
        # Exact seam boundary: difference == seam_max must pass.
        edge = replace(survey, seam_max=100)
        self.assertTrue(paired_evaluation(edge, rows, Detents(0, 0))["draws"][0]["seam_ok"])
        near = replace(survey, seam_max=99)
        self.assertFalse(paired_evaluation(near, rows, Detents(0, 0))["draws"][0]["seam_ok"])

    def test_count_one_below_minimum_is_not_qualified(self):
        survey = replace(self.survey, detail_min=6, seam_min=6)
        report = paired_evaluation(survey, self.rows, Detents(1, 0))
        self.assertEqual(report["detail"], 5)
        self.assertFalse(report["detail_passed"])
        self.assertFalse(report["seam_passed"])
        self.assertEqual(report["eligible"], [])

    def test_masked_draw_is_reported_not_silently_counted(self):
        rows = [replace(row, area=0, signal=0) if row.head == "left" and row.draw == "r0"
                else row for row in self.rows]
        report = paired_evaluation(self.survey, rows, Detents(1, 0))
        self.assertEqual([item["draw"] for item in report["invalid_draws"]], ["r0"])
        reason = report["invalid_draws"][0]["heads"][0]
        self.assertEqual(reason, {"head": "left", "reason": "zero_effective_area"})
        self.assertEqual(len(report["draws"]), 7)
        # The dark draw is excluded rather than counted; the remaining five
        # in-band draws still meet the shift floor, but the lost draw is visible.
        self.assertEqual(report["detail"], 5)
        self.assertTrue(report["detail_passed"])

    def test_fully_dark_head_draw_invalidates_the_whole_draw(self):
        rows = [replace(row, area=0, signal=0) if row.head == "right" and row.draw == "r3"
                else row for row in self.rows]
        levels, invalid = paired_levels(self.survey, rows)
        self.assertNotIn("r3", levels["right"])
        self.assertIn("r3", invalid)
        report = paired_evaluation(self.survey, rows, Detents(1, 0))
        self.assertEqual(report["invalid_draws"][0]["draw"], "r3")
        self.assertNotIn("r3", [entry["draw"] for entry in report["draws"]])

    def test_missing_head_marked_when_rows_are_absent(self):
        rows = [row for row in self.rows if not (row.head == "left" and row.draw == "r5")]
        report = paired_evaluation(self.survey, rows, Detents(0, 0))
        invalid = {item["draw"]: item["heads"] for item in report["invalid_draws"]}
        self.assertEqual(invalid["r5"], [{"head": "left", "reason": "missing_head"}])

    def test_fractional_levels_keep_exact_near_miss_semantics(self):
        # Non-integer averages (half milli-lux) exercise exact Fraction math:
        # closed band edge, inclusive seam_max, and a half-unit detent interaction.
        survey = replace(self.survey, draws=("a",),
                         patches={"left": ("p",), "right": ("p",)},
                         target_low=100, target_high=200, seam_max=10,
                         detail_min=1, seam_min=1, step=1, budget=1)

        def row(head, signal, area):
            return obs(head, "p", "a", area, signal)

        # 100 and 110 over area 2: on the low band edge, gap exactly seam_max.
        edge = paired_evaluation(survey, [row("left", 200, 2), row("right", 220, 2)],
                                 Detents(0, 0))["draws"][0]
        self.assertTrue(edge["detail_ok"] and edge["seam_ok"])
        self.assertEqual(edge["left"], [100, 1])
        self.assertEqual(edge["abs_difference"], [10, 1])
        # Right rises by half a milli-lux: gap 10.5 fails but the band still holds.
        near = paired_evaluation(survey, [row("left", 200, 2), row("right", 221, 2)],
                                 Detents(0, 0))["draws"][0]
        self.assertTrue(near["detail_ok"])
        self.assertFalse(near["seam_ok"])
        self.assertEqual(near["abs_difference"], [21, 2])
        # Left half a unit below the band edge: detail fails, gap 10 keeps seam.
        below = paired_evaluation(survey, [row("left", 199, 2), row("right", 219, 2)],
                                  Detents(0, 0))["draws"][0]
        self.assertFalse(below["detail_ok"])
        self.assertTrue(below["seam_ok"])
        # One integer detent moves the exact fraction by exactly one milli-lux.
        lifted = paired_evaluation(survey, [row("left", 199, 2), row("right", 219, 2)],
                                   Detents(1, 0))["draws"][0]
        self.assertEqual(lifted["left"], [201, 2])
        self.assertTrue(lifted["detail_ok"] and lifted["seam_ok"])

    def test_identity_crossed_shard_with_identical_marginals_changes_paired_result(self):
        # Swap the right bank's draw IDs while preserving the multiset of right
        # levels: ranked marginals stay identical, but same-draw pairing changes.
        perm = {"r0": "r3", "r1": "r2", "r2": "r1", "r3": "r0",
                "r4": "r5", "r5": "r4", "r6": "r7", "r7": "r6"}
        crossed = []
        for row in self.rows:
            if row.head == "right":
                crossed.append(replace(row, draw=perm[row.draw]))
            else:
                crossed.append(row)
        rank_before = rank_comparison(self.survey, self.rows, Detents(1, 0))["marginals"]
        rank_after = rank_comparison(self.survey, crossed, Detents(1, 0))["marginals"]
        self.assertEqual(rank_before, rank_after)
        before = paired_evaluation(self.survey, self.rows, Detents(1, 0))
        after = paired_evaluation(self.survey, crossed, Detents(1, 0))
        self.assertNotEqual(
            [(e["draw"], e["detail_ok"], e["seam_ok"]) for e in before["draws"]],
            [(e["draw"], e["detail_ok"], e["seam_ok"]) for e in after["draws"]])
        self.assertNotEqual((before["detail"], before["seam"]),
                            (after["detail"], after["seam"]))


class TestShiftStrategy(unittest.TestCase):
    def setUp(self):
        self.survey = example_card()
        self.rows = example_rows()

    def test_sample_requires_choosing_one_commitment(self):
        plan = shift_strategy(self.survey, self.rows)
        self.assertEqual(plan["decision"], "protect_detail")
        self.assertEqual(plan["selected_setup"], {"left": 0, "right": 0})
        self.assertEqual(plan["released"], ["detail"])
        deferred = plan["deferred"][0]
        self.assertEqual(deferred["kind"], "seam")
        self.assertEqual(deferred["status"], "recheck")
        self.assertEqual(deferred["recommended_setup"], {"left": 2, "right": 0})
        # The full, exhaustive table is retained for inspection.
        self.assertEqual(len(plan["configurations"]), 15)
        seam_options = [c["detents"] for c in plan["configurations"] if c["seam_passed"]]
        self.assertIn({"left": 2, "right": 0}, seam_options)
        self.assertNotIn({"left": 3, "right": 1},
                         [c["detents"] for c in plan["configurations"] if c["detail_passed"]
                          and c["seam_passed"]])

    def test_strategy_is_deterministic_and_order_independent(self):
        first = shift_strategy(self.survey, self.rows)
        second = shift_strategy(self.survey, self.rows[::-1])
        self.assertEqual(first, second)

    def test_blocked_when_no_setup_can_qualify(self):
        # Tighten both gates so none of the 15 setups can reach them.
        survey = replace(self.survey, detail_min=9, seam_min=9)
        plan = shift_strategy(survey, self.rows)
        self.assertEqual(plan["decision"], "blocked")
        self.assertIsNone(plan["selected_setup"])
        self.assertFalse(plan["dispatchable"])
        self.assertEqual([item["status"] for item in plan["deferred"]],
                         ["blocked", "blocked"])

    def test_dual_gate_setup_releases_both_kinds(self):
        # Loosen the gates so the neutral setup passes both at once.
        survey = replace(self.survey, detail_min=4, seam_min=4)
        plan = shift_strategy(survey, self.rows)
        self.assertEqual(plan["decision"], "release_both")
        self.assertEqual(plan["released"], ["detail", "seam"])
        self.assertEqual(plan["deferred"], [])

    def test_configuration_table_exhausts_attainable_pairs(self):
        table = configuration_table(self.survey, self.rows)
        self.assertEqual(len(table), 15)
        self.assertEqual({(c["detents"]["left"], c["detents"]["right"]) for c in table},
                         {(l, r) for l in range(5) for r in range(5 - l)})


if __name__ == "__main__":
    unittest.main()
