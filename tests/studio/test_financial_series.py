"""Historical F10 is a read-only comparison, separate from point-in-time research."""

from datetime import date

import pytest

from rl_quant_trading.studio import financial_history as history
from rl_quant_trading.studio.net import Client, FeedError

TODAY = date(2026, 12, 27)


def report(period, kind="累计", **kwargs):
    return {"period": period, "kind": kind, "sales": 123, "roe": 0, "ccy": "CNY", **kwargs}


def test_build_by_code_filter_owner_and_updates(store):
    state = {
        "id": 4,
        "market": "cn",
        "rows": {
            "s": {
                "listed": "2021-06-30",
                "issuerKey": "em:1111111",
                "report": report("2026-09-30", sales=101, orgCode="1111111"),
            }
        },
    }
    for period, detail in [
        ("2020-12-31", {}),
        ("2021-12-31", {"orgCode": "2222222"}),
        ("2022-12-31", {"published": "2023-01-12", "updated": "2026-11-15"}),
        ("2023-12-31", {"published": "2027-01-12"}),
        ("2024-12-31", {"published": "2024-01-01"}),
        ("2025-12-31", {"effective": "2027-01-01"}),
        ("2026-09-30", {"sales": 102}),
    ]:
        doc = report(period, **{"orgCode": "1111111", **detail})
        store.put("dated_reports", "cn", {"data": {"s": doc}, "observed": str(TODAY)}, period)
    summary = history.build(store, "cn")
    assert summary["records"] == 7 and summary["symbols"] == 1
    data = history.timeline(store, state, "s", today=TODAY)
    assert data["issuerMatched"] and data["excluded"] == 2 and data["id"] == 4
    assert [x["period"] for x in data["periods"]] == ["2026-09-30", "2022-12-31"]
    assert data["periods"][0]["sales"] == 101 and data["periods"][1]["kind"] == "年报"
    assert state["rows"]["s"]["report"]["kind"] == "累计"
    with pytest.raises(ValueError):
        history.timeline(store, state, "unknown", today=TODAY)


def test_keep_old_reports_on_rollover_and_avoid_similar_tickers(store):
    before = {"A": report("2025-12-31", "年报", sales=0), "AA": report("2026-03-31", "单季")}
    now = {"A": report("2026-03-31", "单季")}
    history.retain_previous(store, "us", before, now)
    history.retain_previous(store, "us", before, now)
    state = {"id": 1, "market": "us", "rows": {"A": {"report": now["A"]}}}
    result = history.timeline(store, state, "A", today=TODAY)
    assert [x["sales"] for x in result["periods"]] == [123, 0]
    assert not result["issuerMatched"]
    assert not store.get("dated_reports", "us", "2025-12-31")


def test_undated_hk_reports_only_enter_f10(store, monkeypatch):
    def rows(client, m, today, *, start, end, annual_only):
        assert m == "hk" and start == date(2023, 1, 1) and end == date(2024, 1, 1)
        assert not annual_only
        for i in range(60):
            for period in ("2023-06-30", "2023-12-31"):
                yield str(i), report(period, published="")
        yield "0", report("2024-03-31")

    monkeypatch.setattr(history, "_other", rows)
    for _ in range(2):
        assert history.capture_year(store, Client(), "hk", 2023, TODAY) == 120
    history.build(store, "hk")
    state = {"market": "hk", "id": 1, "rows": {"0": {"report": {}}}}
    result = history.timeline(store, state, "0", today=TODAY)
    assert len(result["periods"]) == 2 and not any(r["published"] for r in result["periods"])
    assert store.get("dated_reports", "hk", "2023-12-31") is None
    monkeypatch.setattr(history, "_other", lambda *a, **k: [])
    with pytest.raises(FeedError):
        history.capture_year(store, Client(), "hk", 2023, TODAY, force=True)
    assert len(store.get(history.BOOK, "hk", "2023")["data"]) == 60


def test_us_fiscal_year_and_quarter_can_coexist(store, monkeypatch):
    def rows(*args, annual_only, **kwargs):
        assert annual_only
        for i in range(60):
            yield str(i), report("2024-09-28", "年报", published="2024-11-01", sales=400)
            yield str(i), report("2024-09-28", "单季", published="2024-11-01")

    monkeypatch.setattr(history, "_other", rows)
    monkeypatch.setattr(history, "_us_financials", lambda *a, **k: [])
    assert history.capture_year(store, Client(), "us", 2024, TODAY) == 60
    store.put(
        "dated_reports",
        "us",
        {"data": {"1": report("2024-09-28", "单季", published="2024-11-02", sales=100)}},
        "2024-09-30",
    )
    history.build(store, "us")
    state = {"market": "us", "id": 1, "rows": {"1": {"report": {}}}}
    result = history.timeline(store, state, "1", today=TODAY)
    assert {r["kind"]: r["sales"] for r in result["periods"]} == {"年报": 400, "单季": 100}


def test_k_line_uses_only_issuer_matched_dated_releases(store):
    from datetime import date
    from rl_quant_trading.studio import financial_history, evidence_archive
    from rl_quant_trading.studio.store import Store

    series = dict(
        period="2023-12-31",
        published="2024-02-10",
        effective="2024-02-12",
        kind="年报",
        quarters=4,
        cik="1",
        url="https://example.org",
    )
    sample = {"symbol": "REAL", "cik": "1", "listed": "2021-01-01"}
    old = Store(store.root / "history")
    old.put(
        evidence_archive.BOOK,
        "us",
        [
            series,
            {**series, "cik": "2"},
            {**series, "published": "2023-12-31"},
            {
                **series,
                "period": "2018-12-31",
                "published": "2019-01-23",
                "effective": "2019-01-23",
            },
        ],
        "REAL",
    )
    assert not financial_history.chart_releases(store, "us", sample, date(2024, 2, 11))
    points = financial_history.chart_releases(store, "us", sample, date(2024, 2, 12))
    assert len(points) == 1
    assert points[0]["published"] == "2024-02-10" and points[0]["effective"] == "2024-02-12"
    assert points[0]["url"] == "https://example.org"
