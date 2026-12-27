"""Public trading disclosures for manual review only, isolated from stock signals.

Store a revision per disclosure date using the same batched files as financing statistics.
A snapshot pins a revision ceiling. Company names and dates in records retain their original
meaning: the last trading day of a multi-session report, a holdings date or a filing date.
"""

from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import date, datetime, timedelta
import json
import logging
import math
from pathlib import Path
import re

from . import activity, evidence_archive as evidence
from .fundamentals import CN_DC
from .markets import MARKETS, UTC
from .net import Cancelled, Client, FeedError
from .store import Store

log = logging.getLogger(__name__)
NAMES = {
    "cn": "东方财富 · 沪深北龙虎榜",
    "hk": "东方财富 · 港股通持股",
    "us": "SEC · Form 4 买卖申报",
}
LINKS = {
    "cn": "https://data.eastmoney.com/stock/tradedetail.html",
    "hk": "https://data.eastmoney.com/hsgtcg/StockStatistics.html?tab=3",
    "us": "https://www.sec.gov/data-research/sec-markets-data/insider-transactions-data-sets",
}
REPORTS = {"cn": "RPT_DAILYBILLBOARD_DETAILSNEW", "hk": "RPT_MUTUAL_STOCK_HOLDRANKS"}
ORDER = {"cn": "TRADE_DATE,TRADE_ID", "hk": "TRADE_DATE,SECUCODE,MUTUAL_TYPE"}
FIELDS = {
    "cn": "TRADE_DATE,SECUCODE,SECURITY_NAME_ABBR,SECURITY_TYPE_CODE,EXPLANATION,TRADE_ID,BILLBOARD_BUY_AMT,BILLBOARD_SELL_AMT,BILLBOARD_NET_AMT,CHANGE_RATE,CLOSE_PRICE,TRADE_MARKET",
    "hk": "TRADE_DATE,HOLD_DATE,SECUCODE,MUTUAL_TYPE,INTERVAL_TYPE,SECURITY_NAME,HOLD_SHARES,HOLD_SHARES_CHANGE,HOLD_SHARES_RATIO,CLOSE_PRICE",
}
PAGE_SIZE = 500
TYPES = re.compile(r"(?:(?:60|68)\d{4}\.SH|(?:00|30)\d{4}\.SZ|(?:4|8|9)\d{5}\.BJ)")


def namespace(m):
    return "disclosure_v1_" + m


def number(raw, *, signed=False):
    if raw in (None, "", "-"):
        return None
    value = float(raw)
    if not math.isfinite(value) or not signed and value < 0:
        raise FeedError("金额或数量异常")
    return value


def fetch(client, m, start, end, *, max_pages=50):
    """Read a bounded window. Reject incomplete pages and changes during pagination."""
    where = f"(TRADE_DATE>='{start}')(TRADE_DATE<='{end}')"
    keys = ORDER[m].split(",")
    seen = set()
    rows = []
    total = 0
    for i in range(1, max_pages + 1):
        client.check()
        raw = client.json(
            CN_DC,
            params={
                "reportName": REPORTS[m],
                "columns": FIELDS[m],
                "pageSize": PAGE_SIZE,
                "pageNumber": i,
                "sortColumns": ORDER[m],
                "sortTypes": ",".join(["-1"] * len(keys)),
                "source": "WEB",
                "client": "WEB",
                "filter": where,
            },
            gap=1.6,
            timeout=24,
        )
        if not raw.get("success") or not raw.get("result"):
            if i == 1 and (raw.get("code") == 9201 or raw.get("message") == "返回数据为空"):
                return []
            raise FeedError("未取得完整披露记录")
        result = raw["result"]
        if i == 1:
            total = int(result["count"])
        pages = int(result["pages"])
        if (
            total != int(result["count"])
            or pages != math.ceil(total / PAGE_SIZE)
            or pages > max_pages
        ):
            raise FeedError("披露页数或总数已变，请稍后重试")
        for x in result["data"]:
            day = date.fromisoformat(x["TRADE_DATE"][:10])
            key = tuple(x[k] for k in keys)
            if not start <= day <= end or key in seen:
                raise FeedError("披露日期越界或键值重复")
            rows.append(x)
            seen.add(key)
        if i == pages and total == len(rows):
            return rows
        if len(rows) != i * PAGE_SIZE:
            break
    raise FeedError("披露文件未完整下载")


def china(row):
    if row.get("SECURITY_TYPE_CODE") != "058001001" or not TYPES.fullmatch(row["SECUCODE"]):
        return None
    buy = number(row.get("BILLBOARD_BUY_AMT"))
    sell = number(row.get("BILLBOARD_SELL_AMT"))
    net = number(row.get("BILLBOARD_NET_AMT"), signed=True)
    if buy is None or sell is None:
        net = None
    elif net is not None and abs(buy - sell - net) > max(101, max(buy, sell) * 0.0001):
        net = None
    # Never sum overlapping one-day and multi-day events or import future-return columns.
    return {
        "name": str(row.get("SECURITY_NAME_ABBR") or "")[:45],
        "reason": str(row.get("EXPLANATION") or "原因待核")[:255],
        "buy": buy,
        "sell": sell,
        "net": net,
        "record": int(row["TRADE_ID"]),
    }


def hongkong(row, day):
    if (
        row["MUTUAL_TYPE"] not in {"002", "004"}
        or str(row["INTERVAL_TYPE"]) != "1"
        or not re.fullmatch(r"\d{5}\.HK", row["SECUCODE"])
        or row["HOLD_DATE"][:10] != day
    ):
        return None
    shares = number(row.get("HOLD_SHARES"))
    delta = number(row.get("HOLD_SHARES_CHANGE"), signed=True)
    ratio = number(row.get("HOLD_SHARES_RATIO"))
    if shares is None or not shares.is_integer():
        return None
    return {
        "name": str(row.get("SECURITY_NAME") or "")[:45],
        "shares": shares,
        "delta": delta,
        "ratio": ratio / 100 if ratio is not None and ratio <= 100 else None,
    }


def grouped(m, rows):
    dates = defaultdict(lambda: defaultdict(list))
    seen = set()
    for row in rows:
        symbol = row["SECUCODE"]
        day = str(date.fromisoformat(row["TRADE_DATE"][:10]))
        event = china(row) if m == "cn" else hongkong(row, day)
        if event is None:
            continue
        key = tuple(row[k] for k in ORDER[m].split(","))
        if key in seen:
            raise FeedError("披露主键重复")
        seen.add(key)
        events = dates[day][symbol]
        if m == "hk" and events:
            # North/South routes can publish the same consolidated share balance. Never add them.
            if event != events[0]:
                del dates[day][symbol]
            continue
        events.append(event)
    for codes in dates.values():
        for items in codes.values():
            if m == "cn":
                items.sort(key=lambda x: x["record"])
    return dates


def write(db, m, dates):
    keys = sorted(d for d, v in dates.items() if v)
    with db.db() as con:
        con.execute("PRAGMA cache_size=-16384")
        for i in range(0, len(keys), 48):
            con.execute("BEGIN IMMEDIATE")
            for d in keys[i : i + 48]:
                activity.save_sheet(con, namespace(m), d, LINKS[m], dates[d])
            con.commit()
    return len(keys)


def index_filings(db, tape, rows, through):
    """Build filing-date browsing keys after an explicit SEC archive import."""
    dates = defaultdict(lambda: defaultdict(list))
    summary = tape.get(evidence.OWNERSHIP, "us")
    if not summary:
        raise FeedError("缺少本机 Form 4 档案")
    for code, items in evidence.collection(tape, "us", rows, kind=evidence.OWNERSHIP):
        row = rows[code]
        for item in items:
            day = item["published"]
            # The original archive requires a unique SEC ticker/CIK pair. A second,
            # optional directory identifier must not contradict the filing.
            if row.get("cik") and item["cik"] != row["cik"]:
                continue
            when = date.fromisoformat(item["period"])
            if not when <= date.fromisoformat(day) <= through or (
                row.get("listed") and item["period"] < row["listed"]
            ):
                continue
            match = re.search(r"/(\d{10}-\d{2}-\d{6})-index\.html$", item["url"])
            qty = number(item["shares"])
            if not match or not qty or item["side"] not in {"P", "S"}:
                continue
            owner = row.get("issuerKey") or row.get("english") or row["name"]
            dates[day][code].append(
                [item["period"], item["side"], qty, match.group(1), item["cik"], owner]
            )
    for data in dates.values():
        for events in data.values():
            events.sort()
    count = write(db, "us", dates)
    db.put("indexed_form4_v1", "us", {"built": summary["built"], "days": count})
    return count


def describe(db, m, through):
    """Pin the last committed revision. New daily imports cannot change this snapshot."""
    with db.db() as con:
        row = con.execute(
            """
        SELECT MAX(id),MIN(day),MAX(day),COUNT(*),SUM(total) FROM activity_sheet
        WHERE id IN (SELECT MAX(id) FROM activity_sheet WHERE market=? AND day<=? GROUP BY day)
        """,
            (namespace(m), str(through)),
        ).fetchone()
        if not row[0]:
            return None
        latest = con.execute(
            "SELECT fetched,total FROM activity_sheet WHERE market=? AND day=? AND id<=? ORDER BY id DESC LIMIT 1",
            (namespace(m), row[2], row[0]),
        ).fetchone()
    return {
        "ceiling": row[0],
        "from": row[1],
        "to": row[2],
        "days": row[3],
        "observations": row[4],
        "fetched": latest[0],
        "total": latest[1],
    }


def collect(db, client, m, day, now, *, offline, refresh):
    checked = False
    failure = False
    if m != "us" and not offline:
        prior = db.updated("disclosure_check_v1", m)
        if not prior or not timedelta(0) <= now - datetime.fromisoformat(prior) < timedelta(
            minutes=20 if refresh else 120
        ):
            try:
                prior = describe(db, m, day)
                start = day - timedelta(days=6 if m == "cn" else 3)
                if prior:
                    last = date.fromisoformat(prior["to"])
                    start = (
                        max(day - timedelta(days=12), min(start, last)) if last < start else last
                    )
                rows = fetch(client, m, start, day)
                checked = bool(write(db, m, grouped(m, rows)))
                if checked:
                    db.put("disclosure_check_v1", m, {"asOf": str(day)})
                else:
                    failure = True
            except Cancelled:
                raise
            except Exception as exc:
                failure = True
                log.info("Supplemental file unavailable: %s %s", m, type(exc).__name__)
    info = describe(db, m, day)
    if not info and (offline or m == "us"):
        return None, None
    current = "ok" if checked else "cached"
    if not info:
        current = "failed"
    elif m != "us" and date.fromisoformat(info["to"]) < day - timedelta(days=6):
        current = "expired"
    elif failure:
        current = "fallback"
    summary = info or {}
    return info, {
        "name": NAMES[m],
        "kind": "disclosure",
        "url": LINKS[m],
        "state": current,
        "count": summary.get("total", 0),
        "date": summary.get("to", ""),
        "fetched": summary.get("fetched", ""),
    }


def display(m, code, when, items, row):
    if m == "us":
        valid = [
            (day, side, qty, document, cik)
            for day, side, qty, document, cik, owner in items
            if row
            and (
                row["cik"] == cik
                if row.get("cik")
                else owner == (row.get("issuerKey") or row.get("english") or row["name"])
            )
            and (not row.get("listed") or day >= row["listed"])
        ]
        return [
            {
                "symbol": code,
                "name": row["name"],
                "day": when,
                "period": d,
                "side": side,
                "shares": qty,
                "url": evidence.filing_url(cik, doc),
                "lookup": True,
            }
            for d, side, qty, doc, cik in valid
        ]
    return [
        {
            "symbol": code,
            "day": when,
            **entry,
            "lookup": bool(row and (not row.get("listed") or row["listed"] <= when)),
        }
        for entry in items
    ]


def read(db, snapshot, *, symbol="", day=""):
    """A global table retains historical names. Code lookups exclude pre-listing observations."""
    m = snapshot["market"]
    rows = snapshot["rows"]
    if symbol and symbol not in rows:
        raise ValueError("找不到该市场的股票")
    info = snapshot.get("disclosures")
    result = {
        "id": snapshot["id"],
        "market": m,
        "through": snapshot["asOf"],
        "day": "",
        "source": NAMES[m],
        "url": LINKS[m],
        "dates": [],
        "items": [],
        "fetched": "",
    }
    if not info:
        return result
    with db.db() as con:
        dates = con.execute(
            """SELECT day,MAX(id) AS id FROM activity_sheet
        WHERE market=? AND day<=? AND id<=? GROUP BY day ORDER BY day DESC
        """,
            (namespace(m), snapshot["asOf"], info["ceiling"]),
        ).fetchall()
        if not dates:
            return result
        table = dict(dates)
        if day and day not in table:
            raise ValueError("日期未收录")
        selected = day or dates[0][0]
        if symbol:
            saved = con.execute(
                """SELECT h.day,l.symbol,l.numbers FROM activity_sheet h
                JOIN activity_line l ON l.sheet=h.id AND l.symbol=?
                WHERE h.id IN (SELECT MAX(id) FROM activity_sheet
                WHERE market=? AND day<=? AND id<=? GROUP BY day)
                ORDER BY h.day DESC""",
                (symbol, namespace(m), selected, info["ceiling"]),
            ).fetchall()
        else:
            result["dates"] = list(table)
            saved = con.execute(
                "SELECT ? AS day,symbol,numbers FROM activity_line WHERE sheet=?",
                (selected, table[selected]),
            ).fetchall()
        result["fetched"] = con.execute(
            "SELECT fetched FROM activity_sheet WHERE id=?", (table[selected],)
        ).fetchone()[0]
    result["day"] = selected
    for when, code, payload in saved:
        for item in display(m, code, when, json.loads(payload), rows.get(code)):
            if not symbol or item["lookup"]:
                result["items"].append(item)
    return result


def main():
    parser = argparse.ArgumentParser(
        description="补充龙虎榜、港股通持股或索引已有 SEC Form 4，更新软件后查看"
    )
    parser.add_argument("--root", type=Path, default=Path("data/studio"))
    parser.add_argument("--market", choices=list(MARKETS), required=True)
    parser.add_argument("--since", type=date.fromisoformat)
    args = parser.parse_args()
    db = Store(args.root)
    m = args.market
    state = db.latest(m)
    if not state:
        parser.error("请先更新市场行情")
    end = min(date.fromisoformat(state["asOf"]), MARKETS[m].completed(datetime.now(UTC)))
    if m == "us":
        index_filings(db, Store(args.root / "history"), state["rows"], end)
    else:
        start = args.since or end - timedelta(days=31)
        if start > end or start < date(1990, 1, 1):
            parser.error("起始日不在可查询范围")
        client = Client()
        while end >= start:
            begin = max(start, end - timedelta(days=9 if m == "hk" else 89))
            saved = write(db, m, grouped(m, fetch(client, m, begin, end, max_pages=120)))
            print(m, begin, end, saved, flush=True)
            end = begin - timedelta(days=1)
    print(describe(db, m, state["asOf"]))


if __name__ == "__main__":
    main()
