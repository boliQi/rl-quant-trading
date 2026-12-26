"""Company newswires shared across markets. A vendor association is only a reading lead."""

from __future__ import annotations

from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
import json
import re
from urllib.parse import urlparse

from .context import cached
from .events import _plain, evidence
from .markets import SHANGHAI
from .net import Client, FeedError
from .store import Store

EAST = "https://np-weblist.eastmoney.com/comm/web/getFastNewsList"
SINA = "https://zhibo.sina.com.cn/api/zhibo/feed"
PAGE_SIZE = 100
PAGE_LIMIT = 8
DAYS = 5
PER_SYMBOL = 8


def _ticker(market, value):
    if not isinstance(value, str):
        return ""
    code = value.upper()
    if market == "cn":
        match = re.fullmatch(r"(SZ|SH|BJ)([0-9]{6})", code)
        if match:
            return match[2] + "." + match[1]
    if market == "hk" and re.fullmatch(r"[0-9]{4,5}", code):
        return code.zfill(5) + ".HK"
    if market == "us" and re.fullmatch(r"[A-Z]{1,6}(?:\.[AB])?", code):
        return code
    return ""


def _east(token):
    prefix, sep, value = str(token).partition(".")
    if not sep:
        return ""
    if prefix in ("0", "1"):
        exchange = "bj" if value.startswith("92") else ("sh" if prefix == "1" else "sz")
        return _ticker("cn", exchange + value)
    if prefix == "116":
        return _ticker("hk", value)
    if prefix in ("105", "106", "107"):
        return _ticker("us", value)
    return ""


def _sina(item):
    raw = item.get("ext") or "{}"
    data = json.loads(raw) if isinstance(raw, str) else raw
    tags = (
        _ticker(x.get("market"), x.get("symbol", ""))
        for x in data.get("stocks") or []
        if isinstance(x, dict)
    )
    title = _plain(item.get("rich_text", ""))
    heading = re.match(r"^【([^】]{4,150})】", title)
    heading = heading[1] if heading else re.split(r"[。\n]", title, 1)[0][:80]
    url = item.get("docurl", "")
    if not url or urlparse(url).hostname not in {"finance.sina.cn", "finance.sina.com.cn"}:
        return None
    return heading, url, item.get("create_time"), tags


def _em(item):
    article = str(item.get("code", ""))
    if not re.fullmatch(r"[0-9]{15,22}", article):
        return None
    tags = (_east(value) for value in item.get("stockList") or [])
    return (
        item.get("title"),
        f"https://finance.eastmoney.com/a/{article}.html",
        item.get("showTime"),
        tags,
    )


def _page(client, provider, number, cursor):
    if provider == "sina":
        data = client.json(
            SINA,
            params={
                "zhibo_id": 152,
                "page": number,
                "page_size": PAGE_SIZE,
                "dire": "f",
                "tag_id": "3",
            },
            gap=0.85,
        )
        return data["result"]["data"]["feed"]["list"], str(number)
    data = client.json(
        EAST,
        params={
            "client": "web",
            "biz": "web_724",
            "fastColumn": "103",
            "sortEnd": cursor,
            "pageSize": PAGE_SIZE,
            "req_trace": "1",
        },
        gap=0.85,
    )["data"]
    return data["fastNewsList"], str(data.get("sortEnd") or "")


def _pull(client, provider, name, now, previous):
    parse = _sina if provider == "sina" else _em
    cutoff = now - timedelta(days=DAYS)
    prior = {
        r["url"]: r for r in previous if cutoff <= datetime.fromisoformat(r["published"]) <= now
    }
    collected = {}
    cursor = ""
    for number in range(1, PAGE_LIMIT + 1):
        client.check()
        rows, following = _page(client, provider, number, cursor)
        if not isinstance(rows, list) or (not rows and number == 1):
            raise FeedError("公司快讯列表不可用")
        hits = 0
        older = 0
        for item in rows:
            try:
                parts = parse(item)
                if not parts:
                    continue
                title, url, stamp, symbols = parts
                linked = sorted({s for s in symbols if s})
                published = datetime.fromisoformat(stamp)
                if published.tzinfo is None:
                    published = published.replace(tzinfo=SHANGHAI)
                if published < cutoff:
                    older += 1
                    continue
                if not linked or published > now:
                    continue
                row = evidence(title, url, published, name, "wire", now)
                if not row:
                    continue
            except (AttributeError, KeyError, TypeError, ValueError):
                continue
            hits += int(url in prior)
            collected[url] = {**row, "symbols": linked}
        # Each update rechecks overlapping pages for edits, then stops at cached material.
        if (
            hits >= 20
            or older >= 10
            or len(rows) < PAGE_SIZE
            or not following
            or following == cursor
        ):
            break
        cursor = following
    if not collected:
        raise FeedError("未取得近期带证券代码的公司快讯")
    return sorted({**prior, **collected}.values(), key=lambda x: x["published"], reverse=True)[
        :2000
    ]


def collect(db: Store, client: Client, rows: dict, now: datetime, *, offline=False, refresh=False):
    """Fetch the two feeds once per workspace. Return only exact ticker matches in this directory."""
    providers = [
        ("east", "东方财富 · 上市公司快讯", "https://kuaixun.eastmoney.com/ssgs.html"),
        ("sina", "新浪财经 · 公司快讯", "https://finance.sina.com.cn/7x24/"),
    ]

    def load(task):
        key, name, url = task

        def fetch():
            previous = db.get("wire", "global", name, default={}).get("data", [])
            return _pull(client, key, name, now, previous)

        return cached(
            db,
            client,
            "wire",
            "global",
            name,
            url,
            fetch,
            now,
            ttl=0.25 if refresh else 2,
            offline=offline,
            max_age=36,
        )

    results = defaultdict(list)
    sources = []
    with ThreadPoolExecutor(max_workers=2) as pool:
        for values, meta in pool.map(load, providers):
            count = 0
            for entry in values or ():
                if (
                    not now - timedelta(days=DAYS)
                    <= datetime.fromisoformat(entry["published"])
                    <= now
                ):
                    continue
                tickers = [s for s in entry["symbols"] if s in rows]
                if not tickers:
                    continue
                count += 1
                item = {k: v for k, v in entry.items() if k != "symbols"}
                for symbol in tickers:
                    results[symbol].append({**item, "symbol": symbol})
            sources.append({**meta, "count": count})
    return results, sources


def attach(companies, results):
    """Append a bounded number of distinct leads without displacing primary filings or direct news."""
    matched = 0
    links = 0
    urls = set()

    def key(v):
        return (v["day"], re.sub(r"[\W_]", "", v["title"].lower()))

    for symbol, leads in results.items():
        row = companies.get(symbol, {})
        seen = {key(v) for v in row.get("items", ())}
        extras = []
        for lead in sorted(leads, key=lambda v: v["published"], reverse=True):
            if key(lead) in seen:
                continue
            seen.add(key(lead))
            urls.add(lead["url"])
            extras.append(lead)
            if len(extras) == PER_SYMBOL:
                break
        if not extras:
            continue
        if symbol not in companies:
            row = companies[symbol] = dict(
                items=[], filingsChecked=False, newsChecked=False, indexOnly=True
            )
        row["items"].extend(extras)
        row["items"].sort(key=lambda v: datetime.fromisoformat(v["published"]), reverse=True)
        matched += 1
        links += len(extras)
    return {"wireCompanies": matched, "wireStories": len(urls), "wireLinks": links}
