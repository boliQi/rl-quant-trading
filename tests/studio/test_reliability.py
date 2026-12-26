"""Only a single time grid contributes to the reported uncertainty range."""

import numpy as np
import pytest
from rl_quant_trading.studio.reliability import block_range, paired


def test_cash_costs_and_matched_capital():
    result = paired(
        np.array([20251201, 20251208, 20251215]),
        np.array([0.1, 0.1, -0.5]),
        np.array([[1.2, np.nan], [1.1, 1.1], [1.1, 1.5]]),
        np.array([[1, 0], [1, 1], [0, 0]], dtype=bool),
        np.array([[1, 1], [0, 0], [0, 1]], dtype=bool),
        0,
    )
    assert result["positions"] == 3 and result["blocked"] == 1
    assert result["fill"] == 0.5 and result["active"] == 2
    assert result["table"][0]["net"] == pytest.approx(0.21)
    assert result["table"][0]["positive"] == 1
    assert result["index"] == pytest.approx(0.155)
    assert result["extra"] == pytest.approx(0.05 / 3, abs=0.000001)
    assert result["withoutBest"] == 0 and result["bestSignal"] == "2025-12-01"
    assert result["interval"] is None
    assert result["table"][-1]["net"] == pytest.approx(1.094 * 1.089 - 1)


def test_circular_blocks_reproducible_and_minimum_active():
    assert block_range(np.full(23, 0.4)) is None
    low = block_range(np.full(40, -0.01))
    assert low["lo"] == low["hi"] == -0.01
    q = np.linspace(-0.045, 0.045, 120)
    assert block_range(q) == block_range(q)
    assert block_range(q)["lo"] < 0 < block_range(q)["hi"]
    prices = np.full((30, 3), 1.1)
    mask = np.zeros_like(prices, dtype=bool)
    mask[:12] = True
    record = paired(np.full(30, 20261220), np.zeros(30), prices, mask, ~mask, 0.01)
    assert record["interval"] is None
    mask[:24] = True
    assert (
        paired(np.full(30, 20261220), np.zeros(30), prices, mask, ~mask, 0.01)["interval"]["lo"] > 0
    )
