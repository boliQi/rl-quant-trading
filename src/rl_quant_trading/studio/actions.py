"""Forthcoming publicly listed corporate events, with market-local dates and linked evidence."""

from __future__ import annotations

from datetime import date, datetime, timedelta
import re

from bs4 import BeautifulSoup

from .fundamentals import CN_DC, number, rows
from .markets import MARKETS, stamp
from .net import FeedError, restricted_hkex

CN_SOURCE = "https://data.eastmoney.com/yjfp/"
CN_UNLOCK = "https://data.eastmoney.com/dxf/detail.html?market=all"
CN_UNLOCK_LABEL = "东方财富 · 限售股解禁"
HK_MAIN = "https://www3.hkexnews.hk/reports/doe/eent.htm"
HK_GEM = "https://www3.hkexnews.hk/reports/doe/eentgem.htm"
HK_DIV = "https://hk.eastmoney.com/"
HK_DIV_LABEL = "东方财富 · 港股除净日"
US_DIV = "https://screenercharts.com/us/dividends"
US_EARNINGS = "https://screenercharts.com/us/calendar"
MONTHS = "jan feb mar apr may jun jul aug sep oct nov dec".split()


def record(m, code, day, title, provider, url, *, kind="exDate", estimated=False):
    return {
        "symbol": code,
        "day": day.isoformat(),
        "title": title,
        "source": provider,
        "url": url,
        "timezone": MARKETS[m].timezone,
        "observed": stamp(),
        "kind": kind,
        "estimated": estimated,
    }


def cn_unlocks(client, now):
    """Indicative dates only. A lock-up ending is not a sale or a price adjustment."""
    mk = MARKETS["cn"]
    today = now.astimezone(mk.tz).date()
    end = today + timedelta(days=155)
    fields = "SECUCODE,FREE_DATE,FREE_SHARES_TYPE,CURRENT_FREE_SHARES,TOTAL_RATIO,EUTIME"
    entries = rows(
        client,
        "RPT_LIFT_STAGE",
        fields,
        api=CN_DC,
        limit=15,
        where=f"(FREE_DATE>='{today}')(FREE_DATE<='{end}')",
        sort="FREE_DATE,SECUCODE",
    )
    out = {}
    for row in entries:
        symbol = row.get("SECUCODE") or ""
        if not re.fullmatch(r"\d{6}\.(SH|SZ|BJ)", symbol):
            continue
        try:
            day = date.fromisoformat(row["FREE_DATE"][:10])
            updated = datetime.fromisoformat(row["EUTIME"]).replace(tzinfo=mk.tz)
        except (KeyError, ValueError, TypeError):
            continue
        if not today <= day <= end or updated > now:
            continue
        kind = " ".join((row.get("FREE_SHARES_TYPE") or "").split())[:80]
        v = record(
            "cn",
            symbol,
            day,
            "限售股解禁预告" + (" · " + kind if kind else ""),
            CN_UNLOCK_LABEL,
            CN_UNLOCK,
            kind="unlock",
            estimated=True,
        )
        count = number(row.get("CURRENT_FREE_SHARES"))
        ratio = number(row.get("TOTAL_RATIO"))
        if count and 0 < count < 1e9 and ratio and 0 < ratio <= 1:
            v.update(shares=round(count * 10000), fraction=ratio)
        if not mk.session(day):
            v["title"] += " · 非交易日，待核实"
        out[symbol, day, kind] = v
    return list(out.values())


def confirm_unlock(event, row):
    """Show scale only if the issuer's latest reported cap independently supports it."""
    if event.get("kind") != "unlock" or not event.get("fraction"):
        return event
    q = row["quote"]
    size, ratio = event.get("shares"), event["fraction"]
    price, cap = q.get("price"), q.get("cap")
    if not (size and cap and price and 0.98 <= size * price / cap / ratio <= 1.02):
        return {k: v for k, v in event.items() if k not in ("shares", "fraction")}
    share = f"{ratio:.2%}" if ratio >= 0.0001 else "不足 0.01%"
    return {**event, "title": event["title"] + f" · 预计占总股本 {share}"}


def cn_distributions(client, now):
    """Require published implementation and a dated ex-distribution event. Ignore proposals."""
    market = MARKETS["cn"]
    today = now.astimezone(market.tz).date()
    fields = "SECUCODE,NOTICE_DATE,EX_DIVIDEND_DATE,ASSIGN_PROGRESS,IMPL_PLAN_PROFILE"
    entries = rows(
        client,
        "RPT_SHAREBONUS_DET",
        fields,
        api=CN_DC,
        where=f"(EX_DIVIDEND_DATE>='{today}')",
        sort="EX_DIVIDEND_DATE,SECUCODE",
        limit=15,
    )
    out = {}
    for row in entries:
        code = row["SECUCODE"]
        notice = (row.get("NOTICE_DATE") or "")[:10]
        if (
            not notice
            or notice > str(today)
            or row.get("ASSIGN_PROGRESS") != "实施分配"
            or not re.fullmatch(r"\d{6}\.(SH|SZ|BJ)", code)
        ):
            continue
        day = date.fromisoformat(row["EX_DIVIDEND_DATE"][:10])
        if today <= day <= today + timedelta(days=105) and market.session(day):
            out[code, day] = record(
                "cn", code, day, "除权除息 · 复核实施公告", "东方财富 · 分红送配", CN_SOURCE
            )
    return list(out.values())


def _hk_ex_date(value, closing):
    """A DD/MM ex-date needs an unambiguous full record or closure date nearby."""
    short = re.fullmatch(r"(\d{1,2})/(\d{1,2})(?:/(20\d{2}))?", value)
    if not short:
        return None
    d, m, year = short.groups()
    if year:
        try:
            return date(int(year), int(m), int(d))
        except ValueError:
            return None
    known = re.search(r"(\d{1,2}/\d{1,2}/20\d{2})", closing)
    if known is None:
        return None
    try:
        ref = datetime.strptime(known[1], "%d/%m/%Y").date()
    except ValueError:
        return None
    # A Jan record date can refer to Dec, but a missing year must not roll by a full year.
    for y in (ref.year, ref.year - 1):
        try:
            day = date(y, int(m), int(d))
        except ValueError:
            continue
        if 0 <= (ref - day).days <= 14:
            return day
    return None


def hk_entitlements(client, now, url):
    market = MARKETS["hk"]
    today = now.astimezone(market.tz).date()
    doc = BeautifulSoup(client.get(url).decode("utf-8-sig"), "html.parser")
    text = doc.get_text(" ", strip=True)
    if "Dividends & Other Entitlements" not in text or "Ex-Date" not in text:
        raise FeedError("港交所权益表格式异常")
    posted = re.search(r"Date\s*:\s*(\d{2}/\d{2}/20\d{2})", text)
    if not posted or not 0 <= (today - datetime.strptime(posted[1], "%d/%m/%Y").date()).days <= 10:
        raise FeedError("港交所权益表日期不符")
    out = {}
    for tr in doc.select("tr"):
        fields = [el.get_text(" ", strip=True) for el in tr.select("td")]
        if len(fields) != 6:
            continue
        # The public HTML sometimes misses a closing </td> after the stock code.
        match = re.search(r"\((\d{1,5})\)", fields[1])
        day = _hk_ex_date(fields[4], fields[5])
        if (
            not match
            or not day
            or not today <= day <= today + timedelta(days=105)
            or not market.session(day)
        ):
            continue
        code = match[1].zfill(5) + ".HK"
        label = "除净日 · 核对派息公告" if "DIVIDEND" in fields[3] else "除权日 · 核对权益安排"
        out[code, day] = record("hk", code, day, label, "港交所 · 股息及其他权益", url)
    return list(out.values())


def us_calendar(client, now, *, earnings=False):
    """Extract dated US sections only. Initials in company icons are not ticker symbols."""
    market = MARKETS["us"]
    today = now.astimezone(market.tz).date()
    url = US_EARNINGS if earnings else US_DIV
    doc = BeautifulSoup(client.get(url).decode("utf-8-sig"), "html.parser")
    name = "US earnings calendar" if earnings else "US dividend calendar"
    if not doc.h1 or name.lower() not in doc.h1.get_text(" ", strip=True).lower():
        raise FeedError("美股日程格式异常")
    out = {}
    dated = 0
    for heading in doc.select("h3"):
        match = re.match(r"^(\d{1,2}) ([A-Za-z]{3}) (20\d{2})\b", heading.get_text(" ", strip=True))
        if not match or match[2].lower() not in MONTHS:
            continue
        day = date(int(match[3]), MONTHS.index(match[2].lower()) + 1, int(match[1]))
        if not today <= day <= today + timedelta(days=30) or not market.session(day):
            continue
        table = heading.find_next("table")
        if table is None or table.find_previous("h3") is not heading:
            continue
        dated += 1
        for row in table.select("tr"):
            tag = row.select_one("td:first-child [data-sym]")
            if tag is None:
                continue
            code = tag["data-sym"].strip().replace("-", ".")
            if not re.fullmatch(r"[A-Z]{1,6}(?:\.[A-Z])?", code):
                continue
            link = row.select_one("td:first-child a[href]")
            if not link or link["href"].split("/")[-1].upper().replace("-", ".") != code:
                continue
            title = "预估财报日 · 需公司确认" if earnings else "除息日线索 · 需公司确认"
            out[code, day] = record(
                "us",
                code,
                day,
                title,
                "ScreenerCharts",
                url,
                estimated=True,
                kind="earnings" if earnings else "exDate",
            )
    if not dated or not out:
        raise FeedError("近期美股日程缺失")
    return list(out.values())


def hk_distributions(client, now):
    """Only public, already announced HK ex-dates, excluding payment dates and proposals."""
    market = MARKETS["hk"]
    today = now.astimezone(market.tz).date()
    entries = rows(
        client,
        "RPT_HKF10_MAIN_DIVBASIC",
        "SECUCODE,SECURITY_CODE,NOTICE_DATE,UPDATE_DATE,REPORT_TYPE,EX_DIVIDEND_DATE,DIVIDEND_DATE,PLAN_EXPLAIN",
        where=f'(EX_DIVIDEND_DATE>="{today:%Y/%m/%d}")',
        sort="NOTICE_DATE,SECUCODE",
        limit=8,
    )
    out = {}
    for row in entries:
        code = row.get("SECUCODE") or ""
        text = row.get("PLAN_EXPLAIN") or ""
        if (
            not re.fullmatch(r"0\d{4}\.HK", code)
            or code[:5] != row.get("SECURITY_CODE")
            or not text
            or re.search(r"不派|未派|不分配|取消|撤回|建议|建議|尚待", text)
        ):
            continue
        try:
            notice = date.fromisoformat(row["NOTICE_DATE"][:10])
            updated = date.fromisoformat((row.get("UPDATE_DATE") or row["NOTICE_DATE"])[:10])
            day = date.fromisoformat(row["EX_DIVIDEND_DATE"].replace("/", "-"))
            payment = row.get("DIVIDEND_DATE")
            if payment and date.fromisoformat(payment.replace("/", "-")) < day:
                continue
        except (KeyError, ValueError, AttributeError, TypeError):
            continue
        if (
            max(notice, updated) > today
            or not today <= day <= today + timedelta(days=105)
            or not market.session(day)
        ):
            continue
        link = (
            "https://emweb.securities.eastmoney.com/PC_HKF10/pages/home/index.html?code=" + code[:5]
        )
        out[code, day] = record("hk", code, day, "除净日 · 核对分配方案", HK_DIV_LABEL, link)
    return list(out.values())


def sources(m):
    if m == "cn":
        return [
            ("A 股 · 除权除息", CN_SOURCE, cn_distributions),
            (CN_UNLOCK_LABEL, CN_UNLOCK, cn_unlocks),
        ]
    if m == "hk":
        if restricted_hkex(HK_MAIN):
            return [(HK_DIV_LABEL, HK_DIV, hk_distributions)]
        return [
            ("港交所 · 主板权益", HK_MAIN, lambda c, n: hk_entitlements(c, n, HK_MAIN)),
            ("港交所 · 创业板权益", HK_GEM, lambda c, n: hk_entitlements(c, n, HK_GEM)),
        ]
    return [
        ("ScreenerCharts · 除息线索", US_DIV, us_calendar),
        ("ScreenerCharts · 财报线索", US_EARNINGS, lambda c, n: us_calendar(c, n, earnings=True)),
    ]
