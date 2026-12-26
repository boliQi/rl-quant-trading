"""Plan reading list uses bounded, per-company sources, independent of scoring and positions."""

from copy import deepcopy
from datetime import timedelta

import pytest

from fixtures_market import NOW, seed
from rl_quant_trading.studio.engine import calculate
from rl_quant_trading.studio.events import evidence
from rl_quant_trading.studio.net import Client
from rl_quant_trading.studio.views import Workspace, plan_references


def fixture(symbol="600001.SH"):
    return {
        "market": "cn",
        "created": NOW.isoformat(),
        "rows": {symbol: {"symbol": symbol, "report": {"period": "2026-09-30", "roe": 0}}},
        "stats": {symbol: {"currentReport": True}},
        "evidence": {symbol: {"filingsChecked": True, "newsChecked": True, "items": []}},
    }


def story(kind, age, text, symbol="600001.SH"):
    item = evidence(
        text,
        "https://example.com/story",
        NOW - timedelta(days=age),
        "示例",
        kind,
        NOW + timedelta(days=1),
        code=symbol,
    )
    return {**item, "observed": NOW.isoformat()}


def test_reading_order_is_per_kind_and_limited_to_what_was_known():
    symbol = "600001.SH"
    data = fixture()
    items = data["evidence"][symbol]["items"]
    items.extend(
        [
            story("news", 7, "监管通报"),
            story("news", 1, "最新行业消息"),
            story("filing", 22, "重大诉讼"),
            story("filing", 1, "公司回购进展"),
            story("news", 0, "监管通报另一家公司", "600002.SH"),
            story("wire", 0, "监管通报供应商"),
            story("filing", -1, "未来公告"),
            {
                **story("news", 0, "延迟取得的调查"),
                "observed": (NOW + timedelta(hours=1)).isoformat(),
            },
        ]
    )
    before = deepcopy(data)
    refs = plan_references(data, symbol)
    assert refs["news"]["lead"]["title"] == "监管通报"
    assert refs["news"]["priority"] and refs["news"]["count"] == 2
    assert refs["filing"]["lead"]["title"] == "公司回购进展"
    assert not refs["filing"]["priority"] and refs["filing"]["count"] == 2
    assert refs["recent"] and refs["report"]["roe"] == 0
    assert refs["report"]["published"] is None
    assert data == before


def test_empty_query_is_distinct_from_missing_or_fallback():
    symbol = "600001.SH"
    data = fixture()
    data["evidence"][symbol].update(
        newsChecked=False, filingsFallback=True, items=[story("wire", 1, "关联报道")]
    )
    refs = plan_references(data, symbol)
    assert refs["news"]["status"] == "unchecked"
    assert refs["filing"]["status"] == "partial"
    assert refs["news"]["count"] == 0 and refs["news"]["lead"] is None
    data["evidence"][symbol].update(newsChecked=True)
    assert plan_references(data, symbol)["news"]["status"] == "checked"
    data["evidence"][symbol].update(newsIncomplete=True)
    assert plan_references(data, symbol)["news"]["status"] == "partial"


@pytest.mark.parametrize("m", ["cn", "hk", "us"])
def test_home_references_are_limited_to_visible_plans_without_personal_data(store, m):
    seed(store, m, count=24, sessions=600)
    data = calculate(store, Client(), m, mode="cached", publish=False, now=NOW)
    store.publish(data, [])
    view = Workspace(store).home(NOW)["markets"][m]
    visible = {p["symbol"] for group in view["plans"].values() for p in group["items"]}
    assert 0 < len(visible) <= 10
    assert set(view["references"]) == visible
    for row in view["references"].values():
        assert row["financialUrl"].startswith("https://quote.eastmoney.com/")
        assert set(row) == {"filing", "news", "financialUrl", "report", "recent"}
