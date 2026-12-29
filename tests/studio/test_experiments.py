"""Synthetic counterexamples for paired comparisons and recommendation isolation."""

from datetime import date

import numpy as np
import pytest

from fixtures_market import NOW, histories, seed
from rl_quant_trading.studio import challengers, experiments as ex, long_range as lr, retention
from rl_quant_trading.studio.engine import calculate
from rl_quant_trading.studio.factors import factors, panel, ranks
from rl_quant_trading.studio.markets import MARKETS
from rl_quant_trading.studio.net import Cancelled, Client, FeedError
from rl_quant_trading.studio.store import dump


def sample():
    data = histories("us", 34, sessions=1230)
    mk = MARKETS["us"]
    return panel(mk, data[mk.benchmark], data)


def test_distinct_predictions_and_ranks_exclude_ineligible_and_do_not_mutate_scores():
    p = sample()
    f = factors(p)
    f.valid[-1, :] = False
    f.valid[-1, [1, 4, 7]] = True
    base = np.zeros((1, len(p.symbols)), dtype=float)
    base[0, [0, 1, 4, 7]] = [101, 80, 10, 60]
    tree = 100 - base
    original = base.copy()
    matrices = {k: base for k in lr.METHODS}
    c = challengers.latest_ranks(f, 5, matrices, tree)
    assert c["total"] == 3
    assert challengers.comparison(c, 0, "blend") is None
    assert challengers.comparison(c, 1, "blend")["places"]["tree"] == 3
    assert challengers.comparison(c, 1, "blend")["places"]["rule"] == 1
    assert "pullback" not in challengers.latest_ranks(f, 63, matrices, tree)["places"]
    valid = f.valid[-1]
    rule = ranks(base[-1], valid)
    scores = challengers.challengers(f, -1, 5, rule, tree[-1], base[-1])
    np.testing.assert_allclose(scores["equal"], (rule + f.momentum[-1] + 100) / 4, rtol=1e-6)
    np.testing.assert_array_equal(base, original)
    assert challengers.latest_ranks(f, 5, matrices, None) is None


def test_new_forecasts_preserve_reference_and_do_not_look_into_future():
    pytest.importorskip("lightgbm")
    p = sample()
    member = np.ones_like(p.closes, dtype=bool)
    member[:, 0] = False
    ref = lr.forecast(p, member)
    orig = lr.forecast(p, member, alternatives=True)
    for h in (5, 63):
        assert set(ref[h].top) == set(lr.METHODS)
        assert ref[h].reserve is None and orig[h].reserve is not None
        assert set(orig[h].top) == set(lr.METHODS) | (
            {"equal", "defensive", "pullback"} if h == 5 else {"equal", "defensive"}
        )
        for key, top in ref[h].top.items():
            np.testing.assert_array_equal(top, orig[h].top[key])
            np.testing.assert_array_equal(ref[h].atr[key], orig[h].atr[key])
    split = len(p.dates) - 156
    p.opens[split + 1 :, 1:6] *= 1.25
    p.closes[split + 1 :, 1:6] *= 0.5
    member[split + 1 :, 7:10] = False
    changed = lr.forecast(p, member, block=1, alternatives=True)
    for h in (5, 63):
        valid = np.flatnonzero(orig[h].ready[: split + 1])
        assert len(valid) > 250
        for key, top in orig[h].top.items():
            assert not np.any(top[valid] == 0)
            np.testing.assert_array_equal(top[valid], changed[h].top[key][valid])
        assert all(item["lastLabel"] < item["split"] for item in orig[h].fits)
        np.testing.assert_array_equal(orig[h].reserve[: split + 1], changed[h].reserve[: split + 1])
        twenty = np.column_stack([orig[h].top["blend"][valid], orig[h].reserve[valid]])
        assert np.all(np.diff(np.sort(twenty, axis=1), axis=1) > 0)


def test_five_names_fund_the_whole_book_without_reassigning_a_failed_slot():
    p = sample()
    bands = lr.TradingBands(p)
    p.opens[21, :5] = p.closes[20, :5]
    p.closes[21:26, :5] = p.closes[20, :5] * 1.1
    slots = np.arange(5)
    book = lr.Account(0)
    book.step(p, bands, 20, 5, slots, 1.0, picks=5)
    assert book.nav[0] == pytest.approx(1.1)
    assert book.nav[1] < book.nav[0]
    p.opens[21, 1] = np.nan
    book = lr.Account(0)
    book.step(p, bands, 20, 5, slots, 1.0, picks=5)
    assert book.entered == 4 and book.blocked == 1
    assert book.nav[0] == pytest.approx(1.08)
    with pytest.raises(ValueError):
        book.step(p, bands, 20, 5, slots, 1.0, picks=4)


def test_reserve_selection_only_keeps_previously_targeted_names_in_current_top_twenty():
    order = np.arange(5, 25)
    assert retention.retain(order, None).tolist() == list(range(5, 15))
    prior = np.array([25, 24, 23, 21, 16, 15, 14, 13, 0, 1])
    assert retention.retain(order, prior).tolist() == [13, 14, 15, 16, 21, 23, 24, 5, 6, 7]
    with pytest.raises(ValueError):
        retention.retain(np.zeros(20, int), prior)
    with pytest.raises(ValueError):
        retention.retain(np.r_[-1, order[:-1]], None)


def test_constant_lists_have_identical_net_trades_and_no_incomplete_last_position():
    p = sample()
    signal = lr.Signals.empty(len(p.dates))
    signal.ready[300:-5] = True
    signal.top["blend"][:] = np.arange(10)
    signal.reserve = np.tile(np.arange(10, 20), (len(p.dates), 1))
    out = retention.turnover(p, signal, 20250101)
    assert len(out) == 5
    for row in out:
        assert row["direct"] == row["keep"]
        assert row["direct"]["lockedWeight"] < 1e-10
        assert row["direct"]["stressAnnual"] < row["direct"]["annual"]
        assert date.fromisoformat(row["end"]) <= MARKETS["us"].completed(NOW)
    with pytest.raises(ValueError, match="至少一年"):
        retention.turnover(p, signal, 20260801)


def test_paired_difference_is_computed_before_aggregation_and_all_offsets_are_required():
    phases = []
    for a, b in ((0.30, 0.10), (0.09, 0.01), (0.1, 0.25)):

        def item(val):
            return {
                "annual": val + 0.01,
                "stressAnnual": val,
                "hardAnnual": val - 0.02,
                "drawdown": -0.2,
                "entries": 7,
                "lockedWeight": 0.025,
            }

        phases.append(
            {
                "days": 500,
                "start": "2025-01-02",
                "end": "2026-07-01",
                "cycles": 2,
                "cashOnly": 1,
                "stats": {
                    "blend": item(b),
                    "defensive": item(a),
                    "index": {"annual": 0.04},
                    "hold": {"annual": 0.09},
                },
            }
        )
    summary = ex._paired(phases, 10)
    row = summary["methods"]["defensive"]
    assert row["difference"] == pytest.approx(0.08)
    assert row["stress"] == summary["methods"]["blend"]["stress"]
    assert row["indexWins"] == 2 and row["referenceWins"] == 2 and row["hardWins"] == 1
    assert summary["slots"] == 30 and row["fill"] == 0.7
    phases[0]["days"] = 364
    with pytest.raises(ValueError, match="至少一年"):
        ex._paired(phases, 10)


def test_report_from_current_pool_cannot_change_recommendations_or_be_passed_off_as_complete(store):
    pytest.importorskip("lightgbm")
    seed(store, "us", count=35, sessions=1230)
    state = calculate(store, Client(), "us", mode="cached", now=NOW, publish=False)
    state["id"] = store.publish(state, [])
    snapshot = store.latest("us")
    assert ex.read(store, state) is None
    before = dump(snapshot)
    steps = []
    result = ex.build(store, state, Client(), lambda *a: steps.append(a[-1]))
    assert sorted(steps) == steps
    assert result["note"] and list(result["scopes"]) == ["wide"]
    assert all(result["checks"][h][key] for h in ("5", "63") for key in ("equal", "defensive"))
    assert dump(store.latest("us")) == before
    assert not ex.read(store, state)["stale"]
    assert ex.read(store, {**state, "priceKey": "new"})["stale"]
    assert not ex.read(store, {**state, "id": state["id"] + 1})["stale"]
    assert ex.read(store, {**state, "asOf": "2026-12-28"})["stale"]
    first = ex.read(store, state)
    for h, tests in first["scopes"]["wide"]["tests"].items():
        assert set(tests) == {"ten", "five", "window"}
        review = first["scopes"]["wide"]["entryReview"][h]
        assert review["n"] == int(h) and review["annualized"]
        assert review["arms"]["direct"]["stress"] == pytest.approx(
            tests["five"]["methods"]["blend"]["stress"]
        )
        for case, trial in tests.items():
            offsets = trial["offsets"]
            assert len(offsets) == int(h)
            assert trial["slots"] == ex.SCENARIOS[case][0] * sum(
                d["cycles"] - d["cashOnly"] for d in offsets
            )
            assert all(0 <= v["fill"] <= 1 for v in trial["methods"].values())
            assert trial["methods"]["blend"]["difference"] == 0
            assert trial["methods"]["blend"]["referenceWins"] == 0
    assert "priceKey" not in first
    client = Client()
    client.stop.set()
    with pytest.raises(Cancelled):
        ex.build(store, state, client, lambda *_: None)
    with pytest.raises(FeedError, match="行情已变化"):
        ex.build(store, {**state, "priceKey": "wrong"}, Client(), lambda *_: None)
    assert ex.read(store, state) == first


def test_review_gate_blocks_worse_drawdown_and_checks_concentration():
    def make():
        return {
            "positive": 33,
            "indexWins": 32,
            "referenceWins": 33,
            "worst": -0.3,
            "drawdown": -0.2,
        }

    def scope():
        return {
            "tests": {
                "63": {
                    case: {"methods": {key: make() for key in ("blend", "defensive", "equal")}}
                    for case in ex.SCENARIOS
                }
            }
        }

    values = {k: scope() for k in ex.SCOPES}
    assert ex.screen(values, 63) == {"defensive": [], "equal": []}
    wide = values["wide"]["tests"]["63"]
    wide["ten"]["methods"]["equal"]["worst"] = -0.31
    wide["five"]["methods"]["defensive"]["referenceWins"] = 31
    gates = ex.screen(values, 63)
    assert "回撤" in gates["equal"][0] and "前五" in gates["defensive"][0]
    del values["full"]
    assert "缺样本" in ex.screen(values, 63)["equal"][0]
