import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from copystand import stack
from support import database, example_card, example_rows


class TestStack(unittest.TestCase):
    def test_close_rejects_missing_observations_and_reports_coverage(self):
        with database(complete=False) as (db, survey, _):
            stack.add(db, survey.key, [row for row in example_rows() if row.patch == "head"])
            result = stack.coverage(db, survey.key)
            self.assertEqual(result["heads"]["left"]["missing"]["r7"], ["foot"])
            self.assertFalse(result["closed"])
            with self.assertRaisesRegex(ValueError, "missing 16"):
                stack.close(db, survey.key)
            stack.add(db, survey.key, [row for row in example_rows() if row.patch == "foot"])
            self.assertTrue(stack.close(db, survey.key)["changed"])
            self.assertFalse(stack.close(db, survey.key)["changed"])

    def test_identical_replay_is_allowed_after_close(self):
        with database() as (db, survey, _):
            result = stack.add(db, survey.key, example_rows()[1:7])
            self.assertEqual(result, {"inserted": 0, "repeated": 6, "present": 32})
            self.assertEqual(len(stack.observations(db, survey.key)), 32)

    def test_conflict_in_one_transaction_rolls_back_prior_rows(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "run.db"
            survey = example_card()
            first, second = example_rows()[:2]
            with stack.open_stack(path) as db:
                stack.create(db, survey)
                stack.add(db, survey.key, [first])
            with self.assertRaisesRegex(ValueError, "conflicting observation"):
                with stack.open_stack(path) as db:
                    stack.add(db, survey.key, [second, replace(first, signal=first.signal + 1)])
            with stack.open_stack(path) as db:
                self.assertEqual(stack.observations(db, survey.key), [first])

    def test_surveys_are_isolated_even_with_same_draw_id(self):
        with database() as (db, survey, _):
            second = replace(survey, station="south-room", key="desk-22")
            stack.create(db, second)
            row = replace(example_rows()[0], signal=1)
            stack.add(db, second.key, [row])
            self.assertEqual(stack.observations(db, second.key), [row])
            self.assertEqual(len(stack.observations(db, survey.key)), 32)
            listing = stack.catalog(db, "south-room")
            self.assertEqual(listing["surveys"], [{"survey": second.key, "station": second.station,
                                                   "closed": False, "records": 1, "expected": 32}])

    def test_wrong_survey_revision_is_rejected(self):
        with database() as (db, survey, _):
            self.assertFalse(stack.create(db, survey)["created"])
            with self.assertRaisesRegex(ValueError, "definition changed"):
                stack.create(db, replace(survey, target_high=survey.target_high + 1))
            self.assertEqual(stack.load(db, survey.key), (survey, True))

    def test_draw_zero_area_is_visible_after_complete_delivery(self):
        with database(complete=False) as (db, survey, _):
            rows = [replace(row, area=0, signal=0) if row.head == "left" and row.draw == "r0"
                    else row for row in example_rows()]
            stack.add(db, survey.key, rows)
            stack.close(db, survey.key)
            result = stack.coverage(db, survey.key)
            self.assertEqual(result["heads"]["left"]["zero_effective_area"], ["r0"])
            self.assertEqual(result["heads"]["right"]["zero_effective_area"], [])
            counts = stack.capture_counts(db, survey.key)
            self.assertEqual(sum(item["area"] for item in counts["patches"]), 60)

    def test_unplanned_head_patch_and_draw_are_rejected(self):
        with database(complete=False) as (db, survey, _):
            sample = example_rows()[0]
            for address in ({"head": "extra"}, {"patch": "extra"}, {"draw": "extra"}):
                with self.subTest(address=address), self.assertRaisesRegex(ValueError, "unplanned"):
                    stack.add(db, survey.key, [replace(sample, **address)])
            self.assertEqual(stack.observations(db, survey.key), [])
