"""Strict separation of the signal, execution and liquidation close."""

import numpy as np
import pandas as pd
import pytest

from rl_quant_trading.studio import index_policy as ip
from rl_quant_trading.studio.markets import MARKETS, iso


def tape(n):
    days = pd.bdate_range("1973-01-02", periods=n).strftime("%Y%m%d").astype(np.int64)
    close = 200 + np.arange(n) / 10 + np.sin(np.arange(n) / 3) * 9
    return np.column_stack([days, close, close, close, close, np.ones(n), close])


def test_fixed_position_charges_only_entry_and_liquidation():
    prices = np.array([10.0, 9, 16, 15, 18, 8, 14])
    fee = 0.01
    nav, turnover = ip.path(prices, np.ones(3), 2, fee)
    expected = prices / 10 / (1 + fee)
    expected[-1] *= 1 - fee
    np.testing.assert_allclose(nav, expected)
    assert turnover == pytest.approx(1 / (1 + fee) + 1)
    nav, turnover = ip.path(prices, np.zeros(2), 3, fee)
    np.testing.assert_equal(nav, 1)
    assert turnover == 0
    with pytest.raises(ValueError):
        ip.path(prices, np.array([1.01, 0.3]), 3, fee)
    with pytest.raises(ValueError):
        ip.path(prices, np.array([0.2, -0.1]), 3, fee)
    with pytest.raises(ValueError):
        ip.path(prices, np.ones(3), 3, fee)


def test_drift_and_exit_cost_tallied_even_if_target_is_unchanged():
    # After the first day the risky holding has doubled, so must be trimmed.
    nav, traded = ip.path(np.array([1.0, 2.0, 0.5]), np.array([0.5, 0.5]), 1, 0.01)
    opening = 1 / 1.005
    end_one = 1.5 * opening
    trimmed = (opening - 0.5 * end_one) / 0.995
    after = end_one - trimmed * 0.01
    assert nav[0] == pytest.approx(opening)
    assert nav[1] == pytest.approx(after)
    assert nav[-1] == pytest.approx(after * (0.5 + 0.125 * 0.99))
    assert traded == pytest.approx(0.5 * opening + trimmed / end_one + 0.2)


def test_signals_ignore_later_prices_and_execution_does_not_earn_same_day_jump():
    data = tape(132)
    signals = ip.targets(data)
    data[120:, 4] *= 12
    later = ip.targets(data)
    for k, values in signals.items():
        assert np.isnan(values[:119]).all()
        assert np.all((values[119:] >= 0) & (values[119:] <= 1))
        np.testing.assert_equal(values[:120], later[k][:120])
    data[120:, 4] = 3300
    data[131, 4] /= 80
    cash = np.zeros(len(data))
    cash[119] = 1.0
    r = ip.phase(data, {"cash": cash}, 5, 0, 0)
    assert r["signal"] == iso(data[119, 0])
    assert r["first"] == iso(data[120, 0])
    assert r["cycles"] == 2
    assert r["end"] == iso(data[130, 0])
    assert r["stats"]["hold"]["net"] == 0
    assert r["stats"]["cash"]["net"] == 0
    assert r["stats"]["cash"]["target"] == 0.5
    assert r["stats"]["cash"]["annual"] is None


def test_all_offsets_have_fair_baselines_and_daily_drawdowns():
    data = tape(810)
    data[480, 4] /= 10
    out = ip.compare(data, MARKETS["hk"])
    for h in [5, 63]:
        r = out[str(h)]
        assert len(r["phases"]) == h
        assert len(r["years"]) >= 2
        for i, item in enumerate(r["phases"]):
            assert item["offset"] == i
            assert item["first"] == iso(data[120 + i, 0])
            assert item["stats"]["hold"]["drawdown"] < -0.85
            assert item["stats"]["risk"]["stressAnnual"] <= item["stats"]["risk"]["annual"]
            assert "years" not in item
        for name, stats in r["scores"].items():
            assert stats["worst"] == min(item["stats"][name]["drawdown"] for item in r["phases"])
    assert ip.compare(data[:200], MARKETS["cn"]) is None
    with pytest.raises(ValueError):
        ip.targets(data[::-1])
