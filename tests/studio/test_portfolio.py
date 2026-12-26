from collections import Counter

import numpy as np
import pytest

from fixtures_market import NOW, histories
from test_plans import plan
from rl_quant_trading.studio.markets import MARKETS
from rl_quant_trading.studio.plans import defaults, preferences, allocate
from rl_quant_trading.studio.portfolio import _stats, overview


@pytest.mark.parametrize("cap,industry", [(0.1, 1), (0.5, 5), (2, 20), (4, 15), (10, 30)])
def test_aggregate_limits_protect_both_time_frames(cap, industry):
    prefs = preferences({"sectorPct": industry, "riskCapPct": cap, "riskPct": 2, "maxPct": 25})
    value = prefs["budget"]["us"]
    data = {
        "market": "us",
        "diagnostics": {"5": {}, "63": {}},
        "candidates": {
            str(h): [plan(f"X{i + h * 100}", "us", h, 1, f"SECTOR{i % 6}") for i in range(10)]
            for h in [5, 63]
        },
    }
    groups = allocate(data, prefs, NOW)
    all_items = [p for group in groups.values() for p in group["items"]]
    totals = Counter()
    for p in all_items:
        totals[p["sector"]] += p["sizing"]["cost"]
    assert max(totals.values()) <= industry * value / 100 + 0.001
    assert sum(p["sizing"]["loss"] for p in all_items) <= cap * value / 100 + 0.001
    assert sum(totals.values()) <= value
    assert sum(p["sizing"]["shares"] for p in all_items) > 0
    for k in ["riskCapPct", "sectorPct"]:
        with pytest.raises(ValueError):
            preferences({k: 0})


def test_risk_assessment_no_future_bars_no_bridge_or_partial_pairs():
    mk = MARKETS["us"]
    hist = histories("us", 2, 150)
    hist["SIM1"] = hist["SIM0"].copy()
    items = [plan("SIM0", "us", 5, 1), plan("SIM1", "us", 63, 1)]
    for p in items:
        p["sizing"]["shares"] = 10
    through = int(hist["SIM1"][-10, 0])
    ref = _stats(hist, items, mk.benchmark, through, 2000)
    assert ref["samples"] == 126 and len(ref["pairs"]) == 1
    assert ref["pairs"][0]["rho"] == 1 and ref["vol"] > 0
    hist["SIM0"][-9:, 6] *= 13
    assert ref == _stats(hist, items, mk.benchmark, through, 2000)
    hist["SIM0"] = np.delete(hist["SIM0"], 50, axis=0)
    assert _stats(hist, items, mk.benchmark, through, 2000)["samples"] == 124
    hist["SIM1"] = hist["SIM1"][-65:]
    limited = _stats(hist, items, mk.benchmark, through, 2000)
    assert limited["samples"] < 60 and limited["beta"] is limited["vol"] is None
    assert not limited["pairs"]


def test_empty_and_funded_portfolio_reserve_cash_and_costs(store):
    data = {
        "market": "us",
        "asOf": "2026-12-24",
        "diagnostics": {"5": {}, "63": {}},
        "candidates": {"5": [plan("SIM0", "us", 5, 1)], "63": [plan("SIM1", "us", 63, 1)]},
    }
    for symbol, values in histories("us", 2, 150).items():
        store.write_bars("us", symbol, "fixture", values)
    prefs = defaults()
    found = overview(store, data, allocate(data, prefs, NOW), prefs)
    assert found["cost"] + found["cash"] == pytest.approx(prefs["budget"]["us"])
    assert found["cost"] == pytest.approx(found["notional"] + found["costReserve"], abs=0.01)
    assert found["cap"] >= found["loss"] > 0
    assert found["sectors"][0]["cost"] <= found["sectorCap"]
    prefs["budget"]["us"] = 0
    empty = overview(store, data, allocate(data, prefs, NOW), prefs)
    assert empty["count"] == empty["cost"] == empty["cash"] == empty["loss"] == 0
    assert empty["stats"]["samples"] == 0 and empty["watch"] == 2
