"""Regressions for the long-run price comparison and its raw inputs."""

from __future__ import annotations

from datetime import date

import numpy as np
import pytest

from fixtures_market import histories, seed, NOW
from rl_quant_trading.studio import long_range as lr, history_sources as sources
from rl_quant_trading.studio.engine import calculate
from rl_quant_trading.studio.history import copy_missing
from rl_quant_trading.studio.factors import panel
from rl_quant_trading.studio.markets import MARKETS, iso
from rl_quant_trading.studio.net import Client, FeedError
from rl_quant_trading.studio.store import Store, dump


def sample(m="cn", n=32, length=840):
    data = histories(m, n, sessions=length)
    market = MARKETS[m]
    return panel(market, data[market.benchmark], data)


def test_index_history_window_alignment_and_years():
    bars = np.array(
        [
            [d, 1, 1, 1, c, 1, c]
            for d, c in zip(
                (19951227, 19951228, 19951229, 19960102, 19960103, 19960104, 19960105),
                [1.0, 1.0, 2.0, 3.0, 2.0, 4.0, 5.0],
            )
        ]
    )
    out = lr.index_background(bars, "test", "sample")
    assert out["windows"]["63"] is None
    assert out["windows"]["5"]["median"] == 3.5
    assert out["years"][0]["net"] is None
    assert out["years"][1]["net"] == 1.5
    assert out["years"][1]["drawdown"] == pytest.approx(-1 / 3)
    assert out["years"][0]["windows"]["5"]["n"] == 2
    assert out["years"][1]["windows"]["5"] is None
    with pytest.raises(ValueError):
        lr.index_background(bars[::-1], "test", "sample")


def test_index_merge_rejects_seed_gaps_bad_latest_and_mismatched_quotes():
    close = date(2026, 12, 25)
    data = [["2026-12-24", 10, 10.5, 11, 9, 200], ["2026-12-25", 10, 10, 11, 9, 500]]
    assert sources.read_china_index([*data, *data], close).shape == (2, 7)
    for invalid in [
        [*data, ["1990-01-01", 10, 10, 11, 9, 400]],
        data[:1],
        [*data, ["2026-12-24", 10, 10, 11, 9, 200]],
    ]:
        with pytest.raises(FeedError):
            sources.read_china_index(invalid, close)
    with pytest.raises(FeedError):
        sources.parse_members("us", b"not a pinned membership file")


def test_no_position_refill_and_locked_cash_is_not_reinvested():
    p = sample()
    picks = np.arange(lr.PICKS)
    p.closes[:] = 10
    p.opens[:] = 10
    # One unfillable purchase; another position is locked at the planned exit.
    p.opens[1, 0] = 11
    p.closes[4:7, 1] = np.nan
    p.opens[4:7, 1] = np.nan
    bands = lr.TradingBands(p)
    account = lr.Account(0)
    path, _ = account.step(p, bands, 0, 5, picks, 1.0)
    assert path[-1] == pytest.approx(1.0)
    assert account.cash[0] == pytest.approx(0.9)
    assert account.delayed == 1 and account.blocked == 1 and account.stale == 2
    assert list(account.locked) == [1]
    p.closes[7:11] = 11
    path, _ = account.step(p, bands, 5, 5, picks, 1.0)
    # Day seven resumes after a gap and the prior close is not usable for the
    # price band. The next available transaction releases cash, not buying power.
    assert account.stale == 3 and not account.locked
    assert account.nav[0] == pytest.approx(1 + 0.1 * 0.1 + 9 * 0.09 * 0.1)
    assert account.cash[0] == pytest.approx(account.nav[0])
    assert account.nav[1] < account.nav[0]


def test_multiple_missing_windows_preserve_both_cost_books_and_stale_days():
    p = sample("us")
    p.opens[:] = p.closes[:] = 10
    p.opens[5:132, :2] = p.closes[5:132, :2] = np.nan
    a = lr.Account(0.003)
    band = lr.TradingBands(p)
    a.step(p, band, 0, 5, np.arange(lr.PICKS), 1)
    before = a.nav.copy()
    cash = a.cash.copy()
    for t in (5, 68):
        path, stress = a.step(p, band, t, 63, None, 0)
        np.testing.assert_allclose(path, before[0])
        assert stress == pytest.approx(before[1])
        np.testing.assert_allclose(a.cash, cash)
        assert len(a.locked) == 2
    assert a.stale == 2 * 127
    a.step(p, band, 131, 5, None, 0)
    assert not a.locked
    np.testing.assert_allclose(a.cash, (1 - a.half) / (1 + a.half))


def test_cash_haircut_when_last_sale_still_blocked():
    p = sample()
    p.closes[:] = p.opens[:] = 10.0
    p.closes[5, 0] = 9.0
    book = lr.Account(0.003)
    _, stress = book.step(p, lr.TradingBands(p), 0, 5, np.arange(10), 1.0)
    assert book.delayed == 1 and book.cash[0] < book.nav[0] and stress < book.nav[0]
    assert book.cash[0] == pytest.approx(0.9 * (1 - 0.0015) / (1 + 0.0015))
    book.step(p, lr.TradingBands(p), 5, 5, None, 0.0)
    assert not book.locked and book.entered == 10


def test_historical_chinext_and_exposure_use_then_known_close_only():
    p = sample()
    p.symbols[0] = "300001.SZ"
    p.dates[:2] = [20200821, 20200824]
    bands = lr.TradingBands(p)
    assert bands.at(0)[0] == 0.099 and bands.at(1)[0] == 0.199
    before = lr.trend_scale(p.index)
    p.index[401:, 4] *= 0.35
    np.testing.assert_array_equal(lr.trend_scale(p.index)[:401], before[:401])


def test_all_offsets_are_covered_once_and_results_round_trip():
    p = sample()
    for h in (5, 63):
        f = lr.Signals.empty(len(p.dates))
        f.ready[200:-h] = True
        f.count[200:] = 30
        for values in f.top.values():
            values[:] = np.arange(10)
        f.ready[200 + h] = False
        from rl_quant_trading.studio.periods import interval

        daily = {}
        available = np.ones_like(p.closes, dtype=bool)
        expected = np.full(len(p.dates), len(p.symbols), dtype=int)
        expected[:260] = 0
        out = lr.evaluate(p, f, h, available, expected, path_out=daily)
        assert out["coverage"]["unverifiedDays"] == 60
        assert out["coverage"]["from"] == iso(p.dates[260])
        assert out["coverage"]["low"] == 0
        full = interval(daily, out["start"], out["end"])
        for name, line in full["stats"].items():
            for k in ("net", "annual", "drawdown"):
                assert line[k] == pytest.approx(out["stats"][name][k])
        assert out["phases"] == h
        assert out["total"] == len(p.dates) - h - 200
        assert out["samples"] == out["total"] - 1
        assert out["cashOnly"] == 1
        assert out["stats"]["hold"]["net"] == pytest.approx(
            p.index[200 + h * out["cycles"], 4] / p.index[201, 1] - 1
        )
        assert out["stats"]["hold"]["offsets"]["stressPositive"] is None
        assert out["stats"]["hold"]["offsets"]["beatHold"] == 0
        assert out["stats"]["index"]["offsets"]["beat"] == 0
        assert out["trades"][0]["entry"] == iso(p.dates[201])
        assert out["trades"][0]["end"] == iso(p.dates[200 + h])
        assert out["trades"][1]["guardWeight"] == 0
        assert sum(y["days"] for y in out["years"]) == out["cycles"] * h
        for method, report in out["stats"].items():
            assert np.prod([1 + r[method] for r in out["trades"]]) == pytest.approx(
                1 + report["net"]
            )
            assert np.prod([1 + r[method]["net"] for r in out["years"]]) == pytest.approx(
                1 + report["net"]
            )
        assert dump(out)


def test_walk_forward_membership_maturity_and_no_future_selection():
    pytest.importorskip("lightgbm")
    p = sample("us", n=35, length=1150)
    p.dates = np.array(
        [
            int(str(v).replace("-", ""))
            for v in np.busday_offset("1995-01-02", np.arange(len(p.dates)))
        ]
    )
    flag = np.ones_like(p.closes, dtype=bool)
    flag[:, 0] = False
    original = lr.forecast(p, flag, block=2)
    cutoff = 885
    p.closes[cutoff + 1 :, 2:8] *= 1.1
    flag[cutoff + 1 :, 10:16] = False
    changed = lr.forecast(p, flag, block=1)
    for h in (5, 63):
        f = original[h]
        assert f.ready[:cutoff].sum() > 100
        assert all(r["lastLabel"] < r["split"] for r in f.fits)
        assert max(v["split"] for v in f.fits) < "2000-01-01"
        use = np.flatnonzero(f.ready[: cutoff + 1])
        np.testing.assert_array_equal(f.ready[: cutoff + 1], changed[h].ready[: cutoff + 1])
        for k in lr.METHODS:
            assert not np.any(f.top[k][use] == 0)
            np.testing.assert_array_equal(f.top[k][use], changed[h].top[k][use])


def test_recent_promotions_must_agree_and_may_not_replace_a_verified_series(store):
    rows = seed(store, count=25)
    snap = calculate(store, Client(), "cn", mode="cached", now=NOW)
    a, b, c = tuple(snap["bars"])[:3]
    tape = Store(store.root / "history")
    for s in (a, b, c):
        x = store.series("cn", s).copy()
        if s == c:
            x[-1, 4] *= 1.3
        tape.write_bars("cn", s, "yahoo", x)
    with store.db() as con:
        con.execute("DELETE FROM bars WHERE symbol IN (?,?)", (b, c))
    old = store.bar_info("cn")[a]
    assert copy_missing(store, tape, "cn") == {"yahoo": 1, "rejected": 1}
    assert store.bar_info("cn")[a] == old
    assert store.series("cn", c) is None
    assert b in rows and store.series("cn", b) is not None


def test_financial_comparison_reuses_days_and_observes_only_available_fields():
    from rl_quant_trading.studio.long_reports import PairedReports
    from rl_quant_trading.studio.factors import factors

    p = sample("us")
    n = len(p.dates)
    days = np.arange(155, n - 5)
    f = factors(p, days)
    first = 175
    h = 5
    mask = lr.Signals.empty(n)
    mask.ready[days] = True
    mask.count[days] = f.valid.sum(axis=1)
    assert mask.count[days].min() >= 20
    mask.top["rule"][days] = lr._leaders(f.rule[h], f.valid)
    archive = []
    for period in range(160, n - 26, 55):
        for i, s in enumerate(p.symbols):
            archive.append(
                (
                    s,
                    dict(
                        period=iso(p.dates[period]),
                        published=iso(p.dates[period + 7]),
                        updated=iso(p.dates[period + 15]),
                        roe=i,
                        salesYoY=i,
                        profitYoY=i,
                        kind="单季",
                    ),
                )
            )
    paired = PairedReports(p, archive)
    cols = np.arange(len(p.symbols))
    paired.capture(p, cols, f, days, first, {h: mask})
    assert not paired.coverage[:176].any()
    assert paired.coverage[176] == 1.0
    output = paired.compare(p, mask, h)
    assert len(output["phases"]) == h
    assert output["samples"] == n - h - 176
    assert output["includedCoverage"] == 1
    assert output["phases"][0]["active"] == output["phases"][0]["cycles"]
    assert output["change"]["median"] == np.median(
        [r["reports"] - r["rule"] for r in output["phases"]]
    )
    assert mask.ready[first]
    assert dump(output)
    altered = [
        (s, {**r, "roe": -r["roe"], "profitYoY": -r["profitYoY"]})
        if r["updated"] >= iso(p.dates[410])
        else (s, r)
        for s, r in archive
    ]
    check = PairedReports(p, altered)
    check.capture(p, cols, f, days, first, {h: mask})
    np.testing.assert_array_equal(check.top[h][:411], paired.top[h][:411])
    assert np.any(check.top[h][411:] != paired.top[h][411:])
    few = PairedReports(p, [(s, r) for s, r in archive if s in p.symbols[:4]])
    few.capture(p, cols, f, days, first, {h: mask})
    result = few.compare(p, mask, h)
    assert not result["phases"] and not result["samples"] and result["coverage"] < 0.7


def test_historical_fundamentals_exclude_reused_codes_and_unpublished_amendments(store):
    from rl_quant_trading.studio.long_reports import eligible_records

    seed(store, count=25)
    snap = calculate(store, Client(), "cn", mode="cached", now=NOW)
    symbols = list(snap["rows"])[:4]
    for s in symbols:
        snap["rows"][s].update(issuerKey="em:12345678", listed="2021-01-05")
    store.publish(snap, [])
    record = dict(
        period="2025-09-30",
        published="2025-10-22",
        updated="2025-10-24",
        kind="累计",
        orgCode=12345678,
    )
    alternatives = [
        {},
        dict(orgCode="98765432"),
        dict(updated="2026-06-01"),
        dict(period="2020-12-30", published="2021-01-01", updated="2021-01-01"),
    ]
    entries = {s: {**record, **r} for s, r in zip(symbols, alternatives)}
    store.put("dated_reports", "cn", dict(data=entries), "test")
    assert list(eligible_records(store, "cn", symbols)) == [(symbols[0], record)]
    assert not list(eligible_records(store, "hk", symbols))


def test_budget_respects_today_and_leaves_unmeasurable_baskets_in_cash():
    p = sample()
    slots = np.arange(10)
    t = 210
    daily = np.tile([1.03, 0.97], 30)
    prices = np.r_[1, np.cumprod(daily)] * 10
    p.closes[t - 60 : t + 1, slots] = prices[:, None]
    expected = 0.12 / (np.std(daily, ddof=1) * np.sqrt(252))
    assert lr.risk_budget(p, t, slots) == pytest.approx(expected)
    p.closes[t + 1 :, slots] *= 100
    assert lr.risk_budget(p, t, slots) == pytest.approx(expected)
    p.closes[t - 50 : t - 35, slots[0]] = np.nan
    assert lr.risk_budget(p, t, slots) == 0.0
    assert lr.risk_budget(p, 0, slots) == 0.0
    assert lr.risk_budget(p, t, None) == 0.0
    p.closes[t - 60 : t + 1, slots] = np.linspace(10, 10.3, 61)[:, None]
    assert lr.risk_budget(p, t, slots) == 1.0


def test_holding_windows_pair_actual_worst_interval_with_the_index():
    p = sample()
    nav = np.r_[0.8, np.ones(251) * 0.5, 0.5]
    ref = np.r_[1.2, np.ones(251) * 0.75, 0.5]
    [r] = lr.windows(p.dates[: len(nav)], nav, ref)
    assert r["count"] == 2 and r["sessions"] == 252
    assert r["start"] == iso(p.dates[0]) and r["end"] == iso(p.dates[251])
    assert r["low"] == -0.5 and r["baseline"] == -0.25
    assert r["high"] == pytest.approx(0.5 / 0.8 - 1)
    assert r["win"] == 0 and r["beat"] == 0.5
    assert lr.windows(p.dates[:251], nav[:251], ref[:251]) == []


def test_opening_comparison_pairs_every_date_without_replacement_or_lookahead():
    p = sample(length=740)
    h = 5
    count = len(p.dates)
    f = lr.Signals.empty(count)
    f.ready[175:-h] = True
    f.count[175:-h] = 30
    f.atr = {}
    for name, values in f.top.items():
        values[:] = np.arange(10)
        f.atr[name] = np.full(values.shape, 0.02, dtype=np.float32)
    p.opens[1:, :5] = p.closes[:-1, :5] * 1.02
    p.opens[1:, 5:10] = p.closes[:-1, 5:10] * 0.99
    results = lr.evaluate(p, f, h)
    compare = results["entry"]
    assert compare["low"] == -0.65 and compare["high"] == 0.25
    trial = compare["arms"]["rule"]
    assert trial["groups"] == h and trial["fill"] == 0.5
    assert all(row["slots"] == row["entries"] * 2 for row in trial["phases"])
    assert trial["base"] == pytest.approx(results["stats"]["rule"]["offsets"]["annual"]["median"])
    assert trial["phases"][0]["start"] == results["start"]
    assert trial["phases"][0]["end"] == results["end"]
    np.testing.assert_array_equal(f.top["rule"][175], np.arange(10))
    assert trial["hard"] < trial["annual"]
    f.atr["rule"][:] = 0.003
    rejected = lr.run_phase(
        p, f, h, 175, None, lr.TradingBands(p), arms=("rule",), conditional=True
    )
    assert rejected["stats"]["rule"]["net"] == 0.0
    assert rejected["stats"]["rule"]["entries"] == 0


def test_us_supplement_requires_continuity_and_matching_issuer():
    from rl_quant_trading.studio.history import issuer_floor

    stamp = date(2026, 6, 1)
    records = [
        {"cik": "0000001234", "published": s}
        for s in ["2016-05-06", "2024-03-01", "2025-12-15", "2026-07-01"]
    ]
    assert issuer_floor(records, stamp, "1234") == date(2024, 3, 1)
    assert issuer_floor(records, stamp, "1111") is None
    assert issuer_floor(records[:1], stamp) is None
    assert issuer_floor(records[-1:], stamp) is None
    assert issuer_floor(records + [{"cik": "0000004321", "published": "2024-08-01"}], stamp) is None
