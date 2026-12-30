"""Read models for the desktop. Quotes and facts belong to a specific snapshot version."""

from __future__ import annotations

from datetime import date, datetime, timedelta
from itertools import chain
import re
from threading import RLock
from urllib.parse import quote

import numpy as np

from . import depth, freshness, holdings, watch_rules, watchlists
from .industry import links as industry_links
from .events import dedup, tags
from .journal import follow_up, review
from .markets import HORIZONS, MARKETS, UTC, VERSION, iso
from .plans import allocate, defaults, expired, make_plan, preferences, size
from .portfolio import overview
from .prices import IDLE_REF, SOURCES, archive_matches, quote_issue, yahoo_symbol
from .preopen import checklist
from .ranking import rounded
from .store import Store


def event_fields(snapshot, symbol):
    """Window anchored to the local research date, including weekend disclosures."""
    evidence = snapshot.get("evidence", {}).get(symbol, {})
    agenda = snapshot.get("schedule", {}).get(symbol, [])
    fields = {}
    if evidence.get("newsChecked"):
        fields["newsChecked"] = True
    if evidence.get("newsIncomplete"):
        fields["newsIncomplete"] = True
    if not evidence.get("items") and not agenda:
        return fields
    market = MARKETS[snapshot["market"]]
    local = datetime.fromisoformat(snapshot["created"]).astimezone(market.tz).date()
    lower = (local - timedelta(days=13)).isoformat()
    today = local.isoformat()
    disclosures = [
        v for v in evidence.get("items", []) if v["kind"] == "filing" and lower <= v["day"] <= today
    ]
    linked = sum(v["kind"] == "wire" for v in evidence.get("items", ()))
    news = [r for r in evidence.get("items", ()) if r["kind"] == "news"]
    if news:
        fields["newsCount"] = len(news)
        fields["latestNews"] = max(r["day"] for r in news)
    if linked:
        fields["wireCount"] = linked
    if disclosures:
        fields["filingTopics"] = sorted({v.get("subject") or "其他" for v in disclosures})
        fields["lastNotice"] = max(v["day"] for v in disclosures)
    upcoming = min((x["day"] for x in agenda if x["day"] >= today), default=None)
    if upcoming:
        fields["appointment"] = upcoming
        fields["daysAhead"] = (date.fromisoformat(upcoming) - local).days
    for x in agenda:
        field = {"exDate": "exDate", "unlock": "unlockDate"}.get(x.get("kind"), "reportDate")
        day = x["day"]
        if day >= today and (field not in fields or fields[field]["day"] > day):
            fields[field] = {"day": day, "days": (date.fromisoformat(day) - local).days}
    return fields


def paired_ranks(state):
    """Expose comparable relative places only for a complete, dated pool."""
    if state.get("coverage", {}).get("provisional"):
        return {}
    grades = state.get("ratings", {})
    a, b = (grades.get(str(h), {}) for h in HORIZONS)
    n = len(a)
    if not n or a.keys() != b.keys() or state.get("coverage", {}).get("rated") != n:
        return {}
    date = state.get("asOf")
    if not date or any(
        (state.get("rows", {}).get(s, {}).get("quote") or {}).get("date") != date for s in a
    ):
        return {}

    def positions(ratings, source):
        if source == "composite":
            raw = {s: v.get("rank") for s, v in ratings.items()}
        else:
            raw = {
                s: ((v.get("comparison") or {}).get("places") or {}).get("blend")
                for s, v in ratings.items()
            }
        if any(type(x) is not int or x <= 0 for x in raw.values()) or len(set(raw.values())) != n:
            return {}
        if source == "composite":
            return raw if max(raw.values()) == n else {}
        return {s: i for i, s in enumerate(sorted(raw, key=raw.get), 1)}

    first = positions(a, "composite")
    second = positions(b, "composite")
    if not first or not second:
        return {}
    short = positions(a, "blend")
    long = positions(b, "blend")
    if not short or not long:
        return {s: [first[s], second[s]] for s in a}
    return {s: [first[s], second[s], short[s], long[s]] for s in a}


def history_gap(snapshot, symbol):
    """Use the frozen research denominator, independent of the long chart archive."""
    row = snapshot["rows"][symbol]
    q = row.get("quote") or {}
    if (
        "bars" not in snapshot
        or symbol in snapshot["bars"]
        or q.get("date") != snapshot.get("asOf")
        or (q.get("amount") or 0) <= 0
    ):
        return None
    if row.get("pendingClose"):
        return "gapRecheck"
    return quote_issue(q) or "gapDaily"


def history_breakdown(snapshot):
    counts = dict(gapDaily=0, gapQuote=0, gapRange=0, gapRecheck=0)
    coverage = snapshot.get("coverage", {})
    if "bars" not in snapshot or "missingHistories" not in coverage:
        return None
    for code in snapshot["rows"]:
        bucket = history_gap(snapshot, code)
        if bucket:
            counts[bucket] += 1
    if sum(counts.values()) != coverage["missingHistories"] or counts["gapRecheck"] != coverage.get(
        "pendingCloses", 0
    ):
        # Old snapshots may only record a total for provisional prices.
        return None
    return counts


def compact(snapshot, symbol):
    row = snapshot["rows"][symbol]
    q, rpt = row["quote"], row["report"]
    stat = snapshot["stats"].get(symbol, {})
    ratings = snapshot["ratings"]
    short, long = (ratings[str(h)].get(symbol, {}) for h in HORIZONS)
    return {
        **event_fields(snapshot, symbol),
        "market": snapshot["market"],
        "symbol": symbol,
        "name": row["name"],
        "securityType": row.get("securityType"),
        "extended": bool(short and q.get("cap", 0) < MARKETS[snapshot["market"]].min_cap),
        "sector": row["sector"],
        "group": row["group"],
        "board": row["board"],
        "price": q.get("price"),
        "change": q.get("change"),
        "date": q.get("date"),
        "pe": q.get("pe"),
        "cap": q.get("cap"),
        "amount": q.get("amount"),
        "roe": rpt.get("roe"),
        "profitYoY": rpt.get("profitYoY"),
        "salesYoY": rpt.get("salesYoY"),
        "period": rpt.get("period"),
        "amount20": stat.get("amount20"),
        **snapshot.get("windows", {}).get(symbol, {}),
        "historyGap": history_gap(snapshot, symbol),
        **snapshot.get("technicals", {}).get(symbol, {}),
        "r5": stat.get("r5"),
        "r63": stat.get("r63"),
        "vol": stat.get("vol20"),
        "r20": stat.get("r20"),
        "dd": stat.get("dd63"),
        "short": short.get("score"),
        "long": long.get("score"),
        "checked": bool(short.get("checked")),
        "alert": short.get("alert", {}).get("level"),
        "reason": snapshot["reasons"].get(symbol),
        "shortBlock": "、".join(short.get("blockers", [])),
        "longBlock": "、".join(long.get("blockers", [])),
        "search": " ".join(s for s in [row.get("english"), row.get("pinyin")] if s),
    }


def stock_links(m, row):
    code = row["symbol"]
    yahoo = quote(yahoo_symbol(m, code), safe="")
    trading = {
        "cn": "https://quote.eastmoney.com/" + code[-2:].lower() + code[:6] + ".html",
        "hk": "https://quote.eastmoney.com/hk/" + code[:5] + ".html",
        "us": "https://quote.eastmoney.com/us/" + quote(code) + ".html",
    }[m]
    links = [
        {"name": "行情与财务", "url": trading},
        {"name": "Yahoo Finance", "url": f"https://finance.yahoo.com/quote/{yahoo}/"},
    ]
    if m == "cn" and row.get("org"):
        links.append(
            {
                "name": "巨潮资讯",
                "url": "https://www.cninfo.com.cn/new/disclosure/stock?stockCode="
                + code[:6]
                + "&orgId="
                + quote(row["org"]),
            }
        )
    elif m == "hk":
        links.append(
            {"name": "披露易", "url": "https://www1.hkexnews.hk/search/titlesearch.xhtml?lang=zh"}
        )
    elif m == "us":
        links.append(
            {
                "name": "SEC EDGAR",
                "url": "https://www.sec.gov/edgar/browse/?CIK=" + quote(row.get("cik") or code),
            }
        )
    return links


def plan_references(snapshot, symbol):
    """Compact evidence for one company at publication, independent of budgets and scores."""
    records = snapshot.get("evidence", {}).get(symbol, {})
    end = datetime.fromisoformat(snapshot["created"])
    start = end - timedelta(days=21)

    def lead(kind, checked, partial):
        # Only explicit company items. Vendor wire tags are not a company news check.
        found = []
        for item in records.get("items", ()):
            if item["kind"] != kind or item.get("symbol") != symbol:
                continue
            event = datetime.fromisoformat(item["published"])
            if event > end or (
                item.get("observed") and datetime.fromisoformat(item["observed"]) > end
            ):
                continue
            priority = event >= start and (
                item.get("level") in {"review", "hold"}
                or item.get("subject") == "监管与纠纷"
                or "董事會召開日期" in item.get("category", "")
            )
            found.append((priority, event, item))
        status = "checked" if records.get(checked) else "unchecked"
        if records.get(partial):
            status = "partial"
        if not found:
            return {"status": status, "count": 0, "lead": None, "priority": False}
        priority, _, record = max(found, key=lambda x: x[:2])
        return {"status": status, "count": len(found), "lead": record, "priority": priority}

    row = snapshot["rows"][symbol]
    report = row.get("report") or {}
    return {
        "report": {
            key: report.get(key)
            for key in (
                "period",
                "kind",
                "published",
                "source",
                "observed",
                "salesYoY",
                "profitYoY",
                "roe",
                "resultsNotice",
            )
        },
        "financialUrl": stock_links(snapshot["market"], row)[0]["url"],
        "recent": bool(snapshot["stats"].get(symbol, {}).get("currentReport")),
        "filing": lead("filing", "filingsChecked", "filingsFallback"),
        "news": lead("news", "newsChecked", "newsIncomplete"),
    }


def with_history(db: Store, market: str, symbol: str, bars: np.ndarray, source: str):
    return depth.join_earlier(bars, source, *db.archive_series(market, symbol))


def _earlier_benchmark(db, market, current, through):
    """Extend only the left edge after checking the overlap in index points."""
    _, old = db.archive_series("bench_" + market, MARKETS[market].benchmark)
    if old is None or not len(old) or not len(current) or old[0, 0] >= current[0, 0]:
        return current
    end = min(through, old[-1, 0], current[-1, 0])
    days, i, j = np.intersect1d(current[:, 0], old[:, 0], return_indices=True)
    mask = days <= end
    if (
        mask.sum() < 20
        or days[0] != current[0, 0]
        or np.any(np.diff(old[:, 0]) <= 0)
        or not np.isfinite(old[:, 4]).all()
        or np.any(old[:, 4] <= 0)
        or not np.allclose(current[i[mask], 4], old[j[mask], 4], rtol=0.00001, atol=0.01)
    ):
        return current
    return np.vstack([old[old[:, 0] < current[0, 0]], current])


def _price_window(db: Store, data, symbol, *, full, require_snapshot=False):
    """Choose a verified chart without admitting a stale close into research."""
    m = data["market"]
    row = data.get("rows", {}).get(symbol, {})
    meta = data["bars"].get(symbol)
    q = row.get("quote") or {}
    archive_only = (
        not meta and q.get("price") and (not q.get("amount") or q.get("date") != data["asOf"])
    )
    if not meta and not archive_only:
        return None, None
    source = meta["source"] if meta else None
    # Current OHLC and volume can be replaced before the next publication.
    # Read the exact generation for attribution, even if the last close agrees.
    expected = meta if require_snapshot and meta else None
    if expected and not {"last_day", "count", "source", "fetched"}.issubset(expected):
        raise ValueError("缺少本期日线标识，请在更新后重试")
    bars = None if archive_only else db.series(m, symbol, expected=expected)
    if expected and bars is None:
        raise ValueError("日线与本期行情未对齐，请在更新后重试")
    if bars is None and not archive_only:
        return None, None
    through = int(data["asOf"].replace("-", ""))
    origin, old, reference = None, None, None
    if archive_only:
        origin, old = db.archive_series("idle_" + m, symbol)
        if m == "hk" and not archive_matches(old, q):
            reference = db.archive_items(m, symbol, [IDLE_REF]).get((IDLE_REF, symbol))
    elif full:
        origin, old = db.archive_series(m, symbol)
    bars, source = depth.select(
        bars, source, origin, old, q, through, row.get("listed"), reference=reference
    )
    if bars is None:
        return None, None
    if not full:
        bars = bars[-760:]
    if not len(bars):
        return None, None
    return bars, SOURCES.get(source.split("+")[0], "日线")


def preview_closes(db: Store, data, symbols):
    """Small adjusted close strips, matched to the same snapshot as the plan table."""
    from .diversification import LOOKBACK, describe

    if (
        not 1 <= len(symbols) <= 10
        or len(set(symbols)) != len(symbols)
        or any(code not in data["rows"] for code in symbols)
    ):
        raise ValueError("请选择最多 10 只不同的同市场证券")
    through = int(data["asOf"].replace("-", ""))
    series = {}
    index = (data.get("index") or {}).get("series", [])
    calendar = np.array([int(day.replace("-", "")) for day, _ in index[-LOOKBACK - 1 :]])
    prices = np.full((len(calendar), len(symbols)), np.nan)
    for column, symbol in enumerate(symbols):
        series[symbol] = []
        if symbol not in data["bars"]:
            continue
        bars, _ = _price_window(db, data, symbol, full=False)
        if bars is None or not len(bars) or bars[-1, 0] != through:
            continue
        # N close-to-close moves need N + 1 observations, including the anchor.
        recent = bars[-121:]
        if not (np.isfinite(recent[:, [4, 6]]) & (recent[:, [4, 6]] > 0)).all():
            continue
        closes = recent[:, 6] * (recent[-1, 4] / recent[-1, 6])
        series[symbol] = [[iso(d), float(price)] for d, price in zip(recent[:, 0], closes)]
        if len(calendar) and calendar[-1] == through:
            known = bars[np.isin(bars[:, 0], calendar)]
            prices[np.searchsorted(calendar, known[:, 0]), column] = known[:, 6]
    return {
        "id": data["id"],
        "market": data["market"],
        "series": series,
        "association": describe(prices, symbols)
        if len(symbols) > 1 and len(calendar) and calendar[-1] == through
        else None,
    }


def chart_bundle(db: Store, data, symbol, *, full=False):
    bars, source = _price_window(db, data, symbol, full=full)
    if bars is None:
        return [], None
    m = data["market"]
    through = int(data["asOf"].replace("-", ""))
    index = db.series(m, MARKETS[m].benchmark)
    if index is None:
        return [], None
    if len(index) and bars[0, 0] < index[0, 0]:
        index = _earlier_benchmark(db, m, index, through)
    # Rebase adjusted bars to the last displayed close. Timestamp joins never forward-fill.
    idx = dict(zip(index[:, 0].tolist(), index[:, 4].tolist()))
    scale = bars[:, 6] / bars[:, 4] * (bars[-1, 4] / bars[-1, 6])
    values = np.round(bars[:, 1:5] * scale[:, None], 8 if full else 4)
    result = [
        [iso(d), *ohlc, int(vol), rounded(idx.get(d), 3)]
        for d, ohlc, vol in zip(bars[:, 0], values.tolist(), bars[:, 5])
    ]
    return result, source


def overlay(db: Store, data, symbols: list[str]):
    """Return independent, verified close strips on the primary's date range.

    Keep the index on its own calendar, including days the primary did not
    trade. Never attach an index close to a different session.
    """
    if (
        not 1 <= len(symbols) <= 4
        or len(set(symbols)) != len(symbols)
        or not all(s in data["rows"] for s in symbols)
    ):
        raise ValueError("可叠加一只主股和最多三只不同的同市场股票")
    m = data["market"]
    code = MARKETS[m].benchmark
    index = db.series(m, code)
    if index is None or not len(index):
        raise ValueError("本机暂缺基准行情")
    through = int(data["asOf"].replace("-", ""))
    stocks = []
    start = end = None
    for symbol in symbols:
        bars, source = _price_window(db, data, symbol, full=True)
        points = []
        if bars is not None:
            if start is None:
                start, end = bars[0, 0], min(through, bars[-1, 0])
            visible = bars[(bars[:, 0] >= start) & (bars[:, 0] <= end)]
            # Only ratios are used. Keep maximum precision for old split prices.
            points = [
                (iso(day), float(close))
                for day, close in visible[:, [0, 6]]
                if np.isfinite(close) and close > 0
            ]
        if not stocks and not points:
            raise ValueError("主股暂无通过核对的日线")
        stocks.append(
            {
                "name": data["rows"][symbol]["name"],
                "symbol": symbol,
                "source": source,
                "points": points,
            }
        )
    if start < index[0, 0]:
        index = _earlier_benchmark(db, m, index, through)
    points = [
        (iso(day), float(close))
        for day, close in index[(index[:, 0] >= start) & (index[:, 0] <= end)][:, [0, 4]]
        if np.isfinite(close) and close > 0
    ]
    return {
        "id": data["id"],
        "market": m,
        "asOf": data["asOf"],
        "benchmark": {"symbol": code, "name": data["index"]["name"], "points": points},
        "stocks": stocks,
    }


def chart(db: Store, data, symbol, *, full=False):
    return chart_bundle(db, data, symbol, full=full)[0]


def calendar_for(snapshot):
    """Return all currently known items, independent of personal holdings or watch lists."""
    items = list(snapshot["context"].get("agenda", []))
    for symbol, entries in snapshot.get("schedule", {}).items():
        row = snapshot["rows"].get(symbol)
        if not row:
            continue
        items.extend(
            {**entry, "name": row["name"], "sector": row["sector"]}
            for entry in entries
            if entry["symbol"] == symbol
        )
    return sorted(items, key=lambda x: (x["day"], x.get("symbol") or "", x["title"], x["source"]))


def events_for(snapshot, limit=None):
    """Preserve all categories in the bounded snapshot. The UI filters before pagination."""
    return dedup(
        chain(
            snapshot["context"]["policy"],
            (
                {**v, "name": snapshot["rows"][s]["name"], "sector": snapshot["rows"][s]["sector"]}
                for s, events in snapshot["evidence"].items()
                for v in events["items"]
            ),
        ),
        limit=limit,
    )


def news_breakdown(snapshot):
    """Disjoint buckets matching the news filter in the stock screener."""
    result = {k: dict(clear=0, empty=0, partial=0, unchecked=0) for k in ("rated", "traded")}
    current = snapshot["asOf"]
    rated = snapshot.get("ratings", {}).get("5", {})
    for code, row in snapshot.get("rows", {}).items():
        quote = row.get("quote") or {}
        traded = (
            quote.get("date") == current
            and (quote.get("amount") or 0) > 0
            and quote.get("change") is not None
        )
        feed = snapshot.get("evidence", {}).get(code, {})
        if feed.get("newsIncomplete"):
            key = "partial"
        elif not feed.get("newsChecked"):
            key = "unchecked"
        else:
            key = "clear" if any(v["kind"] == "news" for v in feed.get("items", ())) else "empty"
        if rated.get(code, {}).get("score") is not None:
            result["rated"][key] += 1
        if traded:
            result["traded"][key] += 1
    return result


def _lookup_key(text):
    return re.sub(r"[\s.\-_]", "", text).casefold()


class Workspace:
    def __init__(self, db):
        self.db: Store = db
        self.lock = RLock()
        self.cache = {}
        self.lists = {}
        self.search_keys = {}
        self.issuers = {}
        self.news_names = {}
        self.news_groups = {}
        self.history_groups = {}
        self.revision = 0

    def state(self, m, *, required=True):
        if m not in MARKETS:
            raise ValueError("请选择有效市场")
        with self.lock:
            key = self.db.latest(m, version_only=True)
            if not key:
                if required:
                    raise ValueError("此市场尚未生成数据，请先更新")
                return None
            if self.cache.get(m, {}).get("id") != key:
                self.cache[m] = self.db.latest(m)
                self.lists.pop(m, None)
                self.search_keys.pop(m, None)
                self.issuers.pop(m, None)
                self.news_names.pop(m, None)
                self.news_groups.pop(m, None)
                self.history_groups.pop(m, None)
            return self.cache[m]

    def related(self, snapshot, symbol):
        """Exact provider organization identifier, never ticker or partial-name matching."""
        key = snapshot["rows"][symbol].get("issuerKey")
        if not key:
            return []
        result = []
        with self.lock:
            for market in MARKETS:
                other = self.state(market, required=False)
                if not other:
                    continue
                if market not in self.issuers:
                    table = {}
                    for code, row in other["rows"].items():
                        if row.get("issuerKey"):
                            table.setdefault(row["issuerKey"], []).append(code)
                    self.issuers[market] = table
                for code in self.issuers[market].get(key, ()):
                    if (market, code) != (snapshot["market"], symbol):
                        result.append(compact(other, code))
        return result

    def listing(self, m):
        with self.lock:
            data = self.state(m)
            if m not in self.lists:
                rows = [compact(data, s) for s in data["rows"]]
                paired = paired_ranks(data)
                for row in rows:
                    if row["symbol"] in paired:
                        row["periodRanks"] = paired[row["symbol"]]
                self.lists[m] = rows
            return {"market": m, "id": data["id"], "asOf": data["asOf"], "items": self.lists[m]}

    def search(self, query, preferred="cn"):
        key = _lookup_key(query[:100])
        if not key:
            return []
        results = []
        for m in MARKETS:
            with self.lock:
                data = self.state(m, required=False)
                if not data:
                    continue
                if m not in self.search_keys:
                    self.search_keys[m] = {
                        code: (
                            _lookup_key(code),
                            _lookup_key(row["name"]),
                            _lookup_key(row.get("pinyin") or ""),
                            _lookup_key(row.get("english") or ""),
                            _lookup_key(code.split(".")[0]),
                        )
                        for code, row in data["rows"].items()
                    }
                keys = self.search_keys[m]
            for code, names in keys.items():
                if key in names:
                    priority = 0
                elif any(item.startswith(key) for item in names):
                    priority = 1
                elif any(key in item for item in names):
                    priority = 2
                else:
                    continue
                q = data["rows"][code]["quote"]
                results.append(((priority, m != preferred, -q.get("amount", 0), code), data, code))
        return [
            compact(data, symbol) for _, data, symbol in sorted(results, key=lambda x: x[0])[:18]
        ]

    def prefs(self):
        return preferences(self.db.get("settings", "all", default=defaults()))

    def home(self, now=None):
        now = now or datetime.now(UTC)
        markets = {}
        prefs = self.prefs()
        watching, groups = watchlists.summary(self.db)
        for m, market in MARKETS.items():
            data = self.state(m, required=False)
            view = {
                "market": m,
                "name": market.name,
                "currency": market.currency,
                "clock": market.clock(now),
                "id": 0,
                "timezone": market.timezone,
            }
            markets[m] = view
            if data:
                view.update(
                    {
                        key: data[key]
                        for key in (
                            "index",
                            "asOf",
                            "id",
                            "created",
                            "risk",
                            "coverage",
                            "elapsed",
                            "mode",
                            "breadth",
                            "context",
                            "sources",
                            "weights",
                            "constraints",
                            "diagnostics",
                        )
                    }
                )
                with self.lock:
                    if self.news_groups.get(m, (None,))[0] != data["id"]:
                        self.news_groups[m] = (data["id"], news_breakdown(data))
                    if self.history_groups.get(m, (None,))[0] != data["id"]:
                        self.history_groups[m] = (data["id"], history_breakdown(data))
                    view["coverage"] = {
                        **data["coverage"],
                        "newsGroups": self.news_groups[m][1],
                        "historyGroups": self.history_groups[m][1],
                    }
                # Older snapshots used the same price floors, without serialising them.
                view["constraints"] = {"minPrice": market.min_price, **data["constraints"]}
                positions = holdings.evaluate(data, prefs, self.db.holdings(m))
                view["holdings"] = positions
                view["plans"] = allocate(data, prefs, now, inventory=positions)
                history = self.db.get("long_highlights", m, default={})
                for h, basket in view["plans"].items():
                    method = data["studies"][h]["selected"]
                    check = history.get(h, {}).get(method)
                    if check and check["asOf"] <= data["asOf"]:
                        basket["history"] = check
                view["portfolio"] = overview(
                    self.db, data, view["plans"], prefs, inventory=positions
                )
                followed = {
                    item["symbol"] for basket in view["plans"].values() for item in basket["items"]
                }
                view["references"] = {s: plan_references(data, s) for s in sorted(followed)}
                local = [item for item in watching if item["market"] == m]
                followed.update(item["symbol"] for item in local)
                followed.update(item["symbol"] for item in positions["items"])
                agenda = [
                    {**event, "name": data["rows"][sym]["name"]}
                    for sym in followed
                    for event in data.get("schedule", {}).get(sym, [])
                ]
                view["context"] = {
                    **data["context"],
                    "agenda": sorted(
                        data["context"].get("agenda", []) + agenda, key=lambda item: item["day"]
                    ),
                }
                view["stale"] = data["asOf"] < view["clock"]["expected"]
                view["sessionsBehind"] = market.sessions_behind(
                    data["asOf"], view["clock"]["expected"]
                )
                view.update(watch_rules.items(self.db, data, view["stale"]))
                view["watch"] = [
                    compact(data, row["symbol"]) for row in local if row["symbol"] in data["rows"]
                ]
                view["preopen"] = checklist(self.db, data, view, now)
                view["sectors"] = sorted(set(r["sector"] for r in data["rows"].values()))
                view["industry"] = {s: industry_links(s) for s in view["sectors"]}
        return {
            "markets": markets,
            "prefs": prefs,
            "updates": freshness.summary(self, now),
            "watching": watching,
            "watchGroups": groups,
            "version": VERSION,
            "now": now.isoformat(timespec="seconds"),
            "revision": self.revision,
        }

    def pressure(self, query, now=None):
        from .pressure import read

        return read(self, query, now or datetime.now(UTC))

    def detail(self, m, code, now=None):
        from .context import IssuerNames, older_news
        from .financial_history import chart_releases
        from .notice_history import chart_links

        now = now or datetime.now(UTC)
        data = self.state(m)
        if code not in data["rows"]:
            raise ValueError("找不到证券")
        row = data["rows"][code]
        evidence = data["evidence"].get(code, {})
        with self.lock:
            if m not in self.news_names:
                self.news_names[m] = IssuerNames.local(self.db, m, data["rows"])
            names = self.news_names[m]
        bar = data["bars"].get(code)
        prices, source = chart_bundle(self.db, data, code)
        topics = tags(row["sector"])
        plans = {}
        prefs = self.prefs()
        positions = holdings.evaluate(data, prefs, self.db.holdings(m))
        baskets = allocate(data, prefs, now, inventory=positions)
        for h in HORIZONS:
            if code not in data["ratings"][str(h)]:
                continue
            plan = next((item for item in baskets[str(h)]["items"] if item["symbol"] == code), None)
            member = plan is not None
            if not member:
                plan = make_plan(data, code, h)
                plan["sizing"] = size(plan, prefs, expired=expired(plan, now), inventory=positions)
            plans[str(h)] = {**plan, "member": member}
        return {
            "market": m,
            "asOf": data["asOf"],
            "id": data["id"],
            "row": row,
            "related": self.related(data, code),
            "facts": compact(data, code),
            "stat": data["stats"].get(code),
            "source": source,
            "history": bar,
            "chart": prices,
            "releases": chart_releases(self.db, m, row, now.astimezone(MARKETS[m].tz).date()),
            "filingMarks": chart_links(self.db, m, row, now),
            "inactiveHistory": bool(prices and not bar),
            "plans": plans,
            "evidence": evidence,
            "newsArchive": older_news(self.db, m, row, evidence.get("items", []), now, names=names),
            "topics": topics,
            "policy": [
                v for v in data["context"]["policy"] if set(v["topics"]).intersection(topics)
            ][:8],
            "links": stock_links(m, row),
            "agenda": data.get("schedule", {}).get(code, []),
        }

    def journal(self, now=None):
        now = now or datetime.now(UTC)
        plans = self.db.saved()
        for m, market in MARKETS.items():
            records = [r for r in plans if r["market"] == m]
            if not records:
                continue
            data = self.state(m, required=False)
            bars = self.db.read_market(m, {r["symbol"] for r in records} | {market.benchmark})
            for item in records:
                item["review"] = review(
                    item["payload"],
                    item["created"],
                    bars.get(item["symbol"]),
                    now,
                    bars.get(market.benchmark),
                )
                item["followUp"] = follow_up(
                    data, item["payload"], item["created"], item["review"], now
                )
        return plans

    def mutate(self, action: str, payload: dict):
        m, symbol = payload.get("market"), payload.get("symbol")
        note = payload.get("note")
        if note is not None and (not isinstance(note, str) or len(note) > 2400):
            raise ValueError("请将笔记限制在 2400 字以内")
        if action == "watch":
            enabled = payload.get("enabled")
            if type(enabled) is not bool or m not in MARKETS or not isinstance(symbol, str):
                raise ValueError("参数无效")
            if enabled and symbol not in self.state(m)["rows"]:
                raise ValueError("证券不在当前市场")
            self.db.watch(m, symbol, enabled, note)
        elif action == "watch_group":
            watchlists.change(self, payload)
        elif action in ("watch_close", "filter_preset"):
            if not isinstance(m, str) or m not in MARKETS:
                raise ValueError("请选择有效市场")
            watch_rules.change(self.db, self.state(m), action, payload)
        elif action == "save":
            data = self.state(m)
            h = str(payload.get("horizon"))
            if h not in ("5", "63") or payload.get("id") != data["id"]:
                raise ValueError("研究已更新，请重新查看计划")
            plan = self.detail(m, symbol)["plans"].get(h)
            if not plan:
                raise ValueError("此股票尚无计划")
            self.db.save_plan(m, plan)
        elif action == "journal":
            if type(payload.get("id")) is not int or not self.db.change_plan(
                payload["id"], payload.get("status"), note or ""
            ):
                raise ValueError("该记录已移除")
        elif action == "holding":
            holdings.save(self.db, self.state(m), payload)
        elif action == "settings":
            self.db.put("settings", "all", preferences(payload))
        elif action == "opening_updates":
            if type(payload.get("enabled")) is not bool or (
                "scope" in payload and payload["scope"] not in freshness.SCOPES
            ):
                raise ValueError("更新设置无效")
            if "scope" in payload:
                self.db.put(freshness.SCOPE_KEY, "all", payload["scope"])
            self.db.put(freshness.USER_KEY, "all", payload["enabled"])
        else:
            raise ValueError("未知操作")
        self.revision += 1
        return {"ok": True, "revision": self.revision}
