"""Media tags can aid discovery, never substitute for issuer-specific research."""

from datetime import timedelta
import json

from fixtures_market import NOW, seed
from rl_quant_trading.studio import engine, events, wires, context
from rl_quant_trading.studio.net import Client, FeedError


def east(**kwargs):
    item = {
        "title": "示例公司被立案调查",
        "showTime": "2026-12-26 15:40:00",
        "stockList": ["1.600000", "0.000001", "116.00700", "105.AAPL", "90.BK0123", "0.920001"],
        "code": "202612265432109876",
    }
    return {**item, **kwargs}


def sina(**kwargs):
    data = {
        "rich_text": "【测试企业公告】报道正文不入库",
        "create_time": "2026-12-26 15:10:00",
        "ext": json.dumps(
            {
                "stocks": [
                    {"market": "cn", "symbol": "sh600000"},
                    {"market": "hk", "symbol": "0700"},
                    {"market": "us", "symbol": "aapl"},
                    {"market": "fund", "symbol": "159018"},
                ]
            }
        ),
        "docurl": "https://finance.sina.cn/7x24/2026-12-26/detail-example.html",
    }
    return {**data, **kwargs}


def fake_fetch(url, **kwargs):
    if url == wires.SINA:
        return {
            "result": {
                "data": {
                    "feed": {
                        "list": [
                            sina(),
                            sina(ext="not valid"),
                            sina(docurl="https://not-sina.cn/"),
                            sina(
                                create_time="2026-12-27 15:10:00",
                                docurl="https://finance.sina.cn/future",
                            ),
                        ]
                    }
                }
            }
        }
    assert url == wires.EAST
    return {
        "data": {
            "fastNewsList": [
                east(),
                east(code="bad.html"),
                east(showTime="2026-12-01 00:00:00", code="202612015432109876"),
            ]
        }
    }


def test_match_only_market_symbols_and_reuse_shared_feed(store, monkeypatch):
    monkeypatch.setattr(context, "stamp", lambda: NOW.isoformat())
    reader = Client()
    monkeypatch.setattr(reader, "json", fake_fetch)
    cn = dict.fromkeys(["600000.SH", "000001.SZ", "920001.BJ", "159018.SZ", "600000.SZ"])
    leads, feeds = wires.collect(store, reader, cn, NOW)
    assert set(leads) == {"600000.SH", "000001.SZ", "920001.BJ"}
    assert [v["count"] for v in feeds] == [1, 1]
    assert {v["title"] for v in leads["600000.SH"]} == {"示例公司被立案调查", "测试企业公告"}
    assert all(events.classify(v)["level"] == "info" for v in leads["600000.SH"])
    assert all("symbols" not in v and v["symbol"] == "600000.SH" for v in leads["600000.SH"])
    company = {}
    assert wires.attach(company, leads) == {"wireCompanies": 3, "wireStories": 2, "wireLinks": 4}
    assert not any(v["newsChecked"] or v["filingsChecked"] for v in company.values())
    assert wires.attach(company, leads)["wireLinks"] == 0
    offline = Client()
    for code in ("00700.HK", "AAPL"):
        matching, meta = wires.collect(store, offline, {code: {}}, NOW, offline=True)
        assert len(matching[code]) == 2 and all(v["state"] == "cached" for v in meta)
    stale, _ = wires.collect(store, offline, cn, NOW + timedelta(days=8), offline=True)
    assert not stale


def test_bounded_pages_for_repeated_cursor_and_suppressed_duplicate_titles(monkeypatch):
    calls = []

    def page(c, p, n, cur):
        calls.append((n, cur))
        return [
            east(code=f"20261226{n:02}{i:08}", title=f"标题{n} {i}") for i in range(100)
        ], "same"

    monkeypatch.setattr(wires, "_page", page)
    values = wires._pull(Client(), "east", "source", NOW, [])
    assert len(values) == 200 and calls == [(1, ""), (2, "same")]
    prior = {**values[0], "kind": "news"}
    companies = {"AAPL": {"items": [prior], "newsChecked": True}}
    wires.attach(companies, {"AAPL": values})
    assert len(companies["AAPL"]["items"]) == 1 + wires.PER_SYMBOL
    assert companies["AAPL"]["items"][0]["kind"] == "news"
    assert companies["AAPL"]["newsChecked"]


def test_wire_outage_and_late_headline_never_change_sizing(store, monkeypatch):
    seed(store, "cn", count=18, sessions=440)
    monkeypatch.setattr(context, "stamp", lambda: NOW.isoformat())
    reader = Client()

    def calc():
        return engine.calculate(store, reader, "cn", mode="cached", now=NOW, publish=False)

    before = calc()
    monkeypatch.setattr(reader, "json", fake_fetch)
    wires.collect(store, reader, before["rows"], NOW)
    after = calc()
    assert after["coverage"]["wireCompanies"] == 1
    for field in ("diagnostics", "ratings", "candidates", "studies"):
        assert before[field] == after[field]

    def broken(*args, **kw):
        raise FeedError("test outage")

    monkeypatch.setattr(reader, "json", broken)
    links, status = wires.collect(
        store, reader, before["rows"], NOW + timedelta(hours=8), refresh=True
    )
    assert "600000.SH" in links and all(i["state"] == "fallback" for i in status)
