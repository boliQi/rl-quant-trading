"""A second source is opt-in and can veto, but never overwrite, a published open."""

from datetime import timedelta

import numpy as np
import pytest

from test_opening_review import ENTRY, CODE, publish, first, quote
from rl_quant_trading.studio import opening_review as op, prices

LATER = ENTRY + op.VERIFY_AFTER


def yahoo_result(ticker, price=10.2, prev=10.0, factor=1.0):
    return np.array(
        [
            [20261225, prev, prev, prev, prev, 40, prev * factor],
            [20261228, price, 10.4, 9.8, 10.1, 50, 10.1],
        ]
    )


def _raw_ohlc(symbol, opening=10.2):
    return {
        "chart": {
            "result": [
                {
                    "meta": {
                        "symbol": prices.yahoo_symbol("cn", symbol),
                        "currency": "CNY",
                        "dataGranularity": "1d",
                    },
                    "timestamp": [int((ENTRY - timedelta(days=n)).timestamp()) for n in (4, 3, 0)],
                    "indicators": {
                        "quote": [
                            {
                                "open": [10.2, 10, opening],
                                "high": [10.4, 10.1, 10.4],
                                "low": [9.9, 9.8, 9.8],
                                "close": [10, 10, 10.1],
                                "volume": [20, 30, 50],
                            }
                        ],
                        "adjclose": [{"adjclose": [10, 10, 10.1]}],
                    },
                }
            ]
        }
    }


@pytest.mark.parametrize(
    ("primary", "expected"),
    [
        ({}, "repeated"),
        (quote(shares=0), "repeated"),
        (quote(), "inside"),
        (quote(open=10.21), "conflict"),
        (quote(prev=9), "adjusted"),
    ],
)
def test_recent_same_daily_open_needs_snapshot_for_intraday_use(
    store, monkeypatch, primary, expected
):
    reader, version = publish(store, monkeypatch)
    monkeypatch.setattr(op, "quotes", lambda *_: {CODE: primary})
    monkeypatch.setattr(prices, "yahoo_chart", lambda *a, **kw: _raw_ohlc(CODE))
    reader.read("cn", 5, version, now=ENTRY, refresh=True)
    row = first(reader.read("cn", 5, version, now=LATER, verify=True))
    assert row["result"] == expected
    assert row["evidence"]["sameOpenDates"] == ["2026-12-24"]
    assert row["evidence"]["daily"] == 10.2
    if expected != "inside":
        assert row["open"] is row["gap"] is row["inside"] is None
    else:
        assert row["open"] == 10.2
    assert not store.read_market("cn", {CODE})


@pytest.mark.parametrize(("value", "primary"), [(9.75, {}), (10.41, quote())])
def test_daily_range_before_bad_row_is_removed(store, monkeypatch, value, primary):
    reader, version = publish(store, monkeypatch)
    monkeypatch.setattr(op, "quotes", lambda *_: {CODE: primary})
    monkeypatch.setattr(prices, "yahoo_chart", lambda *a, **kw: _raw_ohlc(CODE, value))
    reader.read("cn", 5, version, now=ENTRY, refresh=True)
    row = first(reader.read("cn", 5, version, now=LATER, verify=True))
    assert row["evidence"]["dailyIssue"] == "range" and row["evidence"]["daily"] is None
    assert row["open"] == primary.get("open")
    assert row["result"] == ("inside" if primary else "range")


def test_same_price_is_computed_only_from_earlier_valid_rows(monkeypatch):
    chart = _raw_ohlc("000001.SZ")
    data = chart["chart"]["result"][0]
    data["indicators"]["quote"][0]["volume"][0] = 0
    monkeypatch.setattr(prices, "yahoo_chart", lambda *a, **kw: chart)
    args = (None, op.MARKETS["cn"], "000001.SZ", ENTRY.date())
    assert "sameOpenDates" not in op._second_open(*args)
    data["indicators"]["quote"][0]["volume"][0] = 30
    assert op._second_open(*args)["sameOpenDates"] == ["2026-12-24"]
    data["timestamp"][0] = int((ENTRY - timedelta(days=20)).timestamp())
    assert "sameOpenDates" not in op._second_open(*args)


def test_matching_dates_never_override_conflict_or_existing_official_prices():
    day = ["2026-12-24"]
    prior = {"open": 10.2, "prev": 10, "issue": None, "sameOpenDates": day}
    short = {"open": 10.2, "prev": 10, "issue": None}
    assert op._merge_check(prior, short) == prior
    assert op._merge_check(prior, {**short, "open": 10.25})["issue"] == "conflict"
    plan = {"symbol": CODE, "price": 10.0, "low": 10.1, "high": 10.3}
    missing, daily = (None, "absent"), (10.2, None)
    for code, settled in [("us", False), ("hk", False), ("cn", True)]:
        row = op._checked(plan, code, missing, daily, settled=settled, same_open_dates=day)
        assert row["result"] == "inside" and "sameOpenDates" not in row["evidence"]
    ex = op._checked(
        {**plan, "exDate": {"source": "demo"}}, "cn", missing, daily, same_open_dates=day
    )
    assert ex["result"] == "adjusted"


def test_allowed_only_on_existing_snapshot_no_holdings_or_symbol_input(store, monkeypatch):
    reader, v = publish(store, monkeypatch, True)
    original = store.editions("cn", 5)
    queries = []

    def fetch(client, market, symbol, entry, *, since):
        assert str(entry) == "2026-12-28" and str(since) == "2026-12-18"
        queries.append(symbol)
        return symbol

    def parse(raw, market, symbol, quote_row, day, *, since):
        assert not quote_row and symbol == raw
        return yahoo_result(symbol, 10.2 if symbol == CODE else 10.25)

    monkeypatch.setattr(prices, "yahoo_chart", fetch)
    monkeypatch.setattr(prices, "parse_chart", parse)
    monkeypatch.setattr(
        op, "quotes", lambda client, market, codes, day: {c: quote() for c in codes}
    )
    with pytest.raises(ValueError, match="先查询"):
        reader.read("cn", 5, v, now=LATER, verify=True)
    initially = reader.read("cn", 5, v, now=ENTRY, refresh=True)
    assert initially["checkFrom"] == LATER.isoformat(timespec="seconds")
    assert initially["checkedAt"] is None
    assert reader.read("cn", 5, v, now=LATER) == initially
    for options in (
        dict(now=ENTRY),
        dict(now=LATER, busy=True),
        dict(now=LATER, refresh=True),
        dict(now=LATER + timedelta(days=1)),
    ):
        with pytest.raises(ValueError):
            reader.read("cn", 5, v, verify=True, **options)
    assert not queries
    checked = reader.read("cn", 5, v, now=LATER, verify=True)
    assert checked["source"] == "checked"
    assert queries == [CODE, "600002.SH"]
    assert first(checked)["result"] == "inside"
    denied = checked["lists"]["latest"]["items"][0]
    assert denied["result"] == "conflict" and denied["open"] is denied["inside"] is None
    assert denied["evidence"] == {
        "quote": 10.2,
        "daily": 10.25,
        "quoteIssue": None,
        "dailyIssue": None,
    }
    assert checked == reader.read("cn", 5, v, now=LATER + timedelta(seconds=100))
    assert checked == reader.read("cn", 5, v, now=LATER + timedelta(minutes=9), verify=True)
    assert len(queries) == 2
    assert all(k not in str(checked) for k in ("budget", "shares", "sizing"))
    assert store.editions("cn", 5) == original and not store.read_market("cn", set(queries))


@pytest.mark.parametrize(
    "snapshot,second,result,reason",
    [
        (quote(), 10.2000001, "inside", None),
        (quote(), 10.24, "conflict", None),
        (quote(), 9.7, "inside", "bad"),
        (quote(), None, "inside", "absent"),
        (quote(prev=8.0), 10.2, "adjusted", None),
        ({}, 10.2, "inside", None),
        ({}, None, "absent", "absent"),
        (quote(high=10.0), None, "bad", "absent"),
    ],
)
def test_bad_primary_or_secondary_and_different_openings(
    store, monkeypatch, snapshot, second, result, reason
):
    reader, v = publish(store, monkeypatch)
    monkeypatch.setattr(op, "quotes", lambda *args: {CODE: snapshot})
    reader.read("cn", 5, v, now=ENTRY, refresh=True)
    monkeypatch.setattr(prices, "yahoo_chart", lambda *args, **kwargs: {})

    def parse(*args, **kwargs):
        if second is None:
            raise op.FeedError("missing")
        return yahoo_result(CODE, second)

    monkeypatch.setattr(prices, "parse_chart", parse)
    item = first(reader.read("cn", 5, v, now=LATER, verify=True))
    assert item["result"] == result
    assert item["evidence"]["dailyIssue"] == reason
    if result != "inside":
        assert item["open"] is None and item["gap"] is None and item["inside"] is None


def test_secondary_conflict_sticks_across_further_reads(store, monkeypatch):
    reader, v = publish(store, monkeypatch)
    monkeypatch.setattr(op, "quotes", lambda *args: {CODE: quote()})
    reader.read("cn", 5, v, now=ENTRY, refresh=True)
    replies = iter([10.2, None, 10.23, 10.2])

    def observe(*args):
        value = next(replies)
        if value is None:
            raise op.FeedError("no data")
        return {"open": value, "prev": 10.0, "issue": None}

    monkeypatch.setattr(op, "_second_open", observe)
    for i, expected in enumerate(["inside", "inside", "conflict", "conflict"]):
        now = LATER + i * op.VERIFY_COOLDOWN
        assert first(reader.read("cn", 5, v, now=now, verify=True))["result"] == expected
    assert first(reader.read("cn", 5, v, now=now, refresh=True))["result"] == "conflict"


def test_adjustments_and_limits_keep_dates_and_sources_separate(store, monkeypatch):
    reader, v = publish(store, monkeypatch, True)
    monkeypatch.setattr(op, "quotes", lambda client, m, codes, entry: {s: quote() for s in codes})
    reader.read("cn", 5, v, now=ENTRY, refresh=True)
    calls = []

    def emit(client, market, symbol, entry, **kw):
        calls.append(symbol)
        client.blocked.add("source")
        return {}

    monkeypatch.setattr(prices, "yahoo_chart", emit)
    monkeypatch.setattr(prices, "parse_chart", lambda *a, **k: yahoo_result(CODE, factor=0.9))
    data = reader.read("cn", 5, v, now=LATER, verify=True)
    assert calls == [CODE]
    assert first(data)["result"] == "adjusted"
    assert data["checkStopped"] == "provider"
    assert data["checkAgain"] == (LATER + timedelta(hours=1)).isoformat(timespec="seconds")
    assert first(data)["evidence"]["dailyIssue"] == "adjusted"
    assert data["lists"]["latest"]["items"][0]["evidence"]["dailyIssue"] == "absent"
    with pytest.raises(ValueError, match="暂不可用"):
        reader.read("cn", 5, v, now=LATER + op.VERIFY_COOLDOWN, verify=True)
    assert calls == [CODE]


def test_bounded_comparison_keeps_unseen_members_as_snapshot_only(store, monkeypatch):
    reader, v = publish(store, monkeypatch, True)
    monkeypatch.setattr(op, "quotes", lambda client, m, codes, entry: {s: quote() for s in codes})
    reader.read("cn", 5, v, now=ENTRY, refresh=True)
    clock = iter([0.0, 0.0, 32.0])
    monkeypatch.setattr(op, "monotonic", lambda: next(clock))
    monkeypatch.setattr(
        op,
        "_second_open",
        lambda *args: {"open": float(np.float32(10.2)), "prev": 10.0, "issue": None},
    )
    active = reader.read("cn", 5, v, now=LATER, verify=True)
    assert active["checkStopped"] == "time"
    assert first(active)["evidence"]["daily"] == 10.2
    tail = active["lists"]["latest"]["items"][0]
    assert tail["evidence"]["daily"] is None and tail["open"] == 10.2
