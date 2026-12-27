"""The history desk can continue an interrupted download without publishing a partial study."""

import threading
from datetime import datetime

import numpy as np
import pytest

from rl_quant_trading.studio import library, bulletins, history
from rl_quant_trading.studio.depth import covers
from rl_quant_trading.studio.jobs import Jobs
from rl_quant_trading.studio.markets import UTC, iso, MARKETS
from rl_quant_trading.studio.net import Client, FeedError, Cancelled
from rl_quant_trading.studio.store import Store
from rl_quant_trading.studio.views import Workspace


def daily():
    dates = np.busday_offset("2024-01-01", np.arange(150))
    day = np.char.replace(dates.astype(str), "-", "").astype(float)
    return np.column_stack((day, *[np.ones(len(day)) * v for v in (10, 11, 9, 10, 100, 10)]))


def seed(db):
    bars = daily()
    day = iso(bars[-1, 0])
    quote = {"date": day, "price": 10, "amount": 1000, "change": 0}
    db.publish(
        {
            "market": "cn",
            "asOf": day,
            "rows": {
                "600000.SH": {"name": "模拟", "quote": quote},
                "600001.SH": {"name": "模拟停牌", "quote": dict(quote, amount=0)},
            },
        },
        [],
    )
    return db.latest("cn")


def test_rollover_verifies_entire_overlap_and_keeps_old_data(store):
    data = seed(store)
    tape = Store(store.root / "history")
    bars = daily()
    now = bars[50:].copy()
    now[:, 6] = 9
    store.write_bars("cn", "600000.SH", "yahoo+qt", now)
    tape.write_bars("cn", "600000.SH", "yahoo", bars[:-1])
    assert library.advance(store, tape, data, Client(), lambda *args: None) == 1
    result = tape.series("cn", "600000.SH")
    assert len(result) == 150 and np.all(result[:, 6] == 9)
    assert library.advance(store, tape, data, Client(), lambda *args: None) == 0
    assert covers(bars, result)
    assert not covers(bars, np.delete(result, 29, axis=0))
    assert not covers(bars, result[:-1])
    assert not covers(bars, result[1:])

    def update(now, src="yahoo", price=10):
        return library.rollover(bars[:-1], "yahoo", now, src, {"price": price}, bars[-1, 0])

    assert update(now, "tencent") is None
    assert update(now, price=8) is None
    assert update(now[-20:]) is None
    assert update(np.delete(now, 30, axis=0)) is None
    now[71, 6] *= 1.1
    assert update(now) is None
    np.testing.assert_array_equal(bars, daily())


def test_inventory_never_creates_tape_or_overstates_completed_days(store):
    data = seed(store)
    local = library.inventory(store, data)
    assert not (store.root / "history").exists()
    assert local["archive"]["total"] == 1
    assert local["archive"]["current"] == 0
    assert local["filings"] is None
    tape = Store(store.root / "history")
    tape.write_bars("cn", "600000.SH", "yahoo", daily())
    tape.write_bars("bench_cn", MARKETS["cn"].benchmark, "yahoo", daily())
    tape.write_bars("bench_cn", "000001.SH", "tencent", daily()[:-1])
    summary = library.inventory(store, data)["archive"]
    assert summary["current"] == 1 and summary["bars"] == 150 and not summary["aligned"]
    assert summary["through"] == iso(daily()[-2, 0])


def test_strict_service_inputs_and_snapshot_version(store):
    state = seed(store)
    worker = Jobs(Workspace(store))
    for m, action, span in [
        ("all", "study", 0),
        ("cn", "unknown", 0),
        ("hk", "archive", False),
        ("us", "notices", 12),
        ("cn", "notices", 365.0),
        ("cn", "study", 1),
        ("us", {}, 0),
        ("cn", "activity", 365),
    ]:
        with pytest.raises(ValueError):
            worker.maintain(m, action, span, state["id"])
    with pytest.raises(ValueError):
        worker.start("cn", "library")
    with pytest.raises(ValueError):
        worker.maintain("cn", "study", 0, state["id"] + 1)
    with pytest.raises(FeedError):
        library.run(store, state, "joint", 0, Client(), lambda *args: None)
    assert not (store.root / "history").exists()


def test_stopping_a_job_keeps_previous_research_and_excludes_parallel_writers(store, monkeypatch):
    state = seed(store)
    workspace = Workspace(store)
    worker = Jobs(workspace)
    started = threading.Event()
    store.put("long_study", "cn", {"ready": True})

    def blocked(db, state, action, span, client, tick):
        tick("checking", 2, 3, 44)
        tick("checking", 1, 3, 27)
        started.set()
        client.stop.wait(4)
        tick("finished", 1, 1, 100)
        db.put("long_study", "cn", {})

    monkeypatch.setattr(library, "run", blocked)
    worker.maintain("cn", "study", 0, state["id"])
    assert started.wait(4)
    assert worker.status()["progress"] == 44
    with pytest.raises(ValueError, match="已有"):
        worker.start("cn", "daily")
    worker.cancel()
    worker.thread.join(5)
    assert worker.status()["cancelled"] and not worker.status()["running"]
    assert store.get("long_study", "cn") == {"ready": True}
    assert workspace.revision == 1 and worker.status()["done"] == []


def test_notices_reuse_exact_window_and_check_terminal_status(store, monkeypatch):
    state = seed(store)
    calls = []

    def read(client, m, lookup, now, day, **kw):
        calls.append(day)
        return dict(truncated=False, fetched=datetime.now(UTC).isoformat(), total=0, raw=0, data=[])

    monkeypatch.setattr(bulletins, "get_day", read)
    worker = Jobs(Workspace(store))
    for _ in range(2):
        job = worker.maintain("cn", "notices", 30, state["id"])
        assert job["action"] == "notices"
        worker.thread.join(10)
        assert worker.status()["done"] == [{"market": "cn", "id": state["id"]}]
        assert not worker.status()["errors"]
    assert len(calls) == 30
    status = library.inventory(store, state)
    assert status["filings"]["days"] == 30 and status["indexed"] == 0
    assert status["id"] == state["id"]


def test_offline_cancel_before_publish_does_not_replace_study(store, monkeypatch):
    seed(store)
    tape = Store(store.root / "history")
    store.put("long_study", "cn", {"ready": True})
    client = Client()
    monkeypatch.setattr(history, "background", lambda *a, **kw: {"end": store.latest("cn")["asOf"]})

    def evaluate(*args, **kwargs):
        client.stop.set()
        return {}

    monkeypatch.setattr(history, "evaluate_one", evaluate)
    with pytest.raises(Cancelled):
        history.build_report(store, tape, "cn", ["members"], check=client.check)
    assert store.get("long_study", "cn") == {"ready": True}
