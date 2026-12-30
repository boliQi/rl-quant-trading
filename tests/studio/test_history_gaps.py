"""Daily download ordering and stock-level gaps must share one denominator."""

from datetime import date

import numpy as np
import pytest

from rl_quant_trading.studio import prices, sync, views
from rl_quant_trading.studio.markets import MARKETS, UTC
from rl_quant_trading.studio.net import Client, FeedError

DAY = date(2026, 12, 24)
QUOTE = dict(date=str(DAY), amount=1200, shares=100, open=10, high=13, low=9, price=12, prev=10)


def quotes(names):
    return {s: {"symbol": s, "quote": dict(QUOTE)} for s in names}


@pytest.mark.parametrize(
    "bad",
    [
        dict(high=11),
        dict(low=11),
        dict(open=None),
        dict(shares=0),
        dict(price=np.nan),
        dict(high=np.inf),
        dict(shares="100"),
    ],
)
def test_only_coherent_ohlcv_counts_as_a_complete_quote(bad):
    assert prices.quote_issue(QUOTE) is None
    assert prices.quote_issue({**QUOTE, **bad}) == (
        "gapRange" if bad in (dict(high=11), dict(low=11)) else "gapQuote"
    )
    assert prices.quote_issue({}) == "gapQuote"


def test_queue_protects_user_symbols_and_actions_and_preserves_each_tie():
    names = ["focus", "watch", "renew", "incomplete", "good", "review", "other", "retry", "last"]
    rows = quotes(names)
    for s in ("focus", "renew", "review", "incomplete", "last"):
        rows[s]["quote"]["open"] = None
    rows["good"]["quote"]["low"] = 11
    ordered = prices.daily_queue(names, rows, set(names[:3]), {"review", "watch"}, {"retry": 1})
    assert ordered == [
        "focus",
        "watch",
        "renew",
        "review",
        "good",
        "other",
        "incomplete",
        "last",
        "retry",
    ]
    assert names[3] == "incomplete"


def test_repeated_budget_reaches_incomplete_quotes_before_repeat_failures(store, monkeypatch):
    names = ["focus", "missing", "complete", "second", "third", "broken"]
    rows = quotes(names)
    for s in ("focus", "missing", "broken"):
        rows[s]["quote"]["shares"] = 0
    storage = []

    def download(client, market, row, day):
        storage.append(row["symbol"])
        raise FeedError("未取得同日行情")

    monkeypatch.setattr(prices, "fetch_history", download)

    def fetch(day, limit, **kwargs):
        storage.clear()
        result = prices.update_panel(
            Client(),
            store,
            MARKETS["cn"],
            rows,
            names,
            day,
            workers=1,
            network_budget=limit,
            priority=["focus"],
            **kwargs,
        )
        assert result.get("skipped", 0) == len(storage)
        assert len(storage) + result.get("deferred", 0) == len(names)
        return list(storage)

    assert fetch(DAY, 0) == []
    assert fetch(DAY, 3) == ["focus", "complete", "second"]
    assert fetch(DAY, 3) == ["focus", "third", "missing"]
    assert fetch(DAY, 3) == ["focus", "broken", "complete"]
    assert fetch(DAY, 3, renew=["missing"], recheck={"broken"}) == ["focus", "missing", "broken"]
    for item in rows.values():
        item["quote"]["date"] = "2026-12-25"
    assert fetch(date(2026, 12, 25), 3) == ["focus", "complete", "second"]
    assert fetch(date(2026, 12, 25), None) == names
    assert fetch(date(2026, 12, 25), len(names)) == names
    assert not store.bar_info("cn")


def test_gap_counts_ignore_inactive_symbols_and_long_archive():
    rows = quotes(["a", "b", "c", "d", "e", "f"])
    rows["a"]["quote"]["open"] = None
    rows["b"]["quote"]["shares"] = 0
    rows["c"]["quote"]["amount"] = 0
    rows["d"]["pendingClose"] = True
    rows["e"]["quote"]["date"] = "2026-12-23"
    s = dict(
        asOf=str(DAY),
        rows=rows,
        bars={"b": {}},
        windows={"a": {"historyDays": 1000}},
        coverage=dict(missingHistories=3, pendingCloses=1),
    )
    assert views.history_breakdown(s) == dict(gapQuote=1, gapRange=0, gapRecheck=1, gapDaily=1)
    assert [views.history_gap(s, k) for k in rows] == [
        "gapQuote",
        None,
        None,
        "gapRecheck",
        None,
        "gapDaily",
    ]
    del rows["d"]["pendingClose"]
    assert views.history_breakdown(s) is None
    del s["bars"]
    assert views.history_breakdown(s) is None and views.history_gap(s, "a") is None


def test_daily_supply_passes_protected_priority_and_freezes_pending_status(store, monkeypatch):
    names = [f"{i:06}.SH" for i in range(24)]
    day = MARKETS["cn"].close(DAY).astimezone(UTC).replace(hour=14)
    rows = quotes(names)
    for k in names:
        rows[k].update(name=k, group="", sector="", board="")
        rows[k]["quote"]["cap"] = 1e9
    bars = np.array([[20261224, 10, 13, 9, 12, 100, 12]], dtype=float)
    store.write_bars_many("cn", [(s, "fixture", bars) for s in names])
    monkeypatch.setattr(sync, "_supply", lambda *args: (rows, []))
    monkeypatch.setattr(sync, "pending_rechecks", lambda *args: {names[3]})
    monkeypatch.setattr(sync, "request_codes", lambda *args: names[:2])

    def inspect(client, db, mk, incoming, target, through, **args):
        assert args["network_budget"] == 58
        assert args["priority"] == names[:3] and target[:3] == names[:3]
        assert args["recheck"] == {names[3]}
        return {}

    monkeypatch.setattr(sync, "update_panel", inspect)
    taken, _, eligible, coverage = sync.supply(
        store, Client(), MARKETS["cn"], day, renew=names[1:3]
    )
    assert "pendingClose" not in rows[names[3]] and taken[names[3]]["pendingClose"]
    sample = dict(asOf=str(DAY), bars=eligible, rows=taken, coverage=coverage)
    assert views.history_breakdown(sample) == dict(gapQuote=0, gapRange=0, gapRecheck=1, gapDaily=0)
