"""Match dated Hong Kong results announcements without backdating financial indicators."""

from collections import defaultdict
from datetime import date, datetime, timedelta
import logging
import math
import re
import unicodedata

from .events import ANNOUNCE, evidence
from .markets import SHANGHAI, stamp
from .net import Cancelled, FeedError
from .store import unpack

log = logging.getLogger(__name__)
# No inference from a quarter end alone. Issuer, report kind, period and title must agree.
KINDS = {
    "03-31": ("一季报", "季度業績", r"第?[一1]季"),
    "06-30": ("中报", "中期業績", r"中期|半年度|上半年"),
    "09-30": ("三季报", "季度業績", r"第?[三3]季"),
    "12-31": ("年报", "末期業績", r"全年|年度|末期"),
}
EXCLUDE = re.compile(
    "董事[会會]|附[属屬]公司|延期|延[迟遲]|推[迟遲]|更正|修[订訂]|澄清|[补補]充|"
    "[预預][告警]|盈[利余餘][预預]|盈警|海外[监監]管|[财財][务務][报報]表[变變]更"
)
DIGITS = str.maketrans("〇○零一二三四五六七八九", "000123456789")
KEY = "hk_results_v1"
LABEL = "东方财富 · 港股业绩公告核对"
MAX_REQUESTS = 28


def standard_report(report):
    period = report.get("period") or ""
    year = period[:4]
    kind = KINDS.get(period[5:])
    return bool(
        kind
        and re.fullmatch(r"20\d\d-\d\d-\d\d", period)
        and report.get("fiscalEnd") == "12-31"
        and report.get("start") == year + "-01-01"
        and report.get("periodType") == year + "年" + kind[0]
    )


def matches(period: str, title: str, category: str) -> bool:
    kind = KINDS.get(period[5:])
    if not kind or kind[1] not in category.split() or EXCLUDE.search(category + title):
        return False
    text = re.sub(r"\s+", "", unicodedata.normalize("NFKC", title))
    text = text.replace("三十日", "30日").replace("三十一日", "31日").replace("十二月", "12月")
    text = text.translate(DIGITS)
    day = date.fromisoformat(period)
    dates = re.findall(r"(20\d\d)年(\d{1,2})月(\d{1,2})日", text)
    if dates:
        return {(int(y), int(m), int(d)) for y, m, d in dates} == {(day.year, day.month, day.day)}
    return set(re.findall(r"20\d\d(?=年)", text)) == {str(day.year)} and bool(
        re.search(kind[2], text)
    )


def parse(row, codes, period, now, *, archival=False):
    key = row.get("art_code") or ""
    if not re.fullmatch("AN[0-9]+", key):
        return None
    members = {
        c.get("stock_code")
        for c in row.get("codes") or []
        if "H" in str(c.get("ann_type", "")).split(",")
    }
    if len(members) != 1 or next(iter(members)) not in codes:
        return None
    code = next(iter(members))
    title = row.get("title_ch") or row.get("title") or ""
    category = " ".join(v.get("column_name") or "" for v in row.get("columns") or [])
    if not matches(period, title, category):
        return None
    date_only = archival and not row.get("display_time")
    try:
        if date_only:
            # Older source rows retain the notice day but not the publication
            # time. Keep only the date, and only for historical F10 links.
            when = date.fromisoformat(row["notice_date"][:10])
            if when >= now.astimezone(SHANGHAI).date() - timedelta(days=305):
                return None
            event = datetime.combine(when, datetime.min.time(), SHANGHAI)
        else:
            event = datetime.fromisoformat(row["display_time"][:19]).replace(tzinfo=SHANGHAI)
    except (KeyError, TypeError, ValueError):
        return None
    day = event.date()
    if not date.fromisoformat(period) < day <= date.fromisoformat(period) + timedelta(days=120):
        return None
    if str(day) != (row.get("notice_date") or "")[:10]:
        return None
    item = evidence(
        title,
        f"https://data.eastmoney.com/notices/detail/{code}/{key}.html",
        event,
        "东方财富 · 业绩公告",
        "filing",
        now,
        code=codes[code],
        extra=category,
        precision="date" if date_only else "time",
    )
    return {**item, "published": str(day)} if date_only and item else item


def fetch(client, period, symbols, now, budget, *, archival=False):
    codes = {s[:5]: s for s in symbols}
    start = date.fromisoformat(period)
    end = min(start + timedelta(days=120), now.astimezone(SHANGHAI).date())
    found = defaultdict(dict)
    seen = set()
    expected = None
    # A takeover can generate over a thousand dealing disclosures in a single
    # interval. Only expand an isolated historical lookup, still within budget.
    maximum = 16 if archival and len(symbols) == 1 else 4
    for page in range(1, maximum + 1):
        client.check()
        if not next(budget, None):
            raise FeedError("本次业绩公告核对已达上限")
        params = dict(
            ann_type="H",
            sr=-1,
            page_size=100,
            page_index=page,
            client_source="web",
            stock_list=",".join(codes),
            begin_time=str(start + timedelta(days=1)),
            end_time=str(end),
        )
        data = client.json(ANNOUNCE, params=params, gap=2.3 if archival else 1.1, timeout=12)[
            "data"
        ]
        total = int(data["total_hits"])
        if int(data["page_index"]) != page or expected not in (None, total):
            raise FeedError("业绩公告页码或总数变化")
        expected = total
        for row in data["list"]:
            seen.add(row.get("art_code"))
            item = parse(row, codes, period, now, archival=archival)
            if item:
                found[item["symbol"]][item["url"]] = item
        if page >= math.ceil(total / 100):
            if len(seen) != total:
                raise FeedError("业绩公告返回不完整")
            return {s: next(iter(items.values())) for s, items in found.items() if len(items) == 1}
    raise FeedError("公告过多，无法核实完整期间")


def available(db, rows):
    """Load only the latest matching period of each issuer in one SQLite read."""
    with db.db() as con:
        records = con.execute(
            "SELECT item,payload FROM records WHERE kind=? AND market='hk'", (KEY,)
        )
        result = {}
        for key, payload in records:
            code, _, period = key.partition(":")
            if period and (rows.get(code, {}).get("report") or {}).get("period") == period:
                result[code] = unpack(payload)
    return result


def attach(db, client, rows, symbols, now, *, offline=False, include_cached=False):
    """Attach a separate source only to current research. The archive keeps its own dates."""
    pending = defaultdict(list)
    observed = {}
    usable = {}
    wanted = []
    today = now.astimezone(SHANGHAI).date()
    cached = available(db, rows) if include_cached else {}
    targets = dict.fromkeys(symbols)
    for code in dict.fromkeys([*targets, *cached]):
        report = rows.get(code, {}).get("report") or {}
        if not re.fullmatch(r"0\d{4}\.HK", code) or not standard_report(report):
            continue
        period = report["period"]
        age = (today - date.fromisoformat(period)).days
        if not 0 < age <= 305:
            continue
        old = cached.get(code) if include_cached else db.get(KEY, "hk", code + ":" + period)
        if old:
            elapsed = now - datetime.fromisoformat(old["fetched"])
            ttl = timedelta(
                days=30 if old.get("item") and age > 120 else 7 if old.get("item") else 2
            )
            if timedelta() <= elapsed < ttl:
                wanted.append(code)
                observed[code] = old["fetched"]
                if old.get("item"):
                    usable[code] = old["item"]
                continue
        if code in targets:
            wanted.append(code)
            pending[period].append(code)
    if not wanted:
        return None
    requests = iter(range(1, MAX_REQUESTS + 1))
    fresh = False
    if not offline:
        for period, group in pending.items():
            for index in range(0, len(group), 3):
                batch = group[index : index + 3]
                try:
                    dates = fetch(client, period, batch, now, requests)
                except Cancelled:
                    raise
                except (FeedError, ValueError, KeyError, TypeError) as exc:
                    log.info("HK result dates %s: %s", period, type(exc).__name__)
                    continue
                client.check()
                fresh = True
                fetched = stamp()
                for code in batch:
                    item = dates.get(code)
                    observed[code] = fetched
                    db.put(KEY, "hk", {"fetched": fetched, "item": item}, code + ":" + period)
                    if item:
                        usable[code] = item
    matched = 0
    for code, item in usable.items():
        if (
            item.get("precision") != "date"
            and item["symbol"] == code
            and datetime.fromisoformat(item["published"]) <= now
        ):
            rows[code]["report"] = {**rows[code]["report"], "resultsNotice": item}
            matched += 1
    missing = len(wanted) - len(observed)
    return {
        "kind": "reports",
        "name": LABEL,
        "url": "https://data.eastmoney.com/notices/",
        "count": matched,
        "requested": len(wanted),
        "failed": missing,
        "state": (
            "failed" if not observed else "partial" if missing else "ok" if fresh else "cached"
        ),
        "fetched": min(observed.values(), default=None),
    }
