"""Bounded, dated market disclosure index. A hit can prompt review, silence cannot clear risk."""

from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta
import logging
import math
import re
from urllib.parse import quote

from .events import ANNOUNCE, dedup, evidence
from .markets import SHANGHAI, stamp
from .net import Cancelled, Client, FeedError
from .store import Store

logger = logging.getLogger(__name__)
DAY_LIMIT = 45
LOOKBACK = 7
PAGE_SIZE = 100
LABEL = "东方财富 · 市场公告索引"
ANNOUNCEMENT_TYPE = {"cn": "A", "hk": "H", "us": "U"}


def parse(item, m, lookup, now, *, retained_days=LOOKBACK):
    if not re.fullmatch(r"AN\d+", str(item.get("art_code", ""))):
        return
    try:
        when = datetime.fromisoformat(item["display_time"][:19]).replace(tzinfo=SHANGHAI)
    except (TypeError, ValueError, KeyError):
        return
    if when > now or when < now - timedelta(days=retained_days + 1):
        return
    kind = ANNOUNCEMENT_TYPE[m]
    title = item.get("title_ch") or item.get("title", "")
    category = " ".join(str(v.get("column_name", "")) for v in item.get("columns") or [])
    if m == "us" and re.search(r"Options|Contract Adjustment", category, re.I):
        return
    for company in item.get("codes") or []:
        raw = company.get("stock_code", "")
        key = raw.replace("_", ".") if m == "us" else raw
        if key not in lookup or kind not in str(company.get("ann_type", "")).split(","):
            continue
        url = f"https://data.eastmoney.com/notices/detail/{quote(raw, safe='')}/{item['art_code']}.html"
        event = evidence(
            title, url, when, "东方财富 · 公告", "filing", now, code=lookup[key], extra=category
        )
        if event:
            # The platform may assign an earlier business date to a filing.
            # Keep both dates and never substitute the business date for availability.
            event["noticeDay"] = str(item.get("notice_date") or "")[:10]
            event["filingId"] = item["art_code"]
            event["issuerName"] = str(company.get("short_name") or "")[:100]
            event["securityId"] = str(company.get("inner_code") or "")[:40]
            yield event


def get_day(client: Client, m, lookup, now, day, *, retained_days=LOOKBACK, page_limit=DAY_LIMIT):
    seen = set()
    items = []
    for i in range(1, page_limit + 1):
        params = {
            "ann_type": ANNOUNCEMENT_TYPE[m],
            "sr": -1,
            "page_size": PAGE_SIZE,
            "page_index": i,
            "client_source": "web",
            "begin_time": str(day),
            "end_time": str(day),
        }
        response = client.json(
            ANNOUNCE, params=params, gap=1.25 if retained_days > LOOKBACK else 1.05, timeout=15
        )["data"]
        total = int(response["total_hits"])
        batch = response.get("list") or []
        if (
            total < 0
            or int(response["page_index"]) != i
            or (not batch and total > (i - 1) * PAGE_SIZE)
        ):
            raise FeedError("市场公告索引缺页")
        for item in batch:
            if (item.get("notice_date") or "")[:10] != str(day):
                raise FeedError("市场公告未按指定日期返回")
            if item["art_code"] not in seen:
                items.extend(parse(item, m, lookup, now, retained_days=retained_days))
                seen.add(item["art_code"])
        if i >= math.ceil(total / PAGE_SIZE):
            return {
                "fetched": stamp(),
                "data": items,
                "raw": len(seen),
                "total": total,
                "truncated": len(seen) < total,
            }
    return {"fetched": stamp(), "data": items, "raw": len(seen), "total": total, "truncated": True}


def collect(db: Store, client: Client, m, rows, now, *, offline=False, refresh=False):
    if m not in ANNOUNCEMENT_TYPE:
        raise ValueError("未知市场")
    lookup = {(s.split(".")[0] if m in {"cn", "hk"} else s): s for s in rows}
    today = now.astimezone(SHANGHAI).date()
    events = defaultdict(list)
    fetched = []
    live = False
    partial = 0
    for lag in range(LOOKBACK):
        client.check()
        client.report(m, "bulletins", lag, LOOKBACK)
        day = today - timedelta(days=lag)
        piece = db.get("notice_day", m, str(day))
        # The vendor assigns some notices to the prior business date. Recheck the latest dates.
        ttl = timedelta(hours=(0.25 if refresh else 4) if lag <= 1 else 24)
        if not offline and (piece is None or now - datetime.fromisoformat(piece["fetched"]) >= ttl):
            try:
                new = get_day(client, m, lookup, now, day)
                if piece and new["raw"] < piece["raw"] * 0.9:
                    raise FeedError("公告覆盖骤降")
                client.check()
                db.put("notice_day", m, new, str(day))
                piece = new
                live = True
            except Cancelled:
                raise
            except Exception as exc:
                partial += 1
                logger.info("公告 %s %s: %s", m, day, type(exc).__name__)
        if not piece:
            continue
        fetched.append(piece["fetched"])
        partial += int(piece["truncated"])
        for item in piece["data"]:
            visible = datetime.fromisoformat(item["published"])
            if now - timedelta(days=LOOKBACK) <= visible <= now and item["symbol"] in rows:
                events[item["symbol"]].append(item)
    client.report(m, "bulletins", LOOKBACK, LOOKBACK)
    from .notice_history import sync_index

    sync_index(db, m, since=str(today - timedelta(days=LOOKBACK - 1)), check=client.check)
    state = (
        "failed"
        if not fetched
        else "fallback"
        if partial or len(fetched) < LOOKBACK
        else "ok"
        if live
        else "cached"
    )
    data = {s: dedup(batch, limit=100) for s, batch in events.items()}
    meta = {
        "name": LABEL + " · 近 7 日",
        "url": "https://data.eastmoney.com/notices/",
        "fetched": max(fetched, default=None),
        "state": state,
        "kind": "exchange",
        "count": len(data),
        "pagesIncomplete": partial,
        "days": len(fetched),
        "daysExpected": LOOKBACK,
    }
    return data, meta
