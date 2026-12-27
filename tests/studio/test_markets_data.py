from datetime import date, datetime, timedelta

import numpy as np
import pytest

from rl_quant_trading.studio import events, fundamentals, macro, prices, universe
from rl_quant_trading.studio.context import cached, mentions, recent
from rl_quant_trading.studio.markets import MARKETS, UTC, date_id, iso
from rl_quant_trading.studio.net import Cancelled, Client, FeedError
from fixtures_market import NOW


@pytest.mark.parametrize(
    "market,asof,next_day,expiry",
    [
        ("cn", "2026-12-25", "2026-12-28", "2027-01-04"),
        ("hk", "2026-12-24", "2026-12-28", "2027-01-04"),
        ("us", "2026-12-24", "2026-12-28", "2027-01-04"),
    ],
)
def test_local_clock_and_cross_year_windows(market, asof, next_day, expiry):
    mk = MARKETS[market]
    day = mk.completed(NOW)
    assert iso(date_id(day)) == asof
    assert mk.clock(NOW)["next"] == next_day
    assert str(mk.shift(day, 5)) == expiry
    assert mk.shift(mk.shift(day, 63), -63) == day
    assert mk.clock(NOW)["state"] == "休市"


@pytest.mark.parametrize(
    "market,close",
    [
        ("hk", datetime(2026, 12, 24, 4, 10, tzinfo=UTC)),
        ("cn", datetime(2026, 12, 24, 7, 0, tzinfo=UTC)),
        ("us", datetime(2026, 12, 24, 18, 0, tzinfo=UTC)),
        ("us", datetime(2026, 7, 6, 20, 0, tzinfo=UTC)),
    ],
)
def test_completed_excludes_open_bar_and_respects_half_days(market, close):
    mk = MARKETS[market]
    assert mk.completed(close) == close.date()
    assert mk.completed(close - timedelta(seconds=1)) < close.date()
    with pytest.raises(ValueError):
        mk.completed(close.replace(tzinfo=None))


def test_quote_parser_filters_in_progress_and_converts_units():
    def record(code, volume, day="20261225150500"):
        fields = [""] * 55
        for i, val in {
            1: "模拟",
            2: code[2:],
            3: "20",
            4: "19",
            6: str(volume),
            30: day,
            32: "5.26",
            37: "200",
            39: "13",
            45: "500",
        }.items():
            fields[i] = val
        return f'v_{code}="{"~".join(fields)}";'

    data = (
        record("sh688981", 100000)
        + record("sh601001", 1000)
        + record("sh601002", 1000, "20261228100200")
    ).encode("gb18030")
    rows = universe.parse_quotes(
        data,
        {f"sh{s}": f"{s}.SH" for s in ("688981", "601001", "601002")},
        "cn",
        date(2026, 12, 25),
    )
    assert set(rows) == {"688981.SH", "601001.SH"}
    for v in rows.values():
        assert v["shares"] == 100000
        assert v["amount"] == 2000000 and v["cap"] == 5e10
        assert v["change"] == 5.26 and v["price"] * v["shares"] == v["amount"]


def test_history_rejects_incomplete_days_and_duplicates():
    records = [
        [20261221, 8, 9, 7, 8, 5000, 8],
        [20261222, 8, 6, 7, 9, 5000, 9],
        [20261223, 8, 9, 7, 9, 0, 9],
        [20261224, 8, 9, 7, 9, np.nan, 9],
        [20261225, 8, 9, 7, 9, 5000, 9],
    ]
    assert len(prices.clean_bars(records, date(2026, 12, 24))) == 1
    with pytest.raises(FeedError):
        prices.clean_bars([records[0]] * 2, date(2026, 12, 24))


def test_one_day_update_never_joins_an_ex_rights_gap():
    prior = np.array([[20261223, 10.0, 11.0, 9.0, 10.0, 150.0, 9.0]])
    q = dict(date="2026-12-24", price=10.5, open=10.0, high=11.0, low=9.5, prev=10.0, shares=100)
    last, day = date(2026, 12, 23), date(2026, 12, 24)
    joined = prices.append_session(prior, q, last, day)
    assert joined[-1, 6] == pytest.approx(9.45)
    assert joined[-1, 4] == 10.5
    assert prices.append_session(prior, {**q, "prev": 8}, last, day) is None
    assert prices.append_session(prior, {**q, "low": 11}, last, day) is None
    assert prices.append_session(prior, q, date(2026, 12, 22), day) is None


def test_region_symbols_and_lot_cross_check():
    assert prices.yahoo_symbol("cn", "600000.SH") == "600000.SS"
    assert prices.yahoo_symbol("hk", "00700.HK") == "0700.HK"
    assert prices.yahoo_symbol("us", "BRK.B") == "BRK-B"
    listed = {"00700.HK": {"name": "模拟", "lot": 100, "board": "HKEX"}}
    rows = universe.join_listings(
        MARKETS["hk"], listed, {}, {"00700.HK": {"tradeLot": 500}}, {}, NOW.date()
    )
    assert not rows["00700.HK"]["lotConfirmed"]


def test_financial_date_checks_and_freshest_report(monkeypatch):
    rows = [
        ("S" + str(i), dict(period="2026-09-30", published="2026-11-01", kind="累计"))
        for i in range(12)
    ]
    rows += [
        ("S1", dict(period="2026-06-30", published="2026-08-15", kind="累计")),
        ("X", dict(period="2026-09-30", published="2026-12-27", kind="累计")),
        ("Y", dict(period="2026-09-30", published="", kind="累计")),
        ("Z", dict(period="2026-09-30", published="2026-10-31", updated="2026-12-30", kind="累计")),
        ("X1", dict(period="2026-09-30", published="2026-06-30", kind="累计")),
    ]
    monkeypatch.setattr(fundamentals, "_reports", lambda *_: iter(rows))
    r = fundamentals.read_reports(Client(), "cn", NOW)
    assert len(r) == 12 and r["S1"]["period"] == "2026-09-30"
    assert fundamentals.read_reports(Client(), "hk", NOW)["Y"]["published"] == ""


def test_evidence_does_not_execute_html_or_accept_future_events():
    url = "https://www.cninfo.com.cn/release/1"
    event = events.evidence("<b>模拟公司</b> 立案调查", url, NOW, "测试", "filing", NOW, code="S")
    assert event["title"] == "模拟公司 立案调查" and event["level"] == "hold"
    news = events.evidence("立案调查", url, NOW, "测试", "news", NOW, code="S")
    assert news["level"] == "review"
    assert events.dedup([event, event, None]) == [event]
    for link in (
        "javascript:x",
        "data:text/html,hello",
        "https://a@b/",
        "file:///d:/bad",
        "//example.org",
    ):
        assert events.evidence("模拟公告", link, NOW, "测试", "news", NOW) is None
    assert (
        events.evidence("次日公告", url, NOW + timedelta(seconds=1), "测试", "filing", NOW) is None
    )


def test_mentions_requires_code_or_issuer_and_excludes_promotions():
    row = {"name": "苹果", "symbol": "AAPL", "english": "Apple Inc."}
    assert mentions("Apple releases financial statements", "us", row)
    assert not mentions("META_TITLE_QUOTE AAPL", "us", row)
    assert not mentions("Trading XAAPL", "us", row)
    assert not mentions("A simple explanation", "us", dict(row, symbol="A", english="Alpha"))
    assert mentions("關注騰訊 (00700.HK) 公告", "hk", {"name": "腾讯控股", "symbol": "00700.HK"})


def test_macro_excludes_future_values_releases_units_and_flags_stale():
    series = [
        {"day": "2026-11-07", "rate": 2.1},
        {"day": "2026-11-09", "rate": 2.2},
        {"day": "2026-12-28", "rate": 3.7},
    ]
    bars = macro._readings(
        series, "day", [("rate", "价格", "%")], "Test", "https://example.org", NOW
    )
    assert bars[0]["change"] == 0.1 and bars[0]["value"] == 2.2 and bars[0]["stale"]


def test_stale_cache_never_hidden_or_substituted_when_expired(store):
    def fail():
        raise FeedError("source unavailable")

    when = (NOW - timedelta(hours=25)).isoformat()
    store.put("macro", "cn", {"data": [1], "fetched": when}, "policy")
    assert not recent(when, NOW, hours=3)
    for duration, expected, state in ((30, [1], "fallback"), (5, None, "expired")):
        r, meta = cached(store, Client(), "macro", "cn", "policy", "", fail, NOW, max_age=duration)
        assert r == expected and meta["state"] == state
    c = Client()
    c.stop.set()
    with pytest.raises(Cancelled):
        cached(store, c, "macro", "cn", "policy", "", fail, NOW)


def test_derived_bls_values_use_calendar_periods_not_row_offsets():
    class Source:
        def json(self, url, **kwargs):
            points = [
                {"year": str(y), "period": f"M{m:02d}", "value": v}
                for y, m, v in [
                    (2026, 3, 1200),
                    (2026, 1, 1120),
                    (2025, 13, 9999),
                    (2025, 12, 1150),
                    (2025, 1, 1000),
                ]
            ]
            return {
                "status": "REQUEST_SUCCEEDED",
                "Results": {"series": [{"seriesID": url.split("/")[-1], "data": points}]},
            }

    payroll = macro.bls(Source(), NOW, "CES0000000001")[0]
    assert payroll["unit"] == "万人"
    assert payroll["history"] == [["2026-01-01", -3]]
    assert macro.bls(Source(), NOW, "CES0500000003")[0]["value"] == 12
    assert macro.bls(Source(), NOW, "LNS11300000")[0]["value"] == 1200


def test_monetary_bulletin_handles_annual_summaries_and_mixed_release_dates():
    class Source:
        def json(self, url, **kwargs):
            return {
                "result": {
                    "records": [
                        {"end_of_month": "2026-11", "m2_total": None, "aggr_balance": 54114},
                        {
                            "end_of_month": "2026-10",
                            "m2_total": 1050,
                            "m2_hkd": 400,
                            "aggr_balance": 52000,
                        },
                        {"end_of_month": "2026-00", "m2_total": 632},
                        {"end_of_month": "2025-10", "m2_total": 1000, "m2_hkd": 0},
                        {"end_of_month": None},
                    ]
                }
            }

    metrics = {r["key"]: r for r in macro.hk_monthly(Source(), NOW)}
    assert metrics["m2_total_yoy"]["history"] == [["2026-10-31", 5]]
    assert "m2_hkd_yoy" not in metrics
    assert metrics["hk_balance"]["value"] == 541.14
    assert metrics["hk_balance"]["day"] == "2026-11-30"


def test_domestic_metrics_distinguish_industrial_series_from_ppi():
    class Source:
        def json(self, url, params, **kwargs):
            assert params["reportName"] == "RPT_ECONOMY_INDUS_GROW"
            return {"result": {"data": [{"REPORT_DATE": "2026-10-01", "BASE_SAME": 5.1}]}}

    series = macro.domestic(
        Source(), NOW, entry=next(v for v in macro.MAINLAND if v[2] == "INDUS_GROW")
    )
    assert series[0]["key"] == "INDUS_GROW_BASE_SAME"
    assert series[0]["history"] == [["2026-10-01", 5.1]]


def test_temporary_counters_and_other_securities_stay_out_of_equity_panels():
    for q in ("xx 封闭基金", "Bank Dep Shs Non Cum PFD Ser A", "XX 8% Prf Bonds"):
        assert universe.non_equity("us", dict(name=q))
    assert universe.non_equity("us", dict(name="XX", english="XX ADS (ADW)"))
    assert universe.non_equity("us", dict(name="xx", english="Credit Income Trust"))
    assert not universe.non_equity(
        "us", dict(name="丰业银行", english="Bank Pfd 3 Ordinary Shares", securityType="美股")
    )
    assert not universe.non_equity("us", dict(name="Preferred Bank"))
    bars = np.array([[20221201, 1], [20240101, 2], [20240102, 3]])
    rows = {
        "a": dict(name="新股", listed="2024-01-01"),
        "b": dict(name="新股(旧)"),
        "c": dict(name="新股股权"),
    }
    inputs = universe.research_histories("hk", rows, dict.fromkeys(rows, bars))
    assert list(inputs) == ["a"]
    assert inputs["a"][:, 1].tolist() == [2, 3]
    assert len(bars) == 3
