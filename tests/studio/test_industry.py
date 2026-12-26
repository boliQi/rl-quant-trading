from datetime import date, timedelta
import pandas as pd
import pytest

from fixtures_market import NOW
from rl_quant_trading.studio import industry
from rl_quant_trading.studio.net import FeedError


def test_domestic_period_and_actual_release_are_distinct():
    html = """
    <title>2026年12月中旬流通领域重要生产资料市场价格变动情况 - 国家统计局</title>
    <meta name="PubDate" content="2026/12/24 09:30">
    <table><tr><td>产品名称</td><td>本期价格</td></tr>
    <tr><td>二、有色金属</td></tr>
    <tr><td>电解铜（1#）</td><td>吨</td><td>1000</td><td>50</td><td>5.3</td></tr>
    <tr><td>锌锭</td><td>吨</td><td>—</td><td></td><td></td></tr></table>
    """.encode()
    url = "https://www.stats.gov.cn/sj/zxfb/202612/t20261223_1966146.html"
    data = industry.parse_domestic(html, url, NOW)
    assert list(data) == ["cn:电解铜"]
    row = data["cn:电解铜"]
    assert row["day"] == "2026-12-20" and row["published"].startswith("2026-12-24")
    assert row["value"] == 1000 and row["change"] == pytest.approx(0.053)
    assert row["unit"] == "元/吨" and row["group"] == "有色金属"
    assert industry.mark_freshness([row], date(2027, 1, 31))[0]["stale"]
    with pytest.raises(FeedError):
        industry.parse_domestic(html, url, NOW - timedelta(days=3))


def test_world_and_fed_ignore_future_months_units_and_untrusted_links(monkeypatch):
    class Fixture:
        def get(self, url):
            if url == industry.BANK:
                return b'<a href="https://thedocs.worldbank.org/en/doc/abc/related/CMO-Historical-Data-Monthly.xlsx">data</a>'
            return b"test"

    frame = pd.DataFrame(
        [
            [None, "Crude oil, average", "Copper", "Gold"],
            [None, "($/bbl)", "($/mt)", "other"],
            ["2026M10", 1, 100, 100],
            ["2026M11", 1, 105, 100],
            ["2026M12", 1, 115, 100],
        ]
    )
    monkeypatch.setattr(industry, "_safe_book", lambda *_: frame)
    items = industry.world_prices(Fixture(), NOW)
    assert len(items) == 1 and items[0]["name"] == "铜"
    assert items[0]["value"] == 105 and items[0]["change"] == 0.05
    frame = pd.DataFrame(
        [["Date", "GSCPI"], ["31-Oct-2026", -0.4], ["30-Nov-2026", 0.1], ["31-Dec-2026", 1.5]]
    )
    metric = industry.supply_chain(Fixture(), NOW)[0]
    assert metric["delta"] == 0.5 and metric["change"] is None
    assert metric["period"] == "2026-11"
    frame.iloc[1, 0] = "30-Sep-2026"
    assert industry.supply_chain(Fixture(), NOW)[0]["delta"] is None
    for url in ["https://other.test/data", "//u@trusted.test/data", "http://trusted.test/data"]:
        assert not industry._trusted_link(industry.BANK, url, "trusted.test", "/data")


def test_price_and_rate_evidence_frozen_without_stale_or_irrelevant_fields():
    data = {
        "drivers": [
            {"key": "gscpi", "stale": True},
            {"key": "copper", "value": 100, "history": []},
            {"key": "cn:磷酸铁锂", "value": 200},
        ],
        "macro": [
            {
                "key": "LPR5Y",
                "day": "2026-11-20",
                "monthly": True,
                "value": 3.6,
                "unit": "%",
                "change": -0.1,
            }
        ],
    }
    note = industry.evidence("电池", data)
    assert [e["value"] for e in note["items"]] == [200, 100]
    assert all("history" not in e for e in note["items"])
    assert "采购" in note["question"]
    lending = industry.evidence("银行", data)["items"][0]
    assert lending["period"] == "2026-11" and lending["delta"] == -0.1 and lending["change"] is None
    data["drivers"][1]["value"] = 80
    assert note["items"][1]["value"] == 100
    assert industry.evidence("未分类", data) == {"question": "", "items": []}
    assert "审批" in industry.links("医疗保健设备")["question"]
