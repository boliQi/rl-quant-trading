"""Offline Hong Kong universe, disclosure and release checks. No live exchange in CI."""

from copy import deepcopy
from datetime import timedelta

import pytest

from fixtures_market import NOW
from rl_quant_trading.studio import actions, bulletins, hk_results, universe
from rl_quant_trading.studio.markets import MARKETS
from rl_quant_trading.studio.net import Client, FeedError, _research_session, restricted_hkex

SYMBOL = "00555.HK"
PERIOD = "2026-06-30"


def financial_row():
    return {
        "report": {
            "period": PERIOD,
            "fiscalEnd": "12-31",
            "start": "2026-01-01",
            "periodType": "2026年中报",
            "published": "",
        }
    }


def news():
    return {
        "art_code": "AN20260901111111",
        "display_time": "2026-08-21 16:39:00",
        "notice_date": "2026-08-21 00:00:00",
        "title_ch": "截至二零二六年六月三十日止六个月中期业绩公告",
        "columns": [{"column_name": "中期業績"}],
        "codes": [{"stock_code": "00555", "ann_type": "H"}],
    }


class Source(Client):
    def __init__(self, docs):
        super().__init__()
        self.docs = docs
        self.calls = 0

    def json(self, url, *, params, **kw):
        self.calls += 1
        assert url == hk_results.ANNOUNCE
        assert params["stock_list"] == "00555"
        assert params["ann_type"] == "H"
        assert params["begin_time"] == "2026-07-01"
        return {"data": {"page_index": 1, "total_hits": len(self.docs), "list": self.docs}}


def test_new_release_not_backdated_as_source_financials(store, monkeypatch):
    monkeypatch.setattr(hk_results, "stamp", lambda: NOW.isoformat())
    rows = {SYMBOL: financial_row()}
    original = rows[SYMBOL]["report"]
    client = Source([news()])
    src = hk_results.attach(store, client, rows, [SYMBOL, SYMBOL], NOW)
    assert src["count"] == src["requested"] == 1 and src["state"] == "ok"
    link = rows[SYMBOL]["report"]["resultsNotice"]
    assert link["day"] == "2026-08-21" and link["symbol"] == SYMBOL
    assert "00555/AN20260901111111.html" in link["url"]
    assert not rows[SYMBOL]["report"]["published"] and "resultsNotice" not in original
    again = {SYMBOL: financial_row()}
    assert hk_results.attach(store, client, again, [SYMBOL], NOW, offline=True)["state"] == "cached"
    assert again == rows and client.calls == 1
    earlier = {SYMBOL: financial_row()}
    status = hk_results.attach(
        store, client, earlier, [SYMBOL], NOW - timedelta(minutes=5), offline=True
    )
    assert status["count"] == 0 and "resultsNotice" not in earlier[SYMBOL]["report"]
    unsupported = financial_row()
    unsupported["report"]["fiscalEnd"] = "03-31"
    assert not hk_results.standard_report(unsupported["report"])


def test_release_requires_matching_date_kind_issuer_and_unique_document(store):
    assert hk_results.matches("2026-09-30", "2026年第三季度报告", "季度業績 內幕消息")
    assert hk_results.matches("2026-09-30", "截至2026年9月30日的未经审核业绩", "季度業績")
    assert hk_results.matches("2026-12-31", "二零二六年年度业绩", "末期業績")
    assert hk_results.matches(PERIOD, "二零二六年中期业绩", "股息或分派 中期業績")
    for delta in (
        {"title_ch": "2026年中期业绩预告"},
        {"title_ch": "2026年中期业绩董事会安排"},
        {"title_ch": "2026年中期业绩更正公告"},
        {"title_ch": "2026年中期业绩（截至2026年3月31日止）"},
        {"title_ch": "二零二五年中期业绩"},
        {"columns": [{"column_name": "中期/半年度報告"}]},
        {"columns": [{"column_name": "中期業績 附屬公司的業績"}]},
        {"notice_date": "2026-08-22"},
        {"codes": [{"stock_code": "00555", "ann_type": "A"}]},
        {"codes": [{"stock_code": "00554", "ann_type": "H"}]},
        {"art_code": "invalid"},
    ):
        assert not hk_results.parse({**news(), **delta}, {"00555": SYMBOL}, PERIOD, NOW)
    old = NOW.replace(month=7, day=31)
    assert not hk_results.parse(news(), {"00555": SYMBOL}, PERIOD, old)
    multi = Source([news(), dict(news(), art_code="AN20260901111112")])
    rows = {SYMBOL: financial_row()}
    before = deepcopy(rows)
    assert hk_results.attach(store, multi, rows, [SYMBOL], NOW)["count"] == 0
    assert rows == before
    # Repeated pages or unexamined records cannot establish a unique match.
    with pytest.raises(FeedError, match="不完整"):
        hk_results.fetch(Source([news(), news()]), PERIOD, [SYMBOL], NOW, iter([1]))


def test_provider_redirects_checked_before_every_network_request(monkeypatch):
    import requests

    monkeypatch.delenv("ZHIHENG_HKEX_AUTHORIZED", raising=False)
    first = "https://example.org/feed"
    reached = []

    def respond(self, request, **kwargs):
        reached.append(request.url)
        response = requests.Response()
        response.url = request.url
        response.request = request
        response._content = b""
        response.status_code = 302 if request.url == first else 200
        if response.status_code == 302:
            response.headers["Location"] = destination
        return response

    monkeypatch.setattr(requests.adapters.HTTPAdapter, "send", respond)
    with _research_session() as session:
        session.trust_env = False
        for destination in (universe.HKEX, "//www1.hkexnews.hk/path", "http://example.org/"):
            reached.clear()
            with pytest.raises(FeedError):
                session.get(first)
            assert reached == [first]
        destination = "/new"
        reached.clear()
        assert session.get(first).status_code == 200
        assert reached == [first, "https://example.org/new"]


def test_profile_universe_and_independent_quote_lots(monkeypatch):
    monkeypatch.delenv("ZHIHENG_HKEX_AUTHORIZED", raising=False)
    assert restricted_hkex(universe.HKEX)
    assert restricted_hkex("https://www1.hkexnews.hk/search/titlesearch.xhtml")
    assert restricted_hkex("https://www3.hkexnews.hk/reports/")
    assert not restricted_hkex("https://example.org/")
    info = {
        "name": "示例",
        "tradeLot": 500,
        "listed": "2010-02-01",
        "market": "香港主板",
        "currency": "港元",
    }
    sources = {
        SYMBOL: info,
        "00556.HK": dict(info, listed="2027-01-01"),
        "00557.HK": dict(info, currency="美元"),
        "00558.HK": dict(info, name="示例基金"),
        "80555.HK": info,
    }
    day = MARKETS["hk"].completed(NOW)
    stocks, _ = universe.hk_profiles(sources, day)
    assert set(stocks) == {SYMBOL}
    fields = [""] * 78
    for k, v in {
        1: "示例",
        2: "00555",
        3: "21",
        30: "20261224120000",
        60: "500",
        63: "GP",
        75: "HKD",
    }.items():
        fields[k] = v
    raw = ('v_hk00555="' + "~".join(fields) + '";').encode("gb18030")
    quotes = universe.parse_quotes(raw, {"hk00555": SYMBOL}, "hk", day)

    def merged(**patch):
        q = {SYMBOL: {**quotes[SYMBOL], **patch}}
        return universe.join_listings(MARKETS["hk"], stocks, q, sources, {}, day)

    assert merged()[SYMBOL]["lotConfirmed"]
    assert not merged(tradeLot=100)[SYMBOL]["lotConfirmed"]
    assert not merged(tradeLot=None)[SYMBOL]["lotConfirmed"]
    assert not merged(currency="USD") and not merged(securityClass="GP-FUND-REITS")
    assert not universe.join_listings(MARKETS["hk"], stocks, {}, sources, {}, day)
    monkeypatch.setenv("ZHIHENG_HKEX_AUTHORIZED", "1")
    assert not restricted_hkex(universe.HKEX)


def test_hk_market_index_requires_hong_kong_issuer():
    item = dict(news(), display_time="2026-12-24 16:39:00")
    records = list(bulletins.parse(item, "hk", {"00555": SYMBOL}, NOW))
    assert len(records) == 1 and records[0]["symbol"] == SYMBOL
    assert not list(bulletins.parse(item, "cn", {"00555": "00555.SH"}, NOW))


def test_announced_hk_distributions_use_the_ex_date_not_the_payment(monkeypatch):
    actual = {
        "SECUCODE": SYMBOL,
        "SECURITY_CODE": "00555",
        "NOTICE_DATE": "2026-12-20 00:00:00",
        "EX_DIVIDEND_DATE": "2026/12/28",
        "DIVIDEND_DATE": "2027/01/14",
        "PLAN_EXPLAIN": "每股派港币0.1元",
    }
    monkeypatch.setattr(
        actions,
        "rows",
        lambda *args, **kwargs: [
            actual,
            dict(actual, PLAN_EXPLAIN="每股另派特别股息"),
            dict(actual, EX_DIVIDEND_DATE="2026/12/27"),
            dict(actual, EX_DIVIDEND_DATE="2026/12/29", UPDATE_DATE="2027-01-01"),
            dict(actual, EX_DIVIDEND_DATE="2026/12/30", NOTICE_DATE="2026-12-27"),
            dict(actual, EX_DIVIDEND_DATE="2027/01/05", DIVIDEND_DATE="2026/12/30"),
            dict(actual, EX_DIVIDEND_DATE="2027/01/06", PLAN_EXPLAIN="取消原方案"),
            dict(actual, EX_DIVIDEND_DATE="2027/01/07", SECURITY_CODE="00444"),
            dict(actual, EX_DIVIDEND_DATE=None),
        ],
    )
    records = actions.hk_distributions(None, NOW)
    assert len(records) == 1
    assert records[0]["symbol"] == SYMBOL
    assert records[0]["day"] == "2026-12-28" and records[0]["kind"] == "exDate"
    assert records[0]["url"].endswith("00555")


def test_full_set_of_valid_cached_results_needs_no_additional_requests(store, monkeypatch):
    monkeypatch.setattr(hk_results, "stamp", lambda: NOW.isoformat())
    client = Source([news()])
    hk_results.attach(store, client, {SYMBOL: financial_row()}, [SYMBOL], NOW)
    rows = {SYMBOL: financial_row(), "00444.HK": financial_row()}
    # The expanded cache must not introduce another network call for a non-priority issuer.
    status = hk_results.attach(store, client, rows, [], NOW, include_cached=True)
    assert status["count"] == status["requested"] == 1 and client.calls == 1
    assert "resultsNotice" in rows[SYMBOL]["report"]
    assert "resultsNotice" not in rows["00444.HK"]["report"]
    rows[SYMBOL]["report"]["period"] = "2026-09-30"
    assert hk_results.attach(store, client, rows, [], NOW, include_cached=True) is None


def test_archived_hk_notice_day_never_supplies_a_false_publication_time():
    doc = {
        **news(),
        "display_time": "",
        "notice_date": "2024-08-21 00:00:00",
        "title_ch": "截至2024年6月30日止六个月中期业绩公告",
    }
    args = (doc, {"00555": SYMBOL}, "2024-06-30", NOW)
    assert hk_results.parse(*args) is None
    item = hk_results.parse(*args, archival=True)
    assert item["precision"] == "date" and item["published"] == item["day"] == "2024-08-21"
    assert not hk_results.parse(
        {**news(), "display_time": ""}, {"00555": SYMBOL}, PERIOD, NOW, archival=True
    )
    assert not hk_results.parse(
        {**doc, "notice_date": "2024-11-30"}, {"00555": SYMBOL}, "2024-06-30", NOW, archival=True
    )
