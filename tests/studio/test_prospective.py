from datetime import date, datetime, time, timedelta
import copy

import numpy as np
import pytest

from fixtures_market import NOW, seed
from rl_quant_trading.studio import engine, prospective as log
from rl_quant_trading.studio import store as data
from rl_quant_trading.studio.markets import MARKETS, date_id
from rl_quant_trading.studio.net import Client

US = MARKETS["us"]


def batch(day):
    opening = US.shift(day, 1)
    symbols = [f"S{i:02d}" for i in range(10)]
    return {
        "market": "us",
        "horizon": 5,
        "day": str(day),
        "entry": str(opening),
        "opening": datetime.combine(opening, time(9, 30), US.tz).isoformat(),
        "expires": str(US.shift(day, 5)),
        "cost": 15,
        "extra": 20,
        "method": "blend",
        "universe": 20,
        "top": {"blend": symbols, "rule": symbols[::-1]},
        "pool": {s: {"price": 100.0, "name": s, "limit": None} for s in symbols},
    }


def publish(store, monkeypatch, b, *, when=None, mode="daily", early=False):
    if when is None:
        when = datetime.fromisoformat(b["opening"]) - timedelta(hours=6)
    monkeypatch.setattr(data, "stamp", lambda: when.isoformat())
    snap = {
        "market": "us",
        "asOf": b["day"],
        "mode": mode,
        "revision": "v1",
        "coverage": {"provisional": early},
    }
    store.publish(snap, [], rankings=[b])


def test_first_list_immutable_no_lookback_and_no_early_quotes(store, monkeypatch):
    b = batch(date(2026, 11, 2))
    publish(store, monkeypatch, b, early=True)
    publish(store, monkeypatch, b, mode="inspect")
    publish(store, monkeypatch, b, when=datetime.fromisoformat(b["opening"]))
    assert log.records(store, "us", 5, "2026-12-24") == []
    publish(store, monkeypatch, b)
    changed = copy.deepcopy(b)
    changed["top"]["blend"].reverse()
    publish(store, monkeypatch, changed)
    saved = log.records(store, "us", 5, "2026-12-24")
    assert len(saved) == 1
    assert saved[0]["top"] == b["top"]
    assert log.records(store, "us", 5, "2026-10-30") == []
    assert log.records(store, "us", 63, "2026-12-24") == []


def test_real_ledger_blocks_overlaps_gaps_and_unknown_exits(store, monkeypatch):
    first = date(2026, 10, 12)
    batches = [batch(US.shift(first, n)) for n in (0, 1, 5)]
    for b in batches:
        publish(store, monkeypatch, b)
    state = {"market": "us", "asOf": batches[0]["day"], "rows": {}, "coverage": {}}
    assert log.track(store, state, 5, now=NOW)["periods"][0]["status"] == "waiting"
    state["asOf"] = batches[0]["entry"]
    active = log.track(store, state, 5, now=NOW)
    assert active["periods"][0]["status"] == "active" and active["detail"] is None
    assert not active["selected"]["pool"]["S01"]["available"]
    state["rows"] = {"S01": {"listed": "2010-01-01"}, "S02": {"listed": "2026-10-13"}}
    fresh = log.track(store, state, 5, batches[0]["day"], now=NOW)
    assert fresh["selected"]["pool"]["S01"]["available"]
    assert not fresh["selected"]["pool"]["S02"]["available"]
    assert "available" not in log.records(store, "us", 5, state["asOf"])[0]["pool"]["S01"]
    state["rows"] = {}
    path = np.array(
        [[date_id(US.shift(first, n)), 100, 102, 98, 100, 2000, 100] for n in range(11)], float
    )
    index = path.copy()
    path[5, 6] = 109
    for code in batches[0]["pool"]:
        store.write_bars("us", code, "fixture", path)
    store.write_bars("us", US.benchmark, "fixture", index)
    state["asOf"] = batches[0]["expires"]
    state["coverage"]["provisional"] = True
    assert log.track(store, state, 5, now=NOW)["summary"] is None
    state["coverage"]["provisional"] = False
    result = log.track(store, state, 5, batches[0]["day"], now=NOW)
    assert result["count"] == 1 and result["missing"] == 0
    assert result["detail"]["methods"]["rule"]["net"] == pytest.approx(
        1.09 * (1 - 0.00075) / (1 + 0.00075) - 1
    )
    assert [r["independent"] for r in result["periods"]] == [True, False, True]
    state["asOf"] = batches[-1]["expires"]
    result = log.track(store, state, 5, now=NOW)
    assert result["count"] == 2
    assert result["summary"]["methods"]["blend"]["filled"] == 20
    assert result["summary"]["methods"]["rule"]["wins"] == 1
    # Keep the latest date (older writes are refused), omit the second opening.
    store.write_bars("us", "S08", "fixture", np.delete(path, 6, axis=0))
    result = log.track(store, state, 5, now=NOW)
    assert result["summary"] is None
    assert result["count"] == 1 and result["missing"] == 1 and result["detail"] is None
    with pytest.raises(ValueError):
        log.track(store, state, 10)
    with pytest.raises(ValueError):
        log.track(store, state, 5, "2026-01-01", now=NOW)


def test_incomplete_calendar_or_missing_exit_reference_blocks_pair():
    start = date(2026, 11, 23)
    trial = batch(start)
    path = np.array(
        [[date_id(US.shift(start, n)), 100, 102, 98, 100, 10, 100] for n in range(6)], float
    )
    all_prices = {s: path for s in trial["pool"]} | {US.benchmark: path}
    assert log.resolve(trial, all_prices, {})
    for index in (np.delete(path, 3, axis=0), path.copy()):
        index[3, 0] -= 1
        assert log.resolve(trial, all_prices | {US.benchmark: index}, {}) is None
    trial["pool"]["S02"]["limit"] = 0.099
    assert log.resolve(trial, all_prices | {"S02": np.delete(path, 4, axis=0)}, {}) is None
    no_volume = path.copy()
    no_volume[-1, 5] = 0
    assert log.resolve(trial, all_prices | {"S03": no_volume}, {}) is None


def test_unfilled_order_keeps_cash_and_uncertain_exit_does_not_vanish():
    path = np.array(
        [
            [1, 100, 100, 100, 100, 10, 100],
            [2, 110, 110, 110, 110, 10, 110],
            [3, 88, 88, 88, 88, 10, 88],
        ],
        float,
    )
    frozen = {"price": 100, "limit": 0.099}
    assert log._security(path, frozen, 1, 2, 3, 30, 20) == (0.0, 0.0, False)
    path[1, 1] = 100
    assert log._security(path, frozen, 1, 2, 3, 30, 20) is None
    path[2, 6] = 115
    net, stress, filled = log._security(path, frozen, 1, 2, 3, 30, 20)
    assert filled and stress < net
    assert log._security(path, {"price": 105, "limit": None}, 1, 2, 3, 30, 20) is None


def test_new_and_cached_publication_freeze_only_the_initial_order(store, monkeypatch):
    pytest.importorskip("lightgbm")
    seed(store, "us", count=45, sessions=1230)
    monkeypatch.setattr(data, "stamp", lambda: NOW.isoformat())
    snap = engine.calculate(store, Client(), "us", mode="cached", now=NOW)
    saved = log.track(store, snap, 5, now=NOW)
    assert saved and not saved["count"] and saved["through"] == snap["asOf"]
    original = saved["selected"]
    assert len(original["top"]) == 7
    for k, syms in original["top"].items():
        assert len(set(syms)) == 10
        for i, s in enumerate(syms, 1):
            if s in snap["ratings"]["5"]:
                assert snap["ratings"]["5"][s]["comparison"]["places"][k] == i
    again = engine.calculate(store, Client(), "us", mode="cached", now=NOW)
    assert again["coverage"]["studyReused"]
    assert log.track(store, again, 5, now=NOW) == saved
    later = log.track(store, snap, 63, now=NOW)
    assert "pullback" not in later["selected"]["top"]
    assert later["selected"]["entry"] == original["entry"]
    assert later["selected"]["expires"] > original["expires"]
    stage = log.track(store, snap, 5, now=NOW, stages=True)
    assert stage["selected"]["top"]["primary"] == original["top"][original["method"]][:5]
    assert stage["selected"]["top"]["planned"] == [
        p["symbol"] for p in store.editions("us", 5)[0]["items"]
    ]
    assert not {"budget", "risk", "items", "shares"} & stage["selected"].keys()
    assert all(
        set(row) == {"name", "price", "limit", "available"}
        for row in stage["selected"]["pool"].values()
    )


def test_four_steps_share_candidates_and_leave_empty_slots_in_cash(store, monkeypatch):
    start = date(2026, 11, 23)
    b = batch(start)
    order = ["S01", "S03", "S02", "S04", "S00", "S05", "S06", "S07", "S08", "S09"]
    stocks = [
        {
            "symbol": s,
            "sector": "a" if s in {"S01", "S00"} else s,
            "issuer": "i" if s in {"S02", "S03"} else s,
        }
        for s in order
    ]
    snap = {
        "market": "us",
        "asOf": b["day"],
        "mode": "daily",
        "coverage": {},
        "revision": "r1",
        "ratings": {
            "5": {
                s: {
                    "checked": s != "S04",
                    "blockers": ["no"] if s == "S05" else [],
                    "comparison": {"method": "blend", "places": {"blend": i + 1}},
                }
                for i, s in enumerate(b["top"]["blend"])
            }
        },
        "candidates": {"5": stocks},
        "rows": b["pool"],
    }
    plans = {"5": {"items": [{"symbol": "S08", "sizing": {"shares": 0}}]}}
    grouped = log.stages(snap, [b], plans)
    frozen = grouped[0]
    assert frozen["reviewed"] == 8
    assert frozen["top"] == {
        "primary": ["S00", "S01", "S02", "S03", "S04"],
        "filtered": ["S00", "S02", "S06", "S07", "S08"],
        "composite": ["S01", "S03", "S06", "S07", "S08"],
        "planned": ["S08"],
    }
    when = datetime.fromisoformat(b["opening"])
    monkeypatch.setattr(data, "stamp", lambda: when.isoformat())
    store.publish(snap, [], comparisons=grouped)
    assert not log.records(store, "us", 5, b["day"], stages=True)
    when -= timedelta(hours=1)
    store.publish(snap, [], rankings=[b], comparisons=grouped)
    changed = copy.deepcopy(grouped)
    changed[0]["top"]["planned"] = []
    store.publish(snap, [], comparisons=changed)
    assert log.records(store, "us", 5, b["day"], stages=True)[0]["top"] == frozen["top"]
    assert log.records(store, "us", 5, b["day"])[0]["top"] == b["top"]
    path = np.array(
        [[date_id(US.shift(start, n)), 100, 101, 99, 100, 50, 100] for n in range(6)], float
    )
    path[-1, 6] = 110
    prices = {s: path for s in frozen["pool"]} | {US.benchmark: path}
    ret = log.resolve(frozen, prices, {})["methods"]
    assert ret["planned"]["net"] == pytest.approx(ret["primary"]["net"] / 5)
    assert log.resolve(changed[0], prices, {})["methods"]["planned"] == {
        "net": 0,
        "stress": 0,
        "filled": 0,
    }
    assert log.resolve(frozen, prices | {"S00": None}, {}) is None


def test_longer_checkpoints_use_fixed_names_and_recompute_overlaps(store, monkeypatch):
    start = date(2026, 10, 12)
    sample = []
    for offset in (0, 5, 10):
        b = batch(US.shift(start, offset))
        snap = {"market": "us", "asOf": b["day"], "mode": "daily", "revision": "r1", "coverage": {}}
        now = datetime.fromisoformat(b["opening"]) - timedelta(hours=1)
        monkeypatch.setattr(data, "stamp", lambda: now.isoformat())
        b["top"] = {"primary": b["top"]["blend"][:5]}
        b["pool"] = {s: b["pool"][s] for s in b["top"]["primary"]}
        b["slots"] = 5
        store.publish(snap, [], comparisons=[b])
        sample.append(b)
    first = sample[0]
    day = str(US.shift(start, 20))
    state = {"market": "us", "rows": {}, "asOf": day, "coverage": {}}
    seq = np.array(
        [[date_id(US.shift(start, i)), 100, 108, 98, 100, 1000, 100] for i in range(21)], float
    )
    store.write_bars("us", US.benchmark, "fixture", seq)
    seq[5, 6] = 101
    seq[10, 6] = 102
    seq[20, 6] = 106
    for code in first["pool"]:
        store.write_bars("us", code, "fixture", seq)
    normal = log.track(store, state, 5, first["day"], now=NOW, stages=True)
    longer = log.track(store, state, 5, first["day"], now=NOW, stages=True, holding=10)
    assert [v["independent"] for v in normal["periods"]] == [True, True, True]
    assert [v["independent"] for v in longer["periods"]] == [True, False, True]
    assert normal["selected"]["expires"] == longer["selected"]["originalExpiry"] == first["expires"]
    assert normal["selected"]["top"] == longer["selected"]["top"]
    assert (
        longer["detail"]["methods"]["primary"]["stress"]
        > normal["detail"]["methods"]["primary"]["stress"]
    )
    assert longer["count"] == 2 and normal["count"] == 3
    assert log.track(store, state, 5, first["day"], now=NOW, stages=True) == normal
    state["asOf"] = first["expires"]
    assert log.track(store, state, 5, now=NOW, stages=True, holding=10)["count"] == 0
    for stages, holding in [(False, 20), (True, 63), (True, 7)]:
        with pytest.raises(ValueError):
            log.track(store, state, 5, now=NOW, stages=stages, holding=holding)
