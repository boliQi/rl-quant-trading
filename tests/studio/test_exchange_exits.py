"""Acquisition exchange terms affect locked proceeds only, without changing history."""

from dataclasses import replace
from datetime import date
from types import SimpleNamespace

import numpy as np
import pytest

from rl_quant_trading.studio import exchange_exits as ex, long_range as lr
from rl_quant_trading.studio.markets import MARKETS, date_id, iso


def fixture():
    market = MARKETS["us"]
    days = np.array([date_id(market.shift(date(2024, 1, 2), j)) for j in range(115)])
    idx = np.tile([0, 10, 10, 10, 10, 100, 10], (len(days), 1)).astype(float)
    idx[:, 0] = days
    prices = np.full((len(days), 2), 10.0)
    p = SimpleNamespace(
        symbols=["OLD", "NEW"],
        market=market,
        dates=days,
        closes=prices.copy(),
        raw=prices.copy(),
        opens=prices.copy(),
        index=idx,
        volume=np.full_like(prices, 1000),
        constraints=None,
    )
    members = np.full_like(prices, True, dtype=bool)
    members[81:, 0] = False
    p.opens[81:, 0] = p.raw[81:, 0] = p.closes[81:, 0] = np.nan
    p.closes[86:, 1] = 12.0
    deal = ex.Deal("OLD", "Old", int(days[80]), int(days[81]), 5.0, "example", "NEW", 0.5)
    return p, members, deal


def test_swap_credit_dates_costs_and_no_reinvestment_in_cycle():
    p, member, d = fixture()
    original = p.closes.copy()
    schedule, details = ex.schedule(p, member, 5, deals=[d])
    assert details[-1]["available"] == iso(p.dates[86])
    assert schedule[0] == ex.Credit(0, 86, 11.0, 6.0)
    later, _ = ex.schedule(p, member, 20, deals=[d])
    assert later[0].day == 101
    np.testing.assert_array_equal(original, p.closes)
    book = lr.Account(0.01)
    bands = lr.TradingBands(p)
    nav, _ = book.step(p, bands, 76, 5, np.array([0]), 1.0, picks=1)
    assert 0 in book.locked
    paid = set()
    ex.credit(book, nav, 76, schedule, paid)
    assert not paid and book.cash[0] == pytest.approx(0)
    qty, mark = book.locked[0]
    nav, _ = book.step(p, bands, 81, 7, np.array([1]), 1.0, picks=1)
    assert book.entered == 1
    ex.credit(book, nav, 81, schedule, paid)
    np.testing.assert_allclose(nav[:4], qty[0] * mark)
    np.testing.assert_allclose(nav[4:], qty[0] * (11 - 6 * 0.005))
    np.testing.assert_allclose(book.cash, qty * (11 - 6 * book.half))
    assert not book.locked and paid == {0}
    assert nav[-1] == pytest.approx(book.nav[0])
    book.locked[0] = (qty, mark)
    with pytest.raises(ValueError, match="重复"):
        ex.credit(book, nav, 81, schedule, paid)


def test_missing_or_mismatched_prices_never_create_cash():
    p, member, d = fixture()
    for deal in (
        replace(d, ratio=0.25),
        replace(d, successor="LOST"),
        replace(d, last=int(p.dates[70])),
    ):
        assert not ex.schedule(p, member, 5, deals=[deal])[0]
    for deal in (replace(d, cash=-1), replace(d, successor=d.symbol), replace(d, ratio=np.nan)):
        with pytest.raises(ValueError):
            ex.schedule(p, member, 5, deals=[deal])
    with pytest.raises(ValueError):
        ex.schedule(p, member, 5, deals=[d, d])
    with pytest.raises(ValueError):
        ex.schedule(p, member, 1, deals=[d])
    p.opens[85, 0] = 9.0
    assert not ex.schedule(p, member, 5, deals=[d])[0]
    p.opens[85, 0] = np.nan
    p.volume[86, 1] = 0
    assert not ex.schedule(p, member, 5, deals=[d])[0]
    pending = replace(d, last=int(p.dates[-3]), completed=int(p.dates[-2]))
    member[-3, 0] = True
    schedule, details = ex.schedule(p, member, 5, deals=[pending])
    assert not schedule and details[-1]["status"] == "pending"


def test_contingent_rights_never_added_to_consideration():
    p, member, d = fixture()
    offer = replace(d, cash=9.0, rights=3.0, successor="", ratio=0.0)
    p.closes[80, 0] = 8.0
    schedule, _ = ex.schedule(p, member, 5, deals=[offer])
    assert schedule[0].adjusted == pytest.approx(7.2)
    assert schedule[0].stock_part == 0
    assert not ex.schedule(p, member, 5, deals=[replace(offer, rights=0)])[0]


def test_archived_successor_needs_prior_agreement_and_complete_dates():
    p, member, d = fixture()
    data = p.index.copy()
    data[86:, 6] = 12
    p.raw[80, 1] = np.nan
    original = p.raw.copy()
    source = SimpleNamespace(series=lambda table, symbol: data)
    assert not ex.schedule(p, member, 5, deals=[d])[0]
    receipts, details = ex.schedule(p, member, 5, source, deals=[d])
    assert receipts[0].adjusted == pytest.approx(11.0)
    assert details[-1]["verified"]["support"] == 80
    np.testing.assert_array_equal(original, p.raw)
    data[20:80:2, 6] = 11
    assert not ex.schedule(p, member, 5, source, deals=[d])[0]
    data[:80, 6] = 10
    data[85, 0] -= 1
    assert not ex.schedule(p, member, 5, source, deals=[d])[0]


def test_filing_identifiers_are_distinct_and_not_mixed_with_cash_list():
    ids = {d.symbol for d in ex.DEALS}
    assert len(ids) == len(ex.DEALS) == 27
    assert not ids.intersection(d.ticker for d in ex.cash_exits.DEALS)
    assert all(d.filing.split("/")[0].isdigit() and d.last <= d.completed for d in ex.DEALS)
