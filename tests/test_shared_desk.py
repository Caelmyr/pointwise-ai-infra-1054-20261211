import json
import os
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

from copystand import handoff, stack
from copystand.runs import desk
from support import EXAMPLES, example_card, example_rows


FOLLOW_UP_COMMANDS = """
import json
import sys
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO

from copystand.__main__ import main

database, card, controller = sys.argv[1:]
commands = (
    ("readback", card, "other-station", "1", "0"),
    ("readback-file", card, controller),
    ("claim", card, "detail", "reading-room"),
)
results = []
for command in commands:
    stdout, stderr = StringIO(), StringIO()
    with redirect_stdout(stdout), redirect_stderr(stderr):
        code = main(["--db", database, *command])
    results.append({"code": code, "stdout": stdout.getvalue(), "stderr": stderr.getvalue()})
print(json.dumps(results))
"""


class TestSharedDesk(unittest.TestCase):
    def setUp(self):
        self.folder = self.enterContext(tempfile.TemporaryDirectory())
        self.path = Path(self.folder) / "shared.sqlite"
        self.survey = example_card()

    def stage(self):
        with stack.open_stack(self.path) as db:
            stack.create(db, self.survey)
            stack.add(db, self.survey.key, example_rows())
            stack.close(db, self.survey.key)

    def run_python(self, *args):
        project = EXAMPLES.parent
        invocation = [sys.executable, *map(str, args)]
        environment = dict(os.environ, PYTHONPATH=str(project / "src"), PYTHONDONTWRITEBYTECODE="1")
        return subprocess.run(invocation, cwd=project, env=environment, capture_output=True,
                              text=True, timeout=5)

    def test_processes_share_issued_card_and_work_status(self):
        self.stage()
        result = self.run_python("-m", "copystand", "--db", self.path, "issue", self.survey.key, 1, 0)
        self.assertEqual(result.returncode, 0, result.stderr)
        card = json.loads(result.stdout)["card"]
        # A new interpreter reads the issued card. Each command still reopens its own transaction.
        follow_up = self.run_python("-c", FOLLOW_UP_COMMANDS, self.path, card,
                                    EXAMPLES / "controller.json")
        self.assertEqual(follow_up.returncode, 0, follow_up.stderr)
        fail, read, claim = json.loads(follow_up.stdout)
        self.assertEqual(fail["code"], 2)
        self.assertIn("station", json.loads(fail["stderr"])["error"])
        self.assertEqual(read["code"], 0, read["stderr"])
        self.assertEqual(json.loads(read["stdout"])["handoff"]["reading"], {"left": 1, "right": 0})
        self.assertEqual(claim["code"], 0, claim["stderr"])
        with stack.open_stack(self.path) as db:
            board = handoff.board(db)["jobs"]
            self.assertEqual(len(board), 2)
            shown = next(row for row in board if row["kind"] == "detail")
            self.assertEqual(shown["worker"], "reading-room")
            self.assertEqual(shown["status"], "claimed")

    def test_two_desks_can_replay_same_batch_without_amplification(self):
        with stack.open_stack(self.path) as db:
            stack.create(db, self.survey)
        start = Barrier(2)
        rows = example_rows()

        def deliver(batch):
            start.wait(timeout=4)
            with stack.open_stack(self.path) as db:
                return stack.add(db, self.survey.key, batch)

        with ThreadPoolExecutor(max_workers=2) as pool:
            original = pool.submit(deliver, rows)
            replay = pool.submit(deliver, rows[::-1])
            reports = [original.result(timeout=5), replay.result(timeout=5)]
        self.assertEqual(sorted(report["inserted"] for report in reports), [0, 32])
        self.assertEqual(sorted(report["repeated"] for report in reports), [0, 32])
        with stack.open_stack(self.path) as db:
            self.assertEqual(stack.close(db, self.survey.key)["rows"], 32)
            self.assertEqual(desk.preview(db, self.survey.key, 1, 0)["detail"], 5)

    def test_two_workers_cannot_take_the_same_work(self):
        self.stage()
        with stack.open_stack(self.path) as db:
            card = desk.issue(db, self.survey.key, 1, 0)["card"]
            desk.readback(db, card, self.survey.station, 1, 0)
        start = Barrier(2)

        def grab(worker):
            start.wait(timeout=4)
            try:
                with stack.open_stack(self.path) as db:
                    return handoff.claim(db, card, "detail", worker)
            except ValueError as exc:
                return {"error": str(exc)}

        with ThreadPoolExecutor(max_workers=2) as pool:
            reports = list(pool.map(grab, ("desk-left", "desk-right")))
        self.assertEqual(sum("worker" in item for item in reports), 1)
        winner = next(item["worker"] for item in reports if "worker" in item)
        refused = next(item["error"] for item in reports if "error" in item)
        self.assertIn("already been claimed", refused)
        with stack.open_stack(self.path) as db:
            self.assertEqual(handoff.work_slip(db, card, "detail")["worker"], winner)
