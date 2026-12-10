"""Fixtures reused within the copy stand regression tests."""

from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from copystand import stack
from copystand.cards import read_card, read_shard

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


def example_card(**changes):
    return replace(read_card(EXAMPLES / "survey.json"), **changes)


def example_rows():
    return [row for patch in ("head", "foot") for row in read_shard(EXAMPLES / f"{patch}.ndjson")]


@contextmanager
def database(*, complete=True, survey=None):
    survey = survey or example_card()
    with TemporaryDirectory() as folder:
        db_path = Path(folder) / "copy.sqlite"
        with stack.open_stack(db_path) as db:
            stack.create(db, survey)
            if complete:
                stack.add(db, survey.key, example_rows())
                stack.close(db, survey.key)
            yield db, survey, db_path
