"""Local F10 archive, deliberately separate from the dated research sample.

Current financial feeds reflect restatements. An announcement on the same
period is useful evidence but doesn't date every number in the feed.
"""

from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import date, datetime, timedelta
from itertools import chain
from pathlib import Path

from .fundamentals import _other, _us_financials
from . import hk_archive, hk_results
from .markets import MARKETS, stamp
from .net import Client, FeedError
from .store import Store, pack, unpack
from .evidence_archive import BOOK as PUBLISHED, OWNERSHIP, SOURCES, eligible

BOOK = "financial_books"
INDEX = "financial_index"
RECENT = "financial_retained"
FIELDS = (
    "sales",
    "profit",
    "salesYoY",
    "profitYoY",
    "roe",
    "eps",
    "cashPerShare",
    "grossMargin",
    "netMargin",
    "debt",
)
META = (
    "orgCode",
    "period",
    "periodType",
    "start",
    "fiscalEnd",
    "kind",
    "ccy",
    "published",
    "updated",
    "effective",
    "observed",
)
KINDS = {"年报", "累计", "单季"}


def _valid(record, through):
    if not record or record.get("kind") not in KINDS:
        return False
    try:
        end = date.fromisoformat(record["period"])
        dates = [
            date.fromisoformat(record[k])
            for k in ("published", "updated", "effective")
            if record.get(k)
        ]
        start = date.fromisoformat(record["start"]) if record.get("start") else end
    except (KeyError, TypeError, ValueError):
        return False
    return start <= end <= through and all(end <= dt <= through for dt in dates)


def _trim(record):
    return {k: record[k] for k in (*META, *FIELDS) if record.get(k) is not None}


def capture_year(db: Store, client: Client, m: str, year: int, today: date, *, force=False):
    """Supplement HK periods and US fiscal years. Never write to dated_reports."""
    if m not in {"hk", "us"} or not 1990 <= year <= today.year:
        raise ValueError("不支持的市场或财年")
    start, stop = date(year, 1, 1), date(year + 1, 1, 1)
    old = db.get(BOOK, m, str(year))
    if old and not force and (year < today.year - 1 or old["observed"][:10] >= str(today)):
        return sum(map(len, old["data"].values()))
    records = _other(client, m, today, start=start, end=stop, annual_only=m == "us")
    if m == "us":
        records = chain(
            records, _us_financials(client, today, start=start, end=stop, annual_only=True)
        )
    output = defaultdict(dict)
    for code, r in records:
        if not _valid(r, today) or r["period"][:4] != str(year):
            continue
        if m == "us" and (r["kind"] != "年报" or not r.get("published")):
            continue
        if not any(r.get(f) is not None for f in FIELDS):
            continue
        bucket = output[code]
        key = (r["period"], r["kind"])
        if key not in bucket or (r.get("published") or "") > (bucket[key].get("published") or ""):
            bucket[key] = _trim(r)
    if len(output) < 50 or (old and len(output) < 0.75 * len(old["data"])):
        raise FeedError(f"{year} 财务历史过少，保留旧记录")
    client.check()
    book = {code: list(b.values()) for code, b in output.items()}
    db.put(BOOK, m, {"observed": stamp(), "data": book}, str(year))
    return sum(map(len, book.values()))


def retain_previous(db, m, old, fresh):
    """Keep prior known periods as a normal data refresh rolls forward."""
    now = stamp()
    entries = []
    for code, r in old.items():
        if not r or not r.get("period") or not r.get("kind"):
            continue
        current = fresh.get(code) or {}
        if (r["period"], r["kind"]) == (current.get("period"), current.get("kind")):
            continue
        key = code + ":" + r["period"] + ":" + r["kind"]
        entries.append((RECENT, m, key, now, pack(_trim(r))))
    if entries:
        with db.db() as con:
            con.executemany("INSERT OR REPLACE INTO records VALUES(?,?,?,?,?)", entries)


def build(db: Store, m: str):
    """Transpose quarterly archives once. Opening F10 reads a single ticker."""
    by_symbol = defaultdict(dict)
    with db.db() as con:
        sources = con.execute(
            "SELECT kind,item FROM records WHERE market=? AND kind IN (?,?) ORDER BY kind,item",
            (m, BOOK, "dated_reports"),
        ).fetchall()
    if not sources:
        return {}
    for kind, item in sources:
        book = db.get(kind, m, item)
        for code, records in book["data"].items():
            for record in records if kind == BOOK else [records]:
                if record.get("period") and record.get("kind"):
                    entry = {**_trim(record), "observed": book.get("observed", "")}
                    by_symbol[code][record["period"], record["kind"]] = entry
    if not by_symbol:
        return {}
    indexed = []
    periods = set()
    count = 0
    now = stamp()
    for code, table in by_symbol.items():
        count += len(table)
        periods.update(period for period, _ in table)
        indexed.append((INDEX, m, code, now, pack([table[k] for k in sorted(table)])))
    summary = {
        "from": min(periods),
        "to": max(periods),
        "symbols": len(indexed),
        "records": count,
        "built": now,
    }
    with db.db() as con:
        con.execute("DELETE FROM records WHERE kind=? AND market=?", (INDEX, m))
        con.executemany("INSERT INTO records VALUES(?,?,?,?,?)", indexed)
        con.execute(
            "INSERT OR REPLACE INTO records VALUES(?,?,?,?,?)", (INDEX, m, "", now, pack(summary))
        )
    return summary


def link_hk(db, client, rows, codes, year, now, *, force=False):
    """Keep an independent notice for reading only. Do not date the indicators."""
    book = db.get(BOOK, "hk", str(year))
    if not book:
        raise ValueError("请先补充这一年的港股财报")
    pending = defaultdict(list)
    today = now.astimezone(MARKETS["hk"].tz).date()
    cache = {}
    with db.db() as con:
        for k, blob in con.execute(
            "SELECT item,payload FROM records WHERE kind=? AND market='hk' AND item LIKE ?",
            (hk_results.KEY, f"%:{year}-%"),
        ):
            cache[k] = unpack(blob)
    total = matched = failed = 0
    for code in sorted(set(codes) & rows.keys() & book["data"].keys()):
        listing = rows[code].get("listed") or ""
        if not listing:
            continue
        for r in book["data"][code]:
            if not hk_results.standard_report(r) or not listing <= r["period"] < str(today):
                continue
            total += 1
            period = r["period"]
            old = cache.get(code + ":" + period)
            if (
                old
                and not force
                and (
                    old.get("item")
                    or (
                        old.get("archiveLookup")
                        and old["fetched"][:10] >= str(today - timedelta(days=7))
                    )
                )
            ):
                matched += int(bool(old.get("item")))
                continue
            pending[period].append(code)
    for period, items in sorted(pending.items(), reverse=True):
        batches = [items[i : i + 3] for i in range(0, len(items), 3)]
        for batch in batches:
            try:
                budget = 16 if len(batch) == 1 else 4
                found = hk_results.fetch(
                    client, period, batch, now, iter(range(1, budget + 1)), archival=True
                )
            except (FeedError, ValueError, KeyError, TypeError):
                if client.blocked:
                    raise
                if len(batch) > 1:
                    batches.extend([s] for s in batch)
                    continue
                failed += len(batch)
                continue
            client.check()
            for code in batch:
                item = found.get(code)
                db.put(
                    hk_results.KEY,
                    "hk",
                    {"fetched": stamp(), "item": item, "archiveLookup": True},
                    code + ":" + period,
                )
                matched += int(bool(item))
    return {"requested": total, "matched": matched, "failed": failed}


def _matched(entries, row, today):
    listing = row.get("listed") or ""
    cik = row.get("cik")
    return [
        entry
        for entry in entries
        if (not cik or not entry.get("cik") or cik == entry["cik"])
        and eligible(today, entry, listing)
    ]


def chart_releases(db: Store, m, row, today):
    """Only include filings with an observed disclosure date, never period ends."""
    symbol = row["symbol"]
    extra = db.archive_items(m, symbol, [PUBLISHED])
    entries = _matched(extra.get((PUBLISHED, symbol), []), row, today)
    source = extra.get((PUBLISHED, ""), {}).get("source", "")
    keys = ("period", "published", "effective", "quarters", "form", "salesYoY", "profitYoY", "url")
    return [
        {**{key: entry[key] for key in keys if key in entry}, "source": source} for entry in entries
    ]


def timeline(db: Store, state, symbol: str, *, today=None):
    if not symbol or symbol not in state["rows"]:
        raise ValueError("找不到证券")
    m = state["market"]
    row = state["rows"][symbol]
    today = today or datetime.now(MARKETS[m].tz).date()
    records = db.get(INDEX, m, symbol, default=[])
    units = db.get(hk_archive.CCY, "hk", symbol, default={}) if m == "hk" else {}
    announcements = {}
    with db.db() as con:
        tail = con.execute(
            "SELECT payload FROM records WHERE kind=? AND market=? AND item>=? AND item<? ORDER BY item",
            (RECENT, m, symbol + ":", symbol + ";"),
        )
        records.extend(unpack(r[0]) for r in tail)
        if m == "hk":
            for k, payload in con.execute(
                "SELECT item,payload FROM records WHERE kind=? AND market='hk' AND item>=? AND item<?",
                (hk_results.KEY, symbol + ":", symbol + ";"),
            ):
                announcements[k.split(":")[-1]] = unpack(payload).get("item")
    records.append(row.get("report"))
    listing = row.get("listed") or ""
    owner = row.get("issuerKey") or ""
    output = {}
    excluded = 0
    for r in records:
        if not _valid(r, today):
            continue
        if (listing and r["period"] < listing) or (
            owner and r.get("orgCode") and owner != "em:" + str(r["orgCode"])
        ):
            excluded += 1
            continue
        record = _trim(r)
        if m == "hk":
            record = hk_archive.normalized(record, units)
        if m == "cn" and r["period"].endswith("-12-31") and r["kind"] == "累计":
            record["kind"] = "年报"
        notice = announcements.get(r["period"])
        if (
            notice
            and notice["symbol"] == symbol
            and hk_results.standard_report(r)
            and r["period"] < notice["day"] <= str(today)
        ):
            record["resultsNotice"] = notice
        key = (record["period"], record["kind"])
        output[key] = record
    result = [output[key] for key in sorted(output, reverse=True)]
    kinds = (PUBLISHED, OWNERSHIP) if m == "us" else (PUBLISHED,)
    extra = db.archive_items(m, symbol, kinds)

    def current(entry):
        return (entry.get("published") or "") <= str(today) and (
            not row.get("cik") or not entry.get("cik") or row["cik"] == entry["cik"]
        )

    matched = _matched(extra.get((PUBLISHED, symbol), []), row, today)
    ownership = [
        x
        for x in extra.get((OWNERSHIP, symbol), [])
        if current(x) and (not listing or x["period"] >= listing)
    ]
    return {
        "id": state["id"],
        "symbol": symbol,
        "periods": result,
        "excluded": excluded,
        "issuerMatched": bool(owner and result and all(r.get("orgCode") for r in result)),
        "archive": {
            "matched": matched[::-1],
            "info": extra.get((PUBLISHED, "")),
            "link": SOURCES[m][1],
            "ownership": ownership[::-1],
            "ownershipInfo": extra.get((OWNERSHIP, "")),
        },
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, default=Path("data/studio"))
    parser.add_argument("--market", choices=[*MARKETS, "all"], default="all")
    parser.add_argument("--fetch", action="store_true", help="补取港股历期和美股年报")
    scope = parser.add_mutually_exclusive_group()
    scope.add_argument("--link-hk", action="store_true", help="补查本地恒指月度名单中的业绩公告")
    scope.add_argument(
        "--link-all-hk", action="store_true", help="补查所有可核对上市日期的港股业绩公告"
    )
    parser.add_argument("--since", type=int, default=2010)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    db, client = Store(args.data), Client()
    for m in MARKETS if args.market == "all" else [args.market]:
        if args.fetch and m in ("hk", "us"):
            day = datetime.now(MARKETS[m].tz).date()
            for year in range(day.year, args.since - 1, -1):
                try:
                    print(
                        m,
                        year,
                        capture_year(db, client, m, year, day, force=args.force),
                        flush=True,
                    )
                except FeedError as exc:
                    print(m, year, exc, flush=True)
                    if client.blocked:
                        break
        if m == "hk" and (args.link_hk or args.link_all_hk):
            snapshot = db.latest("hk")
            if not snapshot:
                parser.error("缺少港股行情")
            rows = snapshot["rows"]
            with db.db() as con:
                codes = (
                    set(rows)
                    if args.link_all_hk
                    else {
                        s
                        for row in con.execute(
                            "SELECT payload FROM records WHERE kind='monthly_list' AND market='hk'"
                        )
                        for s in unpack(row[0])["members"]
                    }
                )
            if not codes:
                parser.error("缺少港股行情或恒指月度成分名单")
            now = datetime.now(MARKETS["hk"].tz)
            for year in range(now.year, args.since - 1, -1):
                if db.updated(BOOK, "hk", str(year)):
                    print(
                        m,
                        year,
                        link_hk(db, client, rows, codes, year, now, force=args.force),
                        flush=True,
                    )
        print(m, build(db, m), flush=True)


if __name__ == "__main__":
    main()
