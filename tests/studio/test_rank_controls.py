"""Selections are fixed before the following open. Controls are not trading advice."""

from types import SimpleNamespace

import numpy as np
import pytest

from fixtures_market import histories
from rl_quant_trading.studio import long_range as lr, rank_controls as rc
from rl_quant_trading.studio.factors import panel
from rl_quant_trading.studio.markets import MARKETS


def market(n=42):
    data = histories("cn", n, sessions=520)
    mk = MARKETS["cn"]
    return panel(mk, data[mk.benchmark], data)


def test_matched_and_uniform_paths_are_distinct_in_each_trial_and_reproducible():
    p = market(60)
    cols = np.arange(59, -1, -1)
    t = 256
    choices, q = rc.baskets(p, 63, t, cols)
    assert q.shape == (2, 2, 2) and np.isfinite(q).all()
    assert choices.shape == (400, 5)
    assert np.all(choices[0] == cols[:5])
    assert np.all(choices[1] == cols[[0, 1, 3, 4, 5]])
    assert not set(choices[2:].ravel()).intersection(cols[:5])
    assert all(len(set(trial)) == 5 for trial in choices)
    values = rc.features(p, t, cols)
    for i in range(5):
        near = sorted(
            range(5, len(cols)),
            key=lambda j: (float(((values[j] - values[i]) ** 2).sum()), int(cols[j])),
        )
        for row in choices[2:201]:
            assert row[i] in [cols[j] for j in near if cols[j] not in row[:i]][:5]
    # Even extreme later prices must not change choices.
    p.volume[t + 1 :] = 0
    p.closes[t + 1 :] = np.nan
    p.raw[t + 1 :] = 3
    assert np.array_equal(rc.baskets(p, 63, t, cols)[0], choices)
    assert not np.array_equal(rc.baskets(p, 5, t, cols)[0][2:], choices[2:])


def test_ties_follow_panel_order_and_explicit_turnover_controls_features():
    p = market()
    cols = np.arange(39, -1, -1)
    p.closes[:] = 10
    p.turnover = np.full_like(p.volume, 10000)
    choices, quality = rc.baskets(p, 5, 200, cols, draws=49)
    assert np.all(quality == 0)
    assert all(set(c) <= set(range(5 + j)) for j, c in enumerate(choices[2:51].T))
    p.turnover[181:190, 4] = np.nan
    with pytest.raises(ValueError, match="样本不足"):
        rc.baskets(p, 5, 200, cols)
    with pytest.raises(ValueError):
        rc.baskets(p, 5, 200, np.zeros(22, int))
    with pytest.raises(ValueError):
        rc.baskets(p, 5, 200, cols[:19])


def test_aggregate_phase_equals_long_account_and_includes_skipped_periods():
    p = market()
    h = 5
    bands = lr.TradingBands(p)
    start = 167
    ranks = {t: np.arange(40) for t in range(start, len(p.dates) - h, h) if t != start + 5}
    picks, q = rc.draws_by_day(p, h, ranks, draws=2)
    output = rc.phase(p, h, bands, start, picks, q)
    assert output["signals"] == output["cycles"] - 1
    s = lr.Signals.empty(len(p.dates))
    s.ready[list(ranks)] = True
    s.top["blend"][s.ready] = np.arange(10)
    ref = lr.run_phase(p, s, h, start, None, bands, arms=("blend",), picks=5)
    baseline = ref["stats"]["blend"]
    assert output["annual"] and len(output["values"]) == 6
    assert output["values"][0] == pytest.approx(
        [
            baseline[k]
            for k in ("annual", "stressAnnual", "hardAnnual", "drawdown", "unresolved", "entries")
        ]
        + [0]
    )
    assert output["priceIndex"] == pytest.approx(ref["stats"]["hold"]["annual"])
    assert output["fund"] is None
    short = rc.phase(p, h, bands, max(ranks), picks, q)
    assert short["cycles"] == 1 and not short["annual"]
    assert all(row[1] <= row[0] and row[2] <= row[1] for row in short["values"])


def test_matched_distance_does_not_depend_on_subsequent_spread():
    cols = np.arange(100)
    features = np.stack((cols, cols), axis=1)
    probes, controls = rc._controls(cols, features, [1], 199)
    assert np.max(probes) <= 13
    assert set(controls.ravel()) == set(range(5, 100))


def test_requires_mature_observations():
    p = SimpleNamespace(
        market=MARKETS["cn"],
        symbols=list(map(str, range(25))),
        dates=np.arange(180),
        constraints=None,
    )
    with pytest.raises(ValueError, match="持有期"):
        rc.study(p, 63, {}, False, draws=2)
