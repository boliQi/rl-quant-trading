"""Offline session attribution. Keep descriptive ranks and the execution test separate."""

from __future__ import annotations

from . import session_trial as trial, sorting_jobs as jobs
from .markets import HORIZONS

KEY = "session_study_v1"
WINDOWS = jobs.WINDOWS
CHART = jobs.CHART
paired = jobs.paired
_fund = jobs._fund


def compare(rows, arm, case):
    """Pair the same start dates before comparing. Don't subtract separate medians."""
    return jobs.compare(rows, arm, case, trial.METHODS, "split", trial.CONTROLS)


def summarize(raw, h, scope, keys):
    rows = jobs.offsets(raw, h, keys)
    arms = {key: {name: compare(rows, key, name) for name in trial.ACCOUNTS} for key in keys}
    holding = raw["pool"]["methods"]["split"]["holding"]
    ic = [holding["icVsRolling"], holding["icVsDuplicate"]]
    gain = all(v["mean"] is not None and v["mean"] > 0 for v in ic)
    bound = all(v["interval"] is not None and v["interval"][0] > 0 for v in ic)
    checks = {
        "gain": gain,
        "bounds": bound if scope == "full" else None,
        **{
            key: all(all(x["checks"].values()) for x in cases.values())
            for key, cases in arms.items()
        },
    }
    return {
        "start": min(r["start"] for r in rows),
        "end": max(r["end"] for r in rows),
        "pool": raw["pool"],
        "arms": arms,
        "checks": checks,
        "offsets": rows,
    }


def scope_data(raw, state):
    return jobs.scope_data(raw, state, summarize)


def report(state, scopes, note=""):
    passed = {}
    for h in HORIZONS:
        passed[str(h)] = all(
            key in scopes
            and not scopes[key]["retained"]
            and scopes[key]["asOf"] == state["asOf"]
            and all(v is not False for v in scopes[key]["tests"][str(h)]["checks"].values())
            for key in WINDOWS
        )
    return jobs.report(state, scopes, passed, note)


def read(db, state):
    return jobs.read(db, state, KEY)


def _replay(*args):
    return jobs.replay(*args, collect=trial.collect, run=trial.run, title="训练四组量价排序")


def build(db, state, client, tick):
    return jobs.build(
        db,
        state,
        client,
        tick,
        study_key=KEY,
        compute=_replay,
        unpack=scope_data,
        make_report=report,
    )
