from datetime import date, datetime, timedelta

import numpy as np
import pytest

from rl_quant_trading.studio import notice_history as nh, notice_path as path, views
from rl_quant_trading.studio.markets import MARKETS, date_id, iso


def tape(m="cn", start="2026-11-18", length=100):
    mk = MARKETS[m]
    day = date.fromisoformat(start)
    days = [date_id(mk.shift(day, i)) for i in range(length)]
    source = np.column_stack([days, np.tile([100, 101, 99, 100, 10, 100], (length, 1))]).astype(
        float
    )
    return mk, source


@pytest.mark.parametrize(
    "m,displayed,base,day1",
    [
        ("cn", "2026-11-20T09:12:00+08:00", "2026-11-19", "2026-11-20"),
        ("cn", "2026-11-20T15:00:00+08:00", "2026-11-20", "2026-11-23"),
        ("cn", "2026-11-21T11:00:00+08:00", "2026-11-20", "2026-11-23"),
        ("hk", "2026-12-24T12:08:00+08:00", "2026-12-23", "2026-12-24"),
        ("hk", "2026-12-24T12:11:00+08:00", "2026-12-24", "2026-12-28"),
        ("us", "2026-11-28T01:59:00+08:00", "2026-11-25", "2026-11-27"),
        ("us", "2026-11-28T02:20:00+08:00", "2026-11-27", "2026-11-30"),
        ("us", "2027-03-16T04:01:00+08:00", "2027-03-15", "2027-03-16"),
    ],
)
def test_comparison_uses_the_previous_exchange_close(m, displayed, base, day1):
    market, arr = tape(m)
    when = datetime.fromisoformat(displayed)
    report = path.trace(market, arr, arr, when, when + timedelta(days=45))
    assert report["base"] == base
    assert report["periods"][0]["day"] == day1
    assert report["archivedLate"]


def test_price_paths_ignore_splits_and_leave_each_absent_close_empty():
    mk, idx = tape()
    observed = datetime.fromisoformat("2026-11-20T16:30:00+08:00")
    bars = idx.copy()
    bars[3:, 4] = 50
    bars[4, 5] = 0
    bars[7, 6] = 107
    idx[7, 4] = 102
    data = path.trace(mk, idx, bars, observed, observed)
    assert len(data["path"]) == 64
    assert data["path"][1]["change"] == 0
    assert data["path"][1]["close"] == 50
    assert data["path"][2]["state"] == "missing" and data["path"][2]["change"] is None
    assert data["periods"][1]["excess"] == pytest.approx(0.05)
    assert data["periods"][1]["day"] == iso(idx[7, 0])
    assert data["periods"][3]["day"] == iso(idx[65, 0])
    assert not data["archivedLate"]
    bars[7, 5] = 0
    data = path.trace(mk, idx, bars, observed, observed)
    assert data["periods"][1]["state"] == "missing"
    assert data["periods"][1]["excess"] is None
    assert data["periods"][2]["state"] == "ok"
    bars[2, 5] = 0
    data = path.trace(mk, idx, bars, observed, observed)
    assert data["path"][0]["state"] == "base"
    assert all(v["change"] is None for v in data["path"])


def test_jumps_and_unfinished_periods_are_not_extrapolated():
    mk, idx = tape(length=13)
    when = datetime.fromisoformat("2026-11-20T15:05:00+08:00")
    bars = idx.copy()
    bars[5, 6] = 450
    result = path.trace(mk, idx, bars, when, when)
    assert [p["state"] for p in result["periods"]] == ["ok", "jump", "pending", "pending"]
    assert result["periods"][1]["change"] is None
    later = when + timedelta(days=50)
    with pytest.raises(ValueError):
        path.trace(mk, idx, bars, later, later)
    with pytest.raises(ValueError):
        path.trace(mk, idx, bars, when - timedelta(days=10), when)


def test_lookup_keeps_display_time_observation_time_and_other_filings_separate(store, monkeypatch):
    mk, idx = tape()
    symbol = "600001.SH"
    state = {
        "id": 1,
        "market": "cn",
        "index": {"name": "benchmark"},
        "asOf": iso(idx[11, 0]),
        "rows": {symbol: {"name": "ABC", "listed": "2010-01-05"}},
    }
    when = datetime.fromisoformat("2026-12-17T06:00:00+08:00")

    def filing(n, time, remote="15"):
        return dict(
            title="公告",
            symbol=symbol,
            kind="filing",
            url=f"https://data.eastmoney.com/notices/detail/600001/AN{n}.html",
            published=time + "+08:00",
            observed=when.isoformat(),
            securityId=remote,
        )

    batch = [
        filing(1, "2026-11-20T16:15:00"),
        filing(2, "2026-11-21T10:00:00"),
        filing(3, "2026-11-23T14:01:00"),
        filing(4, "2026-11-23T15:00:00"),
        filing(5, "2026-11-21T06:00:00", "99"),
    ]
    nh.save_day(
        store,
        "cn",
        "2026-11-18",
        dict(raw=5, total=5, truncated=False, data=batch, fetched=when.isoformat()),
    )
    monkeypatch.setattr(views, "_price_window", lambda *a, **kw: (idx, "local"))
    monkeypatch.setattr(store, "series", lambda *a: idx)
    r = path.read(store, state, symbol, "AN1", now=when)
    assert r["base"] == "2026-11-20" and r["path"][-1]["day"] == state["asOf"]
    assert r["overlapCount"] == 2 and [x["number"] for x in r["other"]] == ["AN2", "AN3"]
    with pytest.raises(ValueError):
        path.read(store, state, symbol, "AN1", now=when - timedelta(minutes=1))
    state["rows"][symbol]["listed"] = "2026-11-23"
    with pytest.raises(ValueError):
        path.read(store, state, symbol, "AN1", now=when)
