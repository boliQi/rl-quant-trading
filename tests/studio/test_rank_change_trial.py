"""Movement rules must never select a name using its eventual return."""

from __future__ import annotations

import json

import numpy as np
import pytest

from fixtures_market import histories
from rl_quant_trading.studio import rank_change_trial as study
from rl_quant_trading.studio.factors import panel
from rl_quant_trading.studio.markets import MARKETS, iso


def test_order_restricted_to_common_names_and_stable_ties():
    rng = np.random.default_rng(680)
    for n in [1, 19, 20, 22, 50, 120]:
        for _ in range(10):
            for m in [0, n, n + 1]:
                current = rng.permutation(n + m)
                past = rng.permutation(np.r_[0:n, 600:607])
                ranked, movement, shared, turn = study.adjust(current, past)
                assert shared == n
                if n < 20 or m > n:
                    assert turn is None and not np.isfinite(movement).any()
                    for order in ranked:
                        np.testing.assert_array_equal(order, current)
                    continue
                positions = np.flatnonzero(current < n)
                others = np.flatnonzero(current >= n)
                a = list(current[positions])
                b = list(past[past < n])
                differences = np.array([b.index(k) - a.index(k) for k in a])
                np.testing.assert_array_equal(movement[positions], differences)
                assert np.isnan(movement[others]).all()
                assert turn == pytest.approx(np.abs(differences).mean() / n)
                for i, order in enumerate(ranked):
                    if i == 2:
                        expected = b
                    else:
                        expected = sorted(
                            a,
                            key=lambda k: 5 * a.index(k) + (2 * i - 1) * (b.index(k) - a.index(k)),
                        )
                    np.testing.assert_array_equal(order[positions], expected)
                    np.testing.assert_array_equal(order[others], current[others])
    for bad in [[1, 1], [2.5], [-2], [[2, 3]], [True]]:
        with pytest.raises(ValueError):
            study.adjust(np.arange(21), np.array(bad))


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


def test_lag_is_exact_and_no_outcomes_can_move_a_rank(monkeypatch):
    p, values, t = sample()
    monkeypatch.setattr(study.trial.rt, "cuts", lambda wide: {"wide": 0})
    ref = values[5]
    for table in ref.values():
        table.pop(t + 4)
    original, scores, extra, counts = study.histories(p, 5, ref, True)
    assert counts[t + 4].sum() == 0
    for i, lag in enumerate(study.LAGS):
        assert not extra[t : t + lag, i, 1][np.isfinite(extra[t : t + lag, i, 1])].any()
        assert extra[t + 4 + lag, i, 1] == 0
        assert extra[t + 5 + lag, i, 1] == 1
        np.testing.assert_array_equal(
            original["blend"][t + 4 + lag], original[f"extend{lag}"][t + 4 + lag]
        )
    assert list(extra[t + 5, :, 1]) == [0, 1]
    p.opens[t + 6, :] = np.nan
    book, after, _, seen = study.histories(p, 5, ref, True)
    assert seen[t + 5, 1] == 0 and counts[t + 5, 1] > 0
    assert not np.isfinite(after[t + 5, :, :2]).any()
    np.testing.assert_array_equal(scores[: t + 5], after[: t + 5])
    for name in original:
        for i, order in original[name].items():
            np.testing.assert_array_equal(order, book[name][i])
    for idx in (-1, len(p.dates) - 5, True):
        with pytest.raises(ValueError):
            study.histories(p, 5, {k: {idx: np.arange(30)} for k in ref}, True)
    for wrong in [np.arange(28) + 1, np.arange(40), np.ones(28), np.arange(27)]:
        with pytest.raises(ValueError):
            study.histories(p, 5, {"blend": {t: np.arange(28)}, "rolling": {t: wrong}}, True)
    ref["rolling"].pop(t + 5)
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
    dest = tmp_path / "trial" / "moves.json"
    opts = ["--root", str(tmp_path), "--market", "us", "--wide", "--output", str(dest)]
    study.main(opts)
    data = json.loads(dest.read_bytes())
    assert data["configuration"]["lags"] == [1, 5]
    assert data["configuration"]["weight"] == 0.2
    for h in (5, 63):
        window = data["windows"][str(h)]["wide"]
        pool = window["pool"]
        assert pool["sessions"] == 110
        assert pool["eligible"] == 110 * 28
        assert pool["methods"]["blend"]["overlap"] == [5, 10]
        assert set(pool["methods"]) == set(study.METHODS)
        for lag in study.LAGS:
            assert pool["changes"][str(lag)]["enabled"] == 110 - lag
            for method in ["extend", "smooth"]:
                result = pool["methods"][method + str(lag)]
                assert "vsBlend" in result and "vsPrevious" in result
        assert len(window["offsets"]) == h
        for i, row in enumerate(window["offsets"]):
            assert row["start"] == iso(p.dates[t + i])
            assert row["end"] == iso(p.dates[t + i + h * row["cycles"]])
            assert all(set(v) == set(study.METHODS) for v in row["arms"]["base"].values())
    with pytest.raises(SystemExit):
        study.main(opts)
    assert json.loads(dest.read_bytes()) == data
