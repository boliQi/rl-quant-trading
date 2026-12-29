import numpy as np
import pytest

from rl_quant_trading.studio import diversification as div, long_range as lr
from test_experiments import sample
from test_holding_periods import mock_forecast


def test_pairwise_complete_adjacent_sessions_no_fill_and_no_dilution():
    rng = np.random.default_rng(75)
    levels = np.exp(rng.normal(0, 0.015, (221, 5)).cumsum(axis=0))
    levels[-30, 0] = np.nan
    levels[-60:, 1] = np.nan
    levels[:, 3] = 7
    levels[-67:, 4] = np.nan
    v, c = div.correlations(levels)
    assert c[0, 2] == 124 and c[1, 2] == 66
    assert not np.isfinite(v[:, :1][4, 0])
    assert np.isnan(v[3]).all() and np.isnan(v[4]).all()
    moves = levels[-126:] / levels[-127:-1] - 1
    for i, j in [(0, 1), (0, 2), (1, 2)]:
        ok = np.isfinite(moves[:, [i, j]]).all(axis=1)
        assert c[i, j] == c[j, i] == ok.sum()
        assert v[i, j] == pytest.approx(np.corrcoef(moves[ok][:, [i, j]].T)[0, 1])
    unobserved = div.describe(np.full((0, 2), np.nan), ["a", "b"])
    assert unobserved["pairs"] == [{"a": "b", "b": "a", "rho": None, "days": 0, "high": False}]


def test_ranked_reserve_retains_slots_and_respects_fixed_cutoff():
    rho = np.eye(10)
    rho[1, 0] = rho[0, 1] = 0.70
    rho[2, 0] = rho[0, 2] = np.nan
    assert div.choose(rho) == [0, 2, 3, 4, 5]
    assert div.choose(np.ones_like(rho)) == [0, 1, 2, 3, 4]
    # A rejected candidate does not block another candidate.
    rho[2, 1] = rho[1, 2] = 1.0
    assert div.choose(rho) == [0, 2, 3, 4, 5]


def test_no_signal_uses_later_prices_and_original_results_unchanged():
    p = sample()
    s = mock_forecast(p)
    p.closes[:, 1] = p.closes[:, 0]
    first, _ = div._ranked(p, s)
    assert 1 not in first.top["spread"][400, :5]
    p.closes[401:, 1] = p.closes[401:, 3]
    after, _ = div._ranked(p, s)
    assert np.array_equal(first.top["spread"][400, :5], after.top["spread"][400, :5])
    assert np.array_equal(s.top["blend"][400, :5], np.arange(5))
    rows = div.compare(p, {5: s}, ("full",))["full"]["5"]
    expected = lr.run_phase(p, s, 5, 400, None, lr.TradingBands(p), arms=("blend",), picks=5)
    assert expected["stats"]["blend"] == rows[0]["stats"]["blend"]
    summary = div.summarize(rows)
    assert summary["count"] == 5
    assert 0 < summary["changed"] <= summary["observations"]
