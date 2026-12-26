import numpy as np
import pytest

from fixtures_market import NOW, histories
from rl_quant_trading.studio.factors import panel, factors, training_dates
from rl_quant_trading.studio.learning import rolling_scores
from rl_quant_trading.studio.markets import MARKETS, HORIZONS, iso
from rl_quant_trading.studio.plans import allocate, defaults, diagnostic
from rl_quant_trading.studio.timing import select, sensitivity, sample_rows, sufficient
from rl_quant_trading.studio.validation import labels, limits, simulate, study
from test_plans import plan


@pytest.fixture()
def prices():
    mk = MARKETS["us"]
    data = histories("us", count=32, sessions=1180)
    return panel(mk, data[mk.benchmark], data)


@pytest.mark.parametrize("h", HORIZONS)
def test_sampling_dates_stable_and_all_offsets_disjoint(prices, h):
    p = prices
    f = factors(p)
    short = p.at(slice(1, None))
    idx = np.arange(300, len(p.dates))
    assert np.array_equal(training_dates(p, idx), training_dates(short, idx - 1))
    rows = sample_rows(p, f, h, 20240101, 20250101)
    assert np.all(np.diff(f.days[rows]) == 1)
    assert np.all(p.dates[f.days[rows] + h] < 20250101)
    y, _ = labels(p, f, h)
    values = f.rule[h][rows]
    data = sensitivity(p, f, rows, h, {"rule": values}, limits(p))["rule"]
    scores = []
    for i in range(h):
        subset = rows[i::h]
        sim = simulate(p, f, subset, y, h, {"rule": values[i::h]})
        scores.append(sim["metrics"]["rule"]["stressed"])
    assert data["open"]["count"] == h
    assert data["open"]["minPeriods"] == len(rows) // h
    assert data["open"]["medianStressed"] == pytest.approx(np.median(scores), abs=2e-6)
    assert data["range"]["fill"] <= data["open"]["fill"]
    assert sufficient(data["open"], h)


@pytest.mark.parametrize("h", HORIZONS)
def test_rolling_only_depends_on_mature_labels(prices, h):
    p = prices
    f = factors(p)
    y, end = labels(p, f, h)
    i = int(np.searchsorted(f.days, 780))
    selected = np.array([i, i + 1, i + 5])
    last = f.days[selected[-1]]
    before, meta = rolling_scores(p, f, y, end, h, selected)
    assert meta["ready"] and meta["trainedDays"] == len(selected)
    assert meta["lastLabel"] < iso(p.dates[last])
    y[end >= last] = np.arange(y.shape[1], dtype=float)
    f.features[f.days > last] *= -1
    after, _ = rolling_scores(p, f, y, end, h, selected)
    np.testing.assert_array_equal(before, after)
    assert before.std() > 0


@pytest.mark.parametrize("h", HORIZONS)
def test_method_cannot_be_chosen_from_holdout_returns(prices, h):
    p = prices
    ref = study(p, factors(p), h)
    boundary = np.searchsorted(p.dates, 20250101)
    p.opens[boundary:] *= 0.97
    p.volume[boundary:] *= 0.89
    altered = study(p, factors(p), h)
    assert ref.summary["validationTiming"] == altered.summary["validationTiming"]
    assert ref.summary["selected"] == altered.summary["selected"]
    assert ref.summary["timing"] != altered.summary["timing"]
    assert ref.summary["validationSupported"]
    assert ref.summary["selected"] == select(ref.summary["validationTiming"], horizon=h)


def test_missing_quotes_or_gaps_never_substitute_next_best(prices):
    p = prices
    f = factors(p, np.array([510]))
    scores = {"rule": -np.arange(len(p.symbols))[None, :].astype(float)}
    p.opens[511, 0] = p.closes[510, 0] * 1.15
    v = sensitivity(p, f, np.array([0]), 5, scores, limits(p), k=1)["rule"]
    assert v["range"]["fill"] == v["range"]["medianIndex"] == v["range"]["median"] == 0
    assert v["open"]["fill"] == 1
    p.closes[515, 0] = np.nan
    missing = sensitivity(p, f, np.array([0]), 5, scores, limits(p), k=1)["rule"]
    assert missing["open"]["median"] == pytest.approx(
        p.closes[514, 0] / p.opens[511, 0] * (1 - p.market.cost_bps / 10000) - 1, abs=1e-6
    )
    p.opens[511, 0] = np.nan
    absent = sensitivity(p, f, np.array([0]), 5, scores, limits(p), k=1)["rule"]
    assert absent["open"]["cash"] == 1 and absent["open"]["median"] == 0
    assert select({"rolling": v}, horizon=5) == "rule"


def test_insufficient_or_fragile_research_pauses_sizing():
    base = {"return": 0.2, "drawdown": -0.1, "stressed": 0.1, "ic": 0.03}
    good = {"count": 5, "minPeriods": 49, "positiveStressed": 0.8, "stressedBeating": 0.8}
    item = {"open": good.copy(), "range": good.copy()}
    record = {
        "selected": "rule",
        "horizon": 5,
        "test": {"metrics": {"rule": base}, "periods": 80, "index": {"return": 0.11}},
        "validationSupported": True,
        "timing": {"rule": item},
    }
    assert diagnostic(record)["scale"] == 1
    assert diagnostic({**record, "validationSupported": False})["scale"] == 0
    for mode in ("range", "open"):
        item[mode]["positiveStressed"] = 0.4
        assert diagnostic(record)["title"] == "仅观察"
        assert diagnostic(record)["scale"] == 0
        item[mode]["positiveStressed"] = 0.8
    item["open"]["minPeriods"] = 24
    assert diagnostic(record)["scale"] == 0


def test_a_watch_cannot_block_a_paper_slot():
    candidates = {"63": [{**plan(h=63), "blockers": ["暂停"]}], "5": [plan()]}
    data = {"market": "cn", "candidates": candidates, "diagnostics": {"5": {}, "63": {}}}
    allocation = allocate(data, defaults(), NOW)
    assert allocation["5"]["items"][0]["sizing"]["shares"] > 0
    assert not allocation["63"]["items"]
