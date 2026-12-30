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
    assert summary["recorded"] == 1 and summary["recordedBars"] == 150
    assert summary["through"] == iso(daily()[-2, 0])


def archived_data(store):
    state = seed(store)
    tape = Store(store.root / "history")
    bars = daily()
    for key in ("000001.SH", "000300.SH"):
        tape.write_bars("bench_cn", key, "tencent", bars[:-1])
        store.write_bars("index_cn", key, "tencent", bars)
    store.write_bars("cn", "000300.SH", "csi_checked", bars[-10:])
    tape.write_bars("cn", "600000.SH", "yahoo", bars[:-1])
    store.write_bars("cn", "600000.SH", "yahoo+qt", bars[50:])
    return state, tape, bars


def test_offline_archive_job_reports_additions_and_preserves_prices(store):
    data, tape, bars = archived_data(store)
    original = library.inventory(store, data)["archive"]
    assert original["recordedBars"] == 149 and original["recorded"] == 1
    assert original["current"] == original["bars"] == 0
    # Existing archive retained its own adjustment scale after a supplier revision.
    recent = bars[50:].copy()
    recent[:, 6] *= 0.5
    store.write_bars("cn", "600000.SH", "yahoo+qt", recent)
    worker = Jobs(Workspace(store))
    for n in (1, 0):
        worker.maintain("cn", "archive_local", 0, data["id"])
        worker.thread.join(5)
        job = worker.status()
        assert not job["running"] and not job["errors"]
        assert job["archiveUpdate"] == {"indices": 2 * n, "stocks": n}
        assert job["done"] == [{"market": "cn", "id": data["id"]}]
        np.testing.assert_array_equal(tape.series("cn", "600000.SH"), bars)
        np.testing.assert_array_equal(store.series("cn", "600000.SH"), recent)
        for key in ("000001.SH", "000300.SH"):
            np.testing.assert_array_equal(tape.series("bench_cn", key), bars)
        assert store.latest("cn") == data
        assert library.inventory(store, data)["archive"]["aligned"]


def test_local_archive_requires_existing_tape_completed_close_and_same_version(store):
    data = seed(store)
    with pytest.raises(FeedError, match="联网建立"):
        library.run(store, data, "archive_local", 0, Client(), lambda *_: None)
    assert not (store.root / "history").exists()
    data, tape, bars = archived_data(store)
    with pytest.raises(FeedError, match="收盘"):
        library.run(
            store, dict(data, coverage={"provisional": True}), "archive_local", 0, Client(), print
        )
    with pytest.raises(FeedError, match="变化"):
        library.run(store, dict(data, id=-1), "archive_local", 0, Client(), print)
    with pytest.raises(ValueError):
        library.run(store, data, "archive_local", 1, Client(), print)
    np.testing.assert_array_equal(tape.series("bench_cn", "000300.SH"), bars[:-1])


def test_local_archive_skips_inconsistent_histories_and_preserves_other_scopes(store):
    data, tape, bars = archived_data(store)
    revised = bars.copy()
    revised[8, 5] += 1
    store.write_bars("index_cn", "000300.SH", "tencent", revised)
    store.write_bars("index_cn", "000001.SH", "yahoo", bars)
    store.write_bars("cn", "600000.SH", "tencent", bars)
    tape.write_bars("us", "A", "yahoo", bars[:-1])
    report = library.run(store, data, "archive_local", 0, Client(), lambda *_: None)
    assert report == {"indices": 0, "stocks": 0}
    assert not library.inventory(store, data)["archive"]["aligned"]
    for bucket, key in (
        ("cn", "600000.SH"),
        ("bench_cn", "000300.SH"),
        ("bench_cn", "000001.SH"),
        ("us", "A"),
    ):
        np.testing.assert_array_equal(tape.series(bucket, key), bars[:-1])


def test_index_reuse_checks_every_expected_close_and_daily_reference(store):
    data, tape, bars = archived_data(store)
    end = int(bars[-1, 0])
    market = MARKETS["cn"]
    verify = library._index_extension
    assert verify(market, bars[:-2], bars, end)
    assert not verify(market, bars[:-2], np.delete(bars, -2, axis=0), end)
    assert not verify(market, bars[:-2], bars, end - 1)
    for column, value in ((0, end), (1, 0), (2, 8), (3, 12), (4, np.nan), (5, -1), (6, 9)):
        invalid = bars.copy()
        invalid[-2, column] = value
        assert not verify(market, bars[:-2], invalid, end)
    daily_series = bars[-10:].copy()
    daily_series[-1, 4] = 9
    store.write_bars("cn", market.benchmark, "csi_checked", daily_series)
    assert library.reuse_indices(store, tape, data, Client()) == 1
    np.testing.assert_array_equal(tape.series("bench_cn", market.benchmark), bars[:-1])
    np.testing.assert_array_equal(tape.series("bench_cn", "000001.SH"), bars)


def test_hsi_delayed_volume_allows_new_dates_but_never_rewrites_old_rows(store):
    tape = Store(store.root / "history")
    key = MARKETS["hk"].benchmark
    bars = daily()[:5]
    bars[:, 0] = [20240304, 20240305, 20240306, 20240307, 20240308]
    archived = bars[:3].copy()
    archived[-1, 5] = 0
    tape.write_bars("bench_hk", key, "yahoo", archived)
    for length in (4, 5):
        incoming = bars[:length].copy()
        incoming[-1, 5] = 0
        store.publish({"market": "hk", "asOf": iso(incoming[-1, 0]), "rows": {}}, [])
        state = store.latest("hk")
        store.write_bars("index_hk", key, "yahoo", incoming)
        store.write_bars("hk", key, "tencent", incoming)
        assert library.reuse_indices(store, tape, state, Client()) == 0
        store.write_bars("hk", key, "yahoo", incoming)
        assert library.reuse_indices(store, tape, state, Client()) == 1
        assert library.reuse_indices(store, tape, state, Client()) == 0
        archived = np.vstack([archived, incoming[-1]])
        assert tape.series("bench_hk", key).tobytes() == archived.tobytes()
        np.testing.assert_array_equal(store.series("index_hk", key), incoming)
        np.testing.assert_array_equal(store.series("hk", key), incoming)
        assert store.latest("hk") == state


def test_hsi_late_report_needs_identical_prices_dates_and_daily_confirmation():
    bars = daily()
    old = bars[:-2].copy()
    old[-1, 5] = 0
    confirm = library._hsi_append_only
    assert confirm(old, bars, bars[-2:]) is None
    assert confirm(old, bars, bars[:-1]) is None
    assert confirm(old, bars, None) is None
    for column in range(7):
        modified = bars.copy()
        modified[-4, column] += 1
        assert confirm(old, modified, modified) is None
        modified = bars.copy()
        modified[-3, column] += 1
        assert confirm(old, bars, modified) is None
        modified = bars.copy()
        modified[-1, column] += 1
        assert confirm(old, bars, modified) is None
    for bad_volume in (-1, np.inf, np.nan):
        modified = bars.copy()
        modified[-3, 5] = bad_volume
        assert confirm(old, modified, modified) is None
    changed = bars.copy()
    changed[-3, 1] += 0.01
    assert confirm(old, changed, changed) is None
    assert not library._index_extension(MARKETS["cn"], old, bars, bars[-1, 0])


def test_interrupted_local_extension_can_resume_without_rewriting_indices(store):
    state, tape, bars = archived_data(store)
    client = Client()

    def stop_after_index(*args):
        client.stop.set()

    with pytest.raises(Cancelled):
        library.run(store, state, "archive_local", 0, client, stop_after_index)
    assert not library.inventory(store, state)["archive"]["aligned"]
    assert library.reuse_indices(store, tape, state, Client()) == 2
    np.testing.assert_array_equal(tape.series("cn", "600000.SH"), bars[:-1])
    result = library.run(store, state, "archive_local", 0, Client(), lambda *_: None)
    assert result == {"indices": 0, "stocks": 1}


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
