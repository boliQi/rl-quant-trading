"""Estimate market sensitivity using past sessions and preserve the paired controls."""

from __future__ import annotations

import json

import numpy as np
import pytest

from fixtures_market import histories
from rl_quant_trading.studio import market_component_trial as study
from rl_quant_trading.studio import market_component as mc
from rl_quant_trading.studio.factors import panel
from rl_quant_trading.studio.markets import MARKETS, iso


def sample():
    m = MARKETS["us"]
    raw = histories("us", 32, sessions=408)
    p = panel(m, raw[m.benchmark], raw)
    first = 216
    ranks = {}
    for h in (5, 63):
        order = {i: np.roll(np.arange(28), i % 11) for i in range(first, first + 110)}
        ranks[h] = {"blend": order, "rolling": {i: v[::-1] for i, v in order.items()}}
    return p, ranks, first


@pytest.mark.parametrize("h", [5, 63])
def test_fit_matches_independent_least_squares_and_prevents_future_leakage(h):
    p, _, t = sample()
    p.volume[t - 26, 0] = 0
    p.closes[t - 70, 0] = np.nan
    indices = np.array([6, 0], np.int32)
    output = mc.changes(p, t, indices, h)
    for number, j in enumerate(indices):
        x = np.diff(np.log(p.index[t - 126 : t + 1, 4].astype(float)))
        y = np.diff(np.log(p.closes[t - 126 : t + 1, j].astype(float)))
        active = p.volume[t - 126 : t + 1, j] > 0
        valid = np.isfinite(y) & active[1:] & active[:-1]
        raw = [
            {"total": np.expm1(z)} if v else {"reason": "idle"}
            for z, v in zip(y, valid, strict=True)
        ]
        idx = [{"total": np.expm1(z)} for z in x]
        fit = mc.describe(raw, idx)
        beta, _ = np.linalg.lstsq(
            np.column_stack((x[valid], np.ones(valid.sum()))), y[valid], rcond=None
        )[0]
        signal = valid.copy()
        if h == 5:
            signal[:-5] = False
        else:
            signal[-20:] = False
        k = int(signal.sum())
        direction = -1 if h == 5 else 1
        e = y - beta * x
        vol = np.std(y[valid], ddof=1)
        sigma = np.std(e[valid], ddof=1)
        r = direction * y[signal].sum()
        z = direction * e[signal].sum()
        np.testing.assert_allclose(
            output[number],
            [
                r,
                r / vol / np.sqrt(k),
                z,
                z / sigma / np.sqrt(k),
                beta,
                vol,
                sigma,
                direction * r,
                x[signal].sum(),
                direction * z,
                valid.sum(),
                k,
            ],
            atol=1e-12,
        )
        assert fit == pytest.approx(
            {
                "pairs": valid.sum(),
                "beta": beta,
                "stockVol": vol,
                "residualVol": sigma,
                "explained": np.corrcoef(x[valid], y[valid])[0, 1] ** 2,
            }
        )
    p.closes[t + 1 :] = np.inf
    p.index[t + 1 :] = 0
    p.volume[t + 1 :] = 0
    np.testing.assert_array_equal(mc.changes(p, t, indices, h), output)
    p.volume[t - 2, 0] = 0
    assert np.isnan(mc.changes(p, t, indices, 5)[1, :10]).all()
    assert np.isfinite(mc.changes(p, t, indices, 63)[1, :10]).all()


def test_half_year_coverage_and_constant_series():
    x = [{"total": v} for v in np.linspace(-0.01, 0.01, 126)]
    missing = {"reason": "pending"}
    y = [{"total": 0.0}] * 126
    assert mc.describe(x[:105], x[:105]) == {"reason": "coverage", "pairs": 105}
    assert mc.describe(x, [missing] * 22 + x[22:]) == {"reason": "coverage", "pairs": 104}
    assert mc.describe(x, [missing] * 21 + x[21:])["beta"] == pytest.approx(1)
    assert mc.describe(x, y)["reason"] == "flat"
    assert mc.describe(y, x)["reason"] == "flat"
    with pytest.raises(ValueError):
        mc.describe(x[:-1], x)
    with pytest.raises(ValueError):
        mc.describe(x, x[:-1] + [{"total": -1}])
    p, _, t = sample()
    p.volume[t - 44 : t + 1, 1] = 0
    for h in (5, 63):
        assert np.isnan(mc.changes(p, t, np.array([1]), h)[0, :10]).all()
        assert np.isnan(mc.changes(p, 125, np.array([0]), h)).all()
    p.index[:] = 1
    assert np.isnan(mc.changes(p, t, np.arange(2), 5)[:, :10]).all()
    for ids in ([0, 0], [-1], [len(p.symbols)], [True], [2.6]):
        with pytest.raises(ValueError):
            mc.changes(p, t, ids, 5)
    for clock, horizon in [(-1, 5), (len(p.dates), 63), (10, False), (True, 5), (t, 25)]:
        with pytest.raises(ValueError):
            mc.changes(p, clock, [0], horizon)


def test_unavailable_stocks_have_fixed_slots_and_weak_coverage_never_reorders():
    ranks = np.arange(40)[::-1]
    values = np.full((40, len(mc.COLUMNS)), np.nan)
    values[::2, :4] = np.arange(20)[:, None]
    outputs, n, used = mc.arrange(ranks, values)
    assert n == 20 and used
    assert set(outputs) == set(mc.BLENDS)
    np.testing.assert_array_equal(outputs["alone"][::2], ranks[::2][::-1])
    for group in outputs.values():
        np.testing.assert_array_equal(group[1::2], ranks[1::2])
    values[0, 3] = np.nan
    assert mc.arrange(ranks, values)[2] is False
    values[:] = 0
    for group in mc.arrange(ranks, values)[0].values():
        np.testing.assert_array_equal(group, ranks)
    with pytest.raises(ValueError):
        mc.arrange(np.zeros(40, dtype=int), values)
    with pytest.raises(ValueError):
        mc.arrange(ranks, values[:, :4])


def test_same_names_and_dates_required(monkeypatch):
    p, bundle, t = sample()
    monkeypatch.setattr(study.trial.rt, "cuts", lambda wide: {"wide": 0})
    ref = bundle[5]
    bad = ref["rolling"][t].copy()
    bad[0] = bad[1]
    ref["rolling"][t] = bad
    with pytest.raises(ValueError):
        study.histories(p, 5, ref, True)
    ref["rolling"].pop(t)
    with pytest.raises(ValueError):
        study.histories(p, 5, ref, True)


def test_all_offsets_and_common_create_only_cli(tmp_path, monkeypatch):
    p, values, t = sample()
    monkeypatch.setattr(study.trial.rt, "cuts", lambda wide: {"wide": 0})

    def stub(panel, member, *, price_only, **kwargs):
        assert panel is p and price_only and member is None
        return values

    monkeypatch.setattr(study.trial, "collect", stub)
    monkeypatch.setattr(study.trial.rt, "inputs", lambda *args: (p, None))
    dest = tmp_path / "trial" / "market.json"
    opts = ["--root", str(tmp_path), "--market", "us", "--wide", "--output", str(dest)]
    study.main(opts)
    data = json.loads(dest.read_bytes())
    assert data["configuration"]["minimum"] == 105
    assert data["configuration"]["window"] == 126
    assert data["configuration"]["weight"] == 0.2
    for h in (5, 63):
        window = data["windows"][str(h)]["wide"]
        pool = window["pool"]
        assert pool["sessions"] == 110
        assert pool["eligible"] == 110 * 28
        assert pool["methods"]["blend"]["overlap"] == [5, 10]
        assert set(pool["methods"]) == set(study.METHODS)
        assert pool["enabled"] == pool["sessions"]
        assert set(pool["indicators"]) == set(mc.BASE)
        for name in study.COMPARISONS:
            assert pool["methods"]["neutral"]["vs" + name.capitalize()]["n"] == 110
        assert len(window["offsets"]) == h
        for i, row in enumerate(window["offsets"]):
            assert row["start"] == iso(p.dates[t + i])
            assert row["end"] == iso(p.dates[t + i + h * row["cycles"]])
            assert all(set(v) == set(study.METHODS) for v in row["arms"]["base"].values())
    with pytest.raises(SystemExit):
        study.main(opts)
    assert json.loads(dest.read_bytes()) == data
