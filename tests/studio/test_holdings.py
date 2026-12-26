from copy import deepcopy

import pytest
from fixtures_market import NOW, seed
from rl_quant_trading.studio import engine, holdings
from rl_quant_trading.studio.net import Client
from rl_quant_trading.studio.plans import defaults, allocate, size
from rl_quant_trading.studio.portfolio import overview
from rl_quant_trading.studio.views import Workspace
from test_plans import plan


def inputs():
    stock = plan()
    name = stock["symbol"]
    data = {
        "market": "cn",
        "asOf": stock["asOf"],
        "id": 1,
        "rows": {
            name: {
                "name": "模拟企业",
                "sector": stock["sector"],
                "symbol": name,
                "quote": {"price": 10, "amount": 200000, "date": stock["asOf"]},
            }
        },
        "diagnostics": {"5": {}, "63": {}},
        "candidates": {
            "5": [stock, plan("600002.SH"), plan("600003.SH", sector="新行业")],
            "63": [],
        },
    }
    payload = {"id": 1, "market": "cn", "symbol": name, "shares": 1500, "basis": 8, "stressPct": 10}
    return data, payload


def test_existing_position_uses_budget_risk_and_industry_limit(store):
    data, add = inputs()
    holdings.save(store, data, add)
    prefs = defaults()
    inv = holdings.evaluate(data, prefs, store.holdings("cn"))
    assert inv["items"][0]["pnl"] == 3000 and inv["items"][0]["profitRate"] == 0.25
    assert inv["availableRisk"] == 500 and inv["free"] == 85000
    groups = allocate(data, prefs, NOW, inventory=inv)
    assert groups["5"]["budget"] == 29750
    assert groups["63"]["budget"] == 55250
    first = groups["5"]["items"][0]
    assert first["symbol"] == "600002.SH" and 0 < first["sizing"]["cost"] <= 5000
    assert groups["5"]["loss"] <= 500
    assert size(data["candidates"]["5"][0], prefs, inventory=inv)["shares"] == 0
    stats = overview(store, data, groups, prefs, inventory=inv)
    assert stats["loss"] <= stats["cap"] and stats["sectors"][0]["cost"] <= stats["sectorCap"]
    assert stats["cash"] == round(85000 - first["sizing"]["cost"], 2)
    assert not store.holdings("hk")


def test_missing_or_stale_price_and_removed_symbol_freeze_additions(store):
    data, add = inputs()
    holdings.save(store, data, add)
    prefs = defaults()
    stale = deepcopy(data)
    stale["rows"][add["symbol"]]["quote"]["date"] = "2026-12-01"
    for snapshot in (stale, {**data, "rows": {}}):
        inv = holdings.evaluate(snapshot, prefs, store.holdings("cn"))
        assert inv["missing"] == 1 and inv["free"] == 0
        groups = allocate(snapshot, prefs, NOW, inventory=inv)
        assert not any(x["sizing"]["shares"] for x in groups["5"]["items"])
        assert overview(store, snapshot, groups, prefs, inventory=inv)["cash"] is None
    holdings.save(
        store,
        snapshot,
        {"symbol": add["symbol"], "version": inv["items"][0]["version"], "remove": True},
    )
    assert store.holdings("cn") == []


def test_edit_conflict_and_old_snapshot_rejected(store):
    data, add = inputs()
    holdings.save(store, data, add)
    with pytest.raises(ValueError):
        holdings.save(store, data, add)
    edit = {**add, "version": store.holdings("cn")[0]["version"], "shares": 2000}
    holdings.save(store, data, edit)
    for invalid in (edit, {**edit, "remove": True}, {**edit, "id": 0}):
        with pytest.raises(ValueError):
            holdings.save(store, data, invalid)
    assert store.holdings("cn")[0]["shares"] == 2000


@pytest.mark.parametrize(
    "values",
    [
        {"shares": 0},
        {"shares": True},
        {"shares": 0.1},
        {"basis": 0},
        {"stressPct": float("nan")},
        {"shares": -1},
        {"stressPct": 120},
    ],
)
def test_validate_position(store, values):
    data, add = inputs()
    with pytest.raises(ValueError):
        holdings.save(store, data, {**add, **values})
    assert not store.holdings("cn")


def test_workspace_separate_markets_and_user_records(store):
    seed(store, "us", count=16, sessions=420)
    state = engine.calculate(store, Client(), "us", mode="cached", now=NOW, publish=False)
    version = store.publish(state, [])
    app = Workspace(store)
    symbol = next(iter(state["ratings"]["5"]))
    app.mutate(
        "holding",
        {
            "market": "us",
            "id": version,
            "shares": 10.25,
            "basis": None,
            "symbol": symbol,
            "stressPct": 4.5,
        },
    )
    result = app.home(now=NOW)["markets"]["us"]
    assert result["holdings"]["items"][0]["pnl"] is None
    assert result["portfolio"]["cash"] < defaults()["budget"]["us"]
    assert app.detail("us", symbol, now=NOW)["plans"]["5"]["sizing"]["shares"] == 0
    assert not app.journal(now=NOW) and not store.watches()
    assert not store.get("settings", "all")
