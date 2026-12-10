import tempfile
import unittest
from pathlib import Path

from copystand import handoff, stack
from copystand.lamps import Detents
from copystand.runs import desk
from support import database, example_card, example_rows


class TestHandoff(unittest.TestCase):
    def test_issue_replay_and_first_setup_immutability(self):
        with database() as (db, survey, _):
            original = desk.issue(db, survey.key, 1, 0)
            self.assertEqual(original, desk.issue(db, survey.key, 1, 0))
            with self.assertRaisesRegex(ValueError, "different issued card"):
                desk.issue(db, survey.key, 0, 1)
            self.assertEqual(handoff.view(db, original["card"])["preview"], original["preview"])

    def test_missing_station_readback_blocks_claim(self):
        with database() as (db, survey, _):
            card = desk.issue(db, survey.key, 1, 0)["card"]
            with self.assertRaisesRegex(ValueError, "readback is required"):
                handoff.claim(db, card, "detail", "desk-one")
            with self.assertRaisesRegex(ValueError, "station does not match"):
                handoff.confirm(db, card, "wrong", Detents(1, 0))
            state = handoff.view(db, card)
            self.assertIsNone(state["reading"])
            self.assertEqual(state["claims"], {})

    def test_qualified_claim_persists_on_reopen(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "archive.sqlite"
            survey = example_card()
            with stack.open_stack(path) as db:
                stack.create(db, survey)
                stack.add(db, survey.key, example_rows())
                stack.close(db, survey.key)
                card = desk.issue(db, survey.key, 1, 0)["card"]
                desk.readback(db, card, survey.station, 1, 0)
                self.assertFalse(handoff.claim(db, card, "detail", "desk-one")["repeated"])
            with stack.open_stack(path) as db:
                self.assertTrue(handoff.claim(db, card, "detail", "desk-one")["repeated"])
                with self.assertRaisesRegex(ValueError, "already been claimed"):
                    handoff.claim(db, card, "detail", "desk-two")
                slip = handoff.work_slip(db, card, "detail")
                self.assertEqual(slip["worker"], "desk-one")
                self.assertTrue(slip["controller_matches_setup"])

    def test_receipt_shows_drift_and_accepts_equivalent_readback_replay(self):
        with database() as (db, survey, _):
            card = desk.issue(db, survey.key, 1, 0)["card"]
            reading = desk.readback(db, card, survey.station, 0, 1)
            self.assertEqual(reading, desk.readback(db, card, survey.station, 0, 1))
            with self.assertRaisesRegex(ValueError, "different readback"):
                desk.readback(db, card, survey.station, 2, 1)
            receipt = handoff.receipt(db, card)
            self.assertFalse(receipt["controller"]["matched"])
            self.assertEqual(receipt["controller"]["delta_detents"], {"left": -1, "right": 1})
            self.assertIn("Controller readback differs", handoff.export(db, card)["text"])

    def test_held_work_remains_visible_on_board(self):
        with database() as (db, survey, _):
            card = desk.issue(db, survey.key, 0, 0)["card"]
            self.assertEqual(handoff.receipt(db, card)["jobs"],
                             {"detail": "awaiting_readback", "seam": "review"})
            jobs = handoff.board(db, survey.station, "review")["jobs"]
            self.assertEqual([(job["card"], job["kind"]) for job in jobs], [(card, "seam")])
            self.assertEqual(handoff.station_recap(db)["stations"][0]["review"], 1)
            with self.assertRaisesRegex(ValueError, "no recorded claim"):
                handoff.work_slip(db, card, "seam")

    def test_timeline_reflects_only_recorded_work(self):
        with database() as (db, survey, _):
            card = desk.issue(db, survey.key, 0, 0)["card"]
            self.assertEqual(handoff.timeline(db, card)["awaiting_readback"], ["detail"])
            desk.readback(db, card, survey.station, 0, 0)
            with self.assertRaisesRegex(ValueError, "not cleared"):
                handoff.claim(db, card, "seam", "scanner")
            handoff.claim(db, card, "detail", "scanner")
            trace = handoff.timeline(db, card)
            self.assertEqual(trace["awaiting_readback"], [])
            self.assertEqual([item["event"] for item in trace["events"]],
                             ["issued", "controller_readback", "claimed_work"])
