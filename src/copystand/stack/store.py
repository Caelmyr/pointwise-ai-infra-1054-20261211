"""Transactional survey stack, backed by a single SQLite file."""

import json
import sqlite3
from contextlib import contextmanager

from ..cards import Observation, Survey

SCHEMA = """
CREATE TABLE IF NOT EXISTS survey (
    key TEXT PRIMARY KEY, body TEXT NOT NULL, closed INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS observation (
    survey TEXT NOT NULL REFERENCES survey(key),
    head TEXT NOT NULL, patch TEXT NOT NULL, draw TEXT NOT NULL,
    signal INTEGER NOT NULL, area INTEGER NOT NULL,
    PRIMARY KEY(survey, head, patch, draw)
);
CREATE TABLE IF NOT EXISTS handoff (
    id TEXT PRIMARY KEY, survey TEXT NOT NULL UNIQUE REFERENCES survey(key),
    station TEXT NOT NULL, preview TEXT NOT NULL, reading TEXT
);
CREATE TABLE IF NOT EXISTS claim (
    handoff TEXT NOT NULL REFERENCES handoff(id), kind TEXT NOT NULL,
    worker TEXT NOT NULL, PRIMARY KEY(handoff, kind)
);
"""


def encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


@contextmanager
def open_stack(path):
    connection = sqlite3.connect(path, isolation_level=None)
    try:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.executescript(SCHEMA)
        connection.execute("BEGIN IMMEDIATE")
        try:
            yield connection
        except BaseException:
            connection.rollback()
            raise
        else:
            connection.commit()
    finally:
        connection.close()


def create(db, survey):
    body = encode(survey.public())
    old = db.execute("SELECT body FROM survey WHERE key = ?", (survey.key,)).fetchone()
    if old and old[0] != body:
        raise ValueError("survey definition changed")
    if not old:
        db.execute("INSERT INTO survey (key, body) VALUES (?, ?)", (survey.key, body))
    return {"survey": survey.key, "created": old is None}


def load(db, key):
    row = db.execute("SELECT body, closed FROM survey WHERE key = ?", (key,)).fetchone()
    if row is None:
        raise ValueError(f"unknown survey {key}")
    return Survey.read(json.loads(row[0])), bool(row[1])


def observations(db, key):
    cursor = db.execute(
        "SELECT head, patch, draw, signal, area FROM observation WHERE survey = ?", (key,))
    return [Observation(*row) for row in cursor]


def add(db, key, rows):
    survey, closed = load(db, key)
    draws = set(survey.draws)
    patches = {head: set(names) for head, names in survey.patches.items()}
    inserted = repeated = 0
    for row in rows:
        address = row.address
        if row.draw not in draws or row.patch not in patches.get(row.head, ()):
            raise ValueError(f"unplanned observation {address}")
        old = db.execute(
            "SELECT signal, area FROM observation WHERE survey = ? AND head = ? AND patch = ? AND draw = ?",
            (key, *address)).fetchone()
        if old is not None:
            if old != (row.signal, row.area):
                raise ValueError(f"conflicting observation {address}")
            repeated += 1
            continue
        if closed:
            raise ValueError("survey is closed")
        db.execute("INSERT INTO observation VALUES (?, ?, ?, ?, ?, ?)",
                   (key, *address, row.signal, row.area))
        inserted += 1
    present, = db.execute("SELECT count(*) FROM observation WHERE survey = ?", (key,)).fetchone()
    return {"inserted": inserted, "repeated": repeated, "present": present}


def close(db, key):
    survey, closed = load(db, key)
    rows = observations(db, key)
    missing = survey.addresses() - {row.address for row in rows}
    if missing:
        raise ValueError(f"missing {len(missing)} planned observations")
    db.execute("UPDATE survey SET closed = 1 WHERE key = ?", (key,))
    return {"survey": key, "closed": True, "changed": not closed, "rows": len(rows)}


def capture_counts(db, key):
    survey, closed = load(db, key)
    counts = db.execute(
        "SELECT head, patch, count(draw), sum(area) FROM observation WHERE survey = ? "
        "GROUP BY head, patch ORDER BY head, patch", (key,))
    observed = {(head, patch): (count, area) for head, patch, count, area in counts}
    patches = []
    for head, parts in survey.patches.items():
        for part in parts:
            count, area = observed.get((head, part), (0, 0))
            patches.append({"head": head, "patch": part, "present": count, "area": area,
                            "missing": len(survey.draws) - count})
    return {"survey": key, "closed": closed, "patches": patches}
