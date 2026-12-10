import tempfile
import unittest
from pathlib import Path

from copystand import handoff, stack
from copystand.cards import Observation
from copystand.runs import desk
from support import database, example_card, example_rows


class TestShiftWorkflow(unittest.TestCase):
    def issue_card(self, db, survey, left=0, right=0):
        return desk.issue(db, survey.key, left, right)["card"]

    def test_qualify_and_strategy_expose_draw_basis(self):
        with database() as (db, survey, _):
            report = desk.qualify(db, survey.key, 1, 0)
            self.assertEqual(report["basis"], "draw")
            self.assertEqual((report["detail"], report["seam"]), (5, 5))
            strategy = desk.strategy(db, survey.key)
            self.assertEqual(strategy["decision"], "protect_detail")
            self.assertEqual(strategy["selected_setup"], {"left": 0, "right": 0})
            self.assertEqual(strategy["released"], ["detail"])
            self.assertEqual(strategy["deferred"][0]["kind"], "seam")
            self.assertEqual(strategy["deferred"][0]["status"], "recheck")

    def test_dispatch_issues_selected_card_and_replays_idempotently(self):
        with database() as (db, survey, _):
            first = desk.dispatch(db, survey.key)
            self.assertTrue(first["dispatched"])
            second = desk.dispatch(db, survey.key)
            self.assertEqual(second["handoff"]["card"], first["handoff"]["card"])
            self.assertEqual(second["handoff"]["preview"]["basis"], "draw")
            self.assertEqual(second["handoff"]["preview"]["eligible"], ["detail"])

    def test_blocked_strategy_does_not_issue_a_card(self):
        from copystand.cards import Survey
        # Left 500, right 503 with seam_max 0: no budgeted move reaches the
        # 100-110 band or equalizes the banks, so neither gate can be met.
        draws = tuple(f"d{i}" for i in range(9))
        survey = Survey(key="blocked-1", station=example_card().station, draws=draws,
                        patches={"left": ("p",), "right": ("p",)},
                        target_low=100, target_high=110, seam_max=0,
                        detail_min=9, seam_min=9, step=1, budget=2)
        rows = ([Observation("left", "p", draw, 1, 500) for draw in draws]
                + [Observation("right", "p", draw, 1, 503) for draw in draws])
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "blocked.sqlite"
            with stack.open_stack(path) as db:
                stack.create(db, survey)
                stack.add(db, survey.key, rows)
                stack.close(db, survey.key)
                result = desk.dispatch(db, survey.key)
                self.assertFalse(result["dispatched"])
                self.assertIsNone(result["strategy"]["selected_setup"])
                self.assertEqual(
                    [item["status"] for item in result["strategy"]["deferred"]],
                    ["blocked", "blocked"])
                self.assertEqual(db.execute("SELECT count(*) FROM handoff").fetchone()[0], 0)

    def test_legitimate_claim_flow_persists_through_reopen(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "shift.sqlite"
            survey = example_card()
            with stack.open_stack(path) as db:
                stack.create(db, survey)
                stack.add(db, survey.key, example_rows())
                stack.close(db, survey.key)
                card = desk.dispatch(db, survey.key)["handoff"]["card"]
                desk.readback(db, card, survey.station, 0, 0)
                self.assertEqual(handoff.claim(db, card, "detail", "day-desk")["repeated"], False)
            with stack.open_stack(path) as db:
                receipt = handoff.receipt(db, card)
                self.assertEqual(receipt["jobs"], {"detail": "claimed", "seam": "review"})
                self.assertEqual(receipt["dispositions"]["detail"]["reason"], "claimed")
                self.assertEqual(handoff.claim(db, card, "detail", "day-desk")["repeated"], True)
                slip = handoff.work_slip(db, card, "detail")
                self.assertEqual(slip["worker"], "day-desk")
                self.assertEqual(slip["basis"], "draw")
                self.assertTrue(slip["controller_matches_setup"])

    def test_readback_drift_blocks_plan_qualified_work(self):
        with database() as (db, survey, _):
            # Plan at (0,0) releases detail; readback (2,0) leaves only 4 detail draws.
            card = self.issue_card(db, survey, 0, 0)
            desk.readback(db, card, survey.station, 2, 0)
            with self.assertRaisesRegex(ValueError, "no longer qualifies"):
                handoff.claim(db, card, "detail", "day-desk")
            receipt = handoff.receipt(db, card)
            detail = receipt["dispositions"]["detail"]
            self.assertEqual(detail["status"], "blocked")
            self.assertEqual(detail["reason"], "readback_not_qualified")
            self.assertEqual(detail["plan"], {"count": 5, "required": 5})
            self.assertEqual(detail["readback"], {"count": 4, "required": 5})
            # No valid claim row survives the rejected attempt.
            self.assertEqual(db.execute("SELECT count(*) FROM claim").fetchone()[0], 0)

    def test_readback_qualifying_work_without_plan_release_stays_in_review(self):
        with database() as (db, survey, _):
            card = self.issue_card(db, survey, 0, 0)
            desk.readback(db, card, survey.station, 2, 0)  # seam passes here, plan never released it
            with self.assertRaisesRegex(ValueError, "not cleared"):
                handoff.claim(db, card, "seam", "day-desk")
            seam = handoff.receipt(db, card)["dispositions"]["seam"]
            self.assertEqual(seam["status"], "review")
            self.assertEqual(seam["reason"], "not_released_by_plan")
            self.assertEqual(seam["readback"], {"count": 6, "required": 6})
            with self.assertRaisesRegex(ValueError, "no recorded claim"):
                handoff.work_slip(db, card, "seam")

    def test_cross_station_readback_is_rejected_and_board_filters(self):
        with database() as (db, survey, _):
            card = self.issue_card(db, survey, 0, 0)
            with self.assertRaisesRegex(ValueError, "station does not match"):
                desk.readback(db, card, "other-station", 0, 0)
            self.assertIsNone(handoff.view(db, card)["reading"])
            board = handoff.board(db, survey.station, "awaiting_readback")["jobs"]
            self.assertEqual([(row["kind"], row["reason"]) for row in board],
                             [("detail", "awaiting_controller_readback")])
            self.assertEqual(board[0]["card"], card)

    def test_recheck_work_is_never_listed_as_available(self):
        with database() as (db, survey, _):
            card = self.issue_card(db, survey, 0, 0)
            desk.readback(db, card, survey.station, 2, 0)
            available = handoff.board(db, state="available")["jobs"]
            self.assertEqual(available, [])
            statuses = {row["kind"]: row["status"] for row in handoff.board(db)["jobs"]}
            self.assertEqual(statuses, {"detail": "blocked", "seam": "review"})
            recap = handoff.station_recap(db)["stations"][0]
            self.assertEqual(recap["blocked"], 1)
            self.assertEqual(recap["review"], 1)
            self.assertEqual(recap["available"], 0)

    def test_dual_qualifying_card_can_claim_both_kinds(self):
        from dataclasses import replace
        survey = replace(example_card(), detail_min=4, seam_min=4)
        with database(survey=survey) as (db, loose, _):
            card = desk.issue(db, loose.key, 0, 0)["card"]
            desk.readback(db, card, loose.station, 0, 0)
            handoff.claim(db, card, "detail", "a")
            handoff.claim(db, card, "seam", "b")
            jobs = handoff.receipt(db, card)["jobs"]
            self.assertEqual(jobs, {"detail": "claimed", "seam": "claimed"})


if __name__ == "__main__":
    unittest.main()
