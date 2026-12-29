from datetime import date, timedelta

import numpy as np
import pytest
from fixtures_market import NOW, histories, seed

from rl_quant_trading.studio import (
    evidence_archive,
    experiments,
    filing_experiment as study,
    long_range,
    views,
)
from rl_quant_trading.studio.engine import calculate
from rl_quant_trading.studio.factors import panel
from rl_quant_trading.studio.markets import MARKETS, iso
from rl_quant_trading.studio.net import Cancelled, Client, FeedError
from rl_quant_trading.studio.store import Store, dump


def basket(days=650):
    market = MARKETS["us"]
    data = histories("us", count=26, sessions=days)
    index = data.pop(market.benchmark)
    return panel(market, index, data)


def release(i, period, public):
    return {
        "period": str(period),
        "published": str(public),
        "kind": "单季",
        "roe": i,
        "salesYoY": i,
        "profitYoY": i,
    }


def test_overlay_respects_revisions_coverage_and_membership():
    p = basket()
    # A reduced, noncontiguous column set must map back to the full symbol list.
    cols = np.arange(2, 23)
    positions = np.arange(400, 404)
    dates = [date.fromisoformat(iso(p.dates[i])) for i in positions]
    records = [
        (
            p.symbols[s],
            {
                **release(i, dates[0] - timedelta(days=60), dates[0]),
                "updated": str(dates[1]),
                "effective": str(dates[2]),
            },
        )
        for i, s in enumerate(cols)
    ]
    test = study.FilingTest(p, records)
    score = np.full((4, len(cols)), 50.0)
    mask = np.ones_like(score, dtype=bool)
    mask[:, -1] = False
    atr = np.broadcast_to(cols, score.shape) / 1000
    test.observe(63, positions, cols, mask, score, atr)
    assert test.coverage[63][positions].tolist() == [0, 0, 0, 1]
    for top in test.top[63].values():
        assert (top[positions[:-1]] == -1).all()
        assert top[positions[-1]].tolist() == cols[-11:-1][::-1].tolist()
    np.testing.assert_allclose(test.growth_volatility[positions[-1]], cols[-11:-1][::-1] / 1000)
    for count, ok in ((14, True), (13, False)):
        test = study.FilingTest(p, records[:count])
        test.observe(5, positions, cols, mask, score, atr)
        assert test.coverage[5][positions[-1]] == pytest.approx(count / 20)
        assert bool((test.top[5]["both"][positions[-1]] >= 0).all()) == ok


def test_era_replay_has_no_cross_boundary_exits_or_refills():
    p = basket(3300)
    n = len(p.dates)
    trial = study.FilingTest(p, [])
    s = long_range.Signals.empty(n)
    s.ready[:-63] = True
    s.count[:] = len(p.symbols)
    s.top["blend"][:] = np.arange(10)
    s.atr = {"blend": np.full((n, 10), 0.03)}
    trial.coverage[63][:] = 1
    trial.growth_volatility[:] = 0.03
    trial.top[63]["growth"][:] = s.top["blend"]
    eras = trial.growth_eras(p, s, False)
    for name, year in (("early", "2016"), ("middle", "2022"), ("recent", "2026")):
        assert set(eras[name]) == set(experiments.SCENARIOS)
        for rows in eras[name].values():
            assert len(rows) == 63
            assert max(r["end"] for r in rows)[:4] == year
            assert all(r["stats"]["blend"] == r["stats"]["growth"] for r in rows)
    assert min(r["start"] for r in eras["middle"]["ten"]) >= "2017-01-01"
    assert min(r["start"] for r in eras["recent"]["ten"]) >= "2023-01-01"


def test_filing_experiment_keeps_short_periods_cumulative_and_pairs_cash():
    p = basket()
    s = long_range.Signals.empty(len(p.dates))
    s.ready[:-5] = True
    s.top["blend"][:] = np.arange(10)
    trial = study.FilingTest(p, [])
    assert not trial.evaluate(p, {5: s}, "full")["5"]["phases"]
    trial.coverage[5][-70:] = 0.72
    trial.coverage[5][-37] = 0.5
    for t in trial.top[5].values():
        t[:] = s.top["blend"]
    raw = trial.evaluate(p, {5: s}, "full")
    series = raw["5"]
    assert not series["sufficient"] and len(series["phases"]) == 5
    assert sum(row["cashOnly"] for row in series["phases"]) == 1
    result = study.summarize(
        {"scopes": {"full": raw}, "records": 3, "symbols": 26, "asOf": iso(p.dates[-1])}
    )
    periods = result["full"]["periods"]["5"]
    assert periods["methods"]["quality"]["wins"] == 0
    assert periods["methods"]["both"]["difference"] == 0
    assert periods["methods"]["growth"]["stress"] == pytest.approx(
        np.median([r["stats"]["growth"]["stress"] for r in series["phases"]])
    )


def test_filing_refresh_never_changes_scores_or_overwrites_after_cancellation(store):
    pytest.importorskip("lightgbm")
    seed(store, "cn", count=35, sessions=1230)
    snapshot = calculate(store, Client(), "cn", mode="cached", now=NOW, publish=False)
    snapshot["id"] = store.publish(snapshot, [])
    before = dump(store.latest("cn"))
    assert study.read(store, snapshot) is None
    with pytest.raises(FeedError, match="导入"):
        study.build(store, snapshot, Client(), lambda *_: None)
    archive = Store(store.root / "history")
    quarters = [date(year, month, 30) for year in (2024, 2025, 2026) for month in (3, 6, 9, 12)]
    info = evidence_archive.save(
        archive,
        "cn",
        {
            s: [release(i, t, t + timedelta(days=35)) for t in quarters if t < NOW.date()]
            for i, s in enumerate(snapshot["rows"])
        },
    )
    steps = []
    study.build(store, snapshot, Client(), lambda *args: steps.append(args[-1]))
    assert steps == sorted(steps)
    first = study.read(store, snapshot)
    assert not first["stale"] and "priceKey" not in first
    assert list(first["scopes"]) == ["wide"] and first["note"]
    assert all(
        x["included"] and x["methods"]["blend"]["difference"] == 0
        for x in first["scopes"]["wide"]["periods"].values()
    )
    assert study.read(store, {**snapshot, "priceKey": "other"})["stale"]
    cancel = Client()
    cancel.stop.set()
    with pytest.raises(Cancelled):
        study.build(store, snapshot, cancel, lambda *_: None)
    with pytest.raises(FeedError, match="行情已变化"):
        study.build(store, {**snapshot, "priceKey": "changed"}, Client(), lambda *_: None)
    assert first == study.read(store, snapshot)
    assert dump(store.latest("cn")) == before
    archive.put(evidence_archive.BOOK, "cn", {**info, "built": "new"})
    assert study.read(store, snapshot)["stale"]


def test_batch_preview_matches_detailed_prices_and_rejects_invalid_or_stale_rows(store):
    seed(store, "us", count=18, sessions=320)
    meta = store.bar_info("us")
    state = {
        "id": 3,
        "market": "us",
        "asOf": str(MARKETS["us"].completed(NOW)),
        "rows": {s: {"quote": q} for s, q in store.get("quotes", "us").items()},
        "bars": meta,
    }
    symbols = list(state["rows"])
    code = symbols[0]
    bars = store.series("us", code).copy()
    bars[:-20, 6] *= 0.65
    store.write_bars("us", code, "fixture", bars)
    result = views.preview_closes(store, state, symbols[:5])
    assert result["id"] == 3
    for s, points in result["series"].items():
        assert len(points) == 121
        expected = views.chart(store, state, s)[-121:]
        assert [r[0] for r in points] == [r[0] for r in expected]
        np.testing.assert_allclose(
            [r[1] for r in points], [r[4] for r in expected], rtol=0, atol=0.00005
        )
        tape = store.series("us", s)
        assert points[-1][1] / points[0][1] == pytest.approx(tape[-1, 6] / tape[-121, 6], abs=1e-10)
    assert (
        views.preview_closes(store, {**state, "asOf": "2026-12-28"}, [code])["series"][code] == []
    )
    for bad in (["unknown"], [], symbols[:11], [code, code]):
        with pytest.raises(ValueError):
            views.preview_closes(store, state, bad)
