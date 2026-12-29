from __future__ import annotations

import numpy as np
import pytest

from rl_quant_trading.studio import long_range as lr, selection_audit as audit
from rl_quant_trading.studio.factors import factors
from test_experiments import sample


def test_price_gate_keeps_boundaries_and_excludes_missing():
    atr = np.array([0.065, 0.0651, 0.05, 0.05])
    long = audit._mask(
        63, atr, 0.9, 0.25, 0.12, r63=-0.1, relative60=np.array([0.89, 0.9, np.nan, 1])
    )
    assert long.tolist() == [False, True, False, True]
    short = audit._mask(5, atr, 0.9, -0.06, -0.09, r1=np.array([0.094, 0.02, 0.095, np.nan]))
    assert short.tolist() == [True, False, False, False]
    assert not audit._mask(5, 0.05, 0.7, -0.061, 0.01, r1=0.0)
    assert not audit._mask(63, 0.05, 0.7, 0.0, 0.25, r63=0.2, relative60=1.0)


def test_gate_matches_trailing_factors_and_draws_ignore_future():
    p = sample()
    t = np.array([400, 410, 455])
    cols = np.arange(0, len(p.symbols), 2)
    frame = factors(p, t)
    raw = frame.raw
    atr = raw["atr"][:, cols]
    valid = frame.valid[:, cols]
    blend = frame.rule[5][:, cols]
    trial = audit.PriceScreen(p, draws=3)
    for h in [5, 63]:
        formula = audit._mask(
            h,
            raw["atr"],
            raw["vol20"],
            raw["trend"],
            raw["r5"],
            r1=raw["r1"],
            r63=raw["r63"],
            relative60=p.closes[t] / raw["ma60"],
        )
        assert np.array_equal(trial.gate(h, t, cols, atr), formula[:, cols])
    trial.observe(5, t, cols, valid, blend, atr)
    p.closes[t[-1] + 1 :] *= 3.5
    again = audit.PriceScreen(p, draws=3)
    # A different block layout should not change the chosen names.
    for i in [2, 0, 1]:
        again.observe(5, t[[i]], cols, valid[[i]], blend[[i]], atr[[i]])
    for key, lists in trial.signals[5].top.items():
        assert np.array_equal(lists, again.signals[5].top[key])
        for i, row in enumerate(lists[t]):
            names = row[row >= 0]
            assert len(set(names)) == len(names)
            assert set(names) <= set(cols[valid[i]])
            if key.startswith("screened"):
                assert set(names) <= set(cols[valid[i] & trial.gate(5, t, cols, atr)[i]])
    trial.signals[5].ready[t] = False
    with pytest.raises(ValueError, match="不一致"):
        trial.attach(again.signals)


def test_empty_and_partial_cohorts_never_trade_negative_column():
    p = sample()
    n = len(p.dates)
    origin = n - 6
    signal = lr.Signals.empty(n)
    signal.ready[origin] = True
    signal.atr = {"blend": np.full((n, 10), 0.02)}
    c = p.closes[origin, 0]
    p.opens[origin + 1, 0] = c
    p.closes[origin + 1 :, 0] = 1.1 * c
    p.closes[origin + 1 :, -1] = 100000
    bands = lr.TradingBands(p)

    def result():
        return lr.run_phase(
            p, signal, 5, origin, None, bands, arms=("blend",), conditional=True, picks=5
        )["stats"]["blend"]

    assert result()["entries"] == 0 and result()["net"] == 0
    signal.top["blend"][origin, 0] = 0
    row = result()
    half = p.market.cost_bps / 20000
    assert row["entries"] == 1
    assert row["net"] == pytest.approx((1.1 * (1 - half) / (1 + half) - 1) / 5, abs=1e-6)
    drawn = audit._sample([3, 5], np.random.default_rng(1), 7)
    assert all(set(row[:2]) == {3, 5} and np.all(row[2:] == -1) for row in drawn)
