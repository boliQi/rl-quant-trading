"""Accounting and date alignment of the single-capital two-horizon study."""

from types import SimpleNamespace

import numpy as np
import pytest

from fixtures_market import histories
from rl_quant_trading.studio import joint, long_range as lr
from rl_quant_trading.studio.factors import panel
from rl_quant_trading.studio.markets import MARKETS, iso
from rl_quant_trading.studio.net import FeedError
from rl_quant_trading.studio.store import Store, dump


def market(n=520):
    items = histories("us", 24, sessions=n)
    p = panel(MARKETS["us"], items[MARKETS["us"].benchmark], items)
    p.closes[:] = 10
    p.opens[:] = 10
    p.index[:, 1:5] = 10
    signals = {h: lr.Signals.empty(n) for h in joint.H}
    for k, (h, signal) in enumerate(signals.items()):
        signal.ready[120 + k : -h] = True
        for slots in signal.top.values():
            slots[:] = np.arange(lr.PICKS) + k * lr.PICKS
    return p, signals


def test_same_open_long_priority_single_cash_and_isolated_controls():
    p, _ = market()
    picks = np.arange(lr.PICKS)
    books, bands = joint.Accounts(0.01), lr.TradingBands(p)
    for k in (1, 0):
        books.open(p, bands, 0, 0, k, picks, 1)
    assert books.fills[0].tolist() == [0, lr.PICKS]
    assert books.conflicts[0].tolist() == [lr.PICKS, 0]
    assert books.fills[joint.MIXED].tolist() == [lr.PICKS, 0]
    assert books.fills[joint.MIXED + 5].tolist() == [0, lr.PICKS]
    assert books.cash[0, 0, 0] == 1
    assert abs(books.cash[0, 1, 0]) < 1e-14
    books.close(p, bands, 1)
    assert joint._paths(books.equity[:, :, 0], 0.35)[0] == pytest.approx(0.35 + 0.65 / 1.005)
    for i in range(2, 64):
        books.close(p, bands, i)
    assert books.cash[0, 1] == pytest.approx((1 - books.fees) / (1 + books.fees))
    assert books.cash[joint.MIXED, 0] == pytest.approx(books.cash[0, 1])
    assert (books.asset < 0).all()


def test_locked_share_and_slot_cannot_be_spent_until_sale_close():
    p, _ = market()
    books, bands = joint.Accounts(0), lr.TradingBands(p)
    picks = np.arange(lr.PICKS)
    p.opens[1, 1] = np.nan
    p.closes[5, 0] = np.nan
    books.open(p, bands, 0, 0, 0, picks, 1)
    for i in range(1, 6):
        books.close(p, bands, i)
    assert books.blocked[0, 0] == books.delayed[0, 0] == books.stale[0, 0] == 1
    assert books.equity[0, 0, 0] == pytest.approx(1)
    assert books.cash[0, 0, 0] == pytest.approx(0.9)
    # The delayed sale at today's close may not pay for today's buys.
    books.open(p, bands, 0, 5, 0, picks + 10, 1)
    assert books.cash[0, 0, 0] == pytest.approx(0.09)
    assert books.full[0, 0] == 1
    assert (books.asset[0, 0] == 0).any()
    assert 19 not in books.asset[0, 0]
    p.closes[6, 0] = 8
    books.close(p, bands, 6)
    assert books.cash[0, 0, 0] == pytest.approx(0.17)
    assert books.equity[0, 0, 0] == pytest.approx(0.98)
    assert not (books.asset[0, 0] == 0).any()


def test_all_offsets_shared_start_weight_drift_and_stress():
    p, signals = market()
    p.closes[122:, :10] *= 1.002
    p.closes[128:, 10:20] *= 1.05
    dates, path, books, index = joint.simulate(p, signals, None, "blend")
    assert dates[0] == p.dates[121] and dates[-1] == p.dates[-1]
    assert len(np.unique(joint.OFFSETS, axis=0)) == 315 + 5 + 63
    assert np.all(path[0] == 1)
    assert np.all(books.asset == -1)
    assert path[-1, 0, 1] > path[-1, 0, 0]
    stats = joint.scenario(dates, path, books, index)
    assert stats["start"] == iso(p.dates[121])
    assert stats["hold"] == 0
    assert stats["years"][-1] == stats["chart"][-1]
    assert stats["short"]["conflicts"] == stats["long"]["conflicts"] == 0
    assert stats["splits"]["35"]["endWeight"] < 0.35
    assert "NaN" not in str(dump(stats))
    for pct in (0, 5, 35, 100):
        x = stats["splits"][str(pct)]
        line = joint._paths(path, pct / 100)
        assert line.shape[1] == x["phases"] == {100: 5, 0: 63}.get(pct, 315)
        assert x["firstNet"] == pytest.approx(line[-1, 0] - 1, abs=1e-7)
        assert x["low"] <= x["annual"] <= x["high"]
        assert x["pressure"] < x["annual"]
        assert x["worst"] <= x["draw"] <= 0
        assert x["stressBeat"] <= x["beat"]
        if 0 < pct < 100:
            np.testing.assert_allclose(
                line, (path[:, :315, 0] * pct + path[:, :315, 1] * (100 - pct)) / 100
            )
    # In the absence of duplicate stocks or failed orders, single-sleeve
    # controls should also match the independent long-range simulator.
    for k, h in enumerate(joint.H):
        offset = joint.MIXED + 5 * k
        np.testing.assert_allclose(path[:, 0, k], path[:, offset, k])
        output = {}
        lr.run_phase(
            p,
            signals[h],
            h,
            121,
            np.ones(len(p.dates)),
            lr.TradingBands(p),
            arms=("blend",),
            detail=True,
            path_out=output,
        )
        assert path[-1, offset, k] == pytest.approx(output["series"]["blend"][-1], rel=1e-5)


def test_no_arbitrary_fallback_or_backfill_for_missing_reports_and_quotes(tmp_path):
    p, signals = market()
    paired = SimpleNamespace(coverage=np.zeros(len(p.dates)), top={}, source="synthetic")
    assert joint.simulate(p, signals, None, "reports") is None
    paired.coverage[150:] = 0.71
    for h in joint.H:
        paired.top[h] = signals[h].top["rule"].copy()
    for tag in ("control", "reports"):
        assert joint.schedule(signals, paired, tag)[0] == 150
    paired.coverage[151:] = 0.5
    assert joint.simulate(p, signals, paired, "control") is None
    assert joint.simulate(p, signals, paired, "reports") is None
    with pytest.raises(ValueError):
        joint.schedule(signals, paired, "bad")
    with pytest.raises(FeedError):
        joint.publish(Store(tmp_path), dict(market="us", asOf="2000-01-03"))
    p.index[122, 1] = 0
    with pytest.raises(ValueError):
        joint.simulate(p, signals, paired, "rule")
    signals[5].ready[:] = False
    with pytest.raises(FeedError):
        joint.evaluate(p, None, None, dict(name="us"), signals, paired, styles=("rule",))


def test_tail_cannot_change_initial_orders_or_prior_valuations():
    p, signals = market()
    _, path1, _, _ = joint.simulate(p, signals, None, "rule")
    p.opens[-10:] *= 1.25
    p.closes[-10:] *= 1.25
    _, path2, _, _ = joint.simulate(p, signals, None, "rule")
    np.testing.assert_equal(path1[:-10], path2[:-10])
    assert not np.array_equal(path1[-10:], path2[-10:])


def test_auction_netting_flat_prices_counts_fees_only_on_trades():
    from rl_quant_trading.studio import netting

    p, _ = market()
    b = lr.TradingBands(p)
    ids = np.arange(lr.PICKS)
    a = netting.Auction(0.01, 0.01)
    first, traded = a.cycle(p, b, 1, 6, ids, 1)
    np.testing.assert_allclose(first[0], 1 / (1 + a.half))
    np.testing.assert_allclose(traded[0], first[0])
    second, flow = a.cycle(p, b, 6, 11, ids, 1)
    assert flow[0, 2] == pytest.approx(0, abs=1e-10)
    assert flow[0, 0] > 1.9
    np.testing.assert_allclose(second[-1, 2:], first[0, 2:])
    final, last = a.cycle(p, b, 11, 12, None, 0)
    factor = (1 - a.half) / (1 + a.half)
    np.testing.assert_allclose(final[0], [factor[0] ** 2, factor[1] ** 2, factor[2], factor[3]])
    np.testing.assert_allclose(last, np.ones((1, 4)))
    assert not len(a.cols) and a.repeats == lr.PICKS


def test_auction_retains_failed_sale_locked_cash_no_fill_from_later_close():
    from rl_quant_trading.studio import netting

    p, _ = market()
    b = lr.TradingBands(p)
    ids = np.arange(lr.PICKS)
    a = netting.Auction(0, 0)
    a.cycle(p, b, 1, 6, ids, 1)
    p.opens[6:8, 0] = np.nan
    p.closes[6, 0] = np.nan
    p.closes[7, 0] = 9
    p.opens[8, 0] = 8
    p.closes[8, 0] = 22
    current, flow = a.cycle(p, b, 6, 11, ids + lr.PICKS, 1)
    np.testing.assert_allclose(current[:, 2], [1, 0.99, 0.98, 0.98, 0.98])
    np.testing.assert_allclose(a.cash, 0.08)
    assert len(a.cols) == lr.PICKS and 0 not in a.cols
    np.testing.assert_allclose(flow[0], 1.8)
    np.testing.assert_allclose(flow[2], 0.08 / 0.99)
    assert (a.halts == 1).all()


def test_auction_marks_an_unsold_stretch_and_releases_each_partial_sale_once():
    from rl_quant_trading.studio import netting

    p, _ = market()
    b = lr.TradingBands(p)
    a = netting.Auction(0, 0)
    a.cycle(p, b, 1, 64, np.arange(lr.PICKS), 1)
    p.opens[64:127, :3] = p.closes[64:127, :3] = np.nan
    p.opens[66:, 0] = 8
    p.opens[124:, 1] = 11
    p.closes[80:123, 1] = 12
    path, flow = a.cycle(p, b, 64, 127, None, 0)
    np.testing.assert_equal(a.cols, [2])
    np.testing.assert_allclose(a.cash, 0.89)
    np.testing.assert_allclose(path[[0, 1, 2, 16, 59, 60, 62], 0], [1, 1, 0.98, 1, 1, 0.99, 0.99])
    np.testing.assert_allclose(flow.sum(axis=0), 0.7 + 0.08 + 0.11)
    np.testing.assert_equal(a.halts, 3)


def test_auction_decides_targets_at_prior_close_without_using_same_day_high_or_close():
    from rl_quant_trading.studio import netting

    p, _ = market()
    b = lr.TradingBands(p)
    ids = np.arange(lr.PICKS)
    p.opens[1, 2] = 25
    p.opens[1, 4] = np.nan
    a = netting.Auction(0, 0)
    a.cycle(p, b, 1, 6, ids, 0.7)
    p.closes[1:6] *= 3
    other = netting.Auction(0, 0)
    other.cycle(p, b, 1, 6, ids, 0.7)
    np.testing.assert_allclose(other.units, a.units)
    np.testing.assert_allclose(other.cash, 0.3)
    np.testing.assert_allclose(other.units[0], other.units[2])
    assert (other.blocked == 1).all()
    with pytest.raises(ValueError):
        other.cycle(p, b, 6, 7, np.zeros(lr.PICKS, dtype=int), 1)


def test_auction_timing_sensitivity_finite_and_no_short_final_cycles():
    from rl_quant_trading.studio import netting

    p, signals = market()
    result = netting.study(p, signals, lambda *_: None)
    for h in (5, 63):
        v = result["blend"][str(h)]
        assert len(v["phases"]) == h and v["better"] == h
        assert v["net"]["annual"] > v["full"]["annual"]
        assert v["net"]["pressure"] < v["net"]["annual"]
        assert v["net"]["traded"] < v["full"]["traded"]
        assert abs(v["net"]["unreleased"]) < 1e-12 and v["baseline"] == 0
    dump(result)
