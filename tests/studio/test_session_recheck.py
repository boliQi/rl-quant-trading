from datetime import date, datetime, timedelta

import numpy as np
import pytest

from fixtures_market import histories, NOW, seed
from rl_quant_trading.studio import engine, freshness, prices, short_sessions, sync
from rl_quant_trading.studio.markets import MARKETS, date_id
from rl_quant_trading.studio.net import Client, FeedError

HK = MARKETS["hk"]
DAY = HK.completed(NOW)
SYMBOL = "00700.HK"


def point(x):
    return {
        "date": str(DAY),
        "open": x[-1, 1],
        "high": x[-1, 2],
        "low": x[-1, 3],
        "price": x[-1, 4],
        "shares": x[-1, 5],
        "prev": x[-2, 4],
        "amount": x[-1, 4] * x[-1, 5],
    }


def span():
    x = histories("hk", 1, 90)[SYMBOL]
    assert HK.shortened(DAY)
    new = x[-1].copy()
    new[0] = date_id(HK.shift(DAY, 1))
    return x, new


def test_delayed_daily_source_requires_exact_prior_session_and_full_real_quote(monkeypatch):
    market = MARKETS["cn"]
    day = market.completed(NOW)
    code = "000001.SZ"
    bars = histories("cn", 1, 90)
    prices_only = bars[next(k for k in bars if k != market.benchmark)]
    assert prices_only[-1, 0] == date_id(day)
    row = {"symbol": code, "quote": dict(point(prices_only), date=str(day))}

    def missing(*_):
        raise FeedError("unavailable")

    monkeypatch.setattr(prices, "_em", missing)
    monkeypatch.setattr(prices, "_tencent", missing)
    monkeypatch.setattr(prices, "_yahoo", lambda *a: prices_only[:-1])
    source, x = prices.fetch_history(Client(), market, row, day)
    assert source == "yahoo+qt"
    np.testing.assert_allclose(x[-1, :6], prices_only[-1, :6])
    for k, value in [
        ("amount", 0),
        ("prev", row["quote"]["prev"] * 1.05),
        ("shares", None),
        ("high", 0),
    ]:
        with pytest.raises(FeedError):
            prices.fetch_history(
                Client(), market, {**row, "quote": {**row["quote"], k: value}}, day
            )
    monkeypatch.setattr(prices, "_yahoo", lambda *a: prices_only[:-2])
    with pytest.raises(FeedError):
        prices.fetch_history(Client(), market, row, day)


def test_verified_half_day_can_be_restored_after_a_later_rebase_but_never_overwritten(store):
    x, new = span()
    assert short_sessions.capture(store, HK, DAY, {SYMBOL: {"quote": point(x)}}, {SYMBOL: x}) == 1
    assert not short_sessions.lookup(store, HK, DAY)
    proofs = short_sessions.lookup(store, HK, HK.shift(DAY, 1))[SYMBOL]
    incoming = np.vstack([x[:-1], new])
    incoming[:, 6] *= 0.93
    expect = np.vstack([x, new])
    expect[:, 6] *= 0.93
    actual = short_sessions.restore(incoming, proofs)
    np.testing.assert_allclose(actual, expect)
    assert incoming.shape == x.shape
    revised = actual.copy()
    revised[-2, 5] += 15
    np.testing.assert_array_equal(short_sessions.restore(revised, proofs), revised)
    with_missing = actual[:-1]
    assert len(short_sessions.restore(with_missing, proofs)) == len(with_missing)


def test_half_day_requires_real_volume_confirmed_prices_and_compatible_history(store):
    x, new = span()
    for k in ("shares", "price", "open", "low", "high", "amount"):
        wrong = point(x)
        wrong[k] = 0
        assert short_sessions.witness(DAY, wrong, x) is None
    assert short_sessions.witness(DAY, {**point(x), "date": "2026-12-23"}, x) is None
    assert short_sessions.capture(store, HK, HK.shift(DAY, -1), {}, {}) == 0
    proofs = {date_id(DAY): short_sessions.witness(DAY, point(x), x)}
    for idx in (0, 4, 6):
        mismatch = np.vstack([x[:-1], new])
        mismatch[-10, idx] *= 0.9
        np.testing.assert_array_equal(short_sessions.restore(mismatch, proofs), mismatch)
    late = np.vstack([x[:-1], new])
    late[-1, 0] = 20270125
    np.testing.assert_array_equal(short_sessions.restore(late, proofs), late)
    late[-1, 0] = new[0]
    late[-1, 6] *= 2
    np.testing.assert_array_equal(short_sessions.restore(late, proofs), late)


def test_compatible_tail_cannot_truncate_or_silently_rescale_shares():
    x, new = span()
    y = np.vstack([x[-28:], new])
    y[:, 6] *= 0.8
    merged = prices.preserve_history(x, y)
    assert len(merged) == len(x) + 1
    np.testing.assert_array_equal(merged[:-1, :6], x[:, :6])
    np.testing.assert_allclose(merged[:-1, 6], x[:, 6] * 0.8)
    for j in range(7):
        bad = y.copy()
        bad[-6, j] *= 1.02
        assert prices.preserve_history(x, bad) is None
    assert prices.preserve_history(x, y[-15:]) is None


def test_preserve_longer_path_can_restore_an_extra_trading_day_but_not_lose_one():
    x, new = span()
    partial = np.delete(x, -7, axis=0)
    incoming = np.vstack([x[-28:], new])
    actual = prices.preserve_history(partial, incoming)
    np.testing.assert_array_equal(actual, np.vstack([x, new]))
    assert prices.preserve_history(x, np.vstack([partial[-28:], new])) is None
    incoming[-4, 6] *= 0.9
    assert prices.preserve_history(partial, incoming) is None


def test_a_single_quote_does_not_replace_usable_history(store, monkeypatch):
    x, new = span()
    one = x[-1:].copy()
    row = {"symbol": SYMBOL, "quote": point(x)}
    monkeypatch.setattr(prices, "_em", lambda *a: one)
    monkeypatch.setattr(prices, "_yahoo", lambda *a: x)
    assert prices.fetch_history(Client(), HK, row, DAY)[0] == "yahoo"
    monkeypatch.setattr(prices, "_yahoo", lambda *a: one)
    monkeypatch.setattr(prices, "_tencent", lambda *a: one)
    store.write_bars("hk", SYMBOL, "yahoo", x[:-1])
    count = prices.update_panel(Client(), store, HK, {SYMBOL: row}, [SYMBOL], DAY, deep=True)
    assert count == {"skipped": 1}
    np.testing.assert_array_equal(store.series("hk", SYMBOL), x[:-1])


def test_adjusted_same_day_quote_is_rechecked_without_erasing_old_bar_on_failure(store):
    x, _ = span()
    store.write_bars("hk", SYMBOL, "yahoo", x)
    row = {"symbol": SYMBOL, "quote": point(x)}
    row["quote"]["shares"] += 500
    check = sync.pending_rechecks(
        store.bar_info("hk"), DAY, {"day": str(DAY), "before": "2100-01-01T00:00:00+00:00"}
    )
    assert check == {SYMBOL}
    counts = prices.update_panel(
        Client(), store, HK, {SYMBOL: row}, [SYMBOL], DAY, recheck=check, network_budget=0
    )
    assert counts["incremental"] == 1
    actual = store.series("hk", SYMBOL)
    assert len(actual) == len(x) and actual[-1, 5] == x[-1, 5] + 500
    row["quote"]["prev"] *= 1.02
    counts = prices.update_panel(
        Client(), store, HK, {SYMBOL: row}, [SYMBOL], DAY, recheck=check, network_budget=0
    )
    assert counts["deferred"] == 1
    np.testing.assert_array_equal(store.series("hk", SYMBOL), actual)


def test_early_quote_cannot_become_a_funded_first_edition(store, monkeypatch):
    close = HK.close(DAY)
    early = close + timedelta(minutes=10)
    settled = close + freshness.DELAY
    assert freshness.provisional(HK, DAY, early.isoformat())
    assert not freshness.provisional(HK, DAY, settled.isoformat())
    assert not freshness.provisional(HK, DAY, "unknown")
    seed(store, "hk")
    draft = engine.calculate(store, Client(), "hk", mode="cached", now=early)
    assert draft["coverage"]["provisional"]
    assert all(v["scale"] == 0 for v in draft["diagnostics"].values())
    assert not store.editions("hk", 5) and not store.signals("hk")
    assert freshness.describe(HK, early, draft, {})["state"] == "settling"
    next_step = freshness.describe(HK, settled, draft, {})
    assert next_step["mode"] == "daily" and next_step["state"] == "pending"

    # A new real close occurring during a refresh must still prevent publication.
    class Later(datetime):
        @classmethod
        def now(cls, tz=None):
            return HK.close(date(2026, 12, 28)).astimezone(tz)

    monkeypatch.setattr(engine, "datetime", Later)
    with pytest.raises(FeedError, match="更新期间"):
        engine.calculate(store, Client(), "hk", mode="cached", now=settled)


@pytest.mark.parametrize("late", [False, True])
def test_settled_retry_handles_partial_failure_and_restarts(store, monkeypatch, late):
    from rl_quant_trading.studio import store as sql

    market = MARKETS["us"]
    day = market.completed(NOW)
    assert market.shortened(day)
    ready = market.close(day) + freshness.DELAY
    early = ready - timedelta(seconds=15)
    now = ready + timedelta(seconds=12, microseconds=412000)
    current = [early]
    monkeypatch.setattr(sql, "stamp", lambda: current[0].isoformat(timespec="seconds"))
    seed(store, "us", count=30, sessions=290)
    old = store.get("quotes", "us")
    raw = store.series("us", market.benchmark)
    code = next(iter(old))
    new = {s: dict(q) for s, q in old.items()}
    new[code]["shares"] += 101
    calls = []

    def updated_quotes(*args):
        calls.append("quotes")
        return new

    def unavailable(*args):
        calls.append("index")
        raise FeedError("延迟")

    if late:
        # Both feeds finished after the buffer despite starting before it.
        current[0] = ready + timedelta(seconds=2)
        store.put("quotes", "us", old)
        store.write_bars("us", market.benchmark, "fixture", raw)
        monkeypatch.setattr(sync, "quotes", lambda *_: old)
        sync._supply(store, Client(), market, early, False)
    current[0] = now
    monkeypatch.setattr(sync, "quotes", updated_quotes)
    monkeypatch.setattr(sync, "fetch_index", unavailable)
    _, _, _, status = sync.supply(store, Client(), market, now, mode="daily")
    assert status["provisional"] and sorted(calls) == ["index", "quotes"]
    assert store.get("quotes", "us")[code]["shares"] == new[code]["shares"]
    # Cached requests cannot silently clear an unresolved close.
    _, _, _, cached = sync.supply(store, Client(), market, now, mode="cached")
    assert cached["provisional"] and len(calls) == 2
    monkeypatch.setattr(sync, "fetch_index", lambda *_: ("fixture", raw))
    _, _, eligible, settled = sync.supply(store, Client(), market, now, mode="daily")
    assert not settled["provisional"]
    assert len(eligible) == 30 and not settled["pendingCloses"]
    assert store.series("us", code)[-1, 5] == new[code]["shares"]
    assert len(calls) == 2
    review = store.get("close_review", "us")
    assert not sync.pending_rechecks(store.bar_info("us"), day, review)
    assert not sync.pending_rechecks(
        store.bar_info("us"), day, {"day": str(day), "before": now.isoformat()}
    )
