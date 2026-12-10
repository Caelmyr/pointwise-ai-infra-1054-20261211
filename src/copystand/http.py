"""Small local JSON transport for producers and the scanning desk."""

import json
import sqlite3
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from . import handoff, stack
from .cards import Survey, decode, read_inline
from .runs import desk

MAX_BODY = 2 * 1024 * 1024
JSON_ROUTES = {
    "/surveys": (lambda db, body: stack.create(db, Survey.read(body)), 201),
    "/ingest": (lambda db, b: stack.add(db, b["survey"], read_inline(b["observations"])), 200),
    "/close": (lambda db, b: stack.close(db, b["survey"]), 200),
    "/preview": (lambda db, b: desk.preview(db, b["survey"], b["left"], b["right"]), 200),
    "/qualify": (lambda db, b: desk.qualify(db, b["survey"], b["left"], b["right"]), 200),
    "/strategy": (lambda db, b: desk.strategy(db, b["survey"]), 200),
    "/dispatch": (lambda db, b: desk.dispatch(db, b["survey"]), 201),
    "/issue": (lambda db, b: desk.issue(db, b["survey"], b["left"], b["right"]), 201),
    "/readback": (lambda db, b: desk.readback(db, b["card"], b["station"], b["left"], b["right"]), 200),
    "/claim": (lambda db, b: handoff.claim(db, b["card"], b["kind"], b["worker"]), 200),
}
QUERY_ROUTES = {
    "/card": (handoff.view, "card"),
    "/coverage": (stack.coverage, "survey"),
    "/receipt": (handoff.receipt, "card"),
    "/board": (lambda db, station: handoff.board(db, station or None), "station"),
}


def build_server(address, database):
    class DeskHandler(BaseHTTPRequestHandler):
        def send_json(self, status, payload):
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            url = urlsplit(self.path)
            if url.path == "/healthz":
                self.send_json(200, {"status": "ok"})
                return
            if url.path == "/routes":
                self.send_json(200, {"GET": sorted((*QUERY_ROUTES, "/healthz", "/routes")),
                                     "POST": sorted(JSON_ROUTES)})
                return
            route = QUERY_ROUTES.get(url.path)
            if route is None:
                self.send_json(404, {"error": "unknown route"})
                return
            handler, query_key = route
            query = parse_qs(url.query)
            value = query.get(query_key, [""])[0]
            self.transact(200, handler, value)

        def do_POST(self):
            route = JSON_ROUTES.get(urlsplit(self.path).path)
            if route is None:
                self.send_json(404, {"error": "unknown route"})
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if not 0 < length <= MAX_BODY:
                    self.send_json(413, {"error": "request body must be between 1 byte and 2 MiB"})
                    return
                payload = decode(self.rfile.read(length))
                if not isinstance(payload, dict):
                    raise ValueError("request must be a JSON object")
            except (ValueError, UnicodeError) as exc:
                self.send_json(400, {"error": str(exc)})
                return
            handler, status = route
            self.transact(status, handler, payload)

        def transact(self, status, handler, payload):
            try:
                with stack.open_stack(database) as db:
                    result = handler(db, payload)
            except (ValueError, KeyError, TypeError) as exc:
                self.send_json(400, {"error": str(exc)})
                return
            except sqlite3.Error:
                self.send_json(503, {"error": "survey stack is unavailable"})
                return
            self.send_json(status, result)

    return ThreadingHTTPServer(address, DeskHandler)
