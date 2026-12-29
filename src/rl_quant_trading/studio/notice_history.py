"""Dated public filing headlines. Keep local chronology separate from research labels.

Each release retains the vendor's notice date, actual display timestamp and the
local observation time. A past notice date alone says nothing about what a user
could have known at a historical close. Empty search results never clear a risk.
"""

from __future__ import annotations

import argparse
import re
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path
from urllib.parse import urlsplit

from . import bulletins
from .events import SUBJECTS, classify
from .markets import MARKETS, SHANGHAI, UTC, stamp
from .net import Client, FeedError
from .store import Store, unpack

MAX_DAYS = 366
KIND = "notice_day"
HOST = urlsplit(bulletins.ANNOUNCE).hostname


def lookups(workspace, markets):
    result = {}
    for m in markets:
        if m not in MARKETS:
            raise ValueError("请选择有效市场")
        state = workspace.latest(m)
        if not state:
            raise ValueError("请先更新该市场")
        result[m] = {(s.split(".")[0] if m in {"cn", "hk"} else s): s for s in state["rows"]}
    return result


def capture(workspace, db, client, markets, today, days, *, retry=False, report=print):
    """Read one page at a time, resume by market and date, obey the client's circuit breaker."""
    if type(days) is not int or not 1 <= days <= MAX_DAYS or today > datetime.now(SHANGHAI).date():
        raise ValueError("请选择已到达的日期和 1 至 366 天的长度")
    ids = lookups(workspace, markets)
    counts = Counter()
    failures = 0
    for lag in range(days):
        day = today - timedelta(days=lag)
        for m, lookup in ids.items():
            client.check()
            if HOST in client.blocked:
                raise FeedError("公告来源暂不可用，已保留下载进度")
            prior = db.get(KIND, m, str(day))
            now = datetime.now(UTC)
            if prior:
                elapsed = now - datetime.fromisoformat(prior["fetched"])
                final = now.astimezone(SHANGHAI).date() - day > timedelta(days=2)
                fetched_on = datetime.fromisoformat(prior["fetched"]).astimezone(SHANGHAI).date()
                if (
                    final and fetched_on > day + timedelta(days=1) or elapsed < timedelta(hours=4)
                ) and not (retry and prior["truncated"]):
                    counts["cached"] += 1
                    continue
            client.report(m, "bulletins", lag, days)
            try:
                item = bulletins.get_day(
                    client,
                    m,
                    lookup,
                    now,
                    day,
                    retained_days=max(days + 31, (now.date() - day).days + 31),
                    page_limit=bulletins.DAY_LIMIT,
                )
                bulletins.prepare_day(prior, item)
            except (FeedError, IndexError, ValueError, TypeError, KeyError, OverflowError) as exc:
                counts["error"] += 1
                failures += 1
                report(
                    stamp(),
                    m,
                    str(day),
                    "unavailable",
                    type(exc).__name__,
                    str(exc)[:65],
                    flush=True,
                )
                if failures >= 3 or HOST in client.blocked:
                    raise FeedError("公告来源异常，已保留下载进度") from exc
                continue
            client.check()
            db.put(KIND, m, item, str(day))
            failures = 0
            counts["days"] += 1
            counts["raw"] += item["raw"]
            counts["partial"] += int(item["truncated"])
            counts["mapped"] += len(item["data"])
            if item["truncated"] or lag < 3 or (lag + 1) % 5 == 0:
                report(
                    stamp(),
                    m,
                    str(day),
                    lag + 1,
                    "/",
                    days,
                    item["raw"],
                    item["total"],
                    dict(counts),
                    dict(client.stats),
                    flush=True,
                )
    return dict(counts)


SECTIONS = tuple(v[0] for v in SUBJECTS) + ("其他",)
PAGE = 40
HREF = re.compile(
    r"https://data\.eastmoney\.com/notices/detail/([a-zA-Z.0-9_-]{1,24})/(AN\d{1,36})\.html"
)


def _key(m, symbol):
    if m == "us":
        return symbol.replace(".", "_")
    return symbol.split(".")[0]


def normalize(m, day, event, when):
    """Index only links bound to the exact returned security and notice."""
    location = HREF.fullmatch(str(event.get("url", "")))
    symbol = event.get("symbol")
    if not location or not isinstance(symbol, str) or not symbol or event.get("kind") != "filing":
        return
    code, number = location.groups()
    if _key(m, symbol) != code or event.get("filingId", number) != number:
        return
    if event.get("noticeDay") and event["noticeDay"] != day:
        return
    try:
        displayed = datetime.fromisoformat(event["published"])
        observed = datetime.fromisoformat(event["observed"])
        if not displayed.tzinfo or not observed.tzinfo or displayed > observed or displayed > when:
            return
    except (ValueError, TypeError, KeyError):
        return
    normalized = classify(event)
    return (
        m,
        symbol,
        number,
        day,
        displayed.astimezone(SHANGHAI).isoformat(timespec="seconds"),
        observed.astimezone(UTC).isoformat(timespec="seconds"),
        str(event["title"])[:300],
        str(event.get("category", ""))[:260],
        str(event.get("issuerName", ""))[:100],
        str(event.get("securityId", ""))[:40],
        normalized["subject"],
        normalized["level"],
        event["url"],
    )


@dataclass
class _Day:
    day: str
    fetched: str
    total: int
    loaded: int
    partial: bool
    headers: list[tuple]


def save_day(db, m, day, piece):
    item = _prepare(m, day, piece)
    with db.db() as con:
        return bool(_commit(con, m, [item]))


def _prepare(m, day, piece):
    if m not in MARKETS or str(date.fromisoformat(day)) != day:
        raise ValueError("市场或公告日期无效")
    when = datetime.fromisoformat(piece["fetched"])
    if not when.tzinfo:
        raise ValueError("公告抓取时间缺少时区")
    headers = [record for event in piece["data"] if (record := normalize(m, day, event, when))]
    partial = bool(
        piece["truncated"] or len(headers) != len(piece["data"]) or piece["raw"] < piece["total"]
    )
    return _Day(day, piece["fetched"], piece["total"], piece["raw"], partial, headers)


def _replace(con, m, item):
    day = item.day
    when = datetime.fromisoformat(item.fetched)
    last = con.execute(
        "SELECT fetched,loaded FROM filing_sheet WHERE market=? AND notice_day=?", (m, day)
    ).fetchone()
    if last and (
        datetime.fromisoformat(last["fetched"]) > when
        or item.partial
        and last["loaded"] > item.loaded
    ):
        return False
    if not item.partial:
        con.execute("DELETE FROM filing_header WHERE market=? AND notice_day=?", (m, day))
    con.executemany(
        """INSERT INTO filing_header VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)
         ON CONFLICT(market,symbol,number) DO UPDATE SET
            notice_day=excluded.notice_day,displayed=excluded.displayed,
            title=excluded.title,category=excluded.category,
            issuer=excluded.issuer,remote_id=excluded.remote_id,
            level=excluded.level,subject=excluded.subject,link=excluded.link,
            observed=excluded.observed
         WHERE excluded.observed>=filing_header.observed""",
        item.headers,
    )
    con.execute(
        "INSERT OR REPLACE INTO filing_sheet VALUES (?,?,?,?,?,?)",
        (m, day, item.fetched, item.total, item.loaded, int(item.partial)),
    )
    return True


def _commit(con, m, pending):
    if not pending:
        return 0
    changed = 0
    with con:
        con.execute("BEGIN IMMEDIATE")
        for item in pending:
            changed += int(_replace(con, m, item))
    return changed


def sync_index(db, m, *, since="1900-01-01", force=False, check=None):
    """Index bounded groups. Never hold the writer lock during parsing or a progress callback."""
    if m not in MARKETS:
        raise ValueError("市场无效")
    changed = 0
    with db.db() as con:
        rows = con.execute(
            """SELECT r.item,s.fetched,r.updated FROM records r
            LEFT JOIN filing_sheet s ON s.market=r.market AND s.notice_day=r.item
            WHERE r.kind=? AND r.market=? AND r.item>=? ORDER BY r.item DESC""",
            (KIND, m, since),
        ).fetchall()
        if len(rows) > 1:
            # Reopening the last SQLite handle once per day forces a full
            # WAL checkpoint per partition on a large existing database.
            con.execute("PRAGMA cache_size=-65536")
            con.execute("PRAGMA wal_autocheckpoint=16384")
        pending = []
        count = 0
        try:
            for day, fetched, updated in rows:
                if not force and fetched and updated <= fetched:
                    continue
                if check:
                    check()
                row = con.execute(
                    "SELECT payload FROM records WHERE kind=? AND market=? AND item=?",
                    (KIND, m, day),
                ).fetchone()
                if not row:
                    continue
                piece = unpack(row[0])
                if not piece or (not force and piece["fetched"] == fetched):
                    continue
                item = _prepare(m, day, piece)
                del piece
                if pending and (count + len(item.headers) > 12000 or len(pending) >= 12):
                    ready, pending, count = pending, [], 0
                    changed += _commit(con, m, ready)
                    del ready
                pending.append(item)
                count += len(item.headers)
        finally:
            # Flush verified days if a later parse or cancellation stops this run.
            changed += _commit(con, m, pending)
    return changed


def _boundary(text, limit):
    if not text:
        return None
    try:
        dt = date.fromisoformat(text)
        if text != str(dt):
            raise ValueError
    except (TypeError, ValueError) as exc:
        raise ValueError("请输入有效日期") from exc
    return datetime.combine(dt, limit, SHANGHAI)


def _like(q):
    return "%" + q.replace("!", "!!").replace("%", "!%").replace("_", "!_") + "%"


def _matched_page(con, source, params, page, *, keyword):
    """Select only row IDs before fetching the page of larger title records."""
    order = " ORDER BY displayed DESC,number DESC,symbol"
    if not keyword:
        total = con.execute("SELECT COUNT(*) FROM " + source, params).fetchone()[0]
        page = min(page, max(1, (total + PAGE - 1) // PAGE))
        rows = con.execute(
            "SELECT rowid FROM " + source + order + " LIMIT ? OFFSET ?",
            (*params, PAGE, (page - 1) * PAGE),
        )
        return total, page, [r[0] for r in rows]
    # A substring match needs to inspect the title and former issuer name.
    # Repeating this scan for a COUNT and the last page is especially costly
    # for infrequent search terms. Hold at most two pages of IDs at once.
    rows = con.execute("SELECT rowid FROM " + source + order, params)
    selected, last = [], []
    total = pages = 0
    while batch := rows.fetchmany(PAGE):
        total += len(batch)
        pages += 1
        last = batch
        if page == pages:
            selected = batch
    return total, min(page, max(pages, 1)), [r[0] for r in selected or last]


def status(db, m):
    with db.db() as con:
        stats = con.execute(
            """SELECT MIN(notice_day),MAX(notice_day),COUNT(*),SUM(partial),MAX(fetched)
            FROM filing_sheet WHERE market=?""",
            (m,),
        ).fetchone()
        if not stats[2]:
            return None
        lo, hi, n, partial, fetched = stats
        return {
            "from": lo,
            "to": hi,
            "days": n,
            "partial": partial,
            "fetched": fetched,
            "missing": (date.fromisoformat(hi) - date.fromisoformat(lo)).days + 1 - n,
        }


def search(db, state, data, *, now=None):
    now = now or datetime.now(UTC)
    m = state["market"]
    rows = state["rows"]
    symbol = data.get("symbol", "")
    q = data.get("q", "").strip()
    section = data.get("section", "")
    focus = data.get("focus", "")
    try:
        page = int(data.get("page", "1"))
    except (ValueError, TypeError) as exc:
        raise ValueError("页码无效") from exc
    if (
        m not in MARKETS
        or symbol
        and symbol not in rows
        or len(q) > 80
        or "\x00" in q
        or section
        and section not in SECTIONS
        or focus not in ("", "flag", "hold", "watch")
        or not 1 <= page <= 100000
    ):
        raise ValueError("请选择有效的公告检索条件")
    start = _boundary(data.get("start", ""), time.min)
    end = _boundary(data.get("end", ""), time.max)
    if start and end and start > end:
        raise ValueError("结束日不能早于开始日")
    stmt = ["market=?", "displayed<=?", "observed<=?"]
    params = [
        m,
        min(end or now, now).astimezone(SHANGHAI).isoformat(timespec="seconds"),
        now.astimezone(UTC).isoformat(timespec="seconds"),
    ]
    if start:
        stmt.append("displayed>=?")
        params.append(start.isoformat(timespec="seconds"))
    if symbol:
        stmt.append("symbol=?")
        params.append(symbol)
        listed = rows[symbol].get("listed")
        if listed:
            stmt.append("notice_day>=?")
            params.append(listed)
    if section:
        stmt.append("subject=?")
        params.append(section)
    if focus == "flag":
        stmt.append("level!='info'")
    if focus == "hold":
        stmt.append("level='hold'")
    if focus == "watch":
        stmt.append("symbol IN (SELECT symbol FROM watching WHERE market=?)")
        params.append(m)
    names = []
    if q:
        keys = ("title", "category", "issuer", "symbol", "number")
        if not q.isascii():
            # Symbols and provider notice numbers use ASCII only.
            keys = keys[:3]
        if re.search("[A-Za-z]", q):
            search_terms = [k + " LIKE ? ESCAPE '!'" for k in keys]
            params.extend([_like(q)] * len(keys))
        else:
            search_terms = ["instr(" + k + ",?)>0" for k in keys]
            params.extend([q] * len(keys))
        if not symbol:
            # The abbreviated Chinese name may have changed after a filing.
            names = [s for s, r in rows.items() if q.casefold() in r.get("name", "").casefold()]
            if names and len(names) <= 400:
                search_terms.append("symbol IN (" + ",".join("?" for _ in names) + ")")
                params.extend(names)
            elif names:
                search_terms.append("symbol IN (SELECT symbol FROM matched_names)")
        stmt.append("(" + " OR ".join(search_terms) + ")")
    index = "filing_symbol_day" if symbol or focus == "watch" else "filing_filter"
    source = "filing_header INDEXED BY " + index + " WHERE " + " AND ".join(stmt)
    with db.db() as con:
        con.execute("BEGIN")
        if len(names) > 400:
            con.execute("CREATE TEMP TABLE matched_names(symbol TEXT PRIMARY KEY) WITHOUT ROWID")
            con.executemany("INSERT INTO matched_names VALUES(?)", ((s,) for s in names))
        total, page, ids = _matched_page(con, source, params, page, keyword=bool(q))
        items = []
        query = (
            """SELECT symbol,number,notice_day as noticeDay,displayed,observed,
            title,category,issuer,subject,level,link as url FROM filing_header WHERE rowid IN ("""
            + ",".join("?" for _ in ids)
            + ") ORDER BY displayed DESC,number DESC,symbol"
        )
        for record in con.execute(query, ids) if ids else ():
            item = dict(record)
            stock = rows.get(item["symbol"])
            if stock and stock.get("listed") and stock["listed"] > item["noticeDay"]:
                stock = None
            item["name"] = stock["name"] if stock else ""
            items.append(item)
    return {
        "market": m,
        "archive": status(db, m),
        "sections": list(SECTIONS),
        "page": page,
        "size": PAGE,
        "total": total,
        "items": items,
    }


def chart_links(db, market, row, now):
    """For on-chart reference only. Do not pass this archive to the ranking model."""
    limit = 400
    # An older local database can also contain a market-wide time index.
    # Sorting one issuer's small result is cheaper than scanning a year of all filings.
    with db.db() as con:
        result = con.execute(
            """SELECT displayed,notice_day AS noticeDay,title,link AS url,category
            FROM filing_header INDEXED BY filing_symbol_day
            WHERE market=? AND symbol=? AND displayed BETWEEN ? AND ?
            AND observed<=? AND notice_day>=?
            ORDER BY displayed DESC,number DESC LIMIT ?""",
            (
                market,
                row["symbol"],
                (now - timedelta(days=366)).astimezone(SHANGHAI).isoformat(timespec="seconds"),
                now.astimezone(SHANGHAI).isoformat(timespec="seconds"),
                now.astimezone(UTC).isoformat(timespec="seconds"),
                row.get("listed") or "",
                limit,
            ),
        ).fetchall()
    return [dict(x) for x in result]


def main():
    p = argparse.ArgumentParser(description="按名录补历史公告标题，逐日保存，支持续传")
    p.add_argument("--root", type=Path, default=Path("data/studio"))
    p.add_argument("--market", choices=["all", *MARKETS], default="all")
    p.add_argument("--days", type=int, default=180)
    p.add_argument("--through", type=date.fromisoformat, default=datetime.now(SHANGHAI).date())
    p.add_argument("--retry-partial", action="store_true")
    p.add_argument("--fetch", action="store_true")
    args = p.parse_args()
    db = Store(args.root)
    markets = list(MARKETS) if args.market == "all" else [args.market]
    if args.fetch:
        print(capture(db, db, Client(), markets, args.through, args.days, retry=args.retry_partial))

    for m in markets:
        print(m, sync_index(db, m), status(db, m))


if __name__ == "__main__":
    main()
