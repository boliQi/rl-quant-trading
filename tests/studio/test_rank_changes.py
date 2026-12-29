"""Exercise both saved rank snapshots and the stock-level change calculation."""

from __future__ import annotations

import json
from datetime import date, datetime, time, timedelta

import pytest

from rl_quant_trading.studio import rank_changes, store
from rl_quant_trading.studio.markets import HORIZONS, MARKETS

CN = MARKETS["cn"]
FRIDAY = date(2026, 12, 25)
MONDAY = CN.shift(FRIDAY, 1)
TUESDAY = CN.shift(MONDAY, 1)
SYMBOLS = [f"{i:06}.SZ" for i in range(1, 26)]


def ready(day):
    return CN.close(day) + timedelta(minutes=45)


def insert(db, monkeypatch, day, names, *, when=None, method="blend", revision="r1"):
    monkeypatch.setattr(store, "stamp", lambda: (when or ready(day)).isoformat())
    items = {}
    ratings = {}
    rankings = []
    for symbol in names:
        items[symbol] = {
            "sector": "industry",
            "private": "ignored",
            "quote": {"price": 5, "prev": 6, "date": str(day)},
        }
    for h in HORIZONS:
        order = names if h == 5 else list(reversed(names))
        ratings[str(h)] = {
            symbol: {
                "rank": i,
                "private": "ignored",
                "comparison": {"method": method, "places": {method: (len(names) + 1 - i) * 3}},
            }
            for i, symbol in enumerate(order, 1)
        }
        entry = CN.shift(day, 1)
        rankings.append(
            {
                "market": "cn",
                "horizon": h,
                "day": str(day),
                "entry": str(entry),
                "expires": str(CN.shift(day, h)),
                "method": method,
                "opening": datetime.combine(entry, time(9, 30), CN.tz).isoformat(),
            }
        )
    snapshot = {
        "market": "cn",
        "asOf": str(day),
        "revision": revision,
        "mode": "daily",
        "coverage": {"rated": len(names)},
        "ratings": ratings,
        "rows": items,
    }
    snapshot["id"] = db.publish(snapshot, [], rankings=rankings)
    return snapshot


def test_pool_changes_keep_unknowns_distinct(tmp_path, monkeypatch):
    db = store.Store(tmp_path)
    old = SYMBOLS[:23]
    insert(db, monkeypatch, FRIDAY, old)
    names = [SYMBOLS[24], *SYMBOLS[2:23]]
    names[4], names[8] = names[8], names[4]
    state = insert(db, monkeypatch, MONDAY, names)
    for h in HORIZONS:
        view = rank_changes.read(db, state, h, now=ready(MONDAY))
        assert "private" not in json.dumps(view)
        result = view["report"]
        assert result["day"] == str(FRIDAY) and result["distance"] == 1
        assert [result[k] for k in ("before", "after", "shared")] == [23, 22, 21]
        x, y = (old, names) if h == 5 else (old[::-1], names[::-1])
        for kind, first, last in (("composite", x, y), ("price", x[::-1], y[::-1])):
            a = [s for s in first if s in last]
            b = [s for s in last if s in first]
            for code in set(old) | set(names):
                assert result[kind][code] == [
                    v.index(code) + 1 if code in v else None for v in (first, last, a, b)
                ]


def test_compare_first_preopen_vs_latest_never_same_day(tmp_path, monkeypatch):
    db = store.Store(tmp_path)
    insert(db, monkeypatch, FRIDAY, SYMBOLS)
    insert(db, monkeypatch, FRIDAY, SYMBOLS[::-1], when=ready(FRIDAY) + timedelta(minutes=20))
    insert(db, monkeypatch, MONDAY, SYMBOLS[::-1])
    s = insert(db, monkeypatch, TUESDAY, SYMBOLS, revision="r2")
    prev = rank_changes.read(db, s, 5, now=ready(TUESDAY))["report"]
    assert prev["days"] == [str(MONDAY), str(FRIDAY)]
    assert prev["oldVersion"] and prev["composite"][SYMBOLS[0]] == [25, 1, 25, 1]
    alternative = rank_changes.read(db, s, 5, str(FRIDAY), now=ready(TUESDAY))["report"]
    assert alternative["distance"] == 2 and alternative["composite"][SYMBOLS[0]] == [1, 1, 1, 1]
    assert alternative["created"] == ready(FRIDAY).isoformat()
    with pytest.raises(ValueError, match="找不到"):
        rank_changes.read(db, s, 5, str(TUESDAY), now=ready(TUESDAY))


def test_changed_method_and_changed_listing_date(tmp_path, monkeypatch):
    db = store.Store(tmp_path)
    insert(db, monkeypatch, FRIDAY, SYMBOLS)
    s = insert(db, monkeypatch, MONDAY, SYMBOLS, method="momentum")
    s["rows"][SYMBOLS[3]]["listed"] = str(MONDAY)
    z = rank_changes.read(db, s, 63, now=ready(MONDAY))["report"]
    assert z["price"] is None and z["method"] is None
    assert z["relisted"] == [SYMBOLS[3]] and z["shared"] == 24
    assert z["composite"][SYMBOLS[3]] == [22, 22, None, None]
    assert z["composite"][SYMBOLS[0]] == [25, 25, 24, 24]


def test_respects_time_and_version(tmp_path, monkeypatch):
    db = store.Store(tmp_path)
    insert(db, monkeypatch, FRIDAY, SYMBOLS, when=ready(MONDAY))
    s = insert(db, monkeypatch, MONDAY, SYMBOLS)
    assert rank_changes.read(db, s, 5, now=ready(MONDAY))["reason"] == "first"
    t = insert(db, monkeypatch, TUESDAY, SYMBOLS)
    assert (
        rank_changes.read(db, t, 5, now=ready(TUESDAY) - timedelta(seconds=1))["reason"]
        == "partial"
    )
    for h in (True, 5.0, 10, "63"):
        with pytest.raises(ValueError, match="周期"):
            rank_changes.read(db, t, h, now=ready(TUESDAY))
    t["coverage"]["provisional"] = True
    assert rank_changes.read(db, t, 5, now=ready(TUESDAY))["reason"] == "partial"
    t["coverage"]["provisional"] = False
    insert(db, monkeypatch, TUESDAY, SYMBOLS[::-1])
    with pytest.raises(ValueError, match="版本"):
        rank_changes.read(db, t, 5, now=ready(TUESDAY))


def test_bad_previous_ranks_and_missing_current_prices(tmp_path, monkeypatch):
    db = store.Store(tmp_path)
    insert(db, monkeypatch, FRIDAY, SYMBOLS)
    s = insert(db, monkeypatch, MONDAY, SYMBOLS)
    batch = rank_changes.rank_groups._select(db, CN, 5, ready(MONDAY), str(FRIDAY), "")[0]
    batch["stocks"][SYMBOLS[0]][3] = 2
    s["ratings"]["5"][SYMBOLS[0]]["comparison"]["places"] = None
    assert rank_changes.compare(s, batch, 5)["price"] is None
    batch["stocks"][SYMBOLS[0]][2] = 2
    with pytest.raises(ValueError, match="名次"):
        rank_changes.compare(s, batch, 5)
    s["rows"][SYMBOLS[0]]["quote"]["date"] = str(FRIDAY)
    assert rank_changes.read(db, s, 5, now=ready(MONDAY))["reason"] == "partial"
