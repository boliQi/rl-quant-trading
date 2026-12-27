"""Verified cash consideration is a delayed credit, never a fill or a selection input."""

from types import SimpleNamespace
from dataclasses import replace
from datetime import date
import re

import numpy as np
import pytest

from rl_quant_trading.studio import cash_exits as exits, netting as n, long_range as lr
from rl_quant_trading.studio.markets import MARKETS, date_id, iso


def panel():
    mk = MARKETS["us"]
    days = np.array([date_id(mk.shift(date(2025, 1, 3), i)) for i in range(390)])
    prices = np.full((len(days), 20), 10.0)
    x = SimpleNamespace(
        market=mk,
        symbols=["TEST" + str(i) for i in range(20)],
        dates=days,
        opens=prices.copy(),
        closes=prices.copy(),
        raw=prices.copy(),
        index=np.tile([1, 10, 10, 10, 10, 1, 10], (len(days), 1)).astype(float),
        constraints=None,
    )
    x.index[:, 0] = days
    x.opens[6:, 0] = x.closes[6:, 0] = x.raw[6:, 0] = np.nan
    x.raw[:6, 0] = 20
    members = np.full_like(prices, True, dtype=bool)
    members[6:, 0] = False
    deal = exits.CashDeal("TEST0", "Example", int(days[5]), int(days[6]), 20.4, "fixture")
    return x, members, deal


def test_only_verified_identifiers_and_dated_prices():
    p, member, deal = panel()
    bookings, details = exits.schedule(p, member, 5, deals=[deal])
    assert bookings[0].day == 11 and bookings[0].adjusted == pytest.approx(10.2)
    assert details[0]["available"] == iso(p.dates[11])
    assert details[0]["raw"] == 20 and details[0]["status"] == "matched"
    for d in (
        replace(deal, dollars=31),
        replace(deal, last=deal.last - 10000),
        replace(deal, ticker="TEST"),
        replace(deal, completed=deal.last - 1),
    ):
        assert not exits.schedule(p, member, 5, deals=[d])[0]
    with pytest.raises(ValueError, match="重复"):
        exits.schedule(p, member, 5, deals=[deal, deal])
    with pytest.raises(ValueError):
        exits.schedule(p, member, 0, deals=[deal])
    p.closes[7, 0] = 1
    assert not exits.schedule(p, member, 5, deals=[deal])[0]
    p.closes[7, 0] = np.nan
    member[:] = False
    assert not exits.schedule(p, member, 5, deals=[deal])[0]


def test_no_earlier_credit_and_no_quote_or_turnover_at_receipt():
    p, member, deal = panel()
    bands = lr.TradingBands(p)
    receipts, _ = exits.schedule(p, member, 5, deals=[deal])
    a = n.Auction(0, 0, receipts=receipts)
    a.cycle(p, bands, 1, 6, np.arange(10), 1)
    path, flow = a.cycle(p, bands, 6, 11, None, 0)
    np.testing.assert_allclose(a.cash, 0.9)
    np.testing.assert_allclose(path, 1)
    np.testing.assert_allclose(np.sum(flow, axis=0), 0.9)
    # At the open of day 11 the locked tenth still cannot be spent.
    x, v = a.cycle(p, bands, 11, 20, np.arange(10, 20), 1)
    np.testing.assert_allclose(x, 1.002)
    np.testing.assert_allclose(a.cash, 0.102)
    np.testing.assert_allclose(v[0], 0.9)
    assert a.credited == {"full": {0}, "net": {0}}
    assert not np.isfinite(p.closes[6:, 0]).any()
    path, _ = a.cycle(p, bands, 20, 40, None, 0)
    np.testing.assert_allclose(path, 1.002)
    np.testing.assert_allclose(a.cash, 1.002)
    assert not len(a.cols)


def test_mid_cycle_cash_and_a_delayed_sale_rebase_later_turnover_only():
    p, member, deal = panel()
    bands = lr.TradingBands(p)
    p.opens[6:17, 1] = np.nan
    receipts, _ = exits.schedule(p, member, 5, deals=[deal])
    a = n.Auction(0, 0, receipts=receipts)
    a.cycle(p, bands, 1, 6, np.arange(10), 1)
    prices, turn = a.cycle(p, bands, 6, 26, None, 0)
    np.testing.assert_allclose(prices[:5], 1)
    np.testing.assert_allclose(prices[5:], 1.002)
    np.testing.assert_allclose(turn[0], 0.8)
    np.testing.assert_allclose(turn[11], 0.1 / 1.002)
    np.testing.assert_allclose(a.cash, 1.002)
    assert not np.any(turn[1:11])
    assert not np.any(turn[12:])


def test_receipts_credit_only_actual_holdings_and_remove_their_mark_once():
    p, member, deal = panel()
    receipts, _ = exits.schedule(p, member, 5, deals=[deal])
    a = n.Auction(0.01, 0.02, receipts=receipts)
    path, volume = a.cycle(p, lr.TradingBands(p), 1, 17, np.arange(10), 1)
    half = np.array([0.005, 0.015] * 2)
    np.testing.assert_allclose(path[9], 1 / (1 + half))
    np.testing.assert_allclose(path[10], 1.002 / (1 + half))
    np.testing.assert_allclose(a.cash, 0.102 / (1 + half))
    np.testing.assert_allclose(np.sum(volume, axis=0), 1 / (1 + half))
    assert list(a.cols) == list(range(1, 10))
    other = n.Auction(0, 0, receipts=receipts)
    x, _ = other.cycle(p, lr.TradingBands(p), 1, 16, np.arange(10, 20), 1)
    np.testing.assert_allclose(x, 1.0)
    assert not other.credited["net"]


def test_archive_too_short_and_future_quotes_do_not_trigger_payment():
    p, member, deal = panel()
    p.dates = p.dates[:9]
    assert exits.schedule(p, member, 5, deals=[deal])[1][0]["status"] == "pending"
    assert exits.schedule(p, member, 5, deals=[replace(deal, completed=20990103)]) == ({}, [])
    p, member, deal = panel()
    before = exits.schedule(p, member, 5, deals=[deal])
    p.opens[13:, 0] = p.closes[13:, 0] = 999
    assert before == exits.schedule(p, member, 5, deals=[deal])


def test_original_and_sensitivity_have_same_clock_and_separate_terminals():
    p, member, deal = panel()
    signal = lr.Signals.empty(len(p.dates))
    signal.ready[1:5] = True
    signal.top["blend"][:] = np.arange(10)
    receipts, _ = exits.schedule(p, member, 5, deals=[deal])
    base = n.compare(p, signal, 5, budget=False)
    sensitivity = n.compare(p, signal, 5, budget=False, receipts=receipts)
    again = n.compare(p, signal, 5, budget=False)
    assert again == base
    assert len(base["residual"]) == 1 and base["residual"][0]["net"]["phases"] == 4
    assert not sensitivity["residual"] and sensitivity["credits"]["TEST0"]["net"] == 4
    assert all(base[k] == sensitivity[k] for k in ("start", "end", "baseline"))
    assert sensitivity["net"]["pressure"] > base["net"]["pressure"]
    assert sensitivity["net"]["unreleased"] == 0


def test_cash_registry_references_are_public_filings_with_unique_ids_and_valid_dates():
    assert len(exits.DEALS) == len({r.ticker for r in exits.DEALS}) >= 30
    for x in exits.DEALS:
        assert x.dollars > 0 and date.fromisoformat(iso(x.last)) <= date.fromisoformat(
            iso(x.completed)
        )
        assert re.fullmatch(r"[A-Z]+(-\d{6})?", x.ticker)
        for link in filter(None, (x.filing, x.supporting)):
            assert re.fullmatch(r"\d+/\d+/[\w.-]+\.(?:htm|xml|txt)", link)
