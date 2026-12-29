"""Test quantities fixed before the open, cash, risk and paired comparisons."""

from types import SimpleNamespace
import numpy as np
import pytest
from rl_quant_trading.studio import allocation_study as sz, long_range as lr
from rl_quant_trading.studio.markets import MARKETS


def fixture(n=11):
    prices = np.full((n, 5), 100.0, float)
    dates = np.array([20251001 + r for r in range(n)])
    return SimpleNamespace(
        market=MARKETS["us"],
        dates=dates,
        opens=prices.copy(),
        closes=prices.copy(),
        symbols=["AB" + str(i) for i in range(5)],
        constraints=None,
        index=np.full((n, 7), 100.0),
    )


def test_fixed_quantities_skip_high_opens_keep_low_opens_and_carry_unsold():
    p = fixture()
    p.opens[1] = [100, 102, 96, 90, 100]
    p.closes[5] = [109.0, 80.0, 84.0, 110.0, np.nan]
    bands = lr.TradingBands(p)
    ceiling, loss, plans = sz.weights(5, np.full(5, 0.02), 0.0015)
    assert np.allclose(ceiling, 1.005)
    fills = sz.purchases(p, bands, np.arange(5), ceiling, 0, 5)
    assert list(fills) == [0, 2, 3, 4]
    weights = plans["full"]
    book = lr.Account(0.0015)
    path, spent, count = sz.cycle(book, p, bands, 0, 5, weights, fills, None, set())
    assert count == 4 and list(book.locked) == [4]
    assert abs(spent - (100 + 96 + 90 + 100) / 100.5 * 0.2) < 1e-8
    units = 0.2 / (100.5 * (1 + book.half))
    expected = 1 - spent + units * (109 + 84 + 110) * (1 - book.half)
    np.testing.assert_allclose(book.cash, expected, atol=1e-10)
    np.testing.assert_allclose(book.nav, expected + units * 100, atol=1e-10)
    np.testing.assert_allclose(path[-1], book.nav[0], atol=1e-10)
    # Proceeds from a pending sale do not fund this cycle. A locked name
    # cannot be repurchased, even if it is unlocked at this cycle's first close.
    with pytest.raises(ValueError, match="缺少信号日价格"):
        sz.purchases(p, bands, np.arange(5), ceiling, 5, 5)
    # For the next cycle emulate a late mark on an already reserved position.
    p.closes[5, 4] = 100.0
    p.opens[6] = p.closes[5]
    p.closes[10, :4] = p.opens[6, :4]
    p.closes[6, 4] = 120.0
    before = book.nav.copy()
    cash = book.cash.copy()
    qty = book.locked[4][0].copy()
    new = sz.purchases(p, bands, np.arange(5), ceiling, 5, 5)
    path, spent, count = sz.cycle(book, p, bands, 5, 5, weights, new, None, set())
    assert count == 4 and not book.locked
    assert spent == pytest.approx((cash[1] / before[1]) * 80 / 100.5)
    money = cash * 80.0 / 100.5
    expected = (
        cash - money + money / (1 + book.half) * (1 - book.half) + qty * 120.0 * (1 - book.half)
    )
    np.testing.assert_allclose(book.cash, expected, atol=1e-10)
    np.testing.assert_allclose(book.nav, expected, atol=1e-10)
    np.testing.assert_allclose(path[-1], book.nav[0], atol=1e-10)


@pytest.mark.parametrize("h", [5, 63])
def test_allocations_keep_same_targets_and_respect_limits(h):
    for seed in range(40):
        atr = np.random.default_rng(seed).uniform(0.001, 0.13, 5)
        ceiling, loss, weights = sz.weights(h, atr.tolist(), 0.0045)
        assert set(sz.NAMES) == set(weights)
        for k in ("priority", "proportional"):
            assert np.all(weights[k] <= 0.150000001) and np.all(weights[k] * loss <= 0.005000001)
            assert weights[k] @ loss <= 0.020000001
            assert weights[k].sum() <= (0.35 if h == 5 else 0.65) + 1e-8
        np.testing.assert_allclose(weights["equal"], weights["priority"].mean())
        np.testing.assert_allclose(weights["matched"], weights["proportional"].mean())
        for i in range(1, 5):
            np.testing.assert_array_equal(weights[f"rotate{i}"], np.roll(weights["priority"], i))
        assert (ceiling > 1).all()
        assert (loss > 0.0045).all()


@pytest.mark.parametrize("atr", [[0.05] * 4, [0.05] * 6, [np.nan] * 5, [-1.0] * 5, [1.0] * 5])
def test_reject_incomplete_or_invalid_signal(atr):
    with pytest.raises(ValueError):
        sz.weights(63, atr, 0.003)


def test_receipt_replaces_mark_and_cannot_be_spent_earlier():
    p = fixture()
    bands = lr.TradingBands(p)
    p.closes[4:, 4] = np.nan
    receipt = SimpleNamespace(column=4, day=8, adjusted=90.0, stock_part=30.0)
    paid = set()
    book = lr.Account(0.0015)
    b, _, w = sz.weights(5, [0.02] * 5, 0.0015)
    new = sz.purchases(p, bands, np.arange(5), b, 0, 5)
    sz.cycle(book, p, bands, 0, 5, w["full"], new, {4: receipt}, paid)
    assert not paid and 4 in book.locked
    start = book.nav.copy()
    cash = book.cash.copy()
    qty = book.locked[4][0]
    path, spent, entries = sz.cycle(book, p, bands, 5, 5, np.zeros(5), {}, {4: receipt}, paid)
    assert spent == entries == 0 and not book.locked and paid == {4}
    np.testing.assert_allclose(path[:2], start[0])
    np.testing.assert_allclose(book.cash, cash + qty * (90.0 - 30.0 * book.half))
    np.testing.assert_allclose(path[2:], book.cash[0])
    np.testing.assert_allclose(book.nav, book.cash)


def test_missing_cycle_and_same_date_fund_basis():
    p = fixture()
    p.index[1, 1] = 80
    p.index[10, 4] = 120
    s = lr.Signals.empty(11)
    s.atr = {"blend": np.full_like(s.top["blend"], 0.02, dtype=float)}
    s.ready[0] = True
    s.top["blend"][0, :5] = np.arange(5)
    p.opens[1, :] = 100.5
    # Stay inside despite binary rounding at the exact price threshold.
    s.atr["blend"][0, :5] = 0.02001
    p.closes[5, :] = 110.0
    funds = {"2025-10-02": [0, 80, 0, 0, 80, 0, 72], "2025-10-11": [0, 1, 0, 0, 120, 0, 108]}
    bands = lr.TradingBands(p)
    r = sz.phase(p, s, bands, 5, 0, funds=funds)
    assert r["index"] == pytest.approx(0.5)
    assert not r["annual"] and r["cycles"] == 2 and r["live"] == 1
    assert r["fund"] == pytest.approx(1.5 * (1 - 0.0035 / 2) / (1 + 0.0035 / 2) - 1)
    x = r["methods"]["full"]
    assert x["target"] == 0.5 and x["entries"] == 5
    assert x["index"] == pytest.approx(0.5 * x["used"])
    assert x["fund"] == pytest.approx(x["used"] * r["fund"])
    assert x["zero"] == x["stress"] < x["regular"]
    z = sz.phase(p, s, bands, 5, 0, funds={k: v for k, v in funds.items() if k != "2025-10-02"})
    assert z["fund"] is None
    assert sz.compare([z])["priority"]["stress"]["fund"] == {"wins": 0, "n": 0, "median": None}
    with pytest.raises(ValueError):
        sz.compare([r, dict(z, annual=True)])
    with pytest.raises(ValueError):
        sz.replay(p, s, 5, True)


def test_rotation_compares_per_offset_before_aggregation_and_flags_ties():
    rows = []
    for n in range(3):
        vals = {
            name: dict(stress=0.05, zero=0.04, drawdown=-0.02, index=0.04, fund=None)
            for name in sz.NAMES
        }
        vals["priority"].update(stress=[0.04, 0.06, 0.07][n], zero=0.02)
        for j, v in enumerate([0.03, 0.04, 0.06, 0.08], 1):
            vals[f"rotate{j}"].update(stress=v, drawdown=-0.1 * j)
        rows.append({"annual": True, "methods": vals})
    r = sz.compare(rows)["priority"]
    assert r["drawdown"]["rotated"] == pytest.approx(-0.25)
    assert r["stress"]["rotated"]["wins"] == 2 and r["zero"]["rotated"]["wins"] == 0
    assert r["stress"]["rotated"]["median"] == pytest.approx(0.01)
    assert r["stress"]["index"]["wins"] == 2 and r["stress"]["fund"]["n"] == 0
