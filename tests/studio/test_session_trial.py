"""Common observation masks, current ranks and historical session decomposition."""

from __future__ import annotations

from dataclasses import replace

import numpy as np
import pytest

from fixtures_market import histories
from rl_quant_trading.studio import (
    long_range as lr,
    rank_controls,
    session_factors as sf,
    session_trial as st,
)
from rl_quant_trading.studio.factors import panel, factors, ranks
from rl_quant_trading.studio.markets import MARKETS, iso


def example(n=32, sessions=440):
    raw = histories("us", n, sessions=sessions)
    m = MARKETS["us"]
    return panel(m, raw[m.benchmark], raw)


def test_session_legs_never_bridge_missing_days_or_use_invalid_opening_prints():
    p = example()
    p.volume[15, 0] = 0.0
    p.opens[17, 0] = p.highs[17, 0] * 2.0
    p.opens[18, 0] = np.inf
    p.closes[20, 0] = np.nan
    a, b = sf.log_moves(p)
    assert np.isnan(a[0]).all()
    assert np.array_equal(np.isnan(a), np.isnan(b))
    assert np.isnan(a[[15, 16, 17, 18, 20, 21], 0]).all()
    assert np.isfinite(b[19, 0])
    answer = np.log(p.closes[1:, 1:].astype(float) / p.closes[:-1, 1:])
    np.testing.assert_allclose((a + b)[1:, 1:], answer, atol=1e-12)
    x = 5
    assert a[x, 0] == pytest.approx(np.log(float(p.opens[x, 0]) / float(p.closes[x - 1, 0])))
    assert b[x, 0] == pytest.approx(np.log(float(p.closes[x, 0]) / float(p.opens[x, 0])))


def test_duplicate_and_new_legs_use_identical_paired_days_and_eligible_universe():
    p = example()
    t = 172
    f = factors(p, np.array([t]))
    p.opens[t - 1 : t + 1, 0] = np.nan
    f.valid[:, 1] = False
    vals = sf.extra(p, f)
    assert vals["day5"][0, 0] == vals["night5"][0, 0] == vals["close5"][0, 0] == 50
    assert all(x[0, 1] == 50 for x in vals.values())
    a, b = sf.log_moves(p)
    for name, s in (("day", b), ("night", a), ("close", a + b)):
        avg = s[t - 4 : t + 1].mean(axis=0).astype(np.float32)
        np.testing.assert_allclose(ranks(avg, f.valid[0]), vals[name + "5"][0], atol=1e-5)
    dup = sf.extended(f, vals, "duplicate")
    new = sf.extended(f, vals, "split")
    assert dup.features.shape == new.features.shape
    for array in (new.features, dup.features):
        np.testing.assert_array_equal(array[:, :, :-6], f.features)
    np.testing.assert_array_equal(dup.features[:, :, -6::2], dup.features[:, :, -5::2])
    assert np.any(new.features[:, :, -6::2] != new.features[:, :, -5::2])
    assert sf.extended(f, vals, "rolling") is f
    with pytest.raises(ValueError):
        sf.extended(f, vals, "other")
    with pytest.raises(ValueError):
        sf.extra(p, replace(f, days=np.array([20])))


def test_future_outcomes_have_no_effect_on_paired_features_or_rolling_forecasts():
    p = example(sessions=810)
    dates = np.arange(126, 760)
    old = factors(p, dates)
    t = 650
    rows = np.flatnonzero(dates == t)

    def signal(f):
        parts = sf.extra(p, f)
        augmented = sf.extended(f, parts, "split")
        y, end = sf.labels(p, f, 63)
        pred, meta = sf.rolling_scores(p, augmented, y, end, 63, rows)
        assert meta["lastLabel"] < iso(p.dates[t])
        return augmented.features[rows].copy(), pred

    f0, s0 = signal(old)
    p.closes[t + 1 :, :] *= 1.25
    p.opens[t + 1 :, :] *= 0.92
    p.volume[t + 1 :, 0] = 0
    f1, s1 = signal(factors(p, dates))
    np.testing.assert_array_equal(f0, f1)
    np.testing.assert_array_equal(s0, s1)


def test_research_list_does_not_rerank_the_training_pool_or_reuse_unknown_tickers():
    p = example(sessions=910)
    f = factors(p)
    names = [s for s, ok in zip(p.symbols, f.valid[-1], strict=True) if ok]
    assert len(names) >= 20
    full = sf.research_ranks(p, f, names)
    reduced = sf.research_ranks(p, f, names[::2])
    for h in full:
        for k in sf.DESIGNS:
            sub = reduced[h][k]
            assert sub["lastLabel"] < iso(p.dates[-1]) and sub["total"] == len(names)
            assert sub["places"] == {s: full[h][k]["places"][s] for s in names[::2]}
    with pytest.raises(ValueError):
        sf.research_ranks(p, f, ["expired"])
    with pytest.raises(ValueError):
        sf.research_ranks(p, f, [names[0]] * 2)


def test_common_mask_keeps_all_positions_and_additive_log_spreads():
    p = example(n=100)
    t = 205
    cols = np.arange(100)
    p.opens[t + 1, 0] = np.nan
    p.volume[t + 5, 35] = 0
    x = st.decompose(p, 5, t, cols)
    assert np.isnan(x[:, [0, 35]]).all()
    np.testing.assert_allclose(x[3], x[1] + x[2], atol=1e-14)
    np.testing.assert_allclose(
        x[:, 1:3].sum(axis=0) - x[3, 1:3],
        np.log(p.closes[t + 5, 1:3].astype(float) / p.closes[t, 1:3]),
        atol=1e-14,
    )
    watches = {key: {t: cols} for key in st.METHODS}
    measurements, count = st.measurement(p, 5, watches)
    np.testing.assert_array_equal(count[t], [100, 98])
    assert np.isfinite(measurements[t]).all()
    # Losing one more name in the leading ten prevents the spread. It
    # cannot be replaced by the eleventh name. Whole-pool IC can still pass.
    p.opens[t + 1, 1] = np.nan
    result, counts = st.measurement(p, 5, watches)
    assert np.isnan(result[t, :, :, 1]).all()
    assert np.isfinite(result[t, :, :, 0]).all()
    summary = st.segment(result, counts, 5, t)
    r = summary["methods"]["split"]["holding"]
    assert r["icVsRolling"]["mean"] == 0 and r["icVsRolling"]["interval"] is None
    assert r["spread"]["n"] == 0 and r["spread"]["mean"] is None
    with pytest.raises(ValueError):
        st.decompose(p, 5, len(p.dates) - 4, cols)


def test_original_top_five_account_matches_control_path_with_market_halts():
    p = example()
    p.closes[220:, 0] = np.nan
    days = range(190, 230, 5)
    boards = {t: np.arange(16) for t in days if t not in (200, 220)}
    ctrl = {t: cols[None, :5] for t, cols in boards.items()}
    bands = lr.TradingBands(p)
    actual = st.path(p, 5, bands, days, boards, "five", None, None)
    wanted = rank_controls.path(p, 5, bands, days, ctrl, 0, None)
    np.testing.assert_allclose(actual, wanted, atol=1e-12)
    with pytest.raises(ValueError):
        st.path(p, 5, bands, days, boards, "other", None, None)


def test_current_observations_use_the_exact_original_rolling_and_blend_top_ten():
    p = example(sessions=1230)
    boards = st.collect(p)
    for h, by_method in boards.items():
        orig = st.experiments._current_signals(p, factors(p), h)
        for method in ("rolling", "blend"):
            assert by_method[method].keys() == set(np.flatnonzero(orig.ready))
            for t, order in by_method[method].items():
                np.testing.assert_array_equal(order[:10], orig.top[method][t])
                assert set(order) == set(by_method["split"][t]) == set(by_method["duplicate"][t])
