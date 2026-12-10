import json
import tempfile
import unittest
from pathlib import Path

from copystand import stack
from copystand.runs import desk, workloads
from support import EXAMPLES, database


class TestDesk(unittest.TestCase):
    def test_open_survey_is_not_printable_or_previewable(self):
        with database(complete=False) as (db, survey, _):
            for operation in (desk.preview, desk.issue, desk.characterization, desk.exposure, desk.walk):
                with self.subTest(operation=operation.__name__):
                    with self.assertRaisesRegex(ValueError, "close the survey"):
                        operation(db, survey.key, 1, 0)
            self.assertFalse(desk.describe(db, survey.key)["closed"])

    def test_file_intake_reports_canonical_patch_coverage(self):
        with database(complete=False) as (db, survey, _):
            audit = desk.inspect_file(db, survey.key, EXAMPLES / "head.ndjson")
            self.assertEqual(audit["recognized"], 16)
            self.assertEqual(desk.ingest(db, survey.key, EXAMPLES / "head.ndjson")["inserted"], 16)
            self.assertEqual(desk.ingest(db, survey.key, EXAMPLES / "foot.ndjson")["inserted"], 16)
            stack.close(db, survey.key)
            sketch = desk.characterization(db, survey.key, 1, 0)
            self.assertEqual(len(sketch["patch_coverage"]), 4)
            self.assertEqual(sketch["rank_gaps"]["basis"], "rank")

    def test_demo_persists_a_work_claim_in_disposable_storage(self):
        demo = workloads.demo(EXAMPLES)
        self.assertEqual(demo["claim"]["worker"], "archive-desk")
        self.assertEqual(demo["closed"]["rows"], 32)
        self.assertIn("detail: claimed", demo["printable"]["text"])

    def test_controller_file_reuses_real_readback(self):
        with database() as (db, survey, _), tempfile.TemporaryDirectory() as folder:
            issued = desk.issue(db, survey.key, 1, 0)
            path = Path(folder) / "controller.json"
            reading = {"format": "copy-controller/1", "unit": "detent", "cycle": "attempt-1",
                       "station": survey.station, "settings": {"left": 1, "right": 0}}
            path.write_text(json.dumps(reading))
            result = desk.controller_file(db, issued["card"], path)
            self.assertEqual(result["controller_cycle"], "attempt-1")
            self.assertEqual(result["handoff"]["reading"], reading["settings"])
            diag = desk.controller_review(db, survey.key, 1, 0, path)
            self.assertEqual(diag["max_detent_variation"], 0)

    def test_reblocked_fuzz_keeps_legacy_marginals_identical(self):
        first = workloads.fuzz(5, 7)
        self.assertEqual(first["cases"], 5)
        self.assertEqual(first, workloads.fuzz(5, 7))
        with self.assertRaisesRegex(ValueError, "rounds"):
            workloads.fuzz(0, 7)

    def test_benchmark_includes_odd_last_batch(self):
        result = workloads.benchmark(draws=9, batch=7, seed=123)
        self.assertEqual(result["rows"], 36)
        self.assertEqual(result["batch"], 7)
        self.assertEqual(result["clock"], "perf_counter")
        self.assertGreaterEqual(result["ingest_seconds"], 0)
        self.assertEqual(result["coverage_patches"], 4)

    def test_exposure_view_reports_both_physical_banks(self):
        with database() as (db, survey, _):
            report = desk.exposure(db, survey.key, 1, 0)
            self.assertEqual(len(report["without_patch"]), 4)
            self.assertEqual(report["masks"]["left"]["finite_draws"], 8)
            physical = desk.physical(db, survey.key, 1, 0)
            self.assertEqual(physical["setup"]["unused_detents"], 3)
            self.assertEqual(physical["reset"]["sequence"], [{"bank": "left", "release_detents": 1}])
