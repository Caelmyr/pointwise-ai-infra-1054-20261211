import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from copystand.lamps import Detents, Reading, changes, command_catalog, commands, envelope
from copystand.lamps import feed_sheet, movement, read_calibration_log, reset_sheet, setup_review
from support import example_card


class TestLamp(unittest.TestCase):
    def setUp(self):
        self.survey = example_card()
        self.data = {"format": "copy-controller/1", "unit": "detent", "station": self.survey.station,
                     "cycle": "c-012", "settings": {"left": 1, "right": 2}}

    def test_shared_budget_is_coupled_and_integer(self):
        detents = Detents.validate(self.survey, 2, 2)
        self.assertEqual(detents.offsets(self.survey), (2000, 2000))
        for invalid in ((2, 3), (1.0, 1), (True, 1), (-1, 1), (5, 0)):
            with self.subTest(detents=invalid), self.assertRaises(ValueError):
                Detents.validate(self.survey, *invalid)

    def test_catalog_counts_boundary_and_neutral_pairs(self):
        candidates = list(commands(self.survey))
        self.assertEqual(len(candidates), len(set(candidates)))
        self.assertEqual(len(candidates), envelope(self.survey)["attainable_pairs"])
        self.assertEqual(set(c for c in candidates if c.spent == 4), {Detents(i, 4-i) for i in range(5)})
        self.assertEqual(command_catalog(self.survey)["at_spend"], {0: 1, 1: 2, 2: 3, 3: 4, 4: 5})
        self.assertEqual(list(commands(replace(self.survey, budget=0))), [Detents(0, 0)])

    def test_controller_enforces_station_and_units(self):
        export = Reading.read(self.survey, self.data)
        self.assertEqual(export.public(), self.data)
        for bad in ({"station": "other-room"}, {"unit": "lux"}, {"format": "copy-controller/2"},
                    {"settings": {"left": 3, "right": 2}}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                Reading.read(self.survey, self.data | bad)

    def test_neighbor_moves_conserve_rail_allowance(self):
        available = changes(self.survey, Detents(4, 0))
        moves = {Detents(**item["move"]) for item in available}
        self.assertEqual(moves, {Detents(3, 0), Detents(3, 1)})
        row = next(item for item in available if item["move"]["right"])
        self.assertEqual(row["movement"]["delta_total"], 0)
        self.assertEqual(row["movement"]["delta_milli_lux"], {"left": -1000, "right": 1000})

    def test_calibration_file_replay_and_contradictory_cycle(self):
        later = self.data | {"cycle": "c-013", "settings": {"left": 1, "right": 1}}
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "readings.ndjson"
            path.write_text("\n".join(map(json.dumps, (self.data, self.data, later))))
            readings = read_calibration_log(self.survey, path)
            review = setup_review(self.survey, Detents(1, 2), readings)
            self.assertEqual(review["captured"], 2)
            self.assertEqual(review["last_reading"], later)
            self.assertEqual(review["max_detent_variation"], 1)
            self.assertEqual(review["different"][0]["delta"], {"left": 0, "right": -1})
            path.write_text("\n".join(map(json.dumps, (self.data, later | {"cycle": "c-012"}))))
            with self.assertRaisesRegex(ValueError, "line 2.*two settings"):
                read_calibration_log(self.survey, path)

    def test_reset_and_print_sheet_keep_native_units(self):
        planned = Detents(1, 3)
        sheet = feed_sheet(self.survey, planned)
        self.assertEqual(sheet["offset_milli_lux"], {"left": 1000, "right": 3000})
        self.assertEqual(sheet["unused_detents"], 0)
        self.assertEqual(sheet["left_minus_right_milli_lux"], -2000)
        self.assertTrue(movement(self.survey, planned, planned)["matched"])
        reset = reset_sheet(self.survey, planned)
        self.assertEqual(reset["from_current"]["delta_total"], -4)
        self.assertEqual(reset["sequence"], [{"bank": "left", "release_detents": 1},
                                             {"bank": "right", "release_detents": 3}])
