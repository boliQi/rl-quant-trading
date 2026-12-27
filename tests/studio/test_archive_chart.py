"""Long-chart access may not silently change the current quote window."""

import numpy as np
import pytest

from rl_quant_trading.studio.store import Store
from rl_quant_trading.studio.views import with_history, chart, overlay
from rl_quant_trading.studio.markets import MARKETS


def synthetic_bars():
    days = np.busday_offset("2018-01-01", np.arange(1500))
    day = np.char.replace(days.astype(str), "-", "").astype(float)
    return np.column_stack((day, *[np.ones(len(day)) * v for v in (10, 11, 9, 10, 100, 10)]))


def test_overlay_preserves_the_index_calendar_and_verified_adjustments(store):
    bars = synthetic_bars()
    through = str(int(bars[-11, 0]))
    data = {
        "id": 8,
        "market": "cn",
        "asOf": through,
        "bars": {s: {"source": "em"} for s in "ab"},
        "rows": {s: {"name": s, "quote": {}} for s in "abcde"},
        "index": {"name": "index"},
    }
    store.write_bars("cn", MARKETS["cn"].benchmark, "csi", bars)
    primary = np.delete(bars[500:], 20, axis=0)
    primary[:20, 6] = 5
    store.write_bars("cn", "a", "em", primary)
    store.write_bars("cn", "b", "em", bars[509:1300])
    report = overlay(store, data, ["a", "b", "c"])
    a, b, c = (x["points"] for x in report["stocks"])
    index = report["benchmark"]["points"]
    assert report["id"] == 8 and index[-1][0].replace("-", "") == through
    assert len(index) == 990 and len(a) == 989
    assert index[20][0] not in dict(a) and b[0][0] == index[9][0] and c == []
    assert a[20][1] / a[19][1] == 2
    assert b[-1][0] < a[-1][0] == index[-1][0]
    for invalid in ([], ["a", "a"], ["a", "x"], ["c"], list("abcde")):
        with pytest.raises(ValueError):
            overlay(store, data, invalid)


def test_history_price_join_and_mismatch_protection(store):
    window = synthetic_bars()
    db = Store(store.root / "history")
    db.write_bars("cn", "a", "yahoo", window[:1300])
    recent = window[700:].copy()
    recent[:, 6] *= 0.9  # a newer adjustment scale
    series = with_history(store, "cn", "a", recent, "yahoo+quote")
    np.testing.assert_array_equal(series[:700, 6], np.full(700, 9.0))
    np.testing.assert_array_equal(series[700:], recent)
    assert with_history(store, "cn", "a", recent, "tencent") is recent
    recent[3, 6] *= 1.06
    assert with_history(store, "cn", "a", recent, "yahoo") is recent
    assert with_history(store, "cn", "a", window[1291:], "yahoo") is not None
    assert len(with_history(store, "cn", "a", window[1291:], "yahoo")) == 209
    assert with_history(store, "cn", "missing", recent, "yahoo") is recent


def test_expanded_chart_is_bound_by_the_selected_snapshot(store):
    bars = synthetic_bars()
    through = str(int(bars[-11, 0]))
    data = {"market": "cn", "asOf": through, "bars": {"a": {"source": "em"}}}
    store.write_bars("cn", "a", "em", bars[450:])
    store.write_bars("cn", MARKETS["cn"].benchmark, "csi", bars[550:])
    assert len(chart(store, data, "a")) == 760
    assert len(chart(store, data, "a", full=True)) == 1040
    assert not (store.root / "history").exists()
    Store(store.root / "history").write_bars("cn", "a", "em", bars)
    wide = chart(store, data, "a", full=True)
    assert len(wide) == 1490 and wide[-760:] == chart(store, data, "a")
    assert wide[0][-1] is None and wide[550][-1] == 10
    assert wide[-1][0].replace("-", "") == through
    assert chart(store, data, "other", full=True) == []


def test_early_benchmark_requires_matching_points_and_preserves_gaps(store):
    bars = synthetic_bars()
    db = Store(store.root / "history")
    data = {"market": "cn", "asOf": str(int(bars[-1, 0])), "bars": {"a": {"source": "em"}}}
    code = MARKETS["cn"].benchmark
    store.write_bars("cn", "a", "em", bars)
    store.write_bars("cn", code, "csi", np.delete(bars[500:], 30, axis=0))
    for size in [501, 519, 750]:
        db.write_bars("bench_cn", code, "tencent", np.delete(bars[:size], 3, axis=0))
        wide = chart(store, data, "a", full=True)
        assert wide[0][-1] == (10 if size == 750 else None)
        assert wide[3][-1] is wide[530][-1] is None
        assert wide[500][-1] == 10
    bars[520, 4] += 1
    db.write_bars("bench_cn", code, "tencent", bars)
    assert chart(store, data, "a", full=True)[0][-1] is None


def test_dormant_history_never_enters_current_market_or_implies_today(store):
    from rl_quant_trading.studio.views import chart_bundle
    from rl_quant_trading.studio.markets import iso

    bars = synthetic_bars()
    old = Store(store.root / "history")
    old.write_bars("idle_hk", "A", "tencent", bars[:1200])
    store.write_bars("hk", MARKETS["hk"].benchmark, "yahoo", bars)
    asof = iso(bars[-1, 0])
    q = {"price": 10, "date": asof, "amount": 0}
    state = {
        "market": "hk",
        "asOf": asof,
        "bars": {},
        "rows": {"A": {"listed": iso(bars[250, 0]), "quote": q}},
    }
    rows, source = chart_bundle(store, state, "A", full=True)
    assert len(rows) == 950 and rows[-1][0] < asof and source == "腾讯证券"
    assert store.series("hk", "A") is None and not state["bars"]
    q["price"] = 9
    assert not chart(store, state, "A")
    q.update(price=10, amount=50000)
    assert not chart(store, state, "A")


def test_alternate_feed_uses_its_entire_history_only_on_verified_overlap(store):
    from rl_quant_trading.studio.views import chart_bundle
    from rl_quant_trading.studio.markets import iso

    bars = synthetic_bars()
    old = Store(store.root / "history")
    old.write_bars("hk", "A", "yahoo", bars)
    store.write_bars("hk", MARKETS["hk"].benchmark, "yahoo", bars)
    store.write_bars("hk", "A", "em", bars[-800:])
    state = {
        "market": "hk",
        "asOf": iso(bars[-1, 0]),
        "bars": {"A": {"source": "em"}},
        "rows": {"A": {"quote": {"price": 10}}},
    }
    rows, source = chart_bundle(store, state, "A", full=True)
    assert len(rows) == 1500 and source == "Yahoo Finance"
    bars[-15, 6] = 9.2
    old.write_bars("hk", "A", "yahoo", bars)
    fallback, source = chart_bundle(store, state, "A", full=True)
    assert len(fallback) == 800 and source == "东方财富"


def test_beijing_uses_adjusted_endpoint_and_excludes_pre_exchange_prices():
    from datetime import date
    from rl_quant_trading.studio.prices import _tencent, TENCENT_NEW

    class Source:
        def json(self, url, *, params, **kwargs):
            assert url == TENCENT_NEW
            assert params["param"] == "bj920123,day,,,640,qfq"
            data = [
                [day, 10, 10, 10, 10, 200] for day in ("2021-11-12", "2021-11-15", "2021-11-16")
            ]
            return {"data": {"bj920123": {"qfqday": data}}}

    prices = _tencent(Source(), MARKETS["cn"], "920123.BJ", {}, date(2021, 11, 16))
    assert prices[:, 0].tolist() == [20211115, 20211116] and prices[-1, 5] == 20000


def test_adjustment_changed_between_windows_is_never_joined(monkeypatch):
    from datetime import date
    from rl_quant_trading.studio import history

    bars = synthetic_bars()
    parts = bars[240:885].copy()
    monkeypatch.setattr(history, "_tencent", lambda *a, **k: parts)

    def merge():
        return history.extend_tencent(
            None,
            MARKETS["cn"],
            "a",
            {},
            date(2026, 1, 1),
            bars[860:],
            since=date(1995, 1, 1),
            pages=1,
        )

    assert len(merge()) == 1260
    parts[-1, 4] = 9.4
    assert len(merge()) == 640


def test_cents_quote_restoration_requires_exact_shares_and_all_prices():
    from datetime import date
    from rl_quant_trading.studio.prices import reconcile_cents

    bars = np.array(
        [[20261223, 1.03, 1.03, 0.97, 0.98, 170000, 0.98], [20261224, 0.98, 1, 0.97, 1, 108308, 1]]
    )
    q = dict(price=0.997, date="2026-12-24", prev=0.98, open=0.981, high=1, low=0.97, shares=108308)
    day = date(2026, 12, 24)
    result = reconcile_cents(bars, q, day)
    assert result[-1, 4] == result[-1, 6] == 0.997 and bars[-1, 4] == 1
    for delta in [
        dict(high=1.06),
        dict(date="2026-12-23"),
        dict(prev=0.91),
        dict(shares=108309),
        dict(price=0.99),
    ]:
        assert reconcile_cents(bars, {**q, **delta}, day) is bars


def test_idle_market_can_show_previous_trade_only_when_no_turnover():
    from rl_quant_trading.studio.prices import archive_matches

    seq = np.array([[20261218, 1, 1, 1, 1, 700, 1], [20261221, 1, 1, 1, 1, 1700, 1]])
    q = dict(price=0.99, prev=1, amount=0, shares=0, date="2026-12-24")
    assert archive_matches(seq, q)
    for delta in (
        dict(date="2027-01-21"),
        dict(date="2026-12-21"),
        dict(date="2026-12-18", price=1),
        dict(shares=1),
        dict(amount=1),
        dict(amount=None),
        dict(prev=0.95),
    ):
        assert not archive_matches(seq, {**q, **delta})
    assert not archive_matches(seq[:1], q)
    assert archive_matches(seq, dict(date="2026-12-21", price=1))


def test_zero_turnover_valuation_is_separate_from_trade_history(store):
    from datetime import date
    from types import SimpleNamespace

    from rl_quant_trading.studio.prices import IDLE_REF, _tencent, archive_matches
    from rl_quant_trading.studio.views import chart_bundle

    day = date(2026, 12, 24)
    q = dict(date=str(day), price=0.58, prev=0.59, amount=0, shares=0)
    data = {"market": "hk", "asOf": str(day), "bars": {}, "rows": {"00202.HK": {"quote": q}}}
    values = [
        [f"2026-12-{d}", p, p, p, p, v]
        for d, p, v in [(21, 0.61, 1000), (22, 0.60, 500), (23, 0.59, 0), (24, 0.58, 0)]
    ]
    client = SimpleNamespace(json=lambda *a, **k: {"data": {"hk00202": {"qfqday": values}}})
    reference = {}
    seq = _tencent(client, MARKETS["hk"], "00202.HK", q, day, idle_reference=reference)
    assert seq.shape == (2, 7) and seq[-1, 0] == 20261222 and np.all(seq[:, 5] > 0)
    assert not archive_matches(seq, q)
    assert archive_matches(seq, q, reference)
    assert not archive_matches(seq, {**q, "prev": 0.57}, reference)
    assert not archive_matches(seq, {**q, "shares": 1}, reference)
    assert not archive_matches(seq, q, {**reference, "trade": 0.65})
    assert not archive_matches(seq, q, {**reference, "day": "2026-12-23"})
    archive = Store(store.root / "history")
    archive.write_bars("idle_hk", "00202.HK", "tencent", seq)
    store.write_bars("hk", MARKETS["hk"].benchmark, "yahoo", seq)
    assert not chart_bundle(store, data, "00202.HK")[0]
    archive.put(IDLE_REF, "hk", reference, "00202.HK")
    bars, source = chart_bundle(store, data, "00202.HK")
    assert source == "腾讯证券" and bars[-1][0] == "2026-12-22"
    assert bars[-1][4] == 0.60
    assert store.series("hk", "00202.HK") is None
    assert archive.series("hk", "00202.HK") is None
