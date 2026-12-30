"""Pre-open versions stay fixed. No network on open, and no fill from a stale quote."""

from copy import deepcopy
from datetime import datetime, timedelta

import numpy as np
import pytest

from fixtures_market import NOW
from test_forward import origin, slate
from test_plans import _prices
from rl_quant_trading.studio import opening_review as opening, store as storage
from rl_quant_trading.studio.forward import freeze
from rl_quant_trading.studio.views import Workspace

ENTRY = datetime.fromisoformat("2026-12-28T09:30:00+08:00")
CODE = "600001.SH"


def publish(db, monkeypatch, updated=False):
    monkeypatch.setattr(storage, "stamp", lambda: NOW.isoformat())
    data, groups = origin(), slate()
    first = freeze(data, groups)
    v = db.publish(data, [], editions=first)
    if updated:
        changed = deepcopy(groups)
        p = changed["5"]["items"][0]
        p["sizing"]["shares"] = 0
        p["levels"]["high"] = 10.1
        p["symbol"] = "600002.SH"
        monkeypatch.setattr(storage, "stamp", lambda: (NOW + timedelta(minutes=2)).isoformat())
        v = db.publish(data, [], editions=freeze(data, changed))
    return opening.Reader(Workspace(db)), v


def quote(**extra):
    return {
        "date": "2026-12-28",
        "open": 10.2,
        "high": 10.4,
        "low": 9.2,
        "price": 9.9,
        "amount": 40000,
        "shares": 4000,
        "prev": 10.0,
        **extra,
    }


def first(r):
    return r["lists"]["first"]["items"][0]


def test_ex_date_notices_use_the_original_plan_and_skip_late_data(store, monkeypatch):
    monkeypatch.setattr(storage, "stamp", lambda: NOW.isoformat())
    data, groups = origin(), slate()
    plan = groups["5"]["items"][0]
    at = (NOW - timedelta(minutes=1)).isoformat()
    specimen = {
        "kind": "exDate",
        "day": "2026-12-28",
        "observed": at,
        "source": "公开日程",
        "symbol": CODE,
    }
    plan["events"] = [
        dict(specimen, day="2026-12-29"),
        dict(specimen, symbol="600002.SH"),
        dict(specimen, observed=ENTRY.isoformat()),
        dict(specimen, observed=at[:16]),
        dict(specimen, observed=""),
        specimen,
    ]
    version = store.publish(data, [], editions=freeze(data, groups))
    store.write_bars("cn", CODE, "fixture", _prices())
    monkeypatch.setattr(opening, "quotes", lambda *args: {CODE: quote()})
    reader = opening.Reader(Workspace(store))
    x = first(reader.read("cn", 5, version, now=ENTRY, refresh=True))
    assert x["exDate"] == dict(source="公开日程", observed=at, estimated=False)
    assert x["result"] == "adjusted" and x["open"] is None
    groups["5"]["items"][0]["events"] = []
    updated = store.publish(data, [], editions=freeze(data, groups))
    pair = reader.read("cn", 5, updated, now=ENTRY)
    assert first(pair)["exDate"] == x["exDate"]
    assert "exDate" not in pair["lists"]["latest"]["items"][0]


def test_legacy_schedule_recovery_is_bound_to_one_version(store, monkeypatch):
    monkeypatch.setattr(storage, "stamp", lambda: NOW.isoformat())
    data = origin()
    r = freeze(data, slate())
    store.publish(data, [], editions=r)
    data["schedule"] = {
        CODE: [dict(kind="exDate", day="2026-12-28", observed=NOW.isoformat(), estimated=True)]
    }
    updated = store.publish(data, [], editions=r)
    reader = opening.Reader(Workspace(store))
    pair = reader.read("cn", 5, updated, now=ENTRY)
    assert "exDate" not in first(pair)
    assert pair["lists"]["latest"]["items"][0]["exDate"]["estimated"]
    next_version = store.publish(data, [])
    changed = reader.read("cn", 5, next_version, now=ENTRY)
    assert "exDate" not in changed["lists"]["latest"]["items"][0]


def test_first_and_last_locked_slots_are_separate_and_no_account_fields(store, monkeypatch):
    reader, v = publish(store, monkeypatch, True)

    def no_network(*a):
        pytest.fail("unexpected external request")

    monkeypatch.setattr(opening, "quotes", no_network)
    before = reader.read("cn", 5, v, now=ENTRY - timedelta(seconds=1))
    assert before["source"] == "pending" and not before["online"]
    assert first(before)["funded"] and first(before)["result"] == "waiting"
    assert before["lists"]["latest"]["items"][0]["symbol"] == "600002.SH"
    assert not before["lists"]["latest"]["items"][0]["funded"]
    assert all(key not in str(before) for key in ["shares", "budget", "sizing"])
    with pytest.raises(ValueError, match="首次开盘当天"):
        reader.read("cn", 5, v, now=NOW, refresh=True)
    assert reader.read("cn", 5, v, now=ENTRY)["online"]
    assert first(reader.read("cn", 5, v, now=ENTRY))["result"] == "unread"
    data, groups = origin(), slate()
    monkeypatch.setattr(storage, "stamp", lambda: ENTRY.isoformat())
    v = store.publish(data, [], editions=freeze(data, groups))
    after = reader.read("cn", 5, v, now=ENTRY)
    assert before["lists"]["latest"]["version"] == after["lists"]["latest"]["version"]
    with pytest.raises(ValueError, match="首次开盘当天"):
        reader.read("cn", 5, v, now=ENTRY + timedelta(days=1), refresh=True)


def test_manual_read_is_bounded_cached_and_never_changes_first_edition(store, monkeypatch):
    reader, v = publish(store, monkeypatch, True)
    original = store.editions("cn", 5)
    calls = []

    def load(client, market, codes, entry):
        calls.append(codes)
        assert market.code == "cn" and str(entry) == "2026-12-28"
        return {code: quote() for code in codes}

    monkeypatch.setattr(opening, "quotes", load)
    with pytest.raises(ValueError, match="正在读取"):
        reader.read("cn", 5, v, refresh=True, busy=True, now=ENTRY)
    result = reader.read("cn", 5, v, refresh=True, now=ENTRY)
    assert result["source"] == "quote" and first(result)["inside"]
    assert first(result)["gap"] == pytest.approx(0.02)
    last = result["lists"]["latest"]["items"][0]
    assert not last["funded"] and last["result"] == "above"
    assert reader.read("cn", 5, v, now=ENTRY) == result
    assert reader.read("cn", 5, v, refresh=True, now=ENTRY + timedelta(minutes=1)) == result
    assert calls == [[CODE, "600002.SH"]]
    assert original == store.editions("cn", 5)
    assert not store.read_market("cn", {CODE})
    assert reader.read("cn", 63, v, now=ENTRY)["lists"]["first"]["items"] == []


@pytest.mark.parametrize(
    "changes,expected",
    [
        ({"date": "2026-12-25"}, "absent"),
        ({"open": 0}, "inactive"),
        ({"shares": None}, "inactive"),
        ({"amount": 0}, "inactive"),
        ({"high": 10.1}, "bad"),
        ({"low": 10.1}, "bad"),
        ({"prev": 9.3}, "adjusted"),
        ({"open": 9.8}, "inside"),
        ({"open": 10.3}, "inside"),
        ({"open": 9.7}, "below"),
        ({"open": 11.0, "high": 11.0}, "blocked"),
    ],
)
def test_quote_checks_and_inclusive_bounds(store, monkeypatch, changes, expected):
    reader, v = publish(store, monkeypatch)
    monkeypatch.setattr(opening, "quotes", lambda *args: {CODE: quote(**changes)})
    row = first(reader.read("cn", 5, v, now=ENTRY, refresh=True))
    assert row["result"] == expected
    if expected in {"absent", "inactive", "bad", "adjusted"}:
        assert row["open"] is row["inside"] is row["gap"] is None


def test_later_partial_or_conflicting_quote_cannot_silently_change_result(store, monkeypatch):
    reader, v = publish(store, monkeypatch)
    seq = iter([{CODE: quote()}, {}, {CODE: quote(open=10.1)}, {CODE: quote()}])
    monkeypatch.setattr(opening, "quotes", lambda *a: next(seq))

    def get(i):
        return first(reader.read("cn", 5, v, refresh=True, now=ENTRY + opening.COOLDOWN * i))

    assert get(0) == get(1)
    assert get(2)["result"] == get(3)["result"] == "conflict"


def test_daily_verification_uses_both_days_and_waits_for_publication(store, monkeypatch):
    reader, v = publish(store, monkeypatch)
    bars = _prices()
    store.write_bars("cn", CODE, "local", bars)
    later = ENTRY + timedelta(days=1)
    assert first(reader.read("cn", 5, v, now=later))["result"] == "absent"
    update = origin(day="2026-12-28")
    update["coverage"]["provisional"] = True
    v = store.publish(update, [])
    assert reader.read("cn", 5, v, now=later)["source"] != "daily"
    update["coverage"]["provisional"] = False
    v = store.publish(update, [])
    ready = reader.read("cn", 5, v, now=later)
    assert ready["source"] == "daily" and not ready["online"]
    assert first(ready)["open"] == 10
    update["rows"] = {CODE: {"quote": quote()}}
    v = store.publish(update, [])
    assert first(reader.read("cn", 5, v, now=later))["result"] == "conflict"
    bars[0, 6] = 8
    store.write_bars("cn", CODE, "local", bars)
    assert first(reader.read("cn", 5, v, now=later))["result"] == "adjusted"
    store.write_bars("cn", CODE, "local", bars[1:])
    assert first(reader.read("cn", 5, v, now=later))["result"] == "adjusted"


def test_lookup_rejects_other_dates_versions_symbols_and_mid_request_changes(store, monkeypatch):
    reader, v = publish(store, monkeypatch)
    for args in [
        ("us", 5, v),
        ("cn", 6, v),
        ("cn", True, v),
        ("cn", 5, v + 1),
        ("cn", 5, v, "2020-01-01"),
    ]:
        with pytest.raises(ValueError):
            reader.read(*args, now=ENTRY)

    def change(*a):
        store.publish(origin(), [])
        return {}

    monkeypatch.setattr(opening, "quotes", change)
    with pytest.raises(ValueError, match="研究版本"):
        reader.read("cn", 5, v, now=ENTRY, refresh=True)
    changed = slate()
    changed["5"]["items"][0]["symbol"] = "not valid"
    data = origin()
    v = store.publish(data, [], editions=freeze(data, changed))
    with pytest.raises(ValueError, match="代码"):
        reader.read("cn", 5, v, now=ENTRY, refresh=True)


@pytest.mark.parametrize("price", [9.8, 10.3])
def test_float32_quote_on_exact_boundary_matches_paper_journal(price):
    from rl_quant_trading.studio.journal import observe
    from rl_quant_trading.studio.prices import opening_price

    plan = slate()["5"]["items"][0]
    bars = _prices()
    bars[1, 1] = float(np.float32(price))
    bars[1, 2] = 10.4
    view = opening.position({**plan, **plan["levels"]}, "cn", bars[1, 1], None)
    tracked = observe(plan, NOW.isoformat(), bars, ENTRY + timedelta(hours=8))
    assert tracked["inside"] and view["inside"]
    assert view["open"] == price
    assert opening_price(10.3001, "cn") == 10.3001
    assert opening_price(float(np.float32(1.175)), "hk") == 1.175
    assert opening_price(float(np.float32(10.3001)), "us") == 10.3001
