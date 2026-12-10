"""Archive copy stand CLI."""

import argparse
import json
import sqlite3
import sys

from . import handoff, stack
from .http import build_server
from .runs import desk, workloads

OPERATIONS = {
    "init": (desk.initialize, ("path",)),
    "ingest": (desk.ingest, ("survey", "path")),
    "inspect-shard": (desk.inspect_file, ("survey", "path")),
    "close": (stack.close, ("survey",)),
    "describe": (desk.describe, ("survey",)),
    "coverage": (stack.coverage, ("survey",)),
    "patches": (stack.capture_counts, ("survey",)),
    "catalog": (stack.catalog, ()),
    "preview": (desk.preview, ("survey", "left", "right")),
    "qualify": (desk.qualify, ("survey", "left", "right")),
    "strategy": (desk.strategy, ("survey",)),
    "dispatch": (desk.dispatch, ("survey",)),
    "characterize": (desk.characterization, ("survey", "left", "right")),
    "exposure": (desk.exposure, ("survey", "left", "right")),
    "walk": (desk.walk, ("survey", "left", "right")),
    "controller-review": (desk.controller_review, ("survey", "left", "right", "path")),
    "physical": (desk.physical, ("survey", "left", "right")),
    "issue": (desk.issue, ("survey", "left", "right")),
    "readback": (desk.readback, ("card", "station", "left", "right")),
    "readback-file": (desk.controller_file, ("card", "path")),
    "claim": (handoff.claim, ("card", "kind", "worker")),
    "card": (handoff.view, ("card",)),
    "receipt": (handoff.receipt, ("card",)),
    "timeline": (handoff.timeline, ("card",)),
    "print": (handoff.export, ("card",)),
    "slip": (handoff.work_slip, ("card", "kind")),
    "board": (handoff.board, ()),
    "recap": (handoff.station_recap, ()),
}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", default="copy-bench.sqlite")
    subparsers = parser.add_subparsers(dest="action", required=True)
    for action, (_, arguments) in OPERATIONS.items():
        subparser = subparsers.add_parser(action)
        for argument in arguments:
            subparser.add_argument(argument, type=int if argument in ("left", "right") else str)
    demo = subparsers.add_parser("demo")
    demo.add_argument("--examples", default="examples")
    bench = subparsers.add_parser("bench")
    bench.add_argument("--draws", type=int, default=256)
    bench.add_argument("--batch", type=int, default=128)
    bench.add_argument("--seed", type=int, default=1546)
    fuzz = subparsers.add_parser("fuzz")
    fuzz.add_argument("--rounds", type=int, default=30)
    fuzz.add_argument("--seed", type=int, default=1546)
    serve = subparsers.add_parser("serve")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8080)
    options = parser.parse_args(argv)
    try:
        if options.action == "serve":
            with build_server((options.host, options.port), options.db) as server:
                server.serve_forever()
            return 0
        if options.action == "demo":
            result = workloads.demo(options.examples)
        elif options.action == "bench":
            result = workloads.benchmark(options.draws, options.batch, options.seed)
        elif options.action == "fuzz":
            result = workloads.fuzz(options.rounds, options.seed)
        else:
            target, arguments = OPERATIONS[options.action]
            with stack.open_stack(options.db) as db:
                result = target(db, *(getattr(options, key) for key in arguments))
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error) as exc:
        print(json.dumps({"error": str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 130
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
