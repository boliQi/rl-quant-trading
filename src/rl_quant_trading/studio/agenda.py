"""Events announced for future dates, kept separate from historical or released facts."""

from __future__ import annotations

import calendar
from datetime import date, datetime, timedelta
import re

from bs4 import BeautifulSoup

from . import actions
from .fundamentals import CN_DC, rows
from .markets import MARKETS, SHANGHAI, stamp
from .net import FeedError

FOMC = "https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm"
BEA = "https://www.bea.gov/news/schedule"
LABOR_BASE = "https://www.bls.gov/schedule/news_release/"
EARNINGS = "https://www.investing.com/earnings-calendar/"
# Public dates checked on 2026-12-26. Kept local so a blocked or revised feed does not
# silently move calendar entries. Each entry links to the live source for reconfirmation.
BLS_DAYS = {
    "cpi": ("美国 CPI 发布", (13, 11, 10, 13, 12, 10, 14, 11, 14, 14, 10, 10)),
    "empsit": ("美国就业报告发布", (8, 5, 5, 2, 7, 4, 2, 6, 3, 8, 5, 3)),
}
NBS = "https://www.stats.gov.cn/sj/fbrc/bnxxfb/"
APPOINT = "https://data.eastmoney.com/bbsj/202612/yysj.html"
MONTHS = {name.lower(): i for i, name in enumerate(calendar.month_name) if i}


def item(day, title, source, url, *, symbol="", zone="Asia/Shanghai"):
    return {
        "day": day.isoformat(),
        "title": title,
        "source": source,
        "url": url,
        "symbol": symbol,
        "timezone": zone,
        "observed": stamp(),
    }


def labor_schedule(now):
    today = now.astimezone(MARKETS["us"].tz).date()
    for key, (label, dates) in BLS_DAYS.items():
        for month, num in enumerate(dates, 1):
            day = date(2027, month, num)
            if today <= day <= today + timedelta(days=135):
                yield {
                    **item(
                        day,
                        label,
                        "美国劳工统计局 · 2026-12-26 核对",
                        LABOR_BASE + key + ".htm",
                        zone="America/New_York",
                    ),
                    "observed": "2026-12-26",
                    "scheduled": True,
                }


def bea(client, now, url):
    """Read the table's printed year. Ignore unexpected or missing year markers."""
    today = now.astimezone(MARKETS["us"].tz).date()
    soup = BeautifulSoup(client.get(url).decode("utf8"), "html.parser")
    entries = []
    for table in soup.select("table#release-schedule-table"):
        header = table.find("thead")
        year = re.search(r"Year\s+(20\d{2})", header.get_text(" ", strip=True)) if header else None
        if not year:
            continue
        for row in table.select("tbody tr"):
            dt = row.select_one(".release-date")
            cells = row.select("td")
            if not dt or len(cells) < 3:
                continue
            parts = dt.get_text(" ", strip=True).lower().split()
            if len(parts) != 2 or parts[0] not in MONTHS or not parts[1].isdigit():
                continue
            day = date(int(year[1]), MONTHS[parts[0]], int(parts[1]))
            name = cells[2].get_text(" ", strip=True)
            label = next(
                (
                    v
                    for k, v in (
                        ("Personal Income and Outlays", "美国个人收入与支出（含 PCE）"),
                        ("GDP", "美国 GDP 估计"),
                        ("U.S. International Trade", "美国对外贸易数据"),
                    )
                    if name.startswith(k)
                ),
                None,
            )
            if label and today <= day <= today + timedelta(days=135):
                entries.append(item(day, label, "美国经济分析局", url, zone="America/New_York"))
    return entries


def us_earnings(client, now):
    """A limited public calendar of estimates, not confirmed corporate meeting dates."""
    today = now.astimezone(MARKETS["us"].tz).date()
    doc = BeautifulSoup(client.get(EARNINGS, timeout=14).decode("utf8"), "html.parser")
    events = {}
    for table in doc.select("table"):
        if "EPS" not in table.get_text(" ", strip=True)[:240]:
            continue
        day = None
        for row in table.select("tr"):
            content = row.get_text(" ", strip=True)
            match = re.fullmatch(r"[A-Za-z]+,\s+([A-Za-z]+)\s+(\d{1,2}),\s+(20\d{2})", content)
            if match:
                month = MONTHS.get(match[1].lower())
                day = date(int(match[3]), month, int(match[2])) if month else None
                continue
            if row.find("td", colspan=True) and not row.find("a"):
                day = None
                continue
            if not day or not today <= day <= today + timedelta(days=21):
                continue
            flag = row.select_one('[data-test="flag-US"]')
            link = row.select_one('a[href*="/equities/"]')
            if not flag or not link:
                continue
            ticker = link.get_text(strip=True).replace("-", ".")
            if re.fullmatch(r"[A-Z]{1,6}(?:\.[A-Z])?", ticker):
                events[ticker, day] = {
                    **item(
                        day,
                        "预估财报日 · 需公司确认",
                        "Investing.com",
                        EARNINGS,
                        symbol=ticker,
                        zone="America/New_York",
                    ),
                    "estimated": True,
                    "kind": "earnings",
                }
    return list(events.values())


def fomc(client, now):
    """Last scheduled meeting day, not an assumed time or rate outcome."""
    soup = BeautifulSoup(client.get(FOMC).decode("utf-8-sig"), "html.parser")
    today = now.astimezone(MARKETS["us"].tz).date()
    result = []
    for panel in soup.select("div.panel"):
        header = panel.find("h4")
        match = re.search(
            r"(20\d{2}) FOMC Meetings", header.get_text(" ", strip=True) if header else ""
        )
        if not match:
            continue
        for row in panel.select(".fomc-meeting"):
            month = row.select_one(".fomc-meeting__month")
            times = row.select_one(".fomc-meeting__date")
            if not month or not times:
                continue
            m = MONTHS.get(month.get_text(strip=True).split("/")[-1].strip().lower())
            values = re.findall(r"\d{1,2}", times.get_text(strip=True))
            if not m or not values:
                continue
            try:
                day = date(int(match[1]), m, int(values[-1]))
            except ValueError:
                continue
            if today <= day <= today + timedelta(days=190):
                result.append(
                    item(day, "美联储 FOMC 会议末日", "美联储", FOMC, zone="America/New_York")
                )
    return sorted(result, key=lambda x: x["day"])


def nbs(client, now):
    soup = BeautifulSoup(client.get(NBS).decode("utf-8-sig"), "html.parser")
    header = re.search(
        r"(20\d{2})年国家统计局主要统计信息发布日程表", soup.get_text("", strip=True)
    )
    if not header:
        raise FeedError("未找到统计日历年份")
    today = now.astimezone(SHANGHAI).date()
    result = []
    for tr in soup.select("tr"):
        cols = [x.get_text(" ", strip=True) for x in tr.select("td,th")]
        if len(cols) != 14 or not cols[0].isdigit():
            continue
        if not re.search(
            r"采购经理|国民经济运行|居民消费价格|工业生产者出厂价格|工业增加值|社会消费品零售|固定资产投资",
            cols[1],
        ):
            continue
        for m, cell in enumerate(cols[2:], 1):
            for num in re.findall(r"(?<!\d)(\d{1,2})\s*/", cell):
                try:
                    day = date(int(header[1]), m, int(num))
                except ValueError:
                    continue
                if today <= day <= today + timedelta(days=120):
                    result.append(item(day, cols[1], "国家统计局", NBS))
    return sorted(result, key=lambda x: x["day"])


def cn_reports(client, now):
    today = now.astimezone(SHANGHAI).date()
    fields = (
        "SECUCODE,SECURITY_TYPE,REPORT_DATE,APPOINT_PUBLISH_DATE,IS_PUBLISH,REPORT_TYPE_NAME,EITIME"
    )
    schedule = rows(
        client,
        "RPT_PUBLIC_BS_APPOIN",
        fields,
        api=CN_DC,
        limit=40,
        where=f"(APPOINT_PUBLISH_DATE>='{today}')",
        sort="SECUCODE,REPORT_DATE",
    )
    result = []
    for x in schedule:
        if x["SECURITY_TYPE"] != "A股" or str(x.get("IS_PUBLISH")) != "0":
            continue
        if not re.fullmatch(r"\d{6}\.(SH|SZ|BJ)", x["SECUCODE"]):
            continue
        report = (x.get("REPORT_DATE") or "")[:10]
        when = (x.get("APPOINT_PUBLISH_DATE") or "")[:10]
        if not report or not when or (x.get("EITIME") or "")[:10] > str(today):
            continue
        day = date.fromisoformat(when)
        if not today <= day <= today + timedelta(days=155):
            continue
        url = APPOINT.replace("202612", report[:7].replace("-", ""))
        result.append(
            item(
                day,
                str(x["REPORT_TYPE_NAME"]).strip() + "预约披露",
                "东方财富 · 披露预约",
                url,
                symbol=x["SECUCODE"],
            )
        )
    return sorted(result, key=lambda x: x["day"])


HK_BOARD = "https://www3.hkexnews.hk/reports/bmn/ebmn.htm"
HK_GEM = "https://www3.hkexnews.hk/reports/bmn/ebmngem.htm"


def hk_meetings(client, now, url):
    """Announced board meetings, not a complete earnings calendar."""
    today = now.astimezone(SHANGHAI).date()
    soup = BeautifulSoup(client.get(url).decode("utf-8-sig"), "html.parser")
    header = soup.get_text(" ", strip=True)
    if "Board Meeting Notifications" not in header:
        raise FeedError("港交所董事会日程格式异常")
    result = []
    for row in soup.select("tr"):
        cells = [cell.get_text(" ", strip=True) for cell in row.select("td")]
        if len(cells) != 6 or not re.fullmatch(r"\d{1,5}", cells[3]):
            continue
        try:
            day = datetime.strptime(cells[0], "%d/%m/%Y").date()
        except ValueError:
            continue
        if not today <= day <= today + timedelta(days=130):
            continue
        code = cells[3].zfill(5) + ".HK"
        purpose = cells[4][:55]
        label = "审议业绩" if "RES" in purpose else "董事会会议"
        if "DIV" in purpose:
            label += "及股息事项"
        result.append(
            item(day, f"港交所董事会日程 · {label} ({purpose})", "港交所", url, symbol=code)
        )
    return result


def sources(m):
    out = [("美联储 · 会议日历", FOMC, fomc), *actions.sources(m)]
    if m in {"hk", "us"}:
        for label, path in (("本年", "full/current-year"), ("次年", "next-year")):
            url = f"{BEA}/{path}"
            out.append(
                ("美国经济分析局 · " + label + "日程", url, lambda c, n, url=url: bea(c, n, url))
            )
    if m == "us":
        out.append(("美股预估财报日 · 部分公司", EARNINGS, us_earnings))
    if m in {"cn", "hk"}:
        out.append(("国家统计局 · 发布日程", NBS, nbs))
    if m == "hk":
        out.extend(
            [
                ("港交所 · 主板会议", HK_BOARD, lambda c, n: hk_meetings(c, n, HK_BOARD)),
                ("港交所 · 创业板会议", HK_GEM, lambda c, n: hk_meetings(c, n, HK_GEM)),
            ]
        )
    if m == "cn":
        out.append(("A 股财报预约", "https://data.eastmoney.com/bbsj/", cn_reports))
    return out
