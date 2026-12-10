"""Coverage views used by the station to find missing or dark patches."""

import json
from collections import defaultdict

from ..cards import HEADS
from .store import load


def coverage(db, key):
    survey, closed = load(db, key)
    mask = defaultdict(set)
    areas = defaultdict(int)
    cursor = db.execute(
        "SELECT head, draw, patch, area FROM observation WHERE survey = ?", (key,))
    for head, draw, patch, area in cursor:
        mask[head, draw].add(patch)
        areas[head, draw] += area
    result = {}
    for head in HEADS:
        missing = {}
        dark_draws = []
        for draw in survey.draws:
            absent = sorted(set(survey.patches[head]) - mask[head, draw])
            if absent:
                missing[draw] = absent
            elif areas[head, draw] == 0:
                dark_draws.append(draw)
        result[head] = {"missing": missing, "zero_effective_area": dark_draws,
                        "captured_patches": sum(len(mask[head, draw]) for draw in survey.draws)}
    return {"survey": key, "closed": closed, "heads": result}


def catalog(db, station=None):
    sql = """SELECT s.key, s.body, s.closed, COUNT(o.draw)
             FROM survey s LEFT JOIN observation o ON o.survey=s.key
             GROUP BY s.key ORDER BY s.key"""
    records = []
    for key, body, closed, count in db.execute(sql):
        survey = json.loads(body)
        if station is not None and survey["station"] != station:
            continue
        records.append({"survey": key, "station": survey["station"], "closed": bool(closed),
                        "records": count,
                        "expected": len(survey["draws"]) * sum(map(len, survey["patches"].values()))})
    return {"surveys": records}
