"""Real offline demo, modest benchmark, and deterministic shard reorder exercise."""

from random import Random
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from .. import handoff, stack
from ..cards import Observation, Survey
from . import desk


def demo(example_path):
    example = Path(example_path)
    with TemporaryDirectory() as folder, stack.open_stack(Path(folder) / "bench.sqlite") as db:
        survey = desk.initialize(db, example / "survey.json")["survey"]
        intake = [desk.ingest(db, survey, example / f"{patch}.ndjson")
                  for patch in ("head", "foot")]
        closed = stack.close(db, survey)
        qualification = desk.qualify(db, survey, 1, 0)
        strategy = desk.strategy(db, survey)
        dispatched = desk.dispatch(db, survey)
        card = dispatched["handoff"]
        desk.readback(db, card["card"], card["station"],
                      card["preview"]["detents"]["left"],
                      card["preview"]["detents"]["right"])
        job = handoff.claim(db, card["card"], "detail", "archive-desk")
        return {"survey": survey, "intake": intake, "closed": closed,
                "draw_qualification": qualification, "strategy": strategy,
                "claim": job, "printable": handoff.export(db, card["card"])}


def generated(draws, rng, key):
    if not 2 <= draws <= 4096:
        raise ValueError("draws must be between 2 and 4096")
    ids = tuple(f"r{i:05}" for i in range(draws))
    survey = Survey(key, "camera-bench", ids, {"left": ("head", "foot"), "right": ("head", "foot")},
                    97_000, 103_000, 2000, draws // 2, draws // 2, 1000, 4)
    rows = []
    for draw in ids:
        base = rng.randrange(95_000, 105_000)
        for head in survey.patches:
            for patch in survey.patches[head]:
                area = rng.randrange(1 if patch == "head" else 0, 17)
                signal = area * (base + rng.randrange(-4000, 4001))
                rows.append(Observation(head, patch, draw, signal, area))
    return survey, rows


def load_batches(db, survey, rows, batch):
    stack.create(db, survey)
    for position in range(0, len(rows), batch):
        stack.add(db, survey.key, rows[position:position + batch])
    stack.close(db, survey.key)


def benchmark(draws, batch, seed):
    if batch <= 0:
        raise ValueError("batch must be positive")
    survey, rows = generated(draws, Random(seed), "timed-bench")
    with TemporaryDirectory() as directory, stack.open_stack(Path(directory) / "timed.sqlite") as db:
        started = perf_counter()
        load_batches(db, survey, rows, batch)
        ingested = perf_counter()
        report = desk.preview(db, survey.key, 1, 0)
        computed = perf_counter()
        characterization = desk.characterization(db, survey.key, 1, 0)
        finished = perf_counter()
    return {"draws": draws, "rows": len(rows), "batch": batch, "seed": seed,
            "clock": "perf_counter", "ingest_seconds": ingested - started,
            "preview_seconds": computed - ingested, "characterize_seconds": finished - computed,
            "detail": report["detail"], "seam": report["seam"],
            "coverage_patches": len(characterization["patch_coverage"])}


def fuzz(rounds, seed):
    if not 1 <= rounds <= 300:
        raise ValueError("rounds must be in [1, 300]")
    rng = Random(seed)
    record_count = 0
    with TemporaryDirectory() as directory, stack.open_stack(Path(directory) / "fuzz.sqlite") as db:
        for case in range(rounds):
            survey, rows = generated(rng.randrange(2, 34), rng, f"survey-{case}-x")
            altered = Survey(**(survey.public() | {"key": f"survey-{case}-y"}))
            load_batches(db, survey, rows, len(rows))
            shuffled = list(rows)
            rng.shuffle(shuffled)
            load_batches(db, altered, shuffled, rng.randrange(3, 23))
            repeated = stack.add(db, altered.key, shuffled[:3])
            if repeated["repeated"] != 3:
                raise AssertionError(f"replay invariant failed at case {case}")
            expected = desk.preview(db, survey.key, 0, 1)
            observed = desk.preview(db, altered.key, 0, 1)
            if expected != observed:
                raise AssertionError(f"batch-order invariant failed at case {case}")
            record_count += len(rows)
    return {"cases": rounds, "seed": seed, "source_observations": record_count,
            "invariant": "equal rank preview after reordering, reblocking and replay"}
