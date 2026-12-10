import random
import tempfile
import unittest
from pathlib import Path

from copystand import stack
from copystand.lamps import commands
from copystand.runs import desk
from support import example_card, example_rows


def build(path, survey, batches):
    with stack.open_stack(path) as db:
        stack.create(db, survey)
        for batch in batches:
            stack.add(db, survey.key, batch)
        # An identical replay must be absorbed without amplification.
        stack.add(db, survey.key, batches[0][:3])
        stack.close(db, survey.key)


def full_conclusions(path, survey):
    pairs = list(commands(survey))
    with stack.open_stack(path) as db:
        reports = {(c.left, c.right): desk.qualify(db, survey.key, c.left, c.right)
                   for c in pairs}
        reports["strategy"] = desk.strategy(db, survey.key)
    return reports


class TestIngestInvariants(unittest.TestCase):
    def test_reorder_chunk_replay_and_reopen_give_identical_conclusions(self):
        survey = example_card()
        rows = example_rows()
        rng = random.Random(2026)
        shuffled = rows[:]
        rng.shuffle(shuffled)
        with tempfile.TemporaryDirectory() as folder:
            first = Path(folder) / "first.sqlite"
            second = Path(folder) / "second.sqlite"
            build(first, survey, [rows[:11], rows[11:23], rows[23:]])
            build(second, survey, [shuffled[i:i + 7]
                                   for i in range(0, len(shuffled), 7)])
            baseline = full_conclusions(first, survey)
            self.assertEqual(baseline, full_conclusions(second, survey))
            # Reopening the first database in a fresh connection reproduces it.
            self.assertEqual(baseline, full_conclusions(first, survey))
            # Replay never added rows beyond the planned 32.
            with stack.open_stack(first) as db:
                self.assertEqual(len(stack.observations(db, survey.key)), 32)
            self.assertEqual(baseline["strategy"]["decision"], "protect_detail")

    def test_duplicate_ingest_through_desk_is_idempotent(self):
        survey = example_card()
        rows = example_rows()
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "dup.sqlite"
            with stack.open_stack(path) as db:
                stack.create(db, survey)
                first = stack.add(db, survey.key, rows)
                second = stack.add(db, survey.key, rows[::-1])
                stack.close(db, survey.key)
            self.assertEqual(first["inserted"], 32)
            self.assertEqual((second["inserted"], second["repeated"]), (0, 32))
            baseline = full_conclusions(path, survey)
            self.assertEqual(baseline[(1, 0)]["detail"], 5)


if __name__ == "__main__":
    unittest.main()
