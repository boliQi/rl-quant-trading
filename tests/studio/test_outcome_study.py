"""Event hit rates, tail severity and tradable account paths are different objects."""

from copy import deepcopy
from types import SimpleNamespace

import numpy as np
import pytest

from fixtures_market import NOW, histories, seed
from rl_quant_trading.studio import outcome_study as study
from rl_quant_trading.studio import risk_match, target_measure, target_model, target_payout
from rl_quant_trading.studio.engine import calculate
from rl_quant_trading.studio.factors import factors, panel
from rl_quant_trading.studio.markets import MARKETS
from rl_quant_trading.studio.net import Client, Cancelled, FeedError
from rl_quant_trading.studio.store import dump
from rl_quant_trading.studio.validation import TEST_START, labels


def test_training_uses_only_data_known_before_cutoff_and_equal_signal_weights():
    raw = histories("us", count=42, sessions=1240)
    m = MARKETS["us"]
    p = panel(m, raw[m.benchmark], raw)
    f = factors(p)
    h = 5
    target, end = labels(p, f, h)

    def inputs():
        return target_model.training_set(
            p, f, target, end, TEST_START, h, since=20220101, anchor=None
        )

    x, y, w, meta = inputs()
    assert meta["lastLabel"] < meta["split"] == "2025-01-01"
    assert np.isclose(w.sum(), meta["sessions"])
    assert np.average(y, weights=w) == meta["base"]
    assert meta["rows"] == len(y) == len(x)
    # The target array is only used for its availability. Corrupt all post-split inputs.
    later = p.dates >= TEST_START
    p.closes[later] = np.nan
    p.opens[later] = np.nan
    p.index[later, 1:] = np.nan
    f.features[later[f.days]] = np.nan
    target[later[f.days]] = np.nan
    new = inputs()
    for a, b in zip(new[:3], (x, y, w), strict=True):
        np.testing.assert_array_equal(a, b)
    assert new[-1] == meta
    with pytest.raises(ValueError, match="到期日"):
        target_model.training_set(p, f, target, end - 1, TEST_START, h, since=20220101, anchor=None)


def test_net_labels_use_matching_open_and_close_and_both_half_costs():
    m = MARKETS["us"]
    p = SimpleNamespace(
        market=m,
        dates=np.arange(7),
        opens=np.full((7, 3), 10.0),
        closes=np.full((7, 3), 10.0),
        index=np.full((7, 7), 10.0),
    )
    p.index[0, 4] = 100
    p.index[5, 4] = 10.1
    p.closes[5] = [10.2, 10.02, 10.3]
    p.opens[1, 2] = np.nan
    a, index = target_measure.observe(
        p, 0, 5, np.arange(3), SimpleNamespace(current=np.full(3, 1.0)), True
    )
    half = 0.0035 / 2
    np.testing.assert_allclose(a[:2], np.array([1.02, 1.002]) * (1 - half) / (1 + half) - 1)
    assert np.isnan(a[2]) and index == pytest.approx(0.01)
    assert a[0] > index and a[1] < 0
    with pytest.raises(ValueError, match="持有期"):
        target_measure.observe(p, 2, 5, np.arange(3), None, True)


def test_probabilities_count_endpoints_and_scale_each_day_equally():
    q = np.tile([0.0, 1.0, 0.5], (4, 1))
    a, b = target_measure.reliability(q, np.array([False, True, True]))
    assert a[0, 1] == pytest.approx(1 / 12)
    assert np.isfinite(a).all()
    assert b[0, 0, 0] == b[0, 9, 0] == 1
    assert b[0, :, 1].sum() == pytest.approx(1)
    c, d = target_measure.reliability(np.zeros((4, 150)), np.zeros(150, bool))
    agg = target_measure.calibration(
        np.array([a[0], c[0]]),
        np.array([a[0], c[0]]),
        np.array([2 / 3, 0]),
        np.array([b[0], d[0]]),
        5,
    )
    assert agg["mean"] == pytest.approx(0.25)
    assert agg["bins"][0]["n"] == 151
    assert agg["bins"][0]["share"] == pytest.approx(2 / 3)
    assert agg["bias"] == pytest.approx(-1 / 12)
    assert agg["improvement"]["brier"]["mean"] == 0
    assert target_measure.boundaries(12, 10, 4)["bounds"] == [4 / 12, 0.5]
    with pytest.raises(ValueError):
        target_measure.reliability(q + 0.01, np.zeros(3, bool))


def test_stratification_preserves_all_slots_including_missing_and_ties():
    cols = np.arange(0, 80, 2)
    v = np.repeat(np.arange(4.0), 10)
    turnover = cols.astype(float)
    v[10] = np.nan
    turnover[9:12] = np.nan
    v[0] = np.nan
    score = np.arange(len(cols)) / len(cols)
    order = np.roll(cols, 3)
    methods, exp = risk_match.compare(cols, order, score, v, turnover)
    assert np.array_equal(methods["blend"], order[:10])
    assert np.array_equal(methods["joint"], cols[:-11:-1])
    for k, r in methods.items():
        ref = methods["joint"] if k in {"reverse", "joint"} else methods["blend"]
        assert len(set(r)) == 10
        np.testing.assert_array_equal(
            exp[np.searchsorted(cols, r), 3], exp[np.searchsorted(cols, ref), 3]
        )
    np.testing.assert_array_equal(target_model.order(np.ones(40), order, cols)[0], cols)
    wrong = order.copy()
    wrong[0] = wrong[1]
    with pytest.raises(ValueError):
        risk_match.compare(cols, wrong, score, v, turnover)
    with pytest.raises(ValueError):
        target_model.order(score, wrong, cols)


def test_pair_uses_only_five_complete_rows_and_fractional_expected_shortfall():
    labels = np.array([-0.5, -0.3, 0.1, 0.2, 0.4])
    days = np.tile(labels, (5, 1))
    days[1:, :2] = 0.0
    x = np.stack((days > 0, days > 0, days > 0, days, np.zeros_like(days)), axis=-1)
    payout = target_payout.summary(x)
    # 25 equal observations. The left 5% contains the worst and 1/4 of the second worst.
    assert payout["tail"] == pytest.approx((-0.50 - 0.3 / 4) / 1.25)
    assert payout["mean"] == pytest.approx(payout["positivePart"] + payout["otherPart"])
    assert payout["rate"] == 0.6
    raw = np.repeat(x[:, None], len(target_model.ORDERS), axis=1)
    raw[0, 0, 1, :] = np.nan
    pair = target_payout.pair(raw, 5)
    assert pair["days"] == 4 and pair["control"]["tail"] == 0
    assert pair["hit"]["mean"] == 0 and pair["net"]["mean"] == 0
    raw[:, 0, 3, :] = np.nan
    assert target_payout.pair(raw, 5) is None
    x[1, 0, 2] = 1
    with pytest.raises(ValueError, match="不一致"):
        target_payout.summary(x)


def test_only_offline_complete_studies_install_and_no_portfolios_or_scores_are_changed(store):
    pytest.importorskip("lightgbm")
    seed(store, "us", count=35, sessions=1230)
    state = calculate(store, Client(), "us", mode="cached", now=NOW, publish=False)
    state["id"] = store.publish(state, [])
    before = dump(store.latest("us"))
    assert study.read(store, state) is None
    steps = []
    result = study.build(store, state, Client(), lambda *a: steps.append(a[-1]))
    assert steps == sorted(steps)
    assert list(result["scopes"]) == ["wide"] and result["note"]
    assert not any(any(x.values()) for x in result["passed"].values())
    assert dump(store.latest("us")) == before
    got = study.read(store, state)
    assert not got["stale"] and "priceKey" not in got
    assert study.read(store, {**state, "priceKey": "different"})["stale"]
    for h in (5, 63):
        report = got["scopes"]["wide"]["tests"][str(h)]
        assert len(report["offsets"]) == h
        assert report["pool"]["seen"] > 0
        assert report["fits"][0]["lastLabel"] < report["fits"][0]["split"]
        assert report["leaders"]["blend"]["overlap"] == 5
        for name, record in report["leaders"].items():
            assert record["total"] == report["pool"]["eligible"] * 5
            assert record["common"]["days"] <= record["days"]
            assert record["common"]["hit"]["n"] == record["common"]["days"]
            for account in report["arms"]["base"].values():
                assert name in account["methods"]
                assert account["targets"]["joint"]["changes"]["stress"]["fund"] is None
    client = Client()

    def stopped(*x):
        if "组合重放" in x[0]:
            client.stop.set()

    with pytest.raises(Cancelled):
        study.build(store, state, client, stopped)
    with pytest.raises(FeedError, match="收盘行情"):
        study.build(store, {**state, "coverage": {"provisional": True}}, Client(), lambda *_: None)
    assert study.read(store, state) == got and dump(store.latest("us")) == before


def test_qualification_requires_all_scopes_and_each_hypothesis_passes_separately():
    state = {"id": 1, "market": "us", "asOf": "2026-12-28"}
    scopes = {
        k: {
            "asOf": state["asOf"],
            "retained": False,
            "tests": {
                str(h): {
                    "checks": {
                        t: {"base": True, "rate": True, "bounds": True if k == "full" else None}
                        for t in study.TARGETS
                    }
                }
                for h in (5, 63)
            },
        }
        for k in study.jobs.WINDOWS
    }
    expected = {"joint": True, "matched": True}
    assert study.report(state, scopes)["passed"]["5"] == expected
    alternate = deepcopy(scopes)
    alternate["2016"]["tests"]["5"]["checks"]["matched"]["base"] = False
    result = study.report(state, alternate)["passed"]
    assert result["5"] == {"joint": True, "matched": False} and result["63"] == expected
    alternate["recent"]["retained"] = True
    assert not any(study.report(state, alternate)["passed"]["63"].values())
