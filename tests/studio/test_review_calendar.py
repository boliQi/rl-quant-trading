"""Schedule uses the recorded edition, exchange clock and only the bar for that session."""

from datetime import date, datetime, time, timedelta
from types import SimpleNamespace

import numpy as np
import pytest
from test_forward import origin
from test_plans import plan
from rl_quant_trading.studio import (
    batch_path,
    review_calendar as calendar,
    server,
    store as storage,
)
from rl_quant_trading.studio.forward import freeze
from rl_quant_trading.studio.markets import HORIZONS, MARKETS, SHANGHAI, date_id
from rl_quant_trading.studio.views import Workspace


def seed(store, monkeypatch, m="cn", signal=date(2026, 12, 23), watch=False):
    mk = MARKETS[m]
    days = [mk.shift(signal, n) for n in range(64)]
    opening = datetime.combine(days[1], time(9, 30), mk.tz)
    monkeypatch.setattr(storage, "stamp", lambda: (opening - timedelta(hours=1)).isoformat())
    data = {**origin(day=str(signal)), "market": m}
    baskets = {}
    bars = np.array([[date_id(d), 10.0, 11.0, 9.0, 10.0, 1000.0, 10.0] for d in days])
    for h in HORIZONS:
        candidates = []
        for i in range(2):
            k = f"EXAMPLE{i}"
            pick = {
                **plan(symbol=k, m=m, h=h),
                "asOf": str(signal),
                "name": f"模拟 {i}",
                "entry": str(days[1]),
                "opening": opening.isoformat(),
                "midReview": str(days[3 if h == 5 else 21]),
                "secondReview": str(days[42]) if h == 63 else None,
                "expires": str(days[h]),
                "sizing": {"shares": 0 if i or watch else 100, "reason": "hidden-reason"},
            }
            candidates.append(pick)
            store.write_bars(m, k, "fixture", bars)
        baskets[str(h)] = {"items": candidates, "budget": 50000, "diagnostic": {}}
    store.write_bars(m, mk.benchmark, "fixture", bars)
    store.publish(data, [], editions=freeze(data, baskets))
    return days, bars, data, opening


def events(report, h=5):
    group = next(v for v in report["batches"] if v["h"] == str(h))
    return {e["kind"]: e for e in group["events"]}


@pytest.mark.parametrize("m", MARKETS)
@pytest.mark.parametrize("h", HORIZONS)
def test_exact_beijing_times_on_half_days_and_after_year_end(store, monkeypatch, m, h):
    dates, _, data, opening = seed(store, monkeypatch, m)
    mk = MARKETS[m]
    view = Workspace(store)
    then = opening - timedelta(seconds=1)
    a = calendar.read(view, then)
    assert a["versions"][m] == 1 and not any(a["skipped"].values())
    assert len(a["batches"]) == 2 and all(v["completed"] == 0 for v in a["batches"])
    points = events(a, h)
    assert all(e["state"] == "scheduled" and e["priced"] is None for e in points.values())
    assert datetime.fromisoformat(a["nextChange"]) == opening
    assert [v["step"] for v in points.values()] == ([1, 1, 3, 5] if h == 5 else [1, 1, 21, 42, 63])
    assert points["first"]["day"] == "2026-12-24"
    assert (
        points["first"]["at"]
        == {
            "cn": "2026-12-24T15:45:00+08:00",
            "hk": "2026-12-24T12:55:00+08:00",
            "us": "2026-12-25T02:45:00+08:00",
        }[m]
    )
    assert points["expiry"]["day"] == str(dates[h])
    assert all(
        datetime.fromisoformat(x["at"]).utcoffset() == timedelta(hours=8) for x in points.values()
    )
    at_open = events(calendar.read(view, opening), h)
    assert at_open["open"]["state"] == "opened" and at_open["first"]["state"] == "scheduled"
    first = mk.close(dates[1]) + timedelta(minutes=45)
    assert (
        events(calendar.read(view, first - timedelta(seconds=1)), h)["first"]["state"]
        == "scheduled"
    )
    assert events(calendar.read(view, first), h)["first"]["state"] == "waiting"
    store.publish({**data, "asOf": str(dates[1]), "coverage": {"provisional": True}}, [])
    assert events(calendar.read(view, first), h)["first"]["state"] == "provisional"
    store.publish({**data, "asOf": str(dates[h])}, [])
    due = mk.close(dates[h]) + timedelta(minutes=45)
    done = calendar.read(view, due)
    assert events(done, h)["expiry"]["priced"] == 2
    assert next(v for v in done["batches"] if v["h"] == str(h))["completed"] == h
    assert not set(("budget", "shares", "sizing", "gain", "portfolio")).intersection(
        done["batches"][0]
    )
    payload = storage.dump(done)
    assert all(
        v not in payload
        for v in (b"hidden-reason", b'"budget":', b'"shares":', b'"gain":', b'"net":')
    )


def test_no_fill_forward_and_no_future_knowledge_on_review_day(store, monkeypatch):
    days, bars, data, _ = seed(store, monkeypatch, watch=True)
    store.publish({**data, "asOf": str(days[5])}, [])
    view = Workspace(store)
    store.write_bars("cn", "EXAMPLE0", "fixture", np.delete(bars, 3, axis=0))
    now = MARKETS["cn"].close(days[5]) + timedelta(hours=1)
    result = calendar.read(view, now)
    short = events(result)
    assert not any(p["funded"] for batch in result["batches"] for p in batch["picks"])
    assert short["review"]["state"] == "check" and short["review"]["priced"] == 1
    assert short["review"]["issues"][0]["symbol"] == "EXAMPLE0"
    assert short["first"]["priced"] == short["expiry"]["priced"] == 2
    replay = batch_path.replay(
        store.editions("cn", 5)[0],
        store.read_market("cn", {"EXAMPLE0", "EXAMPLE1", MARKETS["cn"].benchmark}),
        now,
    )
    for event in ("first", "review", "expiry"):
        assert short[event]["priced"] == replay["rows"][short[event]["step"] - 1]["priced"]
    assert all(x["priced"] is None for x in events(result, 63).values() if x["step"] > 1)


@pytest.mark.parametrize(
    "problem",
    ["late", "opening", "duplicate", "date", "midpoint", "second", "future", "unknown_year"],
)
def test_bad_editions_are_isolated(store, monkeypatch, problem):
    _, _, _, opening = seed(store, monkeypatch)
    original = store.editions

    def corrupt(m, h, n):
        rows = original(m, h, n)
        if h == 63:
            x = rows[0]
            if problem == "late":
                x["created"] = x["opening"]
            if problem == "future":
                x["created"] = (opening - timedelta(seconds=1)).isoformat()
            if problem == "opening":
                x["opening"] = opening.replace(hour=10).isoformat()
            if problem == "date":
                x["entry"] = x["expires"]
            if problem == "duplicate":
                x["items"][1]["symbol"] = x["items"][0]["symbol"]
            if problem == "midpoint":
                x["items"][0]["midReview"] = x["expires"]
            if problem == "second":
                x["items"][0]["secondReview"] = None
            if problem == "unknown_year":
                x["day"] = "2025-12-23"
        return rows

    monkeypatch.setattr(store, "editions", corrupt)
    result = calendar.read(Workspace(store), opening - timedelta(minutes=1))
    assert result["skipped"]["cn"] == 1 and [x["h"] for x in result["batches"]] == ["5"]


def test_missing_index_keeps_candidate_quotes_but_blocks_comparison(store, monkeypatch):
    days, bars, data, _ = seed(store, monkeypatch)
    store.publish({**data, "asOf": str(days[5])}, [])
    store.write_bars("cn", MARKETS["cn"].benchmark, "fixture", np.delete(bars, 5, axis=0))
    now = MARKETS["cn"].close(days[5]) + timedelta(hours=1)
    result = events(calendar.read(Workspace(store), now))
    assert result["first"]["state"] == "ready" and result["first"]["matched"] == 2
    assert result["expiry"]["state"] == "reference"
    assert result["expiry"]["priced"] == 2 and result["expiry"]["matched"] == 0


def test_reject_changed_data_during_read(store, monkeypatch):
    _, _, _, opening = seed(store, monkeypatch)
    read = store.read_market

    def other(m, codes):
        store.publish(origin(day="2026-12-24"), [])
        return read(m, codes)

    monkeypatch.setattr(store, "read_market", other)
    with pytest.raises(ValueError, match="版本"):
        calendar.read(Workspace(store), opening)


def test_expiry_kept_for_cross_midnight_then_removed(store, monkeypatch):
    days, _, _, _ = seed(store, monkeypatch, "us")
    end = (MARKETS["us"].close(days[5]) + timedelta(minutes=45)).astimezone(SHANGHAI)
    last = end + timedelta(days=calendar.RECENT_DAYS)
    view = Workspace(store)
    assert list(events(calendar.read(view, last))) == ["expiry"]
    assert {v["h"] for v in calendar.read(view, last + timedelta(days=1))["batches"]} == {"63"}
    with pytest.raises(ValueError, match="时区"):
        calendar.read(view, datetime(2026, 12, 23))


def test_local_api_exposes_no_paths_and_tolerates_storage_errors(store, monkeypatch, tmp_path):
    with server.Service(store, tmp_path) as service:
        monkeypatch.setattr(server, "disk_usage", lambda _: SimpleNamespace(free=1234567890))
        home = service.dispatch_get("home", {})
        assert home["freeMiB"] == 1177 and str(store.root) not in str(home)

        def fail(_):
            raise OSError("no storage probe")

        monkeypatch.setattr(server, "disk_usage", fail)
        assert service.dispatch_get("home", {})["freeMiB"] is None
        assert service.dispatch_get("review_calendar", {})["batches"] == []
