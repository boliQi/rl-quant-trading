"""Information known at the local review date, and bounded warm starts."""

from datetime import date
import pytest

from rl_quant_trading.studio import jobs, sync, views
from rl_quant_trading.studio.markets import MARKETS
from rl_quant_trading.studio.net import FeedError


def test_market_local_filing_window_and_nearest_appointment():
    records = [
        {"kind": "filing", "subject": "回购与分红", "day": "2026-12-11"},
        {"kind": "filing", "subject": "业绩与财报", "day": "2026-12-12"},
        {"kind": "filing", "subject": "业绩与财报", "day": "2026-12-24"},
        {"kind": "filing", "subject": "监管与纠纷", "day": "2026-12-26"},
        {"kind": "news", "subject": "融资与重组", "day": "2026-12-24"},
    ]
    state = {
        "market": "us",
        "created": "2026-12-26T01:00:00+00:00",
        "evidence": {"X": {"items": records}},
        "schedule": {"X": [{"day": d} for d in ("2026-12-24", "2027-01-15", "2026-12-30")]},
    }
    assert views.event_fields(state, "X") == {
        "filingTopics": ["业绩与财报"],
        "newsCount": 1,
        "latestNews": "2026-12-24",
        "lastNotice": "2026-12-24",
        "appointment": "2026-12-30",
        "daysAhead": 5,
        "reportDate": {"day": "2026-12-30", "days": 5},
    }
    assert not views.event_fields(state, "Y")
    state["market"] = "hk"
    result = views.event_fields(state, "X")
    assert "监管与纠纷" in result["filingTopics"] and result["daysAhead"] == 4


def test_calendar_preserves_dates_across_types_and_excludes_unknown_symbols():
    def note(kind, d, symbol="X"):
        return dict(kind=kind, day=d, symbol=symbol, title=kind, source="模拟")

    state = {
        "market": "cn",
        "created": "2026-12-26T01:00:00+00:00",
        "rows": {"X": {"name": "模拟企业", "sector": "工业"}},
        "context": {"agenda": [note("macro", "2026-12-31", "")]},
        "schedule": {
            "X": [
                note("earnings", "2027-01-08"),
                note("unlock", "2026-12-28"),
                note("exDate", "2027-01-08"),
            ],
            "Y": [note("unlock", "2027-01-01", "Y")],
        },
    }
    f = views.event_fields(state, "X")
    assert f["appointment"] == "2026-12-28" and f["unlockDate"]["days"] == 2
    assert f["reportDate"] == f["exDate"] == {"day": "2027-01-08", "days": 13}
    entries = views.calendar_for(state)
    assert [r["kind"] for r in entries] == ["unlock", "macro", "earnings", "exDate"]
    assert entries[0]["name"] == "模拟企业" and entries[0]["sector"] == "工业"
    assert "name" not in state["schedule"]["X"][1]


def test_daily_gap_needs_deeper_refresh_but_small_and_first_panels_are_untouched():
    market = MARKETS["cn"]
    day = date(2026, 12, 28)
    fresh = [str(i) for i in range(400)]
    info = {s: {"last_day": 20261224} for s in fresh}
    sync._check_gap(market, day, fresh, info, 55, 0)
    with pytest.raises(FeedError, match="400.*扩充日线"):
        sync._check_gap(market, day, fresh, info, 55, 400)
    for i, code in enumerate(fresh[:185]):
        info[code]["last_day"] = 20261228 if i % 2 else 20261225
    sync._check_gap(market, day, fresh, info, 55, 400)
    with pytest.raises(FeedError):
        sync._check_gap(market, day, fresh, info, 54, 400)


def test_refresh_symbols_keep_focus_first_and_prioritize_holdings(store):
    store.set_holding("us", "MSFT", {"shares": 42, "basis": 123}, "")
    store.set_holding("cn", "600000.SH", {}, "")
    store.watch("us", "MSFT", True, "private note")
    store.watch("us", "GOOG", True, None)
    assert sync.request_codes(store, "us", "NVDA") == ["NVDA", "MSFT", "GOOG"]
    assert sync.request_codes(store, "us", "MSFT") == ["MSFT", "GOOG"]


def test_eta_ignores_cache_burst_and_resets_on_transition(monkeypatch):
    job = jobs.Jobs(None)
    job.current.update(mode="expand", targets=["cn", "us"])
    ticks = iter(range(0, 120, 2))
    monkeypatch.setattr(jobs, "monotonic", lambda: next(ticks))
    job._report("cn", "bars", 0, 1000)
    job._report("cn", "bars", 800, 1000)
    assert job.status()["barsMinutes"] is None
    for i in range(801, 831):
        job._report("cn", "bars", i, 1000)
    assert job.status()["barsMinutes"] == 6
    job._report("cn", "matrix", 0, 1)
    assert job.status()["barsMinutes"] is None
