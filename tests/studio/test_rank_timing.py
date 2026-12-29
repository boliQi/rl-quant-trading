"""Rank timing remains a paired diagnostic, including when the sample is thin."""

from dataclasses import replace
from types import SimpleNamespace

import numpy as np
import pytest

from fixtures_market import histories
from rl_quant_trading.studio import long_range as lr, rank_groups, rank_timing as rt
from rl_quant_trading.studio.factors import panel
from rl_quant_trading.studio.markets import MARKETS


@pytest.mark.parametrize("gone", [[0], [2, 4, 5], [19], [22, 23, 24, 25], []])
def test_same_ranks_as_live_even_with_missing_quotes_and_ties(gone):
    order = np.arange(37)
    x = (order % 7).astype(float)
    x[gone] = np.nan
    ranks = dict(zip(order, order, strict=True))
    valid = {k: v for k, v in enumerate(x) if np.isfinite(v)}
    expected = rank_groups.measure(ranks, valid, dict.fromkeys(order, "能源"))
    slots, counts, means, ic, spread = rt.measure(order, x)
    assert len(slots) == 10 and slots.sum() == len(x) and counts.sum() == len(valid)
    for index, group in enumerate(expected["groups"]):
        assert slots[index] == group["size"] and counts[index] == group["observed"]
        if counts[index] >= 0.9 * slots[index]:
            assert means[index] == pytest.approx(group["mean"])
        else:
            assert np.isnan(means[index])
    for value, key in ((ic, "correlation"), (spread, "spread")):
        if expected[key] is None:
            assert np.isnan(value)
        else:
            assert value == pytest.approx(expected[key])
    assert np.isnan(rt.measure(order, np.ones(len(x)))[3])


def test_different_periods_and_coverage():
    p = SimpleNamespace(
        dates=np.arange(10) + 20260101,
        opens=np.full((10, 20), 11.0),
        closes=np.full((10, 20), 10.0),
        volume=np.ones((10, 20)),
    )
    p.closes[2] = 12
    p.closes[6] = 13
    p.volume[6, 0] = 0
    rows = rt.history(p, 5, {1: np.arange(20)})
    assert rows["gap"]["means"][1, 0] == pytest.approx(0.10)
    assert rows["session"]["means"][1, 0] == pytest.approx(12 / 11 - 1)
    assert np.isnan(rows["holding"]["means"][1, 0])
    assert rows["holding"]["means"][1, 1] == pytest.approx(13 / 11 - 1)
    assert np.isnan(rows["holding"]["spread"][1])
    assert rt.summarize(p.dates, rows["session"], 5, 20260108) is None
    for sample in ({1: np.zeros(20, int)}, {5: np.arange(20)}, {0: np.arange(-1, 19)}):
        with pytest.raises(ValueError):
            rt.history(p, 5, sample)


@pytest.mark.parametrize("h", [5, 63])
def test_lookback_uses_only_matured_returns_and_requires_200_valid_sessions(h):
    start = 10
    n = start + 252 + h - 1
    ic = np.ones(n + 100)
    ic[start : start + 52] = np.nan
    avg, use = rt.decisions(ic, h, start)
    assert not np.isfinite(avg[:n]).any() and not use[:n].any()
    assert avg[n] == 1 and use[n] == 1
    ic[n - h + 1 :] = -2
    assert np.array_equal(rt.decisions(ic, h, start)[1][: n + 1], use[: n + 1])
    ic[start + 52] = np.nan
    avg, use = rt.decisions(ic, h, start)
    assert np.isnan(avg[n]) and not use[n]
    assert np.isfinite(avg[n + 1]) and use[n + 1]
    assert not use[-1]


def test_resampling_is_reproducible_and_respects_short_windows():
    x = np.arange(600, dtype=float)
    x[17:45] = np.nan
    assert rt.interval(x[:100], 63) is None
    low, high = rt.interval(x, 63)
    assert low < np.nanmean(x) < high
    assert rt.interval(x, 63) == [low, high]
    assert rt.interval(np.ones(600), 63) == [1.0, 1.0]


def test_exact_pairing_even_when_guard_would_select_other_symbols():
    data = histories("cn", 32, sessions=620)
    mk = MARKETS["cn"]
    p = panel(mk, data[mk.benchmark], data)
    s = lr.Signals.empty(len(p.dates))
    s.ready[140:-5] = True
    s.top["blend"][s.ready] = np.arange(10)
    s.top["rule"][s.ready] = np.arange(10, 20)
    bands = lr.TradingBands(p)
    for sign in (1, -1):
        rows = rt.phases(p, s, 5, np.full(len(s.ready), sign), 0, bands)
        assert len(rows) == 5
        for row in rows:
            values = row["stats"]
            assert values["timed"] == values["equal"]
            if sign > 0:
                assert values["all"] == values["timed"] and row["share"] == 1
            else:
                assert values["timed"]["stress"] == 0 and row["share"] == 0
    assert np.all(s.top["rule"][s.ready] == np.arange(10, 20))
    assert rt.phases(p, replace(s, ready=s.ready & False), 5, np.ones(len(s.ready)), 0, bands) == []


def test_capture_preserves_column_identities_and_detects_drift(monkeypatch):
    p = SimpleNamespace(symbols=list(range(40)))
    cols = np.arange(38, -1, -2)
    ready = lr.Signals.empty(3)
    ready.ready[1] = True
    ready.count[1] = 20
    ready.top["blend"][1] = cols[:10]
    ready.reserve = ready.top["blend"].copy()
    ready.reserve[1] = cols[10:]

    def callback(panel, *, observe_scores):
        observe_scores(5, np.array([1]), cols, np.ones((1, 20), bool), np.ones((1, 20)), None)
        return {5: ready}

    monkeypatch.setattr(rt.experiments, "current_signals", callback)
    _, ranks = rt.capture(p, None)
    np.testing.assert_array_equal(ranks[5][1], cols)
    ready.reserve[1, 9] = 2
    with pytest.raises(ValueError, match="前二十"):
        rt.capture(p, None)
