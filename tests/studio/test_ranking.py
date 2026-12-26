import numpy as np
import pytest

from fixtures_market import NOW, histories, seed
from rl_quant_trading.studio.engine import calculate
from rl_quant_trading.studio.factors import factors, panel, ranks
from rl_quant_trading.studio.markets import HORIZONS, MARKETS
from rl_quant_trading.studio.net import Client
from rl_quant_trading.studio.ranking import WEIGHTS, apply_context, macro_risk
from rl_quant_trading.studio.store import dump
from rl_quant_trading.studio.validation import labels, simulate, study, _window


def fixture_panel(m="cn", count=23):
    hist = histories(m, count, 900)
    mk = MARKETS[m]
    return panel(mk, hist[mk.benchmark], hist)


def test_causal_features_survive_future_price_perturbation():
    p = fixture_panel()
    days = np.array([126, 350, 500])
    baseline = factors(p, days)
    p.closes[501:] *= 0.05
    p.highs[501:] = p.lows[501:] = np.nan
    p.raw[501:, 0] *= 15
    p.volume[501:] = 0
    after = factors(p, days)
    np.testing.assert_array_equal(baseline.valid, after.valid)
    np.testing.assert_allclose(baseline.features, after.features, equal_nan=True)
    for h in HORIZONS:
        np.testing.assert_allclose(baseline.rule[h], after.rule[h], equal_nan=True)
        assert sum(WEIGHTS[h].values()) == 100
    assert not np.allclose(after.rule[5], after.rule[63])
    assert len(after.names) == 29


def test_ranks_deterministic_neutral_and_ties():
    values = np.array([[10, 10, 50, np.nan], [4, 4, 4, 4], [0, 1, 2, 3]], float)
    mask = np.ones_like(values, dtype=bool)
    mask[2, :3] = False
    np.testing.assert_allclose(
        ranks(values, mask), [[25, 25, 100, 50], [50, 50, 50, 50], [50, 50, 50, 50]]
    )


@pytest.mark.parametrize("horizon", HORIZONS)
def test_signal_at_close_enters_tomorrow_open_and_stops_at_correct_close(horizon):
    p = fixture_panel()
    f = factors(p)
    y, end = labels(p, f, horizon)
    first = np.flatnonzero(f.valid[:, 0])[0]
    t = f.days[first]
    assert end[first] == t + horizon
    assert y[first, 0] == pytest.approx(p.closes[t + horizon, 0] / p.opens[t + 1, 0] - 1)
    assert np.isnan(y[-1]).all()
    window = _window(p, f, horizon, 20240101, 20250101)
    assert np.all(p.dates[f.days[window]] >= 20240101)
    assert np.all(p.dates[end[window]] < 20250101)
    assert np.all(np.diff(f.days[window]) == horizon)


@pytest.mark.parametrize("horizon", HORIZONS)
def test_fit_and_test_temporal_boundaries(horizon):
    p = fixture_panel()
    f = factors(p)
    result = study(p, f, horizon)
    for report in (result.summary["validFit"], result.summary["testFit"]):
        if report["rows"]:
            assert report["lastLabel"] < report["split"]
    holdout = result.summary["test"]
    assert holdout["start"] >= "2025-01-01"
    for a, b in zip(holdout["cycles"], holdout["cycles"][1:]):
        assert a["signal"] < a["entry"] <= a["exit"] <= b["signal"]
    selected = holdout["metrics"][result.summary["selected"]]
    assert selected["stressed"] < selected["return"]
    assert selected["drawdown"] <= 0
    assert np.isfinite(result.score).all()
    assert dump(result.summary)


def test_locked_entry_keeps_cash_and_does_not_reselect():
    p = fixture_panel()
    f = factors(p, np.array([320]))
    assert f.valid.all()
    p.opens[321, 0] = p.closes[320, 0] * 1.11
    y, _ = labels(p, f, 5)
    assert np.isnan(y[0, 0])
    ranking = -np.arange(len(p.symbols), dtype=float)[None, :]
    stats = simulate(p, f, np.array([0]), y, 5, {"test": ranking}, k=1)
    result = stats["metrics"]["test"]
    assert result["missedEntries"] == 1 and result["positions"] == 0
    assert result["return"] == 0 and result["stressed"] == 0


def test_missing_exit_stays_marked_and_counted():
    p = fixture_panel(m="us")
    f = factors(p, np.array([320]))
    p.closes[325, 0] = np.nan
    y, _ = labels(p, f, 5)
    result = simulate(p, f, np.array([0]), y, 5, {"test": -np.arange(len(p.symbols))[None, :]}, k=1)
    stats = result["metrics"]["test"]
    assert stats["stalePositionDays"] == 1 and stats["unresolvedExits"] == 1
    assert stats["positions"] == 1 and np.isfinite(stats["return"])


def test_disclosure_hold_and_news_review_are_distinct():
    rows = {k: {"sector": "金融"} for k in ("A", "B", "C")}
    ratings = {
        h: {k: {"score": 88, "deductions": {}, "blockers": []} for k in rows} for h in HORIZONS
    }
    order = {h: list(rows) for h in HORIZONS}

    def data(kind, level):
        return {"items": [{"kind": kind, "level": level, "published": NOW.isoformat()}]}

    apply_context(
        {},
        {"A": data("filing", "hold"), "B": data("news", "review"), "C": data("filing", "review")},
        rows,
        ratings,
        order,
        NOW,
    )
    for h in HORIZONS:
        assert ratings[h]["A"]["blockers"]
        assert ratings[h]["B"]["score"] == 88 and not ratings[h]["B"]["blockers"]
        assert ratings[h]["C"]["score"] < 88


@pytest.mark.parametrize(
    "m,key,value,change",
    [
        ("cn", "1W", 1.8, 0.21),
        ("hk", "hibor_fixing_1m", 4, 0.22),
        ("us", "CLOSE", 31, 0),
    ],
)
def test_risk_cuts_require_timely_indicators(m, key, value, change):
    mk = MARKETS[m]
    idx = {"trend": "震荡"}
    breadth = {"advance": 0.55}
    inputs = [
        dict(key=key, value=value, change=change, stale=False),
        dict(key="noop", value=1, stale=False),
    ]
    assert macro_risk(mk, idx, breadth, inputs)["factor"] == 0.75
    inputs[0]["stale"] = True
    assert macro_risk(mk, idx, breadth, inputs)["factor"] == 1
    assert macro_risk(mk, {"trend": "下行"}, {"advance": 0.13}, [])["factor"] == 0


@pytest.mark.parametrize("m", MARKETS)
def test_full_offline_research_and_price_cache(store, m):
    seed(store, m, count=20)
    client = Client()
    one = calculate(store, client, m, mode="cached", publish=False, now=NOW)
    assert one["coverage"]["rated"] == 20
    assert not one["coverage"]["studyReused"]
    assert len(one["ratings"]["63"]) == 20
    reports = store.get("reports", m)
    symbol = max(one["ratings"]["63"], key=lambda s: one["ratings"]["63"][s]["score"])
    reports[symbol]["profit"] = -1e8
    store.put("reports", m, reports)
    two = calculate(store, client, m, mode="cached", publish=False, now=NOW)
    assert two["coverage"]["studyReused"]
    assert dump(one["studies"]) == dump(two["studies"])
    assert two["ratings"]["63"][symbol]["blockers"]
    for h in ("5", "63"):
        assert all(
            one["ratings"][h][s]["parts"]["price"] == two["ratings"][h][s]["parts"]["price"]
            for s in two["ratings"][h]
        )
    assert not any(client.stats.values())
    assert dump(two)
