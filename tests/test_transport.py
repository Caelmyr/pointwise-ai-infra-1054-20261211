import http.client
import json
import tempfile
import unittest
from dataclasses import asdict
from pathlib import Path
from threading import Thread

from copystand.http import build_server
from support import example_card, example_rows


class TestTransport(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = cls.enterClassContext(tempfile.TemporaryDirectory())
        cls.database = Path(folder) / "wire.sqlite"
        server = cls.enterClassContext(build_server(("127.0.0.1", 0), cls.database))
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.001})
        thread.start()
        cls.addClassCleanup(thread.join, 1)
        cls.addClassCleanup(server.shutdown)
        cls.address = server.server_address

    def setUp(self):
        # The handler finishes its database transaction before sending the response.
        self.database.unlink(missing_ok=True)
        self.survey = example_card()

    def request(self, route, payload=None, *, raw=None):
        connection = http.client.HTTPConnection(*self.address, timeout=2)
        try:
            content = json.dumps(payload) if payload is not None else raw
            connection.request("GET" if content is None else "POST", route, body=content)
            response = connection.getresponse()
            self.assertEqual(response.getheader("Content-Type"), "application/json; charset=utf-8")
            return response.status, json.loads(response.read())
        finally:
            connection.close()

    def test_health_and_discovery(self):
        self.assertEqual(self.request("/healthz"), (200, {"status": "ok"}))
        _, routes = self.request("/routes")
        self.assertIn("/coverage", routes["GET"])
        self.assertIn("/readback", routes["POST"])
        self.assertEqual(self.request("/missing")[0], 404)

    def test_wire_intake_to_work_claim(self):
        key = self.survey.key
        status, created = self.request("/surveys", self.survey.public())
        self.assertEqual((status, created["survey"]), (201, key))
        _, coverage = self.request(f"/coverage?survey={key}")
        self.assertEqual(len(coverage["heads"]["left"]["missing"]), 8)
        request = {"survey": key, "observations": [asdict(row) for row in example_rows()]}
        self.assertEqual(self.request("/ingest", request)[1]["inserted"], 32)
        self.assertEqual(self.request("/close", {"survey": key})[1]["rows"], 32)
        status, issued = self.request("/issue", {"survey": key, "left": 1, "right": 0})
        self.assertEqual(status, 201)
        card = issued["card"]
        claim = {"card": card, "kind": "detail", "worker": "bench-http"}
        self.assertEqual(self.request("/claim", claim)[0], 400)
        read = {"card": card, "station": self.survey.station, "left": 1, "right": 0}
        self.assertEqual(self.request("/readback", read)[0], 200)
        self.assertEqual(self.request("/claim", claim)[1]["worker"], "bench-http")
        self.assertEqual(self.request(f"/card?card={card}")[1]["claims"], {"detail": "bench-http"})

    def test_bad_observation_leaves_no_rows(self):
        key = self.survey.key
        self.request("/surveys", self.survey.public())
        first = asdict(example_rows()[0])
        status, result = self.request("/ingest", {"survey": key, "observations": [first, {}]})
        self.assertEqual(status, 400)
        self.assertIn("observation 1", result["error"])
        coverage = self.request(f"/coverage?survey={key}")[1]
        self.assertTrue(all(head["captured_patches"] == 0 for head in coverage["heads"].values()))
        self.assertEqual(self.request("/surveys", raw='{"x":0,"x":1}')[0], 400)

    def test_draw_qualification_strategy_and_dispatch_over_http(self):
        key = self.survey.key
        self.request("/surveys", self.survey.public())
        self.request("/ingest", {"survey": key,
                                 "observations": [asdict(row) for row in example_rows()]})
        self.request("/close", {"survey": key})
        _, qualified = self.request("/qualify", {"survey": key, "left": 1, "right": 0})
        self.assertEqual(qualified["basis"], "draw")
        self.assertEqual((qualified["detail"], qualified["seam"]), (5, 5))
        _, strategy = self.request("/strategy", {"survey": key})
        self.assertEqual(strategy["decision"], "protect_detail")
        self.assertEqual(strategy["selected_setup"], {"left": 0, "right": 0})
        status, dispatched = self.request("/dispatch", {"survey": key})
        self.assertEqual(status, 201)
        self.assertTrue(dispatched["dispatched"])
        card = dispatched["handoff"]["card"]
        # A drifted readback blocks the plan-released detail kind over the wire.
        self.request("/readback", {"card": card, "station": self.survey.station,
                                   "left": 2, "right": 0})
        status, error = self.request("/claim", {"card": card, "kind": "detail",
                                                 "worker": "http-desk"})
        self.assertEqual(status, 400)
        self.assertIn("no longer qualifies", error["error"])
        _, receipt = self.request(f"/receipt?card={card}")
        self.assertEqual(receipt["dispositions"]["detail"]["status"], "blocked")
