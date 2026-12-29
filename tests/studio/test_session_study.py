"""Keep the overnight study reproducible and separate from published plans."""

from copy import deepcopy

import numpy as np
import pytest

from fixtures_market import NOW, seed
from rl_quant_trading.studio import session_study as ss
from rl_quant_trading.studio.engine import calculate
from rl_quant_trading.studio.net import Cancelled, Client, FeedError
from rl_quant_trading.studio.store import dump


def account(v):
    return [v + 0.01, v, v - 0.02, -0.2, 1, 2, 0]


def sample():
    # Median of paired differences is +.10, difference of medians would be +.02.
    raw = []
    for i, (s, c) in enumerate(
        zip([0.1, 0.12, 0.15, 0.4, 0.5], [0.0, 0.02, 0.13, 0.45, 0.35], strict=True)
    ):
        book = {n: account(s if n == "split" else c) for n in ss.trial.METHODS}
        arms = {"base": {name: deepcopy(book) for name in ss.trial.ACCOUNTS}}
        raw.append(
            {
                "arms": arms,
                "index": 0.0,
                "fund": 0.08 if i < 3 else None,
                "annual": True,
                "days": 700,
                "start": f"2007-01-0{i + 1}",
                "end": "2009-01-01",
            }
        )
    ic = {k: {"mean": 0.05, "interval": [0.001, 0.09]} for k in ("icVsRolling", "icVsDuplicate")}
    return {"pool": {"methods": {"split": {"holding": ic}}}, "offsets": raw}


def test_study_pairs_before_summarizing_and_keeps_passive_gaps():
    raw = sample()
    s = ss.summarize(raw, 5, "full", ["base"])
    assert all(s["checks"].values())
    a = s["arms"]["base"]["five"]
    assert a["changes"]["stress"]["blend"] == {
        "med": pytest.approx(0.10),
        "wins": 4,
        "losses": 1,
        "n": 5,
    }
    assert a["methods"]["split"]["stress"] == pytest.approx(0.15)
    assert a["methods"]["blend"]["stress"] == pytest.approx(0.13)
    assert a["changes"]["stress"]["fund"]["n"] == 3
    assert all("fund" not in a["changes"][k] for k in ("zero", "regular"))
    assert ss.paired(np.array([1.0, 0.0]), np.array([np.nan, np.nan])) is None


def test_equal_is_not_a_win_and_no_cherry_picking_in_secondary_checks():
    raw = sample()
    for r in raw["offsets"][:3]:
        r["arms"]["base"]["ceiling"]["split"][2] = r["arms"]["base"]["ceiling"]["blend"][2]
    raw["offsets"][1]["arms"]["base"]["ten"]["split"][3] = -0.201
    ic = raw["pool"]["methods"]["split"]["holding"]
    ic["icVsRolling"]["interval"] = None
    s = ss.summarize(raw, 5, "full", ["base"])
    assert s["checks"] == {"gain": True, "bounds": False, "base": False}
    arm = s["arms"]["base"]
    assert not arm["ceiling"]["checks"]["zero"]
    assert not arm["ten"]["checks"]["risk"]
    assert all(arm["five"]["checks"].values())
    assert ss.summarize(raw, 5, "wide", ["base"])["checks"]["bounds"] is None
    with pytest.raises(ValueError, match="结算"):
        ss.summarize(raw, 5, "full", ["base", "lag5"])
    raw["offsets"][0]["days"] = 360
    with pytest.raises(ValueError, match="至少一年"):
        ss.summarize(raw, 5, "full", ["base"])
    raw["offsets"][0]["start"] = raw["offsets"][1]["start"]
    with pytest.raises(ValueError, match="起点"):
        ss.summarize(raw, 5, "full", ["base"])


def test_missing_and_retained_scopes_never_pass_all_windows():
    state = {"market": "cn", "asOf": "2026-09-03", "id": 1}
    v = {
        "asOf": state["asOf"],
        "retained": False,
        "tests": {h: {"checks": {"gain": True, "base": True}} for h in ("5", "63")},
    }
    scopes = {k: deepcopy(v) for k in ss.WINDOWS}
    assert all(ss.report(state, scopes)["passed"].values())
    scopes["recent"]["retained"] = True
    assert not any(ss.report(state, scopes)["passed"].values())
    del scopes["recent"]
    assert not any(ss.report(state, scopes)["passed"].values())


def test_only_explicit_completed_session_jobs_publish_research(store):
    pytest.importorskip("lightgbm")
    seed(store, "us", count=35, sessions=1230)
    state = calculate(store, Client(), "us", mode="cached", now=NOW, publish=False)
    state["id"] = store.publish(state, [])
    before = dump(store.latest("us"))
    assert ss.read(store, state) is None
    steps = []
    out = ss.build(store, state, Client(), lambda *a: steps.append(a[-1]))
    assert sorted(steps) == steps
    assert list(out["scopes"]) == ["wide"] and out["note"]
    assert not any(out["passed"].values())
    assert dump(store.latest("us")) == before
    got = ss.read(store, state)
    assert "priceKey" not in got and not got["stale"]
    assert ss.read(store, {**state, "priceKey": "new"})["stale"]
    assert not ss.read(store, {**state, "id": state["id"] + 1})["stale"]
    for h in (5, 63):
        row = got["scopes"]["wide"]["tests"][str(h)]
        assert len(row["offsets"]) == h
        assert row["pool"]["seen"] > 0
        assert row["arms"]["base"]["five"]["changes"]["stress"]["fund"] is None
    client = Client()

    def stop(*args):
        if "组合重放" in args[0]:
            client.stop.set()

    with pytest.raises(Cancelled):
        ss.build(store, state, client, stop)
    with pytest.raises(FeedError, match="收盘行情"):
        ss.build(store, {**state, "coverage": {"provisional": True}}, Client(), lambda *_: None)
    with pytest.raises(FeedError, match="版本已变化"):
        ss.build(store, {**state, "id": state["id"] + 1}, Client(), lambda *_: None)
    assert ss.read(store, state) == got
