"""Market and issuer context, cached independently from prices and model scores."""

from __future__ import annotations

from collections import defaultdict, deque
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta
from itertools import zip_longest
import logging
import os
import re

from . import agenda, events, industry, macro, publications
from .markets import Market, stamp
from .net import Cancelled, Client, FeedError, restricted_hkex
from .ranking import issuer
from .store import Store

logger = logging.getLogger(__name__)
NOISE = re.compile(
    r"META_TITLE|討論區|讨论区|股吧|股民交流群|免费荐股|免費薦股|股价行情|"
    r"即時報價|实时行情|股票行情|新浪股市汇|期权链|股市直播|^\[?廣告|"
    r"buy now|top \d+ stocks|unusual options activity|stock price, news|"
    r"millionaire|could soar|sponsored|free stock|price prediction",
    re.I,
)
COMMON_WORDS = frozenset(
    """
    the new national international first second third american general united global china hong kong bank
    group holdings holding services health financial capital technology energy industrial trust one
    standard central real electric modern high advanced western regional public city north south pacific
    gold goldman management digital us solar bio pro air tech private medical best union eastern
    york california japan asia asian san los angeles francisco united states
""".split()
)
GENERIC_TICKERS = frozenset(
    "ALL NOW FOR ARE CEO ONE NET ANY CAN YOU HAS BIG NEW TOP SEE LOW KEY ON IT GAS".split()
)


# Search results can be a quote widget, an option page or a different security
# using the same ticker. Keep issuer news about digital assets and foreign
# listings only when there is independent evidence for the US company.
QUOTE_PAGE = re.compile(
    r"\b(?:interactive stock chart|stock historical prices? & data|options? chain|"
    r"stock quote[s]?,? history|price chart\s*[-|]|stock forecasts?\s*[-|]\s*Yahoo|"
    r"market cap\s*[-–—]\s*[a-z0-9.]+:[a-z]|[a-z]{1,6}\d{6}[cp]\d{8}\b)",
    re.I,
)
DIGITAL_ASSET = re.compile(
    r"\b(?:cryptos?|cryptocurrenc(?:y|ies)|bitcoin|litecoin|dogecoin|ethereum|altcoins?|"
    r"tokens?|tokenized|blockchain|stablecoins?|forex)\b",
    re.I,
)
US_VENUES = frozenset(
    "NYSE NASDAQ NASDAQGS NASDAQCM NASDAQGM NYSEARCA NYSEAMERICAN AMEX BATS".split()
)


def _ticker_conflict(title: str, ticker: str, english: str) -> bool:
    """An exchange prefix or currency pair can disambiguate an otherwise valid bare ticker."""
    code = re.escape(ticker)
    venues = {
        v.upper()
        for v in re.findall(rf"(?<![\w-])([A-Z][A-Z0-9.-]{{1,9}}):\s*{code}(?![A-Za-z0-9])", title)
    }
    if venues & US_VENUES:
        return False
    currency = r"(?:USD[TC]?|EUR|GBP|AUD|CAD|JPY|CNY|HKD|CHF|BTC|ETH)"
    pair = re.search(rf"\b{code}\s*[-/]\s*{currency}\b|\b{currency}\s*[-/]\s*{code}\b", title, re.I)
    if not (venues or pair or DIGITAL_ASSET.search(title)):
        return False
    # A ticker alone can also be the first word of the issuer name.
    words = re.findall(r"[A-Za-z0-9]+", english or "")
    if words and words[0].lower() == "the":
        words = words[1:]
    if not words:
        return True
    if len(words) >= 2:
        name = r"[\W_]+".join(map(re.escape, words[:2]))
        if re.search(rf"(?<![a-z0-9]){name}(?![a-z0-9])", title, re.I):
            return False
    return words[0].casefold() == ticker.casefold() or not _mentions_name(title, english)


def _mentions_name(title, english):
    """Do not accept 'The', 'China' or 'Bank' alone as an issuer match."""
    words = re.findall(r"[A-Za-z0-9]+", english or "")
    if words and words[0].lower() == "the":
        words = words[1:]
    if not words:
        return False
    parts = [words[0]]
    if len(words[0]) < 3 or words[0].lower() in COMMON_WORDS:
        if len(words) < 2 or words[1].lower() in {
            "corp",
            "inc",
            "ltd",
            "co",
            "plc",
            "limited",
            "holdings",
        }:
            return False
        parts.append(words[1])
        if (words[1].lower() in COMMON_WORDS or len(words[1]) < 3) and len(words) > 2:
            parts.append(words[2])
    pattern = r"(?<![a-z0-9])" + r"[\W_]+".join(map(re.escape, parts)) + r"(?![a-z0-9])"
    return bool(re.search(pattern, title, re.I))


def recent(when: str, now: datetime, *, hours: float) -> bool:
    if not when:
        return False
    return timedelta(0) <= now - datetime.fromisoformat(when) < timedelta(hours=hours)


def mentions(title: str, market: str, row: dict) -> bool:
    """Avoid matching a short ticker embedded in a word or a similarly named company."""
    if NOISE.search(title):
        return False
    symbol = row["symbol"].split(".")[0]
    if market == "cn":
        name = re.sub(r"^(?:\*?ST|[NC])", "", row["name"])
        return (len(name) > 1 and name in title) or bool(
            re.search(r"(?<!\d)" + re.escape(symbol) + r"(?!\d)", title)
        )
    english = row.get("english") or ""
    if market == "us":
        if QUOTE_PAGE.search(title) or _ticker_conflict(title, row["symbol"], english):
            return False
        if _mentions_name(title, english):
            return True
        code = re.escape(row["symbol"])
        if len(symbol) < 3 or symbol in GENERIC_TICKERS:
            return bool(
                re.search(r"(?:(?i:NYSE|NASDAQ):|\$|\()\s*" + code + r"(?![A-Za-z0-9])", title)
            )
        return bool(re.search(r"(?<![a-zA-Z0-9])" + code + r"(?![a-zA-Z0-9])", title))
    # Chinese headlines may use simplified or traditional characters, or a reduced code.
    compact = re.sub(r"-(?:SW|W|S|B|T|R|P)$", "", row["name"])
    if (len(compact) >= 2 and compact in title) or re.search(
        r"(?<!\d)0*" + str(int(symbol)) + r"(?:\.HK|[)\]）])", title, re.I
    ):
        return True
    return _mentions_name(title, english)


def cached(
    db: Store,
    client: Client,
    kind: str,
    market: str,
    name: str,
    url: str,
    method,
    now: datetime,
    *,
    ttl=6,
    offline=False,
    empty_ok=False,
    max_age=240,
):
    """A failed download never replaces previous data. Surface both age and status."""
    record = db.get(kind, market, name, default={})
    when = record.get("fetched", "")
    value = record.get("data")
    state = "cached"
    if not (offline or recent(when, now, hours=ttl)):
        client.check()
        try:
            new = method()
            if not new and not empty_ok:
                raise FeedError("未返回可用数据")
            client.check()
            value, when, state = new, stamp(), "ok"
            db.put(kind, market, {"data": value, "fetched": when}, name)
        except Cancelled:
            raise
        except Exception as exc:  # One format or provider cannot invalidate other feeds.
            state = "fallback" if value is not None else "failed"
            logger.info("%s: %s (%s)", kind, name, type(exc).__name__)
    if not when or datetime.fromisoformat(when) < now - timedelta(hours=max_age):
        value, state = None, "expired" if when else "failed"
    return value, {
        "name": name,
        "url": url,
        "state": state,
        "count": len(value or []),
        "fetched": when,
        "kind": kind,
    }


def environment(
    db: Store, client: Client, market: Market, now: datetime, *, offline=False, refresh=False
):
    """Context as observed now. No retroactive moves of headlines to a past signal date."""
    m = market.code
    tasks = [("policy", *t) for t in events.market_feeds(m)] + [
        ("macro", *t) for t in macro.indicators(m)
    ]
    tasks += [("policy", feed.name, feed.url, feed) for feed in publications.sources(m)]
    tasks += [("calendar", *t) for t in agenda.sources(m)]
    tasks += [("industry", *t) for t in industry.sources(m)]
    if m == "hk":
        tasks.append(
            ("exchange", "港交所 · 披露易", "https://www.hkexnews.hk/index_c.htm", events.hkex)
        )

    tasks = [task for task in tasks if not restricted_hkex(task[2])]

    def one(task):
        kind, label, url, method = task
        if isinstance(method, publications.Agency):
            return cached(
                db,
                client,
                kind,
                "global",
                label,
                url,
                lambda: publications.publications(client, method, now),
                now,
                offline=offline,
                ttl=0.25 if refresh else 4,
                max_age=72,
            )
        if kind == "industry":
            # Shared observations should only be downloaded once per refresh.
            return cached(
                db,
                client,
                kind,
                "global",
                label,
                url,
                lambda: method(client, now),
                now,
                ttl=12,
                offline=offline,
                max_age=24 * 10,
            )
        ttl = 3 if kind not in ("macro", "calendar") else 8
        return cached(
            db,
            client,
            kind,
            m,
            label,
            url,
            lambda: method(client, now),
            now,
            offline=offline,
            ttl=0.25 if refresh else ttl,
            max_age=72 if kind in ("calendar", "exchange") else 240,
            empty_ok=kind == "calendar",
        )

    releases, metrics, coverage, filings = [], [], [], {}
    dates = []
    drivers = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        for value, meta in pool.map(one, tasks):
            coverage.append(meta)
            if meta["kind"] == "industry":
                drivers.extend(value or [])
            elif meta["kind"] == "calendar":
                dates.extend(value or [])
            elif meta["kind"] == "exchange":
                filings = value or {}
            elif meta["kind"] == "macro":
                metrics.extend(value or [])
            else:
                releases.extend(value or [])
    today = now.astimezone(market.tz).date()
    if m in ("hk", "us"):
        local_dates = list(agenda.labor_schedule(now))
        if local_dates:
            dates.extend(local_dates)
            coverage.append(
                {
                    "kind": "calendar",
                    "name": "美国劳工统计局 · 预定日程（离线）",
                    "url": "https://www.bls.gov/schedule/2027/home.htm",
                    "state": "cached",
                    "count": len(local_dates),
                    "fetched": "2026-12-26T19:30:00+08:00",
                }
            )
    for metric in metrics:
        dt = datetime.fromisoformat(metric["day"]).date()
        metric["stale"] = dt > today or (today - dt).days > (65 if metric["monthly"] else 10)
    dates = sorted([d for d in dates if d["day"] >= str(today)], key=lambda e: e["day"])
    return {
        "policy": events.dedup(releases, limit=None),
        "macro": metrics,
        "sources": coverage,
        "agenda": dates,
        "drivers": industry.mark_freshness(drivers, today),
    }, filings


USABLE_STATES = {"ok", "cached", "fallback"}


def issuer_status(label, observations, url):
    """Only companies actually queried enter this provider's denominator."""
    usable = [r for r in observations.values() if r["state"] in USABLE_STATES]
    fallback = sum(r["state"] == "fallback" for r in usable)
    fresh = sum(r["state"] == "ok" for r in usable)
    failed = len(observations) - len(usable)
    state = "ok" if fresh else "cached"
    if not usable:
        state = (
            "expired" if all(x["state"] == "expired" for x in observations.values()) else "failed"
        )
    elif failed:
        state = "partial"
    elif fallback:
        state = "fallback"
    return {
        "name": label,
        "kind": "issuer",
        "count": len(usable),
        "state": state,
        "url": url,
        "requested": len(observations),
        "fallback": fallback,
        "failed": failed,
        "fresh": fresh,
        "fetched": min((r["fetched"] for r in usable if r.get("fetched")), default=""),
    }


def _merge_filings(source, company):
    """Prefer stronger warnings first, then the official version at equal severity."""
    merged = {}
    severity = {"info": 0, "review": 1, "hold": 2}
    for value in source:
        entry = events.classify(value)
        normalized = re.sub(r"[\W_]", "", entry["title"].replace(company, "")).casefold()
        key = (entry["day"], normalized) if len(normalized) > 6 else (entry["day"], entry["url"])
        rank = (severity[entry["level"]], entry["source"] != "东方财富 · 公告")
        if key not in merged or rank > merged[key][0]:
            merged[key] = rank, entry
    return events.dedup(
        [v for _, v in sorted(merged.values(), key=lambda t: t[0], reverse=True)], limit=18
    )


def _disclosures(db, client, market, rows, codes, now, offline, recheck):
    """Batch public filing index plus direct issuers from exchanges when available."""
    m = market.code
    result = defaultdict(list)
    mirror, direct = {}, {}
    pending = []
    for code in codes:
        entry = db.get("filings", m, code, default={})
        when = entry.get("fetched")
        needs_fetch = not offline and not recent(when, now, hours=0.25 if code in recheck else 4)
        if needs_fetch:
            pending.append(code)
        state = "expired" if when else "failed"
        if recent(when, now, hours=48):
            result[code].extend(entry["data"])
            state = "fallback" if needs_fetch else "cached"
        mirror[code] = {"state": state, "fetched": when or ""}
    for start in range(0, len(pending), 8):
        group = pending[start : start + 8]
        client.check()
        try:
            batch = events.announcements(client, market, group, now)
        except Cancelled:
            raise
        except Exception as exc:
            logger.info("公告索引 %s: %s", m, type(exc).__name__)
            continue
        for code in group:
            data = [r for r in batch if r["symbol"] == code]
            if not data and len(batch) >= 90:
                # A full page may be dominated by a single issuer.
                continue
            result[code] = data
            when = stamp()
            mirror[code] = {"state": "ok", "fetched": when}
            db.put("filings", m, {"data": data, "fetched": when}, code)
    if m == "cn" or (m == "us" and os.getenv("SEC_USER_AGENT")):
        provider = events.cninfo if m == "cn" else events.sec
        for code in codes:
            client.check()
            if not rows[code].get("org" if m == "cn" else "cik"):
                continue
            data, meta = cached(
                db,
                client,
                "official",
                m,
                code,
                "",
                lambda: provider(client, rows[code], now),
                now,
                offline=offline,
                ttl=0.25 if code in recheck else 6,
                max_age=48,
                empty_ok=True,
            )
            direct[code] = meta
            if data is not None:
                result[code] = list(data) + result[code]
    return result, mirror, direct


NEWS_BATCH = 72


def news_batch(rows, order, excluded, *, limit=NEWS_BATCH):
    """Alternate the two rankings and give each industry one turn per pass."""
    if not order or limit <= 0:
        return []
    universe = {}
    for pair in zip_longest(order[5], order[63]):
        for code in pair:
            if code and code in rows and code not in excluded:
                universe.setdefault(code, rows[code]["sector"])
    sectors = defaultdict(deque)
    for code, sector in universe.items():
        sectors[sector].append(code)
    selected = []
    issuers = set()
    while sectors:
        for sector, queue in list(sectors.items()):
            while queue:
                code = queue.popleft()
                company = issuer(rows[code])
                if company in issuers:
                    continue
                issuers.add(company)
                selected.append(code)
                if len(selected) >= limit:
                    return selected
                break
            if not queue:
                del sectors[sector]
    return selected


def _recent_articles(db, m, now, eligible):
    """Reuse recently checked tickers, including completed lookups with no matching titles."""
    if not eligible:
        return {}
    articles = defaultdict(dict)
    for kind, code, record in db.recent_news(m, now - timedelta(hours=48)):
        if code not in eligible or not recent(record.get("fetched"), now, hours=48):
            continue
        if isinstance(record.get("data"), list):
            articles[code][kind] = record
    return articles


def company_context(
    db: Store,
    client: Client,
    market: Market,
    rows: dict,
    codes: list[str],
    now: datetime,
    exchange: dict,
    *,
    offline=False,
    refresh=False,
    focus="",
    order=None,
    broaden=False,
):
    """Check requested symbols, then reuse optional public news for the broader rated universe."""
    m = market.code
    codes = list(dict.fromkeys(c for c in codes if c in rows))
    recheck = set(codes) if refresh else {focus} if focus else set()
    primary = set(codes)
    eligible = set(order[5]) - primary if order else set()
    saved = _recent_articles(db, m, now, eligible)
    extra = news_batch(rows, order, primary | set(saved)) if broaden and not offline else []
    total = len(codes) + len(extra)
    client.report(m, "evidence", 0, total + 1)
    feeds = defaultdict(list)
    checked = set()
    searched = defaultdict(dict)

    def news(code, prior=None):
        row = rows[code]
        stories, ok, attempts = [], False, {}
        sources = {
            "cn": [events.market_news, events.search_news],
            "hk": [events.stock_news, events.market_news, events.search_news],
            "us": [events.stock_news, events.search_news],
        }[m]
        for feed in sources:
            client.check()
            # Search aggregators are reserved for focused research. Use existing cached articles only.
            if code not in primary and feed is events.search_news and prior is None:
                continue
            if feed is events.market_news and not re.search(r"[一-鿿]", row["name"]):
                continue
            if prior is not None:
                if feed.__name__ not in prior:
                    continue
                item = prior[feed.__name__]
                values = item["data"]
                meta = {"state": "cached", "fetched": item["fetched"]}
            else:
                values, meta = cached(
                    db,
                    client,
                    feed.__name__,
                    m,
                    code,
                    "",
                    lambda: feed(client, market, row, now),
                    now,
                    ttl=0.25 if code in recheck else 4,
                    empty_ok=True,
                    max_age=48,
                    offline=offline or (broaden and code in primary),
                )
            attempts[feed.__name__] = meta
            if values is not None:
                ok = True
                stories.extend(
                    r
                    for r in values
                    if r.get("symbol") == code
                    and r.get("kind") == "news"
                    and now - timedelta(days=35) <= datetime.fromisoformat(r["published"]) <= now
                    and mentions(r["title"], m, row)
                )
            if len(stories) >= 4:
                break
        return code, events.dedup(stories, limit=8), ok, attempts

    def record(answer):
        code, articles, ok, attempts = answer
        for name, meta in attempts.items():
            searched[name][code] = meta
        feeds[code] = articles
        if ok:
            checked.add(code)

    for code, prior in saved.items():
        client.check()
        if code in rows:
            record(news(code, prior))

    with ThreadPoolExecutor(max_workers=4) as pool:
        disclosures = pool.submit(
            _disclosures, db, client, market, rows, codes, now, offline or broaden, recheck
        )
        futures = [pool.submit(news, code) for code in codes + extra]
        for i, f in enumerate(as_completed(futures), 1):
            client.check()
            record(f.result())
            client.report(m, "evidence", i, total + 1)
        filings, mirror, direct = disclosures.result()
    combined = {}
    for code in codes:
        official = exchange.get(code, [])
        merged = _merge_filings(official + filings.get(code, []), rows[code]["name"])
        states = {table[code]["state"] for table in (mirror, direct) if code in table}
        news_states = {table[code]["state"] for table in searched.values() if code in table}
        official_match = m == "hk" and any(v["source"] == "港交所 · 披露易" for v in official)
        combined[code] = {
            "items": [events.classify(v) for v in events.dedup([*merged, *feeds[code]], limit=26)],
            "filingsChecked": bool(official_match or states.intersection(USABLE_STATES)),
            "filingsFallback": bool(
                not official_match
                and "fallback" in states
                and not states.intersection({"ok", "cached"})
            ),
            "newsIncomplete": bool(news_states - {"ok", "cached"}),
            "newsChecked": code in checked,
        }
    # Supplementing a ticker's news never upgrades its filing status or its plan eligibility.
    for code in sorted(set(extra) | set(saved)):
        news_states = {table[code]["state"] for table in searched.values() if code in table}
        combined[code] = {
            "items": events.dedup([*exchange.get(code, []), *feeds[code]], limit=None),
            "filingsChecked": False,
            "newsChecked": code in checked,
            "newsIncomplete": code not in checked or bool(news_states - {"ok", "cached"}),
            "expandedNews": code in checked,
            "indexOnly": bool(exchange.get(code)),
        }
    client.report(m, "evidence", total + 1, total + 1)
    sources = []
    for label, observations, url in [
        ("东方财富 · 公司公告", mirror, "https://data.eastmoney.com/notices/"),
        ("东方财富 · 资讯", searched["market_news"], "https://so.eastmoney.com/"),
        ("Yahoo 财经", searched["stock_news"], "https://finance.yahoo.com/"),
        ("Google 资讯", searched["search_news"], "https://news.google.com/"),
        (
            "巨潮资讯" if m == "cn" else "SEC EDGAR",
            direct,
            "https://www.cninfo.com.cn/" if m == "cn" else "https://www.sec.gov/edgar/search/",
        ),
    ]:
        if observations:
            sources.append(issuer_status(label, observations, url))
    return combined, sources
