import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from copystand.cards import Observation, Survey, describe, fingerprint, inspect, read_inline, read_shard
from support import example_card, example_rows


class TestCards(unittest.TestCase):
    def setUp(self):
        self.survey = example_card()

    def test_preserves_padded_identifiers(self):
        card = Survey.read(self.survey.public() | {"draws": ["03", "3"], "detail_min": 1, "seam_min": 2})
        self.assertEqual(card.draws, ("03", "3"))
        self.assertEqual(len(card.addresses()), 8)
        self.assertIn(("left", "head", "03"), card.addresses())
        self.assertIn(("left", "head", "3"), card.addresses())

    def test_rejects_scalar_draw_list_and_boolean_bounds(self):
        for replacement in ({"draws": "123"}, {"step": True}, {"budget": -1},
                            {"detail_min": 99}, {"target_high": 0},
                            {"patches": {"left": "foot", "right": ["foot"]}}):
            with self.subTest(replacement=replacement):
                with self.assertRaises(ValueError):
                    Survey.read(self.survey.public() | replacement)

    def test_zero_area_requires_zero_signal(self):
        values = {"head": "left", "patch": "foot", "draw": "r0", "area": 0}
        observation = Observation.read(values | {"signal": 0})
        self.assertEqual((observation.signal, observation.area), (0, 0))
        for invalid in (values | {"signal": 1}, values | {"area": -1, "signal": 0}):
            with self.assertRaises(ValueError):
                Observation.read(invalid)

    def test_bom_and_duplicate_field_report_line_number(self):
        first = '{"head":"left","patch":"foot","draw":"r0","area":1,"signal":12}'
        repeated = first[:-1] + ',"signal":6}'
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / "strip.ndjson"
            path.write_text(first + "\r\n\n" + repeated, encoding="utf-8-sig")
            reader = read_shard(path)
            self.assertEqual(next(reader).signal, 12)
            with self.assertRaisesRegex(ValueError, "line 3: duplicate JSON field signal"):
                next(reader)

    def test_shard_inspection_is_order_independent(self):
        rows = example_rows()
        original = inspect(self.survey, rows)
        self.assertEqual(original, inspect(self.survey, rows[::-1]))
        self.assertEqual(original["recognized"], 32)
        self.assertEqual(original["per_head"]["left"]["area"], 32)
        extras = rows + [rows[0], replace(rows[0], patch="other")]
        inspected = inspect(self.survey, extras)
        self.assertEqual(inspected["repeat_addresses"], 1)
        self.assertEqual(inspected["unexpected"], [[rows[0].head, "other", rows[0].draw]])
        self.assertNotEqual(inspected["payload_digest"], original["payload_digest"])

    def test_plan_digest_carries_qualification_bounds(self):
        original = describe(self.survey)
        self.assertEqual(original["expected_rows"], 32)
        self.assertEqual(original["milli_lux_per_detent"], 1000)
        self.assertEqual(original["fingerprint"], fingerprint(self.survey))
        self.assertNotEqual(original["fingerprint"], fingerprint(replace(self.survey, detail_min=4)))

    def test_inline_identifies_first_bad_record(self):
        with self.assertRaisesRegex(ValueError, "must be an array"):
            list(read_inline({}))
        with self.assertRaisesRegex(ValueError, "observation 0"):
            list(read_inline([{"draw": "r3"}]))
