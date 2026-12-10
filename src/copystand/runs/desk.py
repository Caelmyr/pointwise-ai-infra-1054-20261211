"""Desk operation boundaries shared by CLI and HTTP."""

from ..cards import read_card, read_shard
from .. import handoff as tickets
from ..lamps import Detents
from ..quality import rank_comparison
from .. import stack as store


def initialize(db, path):
    return store.create(db, read_card(path))


def ingest(db, survey, path):
    return store.add(db, survey, read_shard(path))


def preview(db, key, left, right):
    survey, closed = store.load(db, key)
    if not closed:
        raise ValueError("close the survey before previewing")
    detents = Detents.validate(survey, left, right)
    return rank_comparison(survey, store.observations(db, key), detents)


def issue(db, key, left, right):
    report = preview(db, key, left, right)
    survey, _ = store.load(db, key)
    return tickets.issue(db, survey, report)


def readback(db, card, station, left, right):
    state = tickets.view(db, card)
    survey, _ = store.load(db, state["survey"])
    detents = Detents.validate(survey, left, right)
    return tickets.confirm(db, card, station, detents)


def inspect_file(db, key, path):
    from ..cards import inspect
    survey, _ = store.load(db, key)
    return inspect(survey, list(read_shard(path)))


def characterization(db, key, left, right):
    from ..quality import gap_profile, inspect
    from ..reduce import patch_profiles, weighted_levels
    from ..reduce import area_table
    survey, closed = store.load(db, key)
    if not closed:
        raise ValueError("close the survey before characterization")
    detents = Detents.validate(survey, left, right)
    rows = store.observations(db, key)
    report = inspect(survey, rows, detents)
    report["patch_profiles"] = patch_profiles(survey, rows)
    report["patch_coverage"] = area_table(rows)
    report["rank_gaps"] = gap_profile(survey, weighted_levels(survey, rows), detents)
    return report


def walk(db, key, left, right):
    from ..quality import trim_walk
    survey, closed = store.load(db, key)
    if not closed:
        raise ValueError("close the survey before comparing adjustments")
    detents = Detents.validate(survey, left, right)
    return trim_walk(survey, store.observations(db, key), detents)


def describe(db, key):
    from ..cards import describe as describe_card
    from ..lamps import envelope
    survey, closed = store.load(db, key)
    return {"plan": describe_card(survey), "allowance": envelope(survey), "closed": closed}


def controller_file(db, card, path):
    from ..lamps import read_controller_file
    state = tickets.view(db, card)
    survey, _ = store.load(db, state["survey"])
    reading = read_controller_file(survey, path)
    result = tickets.confirm(db, card, reading.station, reading.detents)
    return {"controller_cycle": reading.cycle, "handoff": result}


def exposure(db, key, left, right):
    from ..quality import band_table, bank_curve, limiting_draws
    from ..reduce import mask_summary, measure_without, total_support, weighted_levels
    survey, closed = store.load(db, key)
    if not closed:
        raise ValueError("close the survey before reviewing exposure")
    detents = Detents.validate(survey, left, right)
    rows = store.observations(db, key)
    levels = weighted_levels(survey, rows)
    return {"survey": key, "bands": band_table(survey, levels), "curve": bank_curve(survey, levels),
            "limits": limiting_draws(survey, levels, detents), "masks": mask_summary(survey, rows),
            "without_patch": measure_without(survey, rows), "support": total_support(rows)}


def physical(db, key, left, right):
    from ..lamps import changes, command_catalog, feed_sheet, reset_sheet
    survey, _ = store.load(db, key)
    detents = Detents.validate(survey, left, right)
    return {"catalog": command_catalog(survey), "setup": feed_sheet(survey, detents),
            "moves": changes(survey, detents), "reset": reset_sheet(survey, detents)}


def controller_review(db, key, left, right, path):
    from ..lamps import read_calibration_log, setup_review
    survey, _ = store.load(db, key)
    detents = Detents.validate(survey, left, right)
    return setup_review(survey, detents, read_calibration_log(survey, path))
