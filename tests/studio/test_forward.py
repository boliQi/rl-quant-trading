from copy import deepcopy
from datetime import timedelta

import pytest

from fixtures_market import NOW
from test_plans import _prices, plan
from rl_quant_trading.studio import store as storage
from rl_quant_trading.studio.forward import freeze, track
from rl_quant_trading.studio.markets import MARKETS


def origin(mode="daily", day="2026-12-25"):
    return {
        "market": "cn",
        "asOf": day,
        "revision": "example",
        "mode": mode,
        "studies": {h: {"selected": "rolling"} for h in ("5", "63")},
        "risk": {"state": "平稳"},
        "coverage": {"rated": 42},
    }


def slate():
    p = {**plan(), "name": "模拟"}
    p["sizing"] = {"shares": 100, "reason": ""}
    b = {"items": [p], "diagnostic": {"notes": []}, "budget": 10000}
    return {"5": b, "63": {**b, "items": []}}


def test_editions_lock_first_preopen_market_view(store, monkeypatch):
    monkeypatch.setattr(storage, "stamp", lambda: NOW.isoformat())
    data = origin()
    groups = slate()
    assert not freeze(origin("inspect"), groups)
    first = freeze(data, groups)
    initial = store.publish(data, [], editions=first)
    update = deepcopy(first)
    update[0]["budget"] = 9000000
    store.publish(data, [], editions=update)
    record = store.editions("cn", 5)[0]
    assert record["budget"] == 10000 and record["id"] == initial
    monkeypatch.setattr(storage, "stamp", lambda: (NOW + timedelta(days=5)).isoformat())
    late = origin(day="2026-12-28")
    store.publish(late, [], editions=freeze(late, slate()))
    assert len(store.editions("cn", 5)) == len(store.editions("cn", 63)) == 1
    assert track(store, "cn", 5, NOW)["rows"][0]["state"] == "pending"
    with pytest.raises(ValueError):
        store.publish(late, [], editions=first)


def test_forward_paper_uses_original_cash_and_no_early_full_period_return(store, monkeypatch):
    monkeypatch.setattr(storage, "stamp", lambda: NOW.isoformat())
    data = origin()
    store.publish(data, [], editions=freeze(data, slate()))
    late = NOW + timedelta(days=21)
    gaps = track(store, "cn", 5, late)
    assert gaps["gaps"] == 1 and gaps["mean"] is None
    bars = _prices()
    store.write_bars("cn", "600001.SH", "fixture", bars)
    # A missing index must not silently replace a comparable observation with zero.
    assert track(store, "cn", 5, late)["mean"] is None
    store.write_bars("cn", MARKETS["cn"].benchmark, "fixture", bars)
    live = track(store, "cn", 5, NOW + timedelta(days=4))
    assert live["rows"][0]["state"] == "active" and live["matured"] == 0 and live["mean"] is None
    final = track(store, "cn", 5, late)
    assert final["mean"] == pytest.approx((11.5 * 0.997 - 10) * 100 / 10000)
    assert final["index"] == pytest.approx(0.15 * 10 * 100 / 10000)
    assert final["rows"][0]["items"][0]["review"]["sessions"] == 5
    assert final["triggered"] == final["matched"] == 1
    missed = bars.copy()
    missed[1, 1] = 10.6
    store.write_bars("cn", "600001.SH", "fixture", missed)
    empty = track(store, "cn", 5, late)
    assert empty["cash"] == 1 and empty["mean"] == empty["index"] == 0


def test_nonoverlap_grid_uses_expected_expiry_despite_unfilled_periods(store, monkeypatch):
    for day in ["2026-12-25", "2026-12-28", "2027-01-04"]:
        monkeypatch.setattr(storage, "stamp", lambda day=day: day + "T20:10:00+08:00")
        data = origin(day=day)
        b = slate()
        b["5"]["items"] = []
        store.publish(data, [], editions=freeze(data, b))
    results = track(store, "cn", 5, NOW + timedelta(days=32))
    assert results["matched"] == results["cash"] == 2
    assert results["mean"] == 0
    assert [r["independent"] for r in results["rows"]] == [True, False, True]
    with pytest.raises(ValueError):
        track(store, "uk", 5, NOW)
