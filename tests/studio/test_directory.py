"""Identification of ambiguous Nasdaq Trader descriptions and cross-listed issuers."""

from fixtures_market import NOW
from rl_quant_trading.studio.fundamentals import profiles
from rl_quant_trading.studio import events
from rl_quant_trading.studio.markets import MARKETS
from rl_quant_trading.studio.net import FeedError
from rl_quant_trading.studio.ranking import issuer
from rl_quant_trading.studio.context import mentions
from rl_quant_trading.studio.universe import _us, join_listings


def test_reconcile_legal_name_with_provider_confirmation_and_exclude_non_equity():
    class Local:
        def get(self, url):
            if url.endswith("otherlisted.txt"):
                return b"""ACT Symbol|Security Name|Exchange|CQS Symbol|ETF|Round Lot Size|Test Issue|NASDAQ Symbol
AAA|Some legal name Ltd.|N|AAA|N|40|N|AAA
BBB|Another legal name Ltd.|N|BBB|N|10|N|BBB
CCC|Example ADSs|N|CCC|N|10|N|CCC
DDD|Example Preferred Stock|N|DDD|N|1|N|DDD
EEE|Example Ordinary Shares|N|EEE|Y|1|N|EEE
FFF|Example ETF|N|FFF|N|1|N|FFF
"""
            raise FeedError("no other data")

    info = {code: {"securityType": "美国存托凭证"} for code in ("AAA", "DDD", "EEE", "FFF")}
    listings, _ = _us(Local(), NOW.date(), info)
    assert set(listings) == {"AAA", "CCC"}
    listings, _ = _us(Local(), NOW.date())
    assert set(listings) == {"CCC"}


def test_issuer_codes_and_receipts(monkeypatch):
    def records(*args, where, **kwargs):
        assert "美国存托凭证" in where
        for code in ["XX_A", "XX_B"]:
            yield {
                "SECURITY_CODE": code,
                "SECUCODE": code + ".N",
                "SECURITY_NAME_ABBR": "X",
                "BELONG_INDUSTRY": "材料",
                "SECURITY_TYPE": "美股",
                "ORG_CODE": "10123456",
            }

    monkeypatch.setattr("rl_quant_trading.studio.fundamentals.rows", records)
    result = profiles(None, "us")
    rows = join_listings(
        MARKETS["us"],
        {v: {"name": "X", "board": "N"} for v in ("XX.A", "XX.B", "ABC")},
        {},
        result,
        {},
        NOW.date(),
    )
    assert rows["XX.B"]["sector"] == "材料"
    assert issuer(rows["XX.A"]) == issuer(rows["XX.B"]) == "em:10123456"
    assert not rows["ABC"]["issuerKey"]


def test_common_company_words_and_tickers_are_not_news_matches():
    us = {"symbol": "ALL", "english": "The Allstate Corporation"}
    assert mentions("Allstate releases results", "us", us)
    assert mentions("New disclosure (ALL)", "us", us)
    assert not mentions("The market thinks ALL assets may rise", "us", us)
    hk = {"symbol": "00388.HK", "name": "香港交易所", "english": "Hong Kong Exchanges and Clearing"}
    assert not mentions("Hong Kong real estate rises", "hk", hk)
    assert mentions("Hong Kong Exchanges announces results", "hk", hk)
    cn = {"symbol": "600002.SH", "name": "测试企业"}
    assert not mentions("成交量为 16000027 股", "cn", cn)
    assert mentions("报告摘要 600002.SH", "cn", cn)
    assert (
        events.classify({"title": "董事会回购", "kind": "filing", "symbol": "600002.SH"})["level"]
        == "info"
    )
