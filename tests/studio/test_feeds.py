from datetime import date, timedelta

from fixtures_market import NOW
from rl_quant_trading.studio import context, events, prices
from rl_quant_trading.studio.markets import MARKETS
from rl_quant_trading.studio.net import Client, FeedError


def test_issuer_sources_expose_partial_cache_and_total_failure(store, monkeypatch):
    def fail(*args, **kwargs):
        raise FeedError("offline")

    ago = (NOW - timedelta(hours=8)).isoformat()
    cached = {"data": [], "fetched": ago}
    store.put("filings", "us", cached, "ABC")
    store.put("stock_news", "us", cached, "ABC")
    monkeypatch.setattr(events, "announcements", fail)

    def stock_news(*args):
        return fail()

    def search_news(*args):
        return fail()

    monkeypatch.setattr(events, "stock_news", stock_news)
    monkeypatch.setattr(events, "search_news", search_news)
    rows = {x: {"name": x, "symbol": x} for x in ("ABC", "XYZ")}
    items, sources = context.company_context(
        store, Client(), MARKETS["us"], rows, list(rows), NOW, {}, refresh=True
    )
    got = {v["name"]: v for v in sources}
    assert got["东方财富 · 公司公告"]["state"] == "partial"
    assert got["Yahoo 财经"]["count"] == 1 and got["Yahoo 财经"]["requested"] == 2
    assert got["Yahoo 财经"]["fallback"] == 1 and got["Yahoo 财经"]["fetched"] == ago
    assert got["Google 资讯"]["state"] == "failed"
    assert items["ABC"]["filingsFallback"] and items["ABC"]["newsIncomplete"]
    assert not items["XYZ"]["filingsChecked"] and not items["XYZ"]["newsChecked"]


def test_risk_category_survives_mirror_dedup():
    a = events.evidence(
        "关于公司收到通知的公告",
        "https://example.com/report",
        NOW,
        "巨潮资讯",
        "filing",
        NOW,
        code="600000.SH",
    )
    b = dict(a, source="东方财富 · 公告", category="立案调查")
    for items in ([a, b], [b, a]):
        merged = context._merge_filings(items, "测试企业")
        assert len(merged) == 1 and merged[0]["level"] == "hold"


def test_american_exchange_history():
    class Stub:
        def json(self, url, params, **kwargs):
            assert params["param"].startswith("usABC.AM,")
            return {"data": {"usABC.AM": {"qfqday": [["2026-12-24", 20, 21, 22, 19, 50]]}}}

    bars = prices._tencent(Stub(), MARKETS["us"], "ABC", {"id": "ABC.AM"}, date(2026, 12, 24))
    assert bars.shape == (1, 7) and bars[0, 4] == 21
