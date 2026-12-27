from datetime import date, timedelta
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from fixtures_market import NOW, histories, seed
from rl_quant_trading.studio import report_archive, monthly, evidence_archive
from rl_quant_trading.studio.store import Store
from rl_quant_trading.studio.constituents import controls
from rl_quant_trading.studio.factors import factors, panel
from rl_quant_trading.studio.markets import MARKETS, iso
from rl_quant_trading.studio.net import Client, FeedError
from rl_quant_trading.studio.replication import check, START, financial_sources
from rl_quant_trading.studio.report_check import dated_panel, cross_section, compare


def record(end, published, updated="", roe=10):
    return {
        "period": end,
        "published": published,
        "updated": updated,
        "kind": "累计",
        "roe": roe,
        "salesYoY": 0.5,
        "profitYoY": 2,
    }


def test_report_respects_release_update_expiry_and_period_order():
    times = np.array([20250328, 20250331, 20250429, 20250430, 20250503, 20250504, 20250930])
    archive = [
        ("A", record("2025-03-31", "2025-04-29", "2025-05-03", 40)),
        ("A", record("2024-12-31", "2025-03-28", roe=15)),
        ("B", record("2025-03-31", "", roe=8)),
        ("C", record("2025-03-31", "2025-02-28", roe=23)),
    ]
    data = dated_panel(times, ["A", "B", "C"], archive)
    np.testing.assert_allclose(
        data["roe"][:, 0], [np.nan, 15, 15, 15, 15, 40, np.nan], equal_nan=True
    )
    assert np.isnan(data["roe"][:, 1:]).all()
    rev = dated_panel(times, ["A", "B", "C"], archive[::-1])
    np.testing.assert_array_equal(data["period"], rev["period"])
    valid = np.ones((len(times), 3), dtype=bool)
    present, roe, growth = cross_section(data, valid)
    assert np.all(roe == 50) and np.all(growth == 50)
    assert present.sum() == 5


def test_archive_avoids_future_publications_and_unreliable_markets(store, monkeypatch):
    assert report_archive.quarter_end(date(2024, 10, 1)) == date(2024, 12, 31)
    with pytest.raises(ValueError):
        list(report_archive.capture(store, Client(), "hk", NOW.date()))

    def batch(*args):
        for i in range(101):
            yield str(i), record("2024-09-30", "2024-10-02", "2024-10-14")
        yield "unpublished", record("2024-09-30", "")
        yield "later", record("2024-09-30", "2024-10-01", "2026-01-01")

    monkeypatch.setattr(report_archive, "batch", batch)
    output = list(
        report_archive.capture(store, Client(), "cn", date(2024, 11, 20), since=date(2024, 7, 1))
    )
    assert output == [("2024-09-30", 101)]
    data = store.get("dated_reports", "cn", "2024-09-30")["data"]
    assert set(data) == {str(i) for i in range(101)} and data["0"]["effective"] == "2024-10-14"


def test_lagged_months_dont_leak_or_forward_fill_unavailable_lists(store):
    idx = np.array([20241227, 20250110, 20250115, 20250204, 20250310, 20250410])
    data = SimpleNamespace(symbols=["A", "B"], dates=idx, closes=np.ones((len(idx), 2)))
    store.put("monthly_list", "us", dict(members=["A"]), "2024-12")
    store.put("monthly_list", "us", dict(members=["B"]), "2025-01")
    records = dict(
        monthly.capture(store, Client(), "us", date(2025, 1, 1), date(2025, 2, 20), offline=True)
    )
    with pytest.raises(FeedError):
        dict(
            monthly.capture(store, Client(), "us", date(2025, 1, 1), date(2025, 3, 1), offline=True)
        )
    member, count = monthly.mask(data, records)
    np.testing.assert_array_equal(count, [0, 1, 1, 1, 0, 0])
    np.testing.assert_array_equal(member, [[0, 0], [1, 0], [1, 0], [0, 1], [0, 0], [0, 0]])
    assert monthly.normalize("BRK-B", "us") == "BRK.B"
    assert monthly.normalize("0700.HK", "hk") == "00700.HK"
    assert monthly.normalize("600000.SS", "cn") == "600000.SH"
    assert monthly.normalize("2483490D", "us").startswith("UNMAPPED_")
    with pytest.raises(ValueError):
        monthly.normalize("INVALID", "hk")
    with pytest.raises(FeedError):
        monthly.parse([{"Symbol": "AAPL"}], "us")


def test_daily_membership_precedes_ranking_and_share_adjustment():
    mk = MARKETS["cn"]
    data = histories("cn", 21, 320)
    index = data.pop(mk.benchmark)
    frames = []
    for i, (sym, x) in enumerate(data.items()):
        f = pd.DataFrame(x[:, :6], columns=["Date", "Open", "High", "Low", "Close", "Volume"])
        f["Symbol"] = sym
        f["Dividend"] = 0.0
        f["ShareFactor"] = 1.0
        f["is_member"] = i > 0
        if i == 1:
            f.loc[240:, "Close"] /= 2
            f.loc[240, "ShareFactor"] = 2
        frames.append(f)
    frame = pd.concat(frames, ignore_index=True)
    p, members = controls(frame, index)
    np.testing.assert_allclose(p.closes[:, 1], list(data.values())[1][:, 4], rtol=1e-6)
    f = factors(p, membership=members)
    assert not f.valid[:, 0].any() and np.all(f.features[:, 0, :] == 50)
    before = f.features.copy()
    p.volume[:, 0] *= 100
    p.closes[:, 0] *= 20
    np.testing.assert_allclose(factors(p, membership=members).features, before)
    with pytest.raises(ValueError):
        controls(pd.concat([frame, frame.iloc[:1]]), index)
    with pytest.raises(ValueError):
        controls(frame.assign(is_member="True"), index)


def test_finance_comparison_skips_sparse_early_windows():
    mk = MARKETS["us"]
    data = histories("us", 20, sessions=900)
    p = panel(mk, data[mk.benchmark], data)
    f = factors(p)
    archive = [(s, record("2026-06-30", "2026-07-01", roe=i)) for i, s in enumerate(p.symbols)]
    a = compare(p, f, 5, [])
    assert a["periods"] == 0 and a["skipped"] == a["n"] and "base" not in a
    b = compare(p, f, 5, archive)
    assert 5 < b["periods"] < b["n"]
    assert b["start"] > "2026-07-01" and b["includedCoverage"] == 1
    assert b["qualityWeight"] + b["growthWeight"] == 13
    assert b["positive"] <= b["periods"]


def test_monthly_control_keeps_lagged_and_fixed_dates_identical(store):
    listing = seed(store, "us", count=25, sessions=920)
    ids = list(listing)
    d = START
    while d <= NOW.date():
        prev = (d - timedelta(days=1)).strftime("%Y-%m")
        store.put("monthly_list", "us", {"members": ids[:22] if d.year < 2026 else ids[2:]}, prev)
        d = (d + timedelta(days=32)).replace(day=1)
    result = check(store, Client(), "us", offline=True)
    assert result["months"] == 41
    assert result["coverage"] == 1
    for h in ("5", "63"):
        stat = result["studies"][h]
        assert stat["start"] >= iso(20250101) and stat["end"] <= str(NOW.date())
        assert stat["lagged"]["low"] == 22 and stat["fixed"]["low"] == 23
        assert stat["lagged"]["metrics"]["rule"]["positions"] > 0
        assert "finance" not in stat
    assert store.get("monthly_check", "us") == result


def test_monthly_hong_kong_only_uses_dated_independent_history(store):
    s = "00001.HK"
    rows = {s: {"listed": "2024-07-10"}}
    when = date(2026, 8, 24)
    assert not financial_sources(store, "hk", {s}, rows, when)
    tape = Store(store.root / "history")
    current = record("2026-06-30", "2026-08-20")
    evidence_archive.save(
        tape,
        "hk",
        {s: [record("2024-06-30", "2024-08-05"), current, record("2026-06-30", "2026-08-30")]},
    )
    sources = financial_sources(store, "hk", {s}, rows, when)
    assert sources == [(evidence_archive.SOURCES["hk"][0], [(s, current)])]


def test_monthly_sources_are_not_concatenated(store):
    from rl_quant_trading.studio.engine import calculate

    rows = seed(store, "cn", count=12)
    s = next(iter(rows))
    snapshot = calculate(store, Client(), "cn", mode="cached", now=NOW)
    observations = [record("2026-06-30", d) for d in ("2026-08-20", "2026-08-26")]
    store.put("dated_reports", "cn", {"data": {s: observations[0]}}, "2026-06-30")
    evidence_archive.save(Store(store.root / "history"), "cn", {s: [observations[1]]})
    sources = financial_sources(store, "cn", {s}, snapshot["rows"], NOW.date())
    assert len(sources) == 2
    assert sources[0][1] == [(s, observations[0])]
    assert sources[1][1] == [(s, observations[1])]
