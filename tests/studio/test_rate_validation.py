"""Out-of-time validation with equal samples and an unaltered trading calendar."""

from datetime import date, timedelta

import numpy as np
import pytest

from rl_quant_trading.studio import rate_study as study, rate_archive as ar, rate_validation as rv
from rl_quant_trading.studio.markets import date_id


def sample():
    first = date(2006, 1, 1)
    days = [first + timedelta(days=n) for n in range(7000)]
    ticks = [date_id(d) for d in days if d.weekday() < 5]
    idx = np.arange(len(ticks))
    prices = 150 + 12 * np.sin(idx / 51) + 0.05 * idx + np.cos(idx / 8)
    bars = np.column_stack([ticks, *([prices] * 4)])
    readings = [[date_id(d), 1 + ((i // 74) % 4) * 0.25] for i, d in enumerate(days)]
    return bars, readings


def run(bars, values, h=63, **kwargs):
    result = study.evaluate(
        bars, values, ar.METRICS["hongkong"], h, validation=True, detail=True, **kwargs
    )
    assert result["rows"] == [] and "details" not in result
    return result["validation"]


@pytest.mark.parametrize("h", [5, 63])
def test_predictions_are_paired_train_before_january_and_never_include_a_live_call(h):
    bars, values = sample()
    # Remove dates to introduce gaps in both training and test years.
    bars = np.delete(bars, np.r_[700:717, 3000:3030], axis=0)
    values = values[:4000] + values[4030:]
    report = run(bars, values, h)
    assert report["common"] < report["original"]
    assert 0 < report["tested"] == len(report["details"]) < report["common"]
    assert len(report["phases"]) == h
    assert sum(row["count"] for row in report["years"]) == report["tested"]
    lookup = {int(d): i for i, d in enumerate(bars[:, 0])}
    first = lookup[report["details"][0][0]]
    parsed = {date_id(d): d for d in (date(2006, 1, 1) + timedelta(days=n) for n in range(7000))}
    for test in report["years"]:
        assert test["train"] >= 1000 and test["from"] >= str(test["year"] - 10) + "-01-01"
        assert (
            test["through"]
            < str(test["year"]) + "-01-01"
            <= test["first"]
            <= test["last"]
            < test["end"]
        )
    expected = []
    for day, phase, recent, _, older, _, start, a, end, b, y, *pred in report["details"]:
        i = lookup[day]
        assert phase == (i - first) % h
        assert lookup[start] == i + 1 and lookup[end] == i + h + 1
        assert all(0 <= p <= 1 for p in pred) and y == int(b > a)
        assert 3 <= (parsed[day] - parsed[recent]).days <= 13
        assert 30 <= (parsed[day] - parsed[older]).days <= 40
        expected.append([(p - y) ** 2 for p in pred])
    expected = np.array(expected)
    assert np.allclose(
        [v["brier"] for v in report["scores"]], expected.mean(axis=0), atol=2e-10, rtol=0
    )
    for record in report["phases"]:
        keep = np.array([v[1] for v in report["details"]]) == record["offset"]
        assert keep.sum() == record["count"]
        assert record["plus"] == pytest.approx(
            (expected[keep, 1] - expected[keep, 2]).mean(), abs=2e-10
        )


def test_requested_year_is_for_evaluation_only_and_later_data_never_rewrite_earlier_estimates():
    bars, values = sample()
    base = run(bars, values)
    late = run(bars, values, start=20210000)
    assert [r for r in base["years"] if r["year"] >= 2021] == late["years"]
    changed = bars.copy()
    stop = 20210630
    changed[changed[:, 0] > stop, 4] *= 1.27
    revised = [[k, v + (2 if k > stop else 0)] for k, v in values]
    future = run(changed, revised)
    assert [r for r in base["details"] if r[8] <= stop] == [
        r for r in future["details"] if r[8] <= stop
    ]
    assert [(v[0], v[11:]) for v in base["details"] if v[0] <= stop] == [
        (v[0], v[11:]) for v in future["details"] if v[0] <= stop
    ]
    first = next(v for v in base["details"] if v[0] > stop)
    # The price forecast and label should change for some, not all, affected dates.
    assert first[0] > stop and base["details"] != future["details"]


def test_constant_indicator_and_insufficient_training_never_fabricate_a_benefit():
    bars, values = sample()
    simple = run(bars, [[k, 2] for k, _ in values])
    assert all(t["change"] == 0 for t in simple["scores"][1:])
    short = run(bars[:800], values)
    assert short["common"] > 0 and short["tested"] == 0
    assert short["phases"] == short["scores"] == [] and "details" not in short
    none = run(bars[:75], values)
    assert none["tested"] == none["common"] == 0


def test_estimator_matches_augmented_least_squares_and_handles_unseen_categories():
    rng = np.random.default_rng(71)
    x = rng.normal(size=(120, 4))
    x[:100, 2] = 1
    x[100:, 2] = 3
    x[108, 1] = 99
    y = rng.integers(0, 2, size=120)
    actual = rv._estimate(x, y, np.arange(100), np.arange(100, 120))
    cols = x[:, [0, 1, 3]]
    z = np.clip((cols - cols[:100].mean(axis=0)) / cols[:100].std(axis=0), -5, 5)
    z = np.column_stack([np.ones(120), z])
    design = np.vstack([z[:100], np.sqrt(10) * np.eye(4)[1:]])
    coeffs = np.linalg.lstsq(design, np.r_[y[:100], np.zeros(3)], rcond=None)[0]
    assert np.allclose(actual, np.clip(z[100:] @ coeffs, 0, 1), atol=1e-12, rtol=0)
