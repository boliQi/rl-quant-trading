"""Shared-sample risk, deterministic targets and auction limitations."""

from __future__ import annotations

from datetime import date, timedelta
import json
from types import SimpleNamespace

import numpy as np
import pytest

from rl_quant_trading.studio import basket_risk as risk, basket_trial as trial
from rl_quant_trading.studio.markets import MARKETS, date_id


@pytest.mark.parametrize("x", [[0] * 5, [1] * 4, [None] * 5, [np.inf] * 5, [-1] * 5])
def test_invalid_volatilities(x):
    with pytest.raises(ValueError):
        risk.inverse(x)


def test_capped_inverse_against_independent_bisection():
    rng = np.random.default_rng(242638)
    for j in range(50):
        x = np.exp(rng.normal(0, 0.4 + j / 7, 5)).clip(1e-8, 1e5)
        a, b = 0.0, float(x.max())
        for _ in range(90):
            c = (a + b) / 2
            if np.clip(c / x, 0.1, 0.3).sum() >= 1:
                b = c
            else:
                a = c
        np.testing.assert_allclose(risk.inverse(x), np.clip(b / x, 0.1, 0.3), rtol=1e-8, atol=1e-10)
    w = risk.inverse(np.array([1e-8, 1, 5, 10, 80]))
    assert w.min() == 0.1 and w.max() == 0.3


def panel(n=164):
    rng = np.random.default_rng(3917)
    price = 100 * np.cumprod(1 + rng.normal(0, 1, (n, 7)) * np.linspace(0.004, 0.03, 7), axis=0)
    d = date(2025, 1, 3)
    return SimpleNamespace(
        market=MARKETS["us"],
        closes=price,
        opens=np.vstack([price[0], price[:-1]]),
        volume=np.ones_like(price),
        symbols=list("ABCDEFG"),
        dates=np.array([date_id(d + timedelta(days=i)) for i in range(n)]),
        index=np.full((n, 7), 100.0),
        constraints=None,
    )


def test_adjacent_mask_and_read_only_presets():
    p = panel()
    p.volume[0, 1] = 0
    p.closes[2:22, 5] = np.nan
    cols = [6, 1, 5, 0, 4]
    changes, mask = risk.joint(p, 126, cols)
    assert mask.tolist() == [False] * 22 + [True] * 104
    raw, info = risk.weights(changes, len(mask))
    assert info["reason"] == "coverage"
    for w in raw.values():
        np.testing.assert_allclose(w, 0.2)
    p.volume[0, 1] = 1
    changes, mask = risk.joint(p, 126, cols)
    assert len(changes) == 105
    schemes, info = risk.weights(changes, len(mask))
    np.testing.assert_allclose(
        info["downside"], np.sqrt((np.minimum(changes, 0) ** 2).mean(axis=0))
    )
    np.testing.assert_allclose(info["volatility"], np.std(changes, axis=0, ddof=1))
    rows = [
        {
            "values": [
                {"total": float(p.closes[j, c] / p.closes[j - 1, c] - 1)}
                if mask[j - 1]
                else {"reason": "conflict"}
                for j in range(1, 127)
            ]
        }
        for c in cols
    ]
    assert risk.describe(rows[:3]) is None
    live = risk.describe(rows)
    assert live["pairs"] == 105
    for k, w in live["methods"].items():
        np.testing.assert_allclose(w, schemes[k])
    json.dumps(live, allow_nan=False)
    assert risk.weights(changes, 125)[1]["reason"] == "coverage"
    for i, tag in [(19, "declines"), (126, "flat")]:
        z = np.full((126, 5), 0.01)
        z[:i] = -0.01
        scheme, info = risk.weights(z, 126)
        assert info["reason"] == tag
        for w in scheme.values():
            np.testing.assert_allclose(w, 0.2)


@pytest.mark.parametrize(
    "cols", [[0, 1, 2, 2, 3], [0, 1, 2, 3, 9], [-1, 0, 1, 2, 3], [1, 2], [0, 1, 2.0, 3, 4]]
)
def test_bad_columns(cols):
    with pytest.raises(ValueError, match="名单"):
        risk.joint(panel(), 126, cols)


@pytest.mark.parametrize("h", [5, 63])
@pytest.mark.parametrize("market", list(MARKETS))
def test_target_budget_and_future_isolation(h, market):
    p = panel()
    p.market = MARKETS[market]
    args = (p, 126, [0, 1, 2, 3, 4], h, np.linspace(0.003, 0.09, 5))
    _, loss, split, info = risk.basket(*args)
    for key, w in split["common"].items():
        assert abs(w.sum() - info["size"]) < 1e-10
        assert 0.0001 < w.sum() <= (0.35 if h == 5 else 0.65) + 1e-10
        assert max(w * loss) <= 0.005000001 and w @ loss <= 0.020000001 and max(w) <= 0.15000001
        v = split["full"][key]
        assert min(v) >= 0.09999999 and max(v) <= 0.30000001 and np.isclose(v.sum(), 1)
        np.testing.assert_allclose(v * info["size"], w)
    p.closes[127:] = np.nan
    p.volume[127:] = 0
    _, _, w2, info2 = risk.basket(*args)
    assert info2 == info
    for key in risk.METHODS:
        np.testing.assert_array_equal(w2["common"][key], split["common"][key])


def test_tail_includes_initial_loss_and_uses_ceil():
    change = np.r_[-0.3, 0.2, -0.08, np.zeros(18)]
    stats = trial.daily(np.cumprod(1 + change))
    assert stats["tail"] == pytest.approx(-0.19)
    assert stats["drawdown"] == pytest.approx(-0.3)
    for sample in [[], [1, np.nan], [0]]:
        with pytest.raises(ValueError):
            trial.daily(sample)


def test_auction_accounting_and_previous_locks():
    p = panel(137)
    p.opens[127, 0] = p.closes[126, 0] * 1.6
    p.market = MARKETS["cn"]
    p.symbols = [f"60000{i}.SH" for i in range(7)]
    p.constraints = np.zeros_like(p.closes, dtype=np.uint8)
    p.constraints[131, 2] = trial.lr.LIMIT_KNOWN | trial.lr.DOWN_AT_CLOSE
    s = SimpleNamespace(
        ready=np.ones(137, bool),
        top={"blend": np.tile(np.arange(5), (137, 1))},
        atr={"blend": np.full((137, 5), 0.023)},
    )
    bands = trial.lr.TradingBands(p)
    out = trial.phase(p, s, bands, 5, 126)
    assert out["live"] == 2 and not out["annual"]
    for group in out["scales"].values():
        for ret in group.values():
            assert ret["repeated"] == 1
            assert ret["opportunities"] == ret["repeated"] + ret["limited"] + ret["entries"]
            assert ret["target"] == pytest.approx(group["equal"]["target"])
    baseline = trial.ledger.phase(p, s, bands, 5, 126)
    for k, v in baseline["methods"]["full"].items():
        assert out["scales"]["full"]["equal"][k] == pytest.approx(v)
    json.dumps(out, allow_nan=False)
