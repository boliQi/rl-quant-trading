"""Bounded, reversible news discovery tests. Only pre-seeded fixtures or simulated fetches."""

from datetime import timedelta

from fixtures_market import NOW
from rl_quant_trading.studio import context, events, store as storage
from rl_quant_trading.studio.markets import MARKETS
from rl_quant_trading.studio.net import Client, FeedError
from rl_quant_trading.studio.views import event_fields


def listing(n=9):
    rows = {
        f"{600001 + i}.SH": {
            "name": "模拟企业" + str(i),
            "symbol": f"{600001 + i}.SH",
            "sector": "行业" + str(i % 3),
        }
        for i in range(n)
    }
    return rows, {5: list(rows), 63: list(reversed(rows))}


def title(row, t=NOW):
    return events.evidence(
        f"{row['name']} 发布月度报告",
        "https://example.com/news/" + row["symbol"],
        t,
        "模拟新闻",
        "news",
        t,
        code=row["symbol"],
    )


def test_interleaved_queue_prioritises_both_horizons_and_varied_sectors():
    rows, order = listing(90)
    queue = context.news_batch(rows, order, set())
    assert len(queue) == context.NEWS_BATCH == len(set(queue))
    assert queue[:2] == [order[5][0], order[63][0]]
    assert len({rows[s]["sector"] for s in queue[:3]}) == 3
    rows[queue[1]]["issuerKey"] = rows[queue[0]]["issuerKey"] = "same-company"
    selected = context.news_batch(rows, order, {queue[2]}, limit=3)
    assert queue[0] in selected and queue[1] not in selected and queue[2] not in selected
    assert not context.news_batch(rows, order, set(rows))


def test_widening_only_queries_new_tickers_and_does_not_upgrade_disclosures(store, monkeypatch):
    rows, order = listing(78)
    monkeypatch.setattr(context, "stamp", lambda: NOW.isoformat())
    monkeypatch.setattr(storage, "stamp", lambda: NOW.isoformat())
    queried = []

    def market_news(client, market, row, now):
        queried.append(row["symbol"])
        return [title(row)]

    def search_news(*args):
        raise AssertionError("Expanded news must not submit batch requests to a search engine")

    monkeypatch.setattr(events, "market_news", market_news)
    monkeypatch.setattr(events, "search_news", search_news)
    primary = list(rows)[:2]
    supplementary = list(rows)[2]
    exchange = {
        supplementary: [
            dict(
                title(rows[supplementary]),
                kind="filing",
                title="公告",
                url="https://example.com/notice",
            )
        ]
    }
    args = (store, Client(), MARKETS["cn"], rows, primary, NOW, exchange)
    first, _ = context.company_context(*args, order=order, broaden=True)
    assert len(queried) == len(set(queried)) == 72
    assert not set(primary).intersection(queried)
    assert all(first[code]["newsChecked"] and not first[code]["filingsChecked"] for code in queried)
    assert first[supplementary]["expandedNews"]
    assert {item["kind"] for item in first[supplementary]["items"]} == {"news", "filing"}
    second, _ = context.company_context(*args, order=order, broaden=True)
    assert len(queried) == len(set(queried)) == 76
    assert len(second) == 78
    offline, meta = context.company_context(*args, order=order, offline=True)
    assert len(queried) == 76 and len(offline) == 78
    assert any(v["name"] == "东方财富 · 资讯" and v["count"] == 76 for v in meta)
    assert not offline[supplementary]["filingsChecked"] and offline[supplementary]["newsChecked"]
    assert {r["kind"] for r in offline[supplementary]["items"]} == {"news", "filing"}


def test_cache_rejects_future_articles_wrong_codes_and_expired_lookups(store, monkeypatch):
    monkeypatch.setattr(storage, "stamp", lambda: NOW.isoformat())
    rows, order = listing()
    a, b, c, d, e = list(rows)[:5]

    def cache(symbol, hours, items):
        store.put(
            "market_news",
            "cn",
            {"data": items, "fetched": (NOW - timedelta(hours=hours)).isoformat()},
            symbol,
        )

    cache(
        a,
        8,
        [
            title(rows[b]),
            title(rows[a], NOW + timedelta(hours=1)),
            title(rows[a], NOW - timedelta(days=38)),
        ],
    )
    cache(b, 48, [title(rows[b])])
    cache(c, 1, [])
    cache(d, -2, [title(rows[d])])
    cache(e, 2, [title(rows[e])])
    got, _ = context.company_context(
        store, Client(), MARKETS["cn"], rows, [], NOW, {}, order=order, offline=True
    )
    assert set(got) == {a, c, e}
    assert got[a]["newsChecked"] and got[a]["items"] == []
    assert got[c]["newsChecked"] and got[c]["items"] == []
    snapshot = {"market": "cn", "created": NOW.isoformat(), "evidence": got}
    assert event_fields(snapshot, c) == {"newsChecked": True}
    info = event_fields(snapshot, e)
    assert info["newsCount"] == 1 and info["latestNews"] == NOW.date().isoformat()
    assert not event_fields(snapshot, b)


def test_unavailable_extra_news_remains_distinct_from_empty_result(store, monkeypatch):
    rows, order = listing(2)

    def market_news(client, market, row, now):
        if row["symbol"] == order[5][0]:
            raise FeedError("unavailable provider")
        return []

    monkeypatch.setattr(events, "market_news", market_news)
    data, sources = context.company_context(
        store, Client(), MARKETS["cn"], rows, [], NOW, {}, order=order, broaden=True
    )
    missing, empty = [data[s] for s in rows]
    assert missing["newsIncomplete"] and not missing["newsChecked"]
    assert empty["newsChecked"] and not empty["newsIncomplete"]
    assert sources[0]["state"] == "partial" and sources[0]["requested"] == 2


def test_company_news_rejects_currency_pairs_foreign_ticker_collisions_and_quote_pages():
    row = {"symbol": "LTC", "english": "LTC Properties, Inc.", "name": "LTC房产"}
    for title in (
        "Litecoin price (LTC - EUR) price chart - example",
        "Litecoin (LTC) rallied with cryptocurrency markets",
        "LTC/USD falls after inflation data",
        "BTC-LTC price update",
        "A different telecom firm (UPCOM:LTC) approves payout",
        "LTC Properties, Inc. (LTC) Stock Forecasts - Yahoo Finance",
        "LTC270115C00023000 call interactive stock chart",
        "LTC Company Market Cap – NASDAQ:LTC - TradingView",
    ):
        assert not context.mentions(title, "us", row), title
    for title in (
        "LTC updates investment guidance",
        "Stocks to watch on Thursday: LTC, AAPL",
        "Market Chatter: LTC increases payout",
        "LTC Properties, Inc. expands a blockchain trial",
        "NYSE:LTC board reviews crypto exposure",
        "LTC Properties (TSX:LTC) announces financing",
    ):
        assert context.mentions(title, "us", row), title
    other = {"symbol": "ECO", "english": "Sample Shipping", "name": "Sample"}
    assert not context.mentions("A different energy firm (TSX-V:ECO) expands", "us", other)
    assert context.mentions("Sample Shipping (TSX-V:ECO) expands", "us", other)
    assert context.mentions("Shipbuilder (NASDAQ:ECO) announces earnings", "us", other)
    canadian = {"symbol": "TRP", "name": "能源", "english": "TC Energy Corporation"}
    assert context.mentions("TC Energy (TSX:TRP) files a company update", "us", canadian)


def test_company_names_preserve_the_original_title_and_disambiguate():
    def test_title(title, name, code="06198.HK"):
        return context.mentions(
            title, "hk" if code.endswith(".HK") else "cn", {"symbol": code, "name": name}
        )

    assert test_title("深天马A发布年度报告", "深天马Ａ", "000050.SZ")
    assert test_title("万科A拟回购", "万  科Ａ", "000002.SZ")
    assert test_title("金山雲第三季收入增加", "金山云", "03896.HK")
    assert test_title("中國銀行全年業績公布", "中国银行", "03988.HK")
    assert test_title("港口(06198)年度分红报告", "青岛港")
    assert test_title("港口 (6198.HK) 预告", "青岛港")
    assert not test_title("遼寧艦返回青島港", "青岛港")
    assert not test_title("港口(3)事项", "香港中华煤气", "00003.HK")
    assert not test_title("招商證券首予某企業買入評級", "招商证券", "06099.HK")


def test_rotation_preserves_ranked_quota_and_prevents_starvation():
    rows, order = listing(213)
    symbols = list(rows)
    ranked = symbols[:120]
    order = {5: ranked, 63: ranked[::-1]}
    dates = {k: "2026-12-05T23:59:00+00:00" for k in symbols}
    dates[ranked[90]] = "2026-11-30T08:00:00+00:00"
    for x in (ranked[85], symbols[-2]):
        del dates[x]
    chosen = context.expanded_queue(rows, order, set(rows), set(), attempts=dates)
    assert len(chosen) == len(set(chosen)) == 96
    assert len(set(chosen) & set(ranked)) == 72
    assert chosen[0:2] == [ranked[85], ranked[90]]
    assert chosen[72] == symbols[-2]
    # Even when all lookups have become stale, earlier misses/cold symbols take precedence.
    seen = set(chosen)
    for day in (9, 12, 15, 18):
        for x in chosen:
            dates[x] = f"2026-12-{day:02d}T02:10:00+00:00"
        chosen = context.expanded_queue(rows, order, set(rows), set(), attempts=dates)
        seen.update(chosen)
    assert seen == set(rows)
    outside = context.expanded_queue(rows, order, set(symbols[:-1]), set(ranked), attempts=dates)
    assert len(outside) == 92 and not set(outside) & set(ranked)
    assert symbols[-1] not in outside


def test_failed_lookups_are_rotated_but_never_marked_as_checked(store, monkeypatch):
    rows, order = listing(100)
    attempts = []

    def market_news(client, market, row, now):
        attempts.append(row["symbol"])
        raise FeedError("unavailable")

    monkeypatch.setattr(events, "market_news", market_news)
    args = (store, Client(), MARKETS["cn"], rows, [], NOW, {})
    first, _ = context.company_context(*args, order=order, broaden=True)
    assert len(first) == 72
    assert set(store.news_attempts("cn")) == set(first)
    assert all(v["newsIncomplete"] and not v["newsChecked"] for v in first.values())
    assert not context._recent_articles(store, "cn", NOW, set(rows))
    context.company_context(*args, order=order, broaden=True)
    assert set(attempts) == set(rows)
    assert not store.news_attempts("hk")
