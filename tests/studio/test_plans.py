from copy import deepcopy
from datetime import datetime, timedelta

import numpy as np
import pytest

from fixtures_market import NOW
from rl_quant_trading.studio.journal import review
from rl_quant_trading.studio.markets import MARKETS
from rl_quant_trading.studio.plans import (
    allocate,
    defaults,
    diagnostic,
    preferences,
    price_levels,
    size,
)


def plan(symbol="600001.SH", m="cn", h=5, lot=100, sector="测试行业"):
    return dict(
        asOf="2026-12-25",
        entry="2026-12-28",
        opening="2026-12-28T09:30:00+08:00",
        expires="2027-01-04",
        market=m,
        symbol=symbol,
        issuer=symbol,
        sector=sector,
        horizon=h,
        costBps=30,
        lot=lot,
        scale=1,
        blockers=[],
        price=10.0,
        levels={"low": 9.8, "high": 10.3, "invalid": 9.3, "review": 11.6, "lossPerShare": 1.031},
        sizing={"shares": 300},
    )


@pytest.mark.parametrize("m", MARKETS)
@pytest.mark.parametrize("h", [5, 63])
def test_order_of_bands_and_cost_reserve(h, m):
    mk = MARKETS[m]
    r = price_levels(mk, h, 21.45, {"atr": 0.025})
    assert 0 < r["invalid"] < r["low"] < 21.45 < r["high"] < r["review"]
    assert r["lossPerShare"] > r["high"] - r["invalid"]
    assert r["risk"] > 0


@pytest.mark.parametrize(
    "symbol,m,lot,step",
    [
        ("600001.SH", "cn", 100, 100),
        ("688981.SH", "cn", 200, 1),
        ("920982.BJ", "cn", 100, 1),
        ("00700.HK", "hk", 200, 200),
        ("ABC", "us", 1, 1),
    ],
)
def test_sizes_respect_risk_lots_and_cap(symbol, m, lot, step):
    p = plan(symbol, m, lot=lot)
    for risk in (0.1, 0.25, 0.5, 1, 1.5):
        prefs = defaults()
        prefs["riskPct"] = risk
        a = size(p, prefs, remaining=4600)
        assert a["cost"] <= min(4600, prefs["budget"][m] * prefs["maxPct"] / 100)
        assert a["loss"] <= a["riskBudget"] + 0.005
        assert a["shares"] == 0 or a["shares"] >= lot
        assert a["shares"] % step == 0
        assert a["step"] == step


def test_unaffordable_blocked_excluded_or_expired_is_observation_only():
    p = plan()
    prefs = defaults()
    prefs["budget"]["cn"] = 100
    assert not size(p, prefs)["shares"]
    assert not size(p, defaults(), expired=True)["shares"]
    assert not size({**p, "blockers": ["暂停"]}, defaults())["shares"]
    prefs = defaults()
    prefs["skipSectors"] = [p["sector"]]
    assert not size(p, prefs)["shares"]


def test_dual_horizon_allocation_is_cash_bounded_and_diverse():
    candidates = {
        str(h): [plan(f"{600000 + i}.SH", h=h, sector=f"行业{i % 8}") for i in range(30)]
        for h in (5, 63)
    }
    data = {"market": "cn", "candidates": candidates, "diagnostics": {"5": {}, "63": {}}}
    for short in (0, 10, 35, 60, 100):
        prefs = {**defaults(), "shortPct": short}
        alloc = allocate(data, prefs, NOW)
        saved = [item["issuer"] for x in alloc.values() for item in x["items"]]
        assert len(set(saved)) == len(saved)
        assert sum(x["budget"] for x in alloc.values()) == prefs["budget"]["cn"]
        for batch in alloc.values():
            assert len(batch["items"]) <= 5
            assert len({x["sector"] for x in batch["items"]}) == len(batch["items"])
            assert sum(x["sizing"]["cost"] for x in batch["items"]) <= batch["budget"] + 0.001


@pytest.mark.parametrize(
    "bad",
    [
        {"budget": {"us": -1}},
        {"budget": {"hk": True}},
        {"shortPct": None},
        {"riskPct": float("nan")},
        {"maxPct": 26},
        {"skipSectors": ["A", 1]},
        [],
    ],
)
def test_risk_preference_rejects_invalid_numbers(bad):
    with pytest.raises(ValueError):
        preferences(bad)


def test_opening_retires_amounts_without_promoting_observations_or_swapping_horizons():
    candidates = {
        str(h): [plan(f"{600000 + i}.SH", h=h, sector=f"行业{i}") for i in range(15)]
        for h in (5, 63)
    }
    # An unaffordable first slot and a long-only block used to replace
    # funded names as soon as the entire market opened.
    candidates["63"][0]["lot"] = 1_000_000
    candidates["63"][1]["blockers"] = ["观察"]
    snapshot = {"market": "cn", "candidates": candidates, "diagnostics": {"5": {}, "63": {}}}
    backup = deepcopy(snapshot)
    opening = datetime.fromisoformat(candidates["63"][0]["opening"])
    prefs = defaults()
    before = allocate(snapshot, prefs, opening - timedelta(microseconds=1))
    assert before["63"]["items"][0]["symbol"] == "600002.SH"
    assert before["63"]["loss"] > 0 and before["63"]["remaining"] < before["63"]["budget"]
    for now in (opening, opening + timedelta(hours=4), opening + timedelta(days=1)):
        after = allocate(snapshot, prefs, now)
        for h in ("63", "5"):
            group = after[h]
            old = before[h]["items"]
            assert [p["symbol"] for p in group["items"]] == [p["symbol"] for p in old]
            assert group["remaining"] == group["budget"] and group["loss"] == 0
            for p in group["items"]:
                info = p["sizing"]
                assert info["limitLabel"] == "已过期"
                assert all(
                    info[k] == 0 for k in ("shares", "loss", "cost", "exposure", "riskBudget")
                )
    assert snapshot == backup
    prefs["skipSectors"] = ["行业2"]
    assert all(p["sector"] != "行业2" for p in allocate(snapshot, prefs, opening)["63"]["items"])


def test_mixed_dates_do_not_restore_expired_slots():
    old = plan("600002.SH", h=63)
    fresh = dict(plan(h=5), opening="2026-12-29T09:30:00+08:00")
    snapshot = {
        "market": "cn",
        "candidates": {"63": [old], "5": [fresh]},
        "diagnostics": {"5": {}, "63": {}},
    }
    at = datetime.fromisoformat(old["opening"])
    result = allocate(snapshot, defaults(), at)
    assert result["5"]["items"][0]["sizing"]["shares"] > 0
    assert result["63"]["items"][0]["sizing"]["shares"] == 0


def test_adverse_diagnostics_reduce_simulation_risk():
    assert diagnostic({"test": {"periods": 0}, "selected": "rule"})["scale"] == 0
    baseline = {"return": 0.04, "stressed": -0.02, "drawdown": -0.15, "ic": -0.03}
    d = diagnostic(
        {
            "test": {"periods": 7, "index": {"return": 0.2}, "metrics": {"rule": baseline}},
            "selected": "rule",
        }
    )
    assert d["scale"] < 1 and len(d["notes"]) == 4


def _prices():
    return np.array(
        [
            [20261225, 9.9, 10.1, 9.8, 10, 1000, 10],
            [20261228, 10, 10.1, 9, 9.2, 1000, 9.2],
            [20261229, 9.2, 10.6, 9, 10.5, 1000, 10.5],
            [20261230, 10.5, 11, 10, 11, 1000, 11],
            [20261231, 11, 12, 11, 12, 1000, 12],
            [20270104, 12, 13, 11, 11.5, 1000, 11.5],
            [20270105, 11.5, 100, 11, 100, 1000, 100],
        ]
    )


def test_journal_has_no_lookahead_or_fake_stop_fill():
    p = plan()
    series = _prices()
    assert review(p, NOW.isoformat(), series, NOW)["state"] == "pending"
    after = NOW + timedelta(days=4)
    r = review(p, NOW.isoformat(), series, after)
    assert r["state"] == "active" and r["last"] == "2026-12-30"
    assert r["reviewOn"] is None and r["invalidOn"] == "2026-12-28"
    assert r["return"] == pytest.approx(1.1 * 0.997 - 1)
    r = review(p, NOW.isoformat(), series, NOW + timedelta(days=14), series)
    assert r["state"] == "complete" and r["sessions"] == 5 and r["last"] == "2027-01-04"
    assert r["reviewOn"] == "2026-12-31"
    assert r["return"] == pytest.approx(1.15 * 0.997 - 1)
    assert r["index"] == pytest.approx(0.15)


def test_late_save_missing_bar_or_price_gap_never_counted():
    p = plan()
    series = _prices()
    after = NOW + timedelta(days=13)
    assert review(p, after.isoformat(), series, after)["state"] == "late"
    assert review(p, NOW.isoformat(), np.delete(series, 1, axis=0), after)["state"] == "missing"
    series[1, 1] = 11
    assert review(p, NOW.isoformat(), series, after)["state"] == "missed"
    series[0, 4] = 4
    assert review(p, NOW.isoformat(), series, after)["state"] == "adjusted"


def test_changed_ratio_at_open_and_known_ex_date_require_review():
    data = _prices()
    p = plan()
    clock = NOW + timedelta(days=14)
    data[0, 6] *= 0.98
    changed = review(p, NOW.isoformat(), data, clock)
    assert changed["state"] == "adjusted" and "gain" not in changed
    data[1, 6] *= 0.98
    # A later corporate action is already reflected in the adjusted series.
    assert review(p, NOW.isoformat(), data, clock)["return"] == pytest.approx(
        11.5 / 0.98 / 10 * 0.997 - 1
    )
    p["events"] = [{"kind": "exDate", "day": "2026-12-29"}]
    assert review(p, NOW.isoformat(), _prices(), clock)["state"] == "complete"
    p["events"][0]["day"] = "2026-12-28"
    assert review(p, NOW.isoformat(), _prices(), clock)["state"] == "adjusted"


def test_saved_plan_and_first_signal_are_immutable(store):
    before = plan()
    after = deepcopy(before)
    after["levels"]["high"] = 999
    first = store.save_plan("cn", before)
    assert store.save_plan("cn", after) == first
    assert store.saved()[0]["payload"] == before
    assert store.change_plan(first, "archived", "note")
    assert store.saved()[0]["note"] == "note"
    for i in range(5):
        store.publish(
            {"market": "cn", "asOf": before["asOf"], "test": i}, [before if not i else after]
        )
    assert store.signals("cn")[0]["levels"] == before["levels"]
    with pytest.raises(ValueError):
        store.publish({"market": "cn", "asOf": "2025-01-01"}, [])
    assert store.latest("cn")["test"] == 4
    with store.db() as con:
        assert con.execute("SELECT COUNT(*) FROM snapshots").fetchone()[0] == 3
