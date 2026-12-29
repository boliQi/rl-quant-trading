"""Read-only context: margin finance, reportable positions and off-exchange turnover.

The three series have different definitions. An imported file is pinned to its research
snapshot. No holdings, training labels, news scores or allocation rules use these amounts.
"""

from __future__ import annotations

import argparse
import csv
from datetime import date, datetime, timedelta
import hashlib
import io
import logging
import re
from urllib.parse import urljoin, urlparse

from .fundamentals import CN_DC, number, rows
from .markets import MARKETS, UTC, stamp
from .net import Cancelled, Client, FeedError, parse_html
from .store import Store, dump

log = logging.getLogger(__name__)
CN = "https://data.eastmoney.com/rzrq/detail/all.html"
HK = "https://www.sfc.hk/en/Regulatory-functions/Market/Short-position-reporting/Aggregated-reportable-short-positions-of-specified-shares"
US = "https://www.finra.org/finra-data/browse-catalog/short-sale-volume-data/daily-short-sale-volume-files"
FILES = "https://cdn.finra.org/equity/regsho/daily/CNMSshvol"
LINKS = {"cn": CN, "hk": HK, "us": US}
NAMES = {"cn": "东方财富 · 融资融券", "hk": "香港证监会 · 申报淡仓", "us": "FINRA · 场外卖空成交"}
FIELDS = {
    "cn": ("balance", "buy", "repay", "net", "floatRatio", "loanShares", "loanValue"),
    "hk": ("shortShares", "shortValue"),
    "us": ("shortVolume", "exempt", "reported", "volumeRatio"),
}
SFC_HEADER = [
    "Date",
    "Stock Code",
    "Stock Name",
    "Aggregated Reportable Short Positions (Shares)",
    "Aggregated Reportable Short Positions (HK$)",
]
FINRA_HEADER = "Date|Symbol|ShortVolume|ShortExemptVolume|TotalVolume|Market"
MAX_PERIODS = 750
# The initial list was much narrower than the set of designated securities.
HK_EXPANSION = date(2017, 3, 15)
# https://www.bse.cn/important_news/200015060.html
BJ_MARGIN_START = "2023-02-13"


def clean(x):
    return number(x.replace(",", "").strip() if isinstance(x, str) else x)


def _known(stocks, symbol, day):
    stock = stocks.get(symbol)
    return stock is not None and (stock.get("listed") or "") <= str(day)


def _record(result, symbol, values):
    if symbol in result:
        raise FeedError("同一证券出现重复记录")
    result[symbol] = values


def parse_cn(records, stocks, day):
    """Verify finance net purchases and the sum of the two balances in CNY."""
    result = {}
    keys = "RZYE RZMRE RZCHE RZJME RQYL RQYE RZRQYE".split()
    for row in records:
        code = row.get("SECUCODE") or ""
        if not re.fullmatch(r"\d{6}\.(SH|SZ|BJ)", code) or not _known(stocks, code, day):
            continue
        if str(row.get("DATE", ""))[:10] != str(day):
            raise FeedError("两融交易日期不匹配")
        quote = stocks[code].get("quote", {})
        close = clean(row.get("SPJ"))
        if (
            quote.get("date") == str(day)
            and close
            and quote.get("price")
            and abs(close - quote["price"]) > 0.005
        ):
            continue
        values = [clean(row.get(k)) for k in keys]
        if any(v is None or abs(v) > 1e15 for v in values):
            continue
        balance, buy, repay, net, loans, loan_value, gross = values
        if min(balance, buy, repay, loans, loan_value) < 0:
            continue
        if abs(buy - repay - net) > 0.01 or abs(balance + loan_value - gross) > 0.02:
            continue
        ratio, cap = clean(row.get("RZYEZB")), clean(row.get("SZ"))
        if not (
            cap
            and cap > 0
            and ratio is not None
            and 0 <= ratio <= 100
            and abs(balance / cap * 100 - ratio) < 0.001
        ):
            ratio = None
        _record(result, code, [balance, buy, repay, net, ratio, loans, loan_value])
    return result


def sfc_links(body, latest):
    links = {}
    for anchor in parse_html(body.decode("utf-8-sig")).select("a[href]"):
        url = urljoin(HK, anchor["href"])
        parsed = urlparse(url)
        match = re.fullmatch(
            r"/-/media/EN/pdf/spr/\d{4}/\d{2}/\d{2}/Short_Position_Reporting_Aggregated_Data_(\d{8})\.csv",
            parsed.path,
            re.I,
        )
        if parsed.scheme != "https" or parsed.netloc != "www.sfc.hk" or not match:
            continue
        try:
            day = datetime.strptime(match[1], "%Y%m%d").date()
        except ValueError:
            continue
        if day <= latest:
            links.setdefault(day, url)
    if not links:
        raise FeedError("证监会周报目录为空")
    return links


def parse_hk(body, stocks, day):
    table = csv.reader(io.StringIO(body.decode("utf-8-sig")))
    if [x.strip().lower() for x in next(table, [])] != [x.lower() for x in SFC_HEADER]:
        raise FeedError("申报淡仓列名变化")
    result = {}
    for row in table:
        if not row:
            continue
        if len(row) != 5 or not row[1].strip().isdigit():
            raise FeedError("申报淡仓文件不完整")
        if datetime.strptime(row[0].strip(), "%d/%m/%Y").date() != day:
            raise FeedError("申报淡仓日期不匹配")
        code = row[1].strip().zfill(5) + ".HK"
        if not _known(stocks, code, day):
            continue
        shares, value = map(clean, row[3:])
        if (
            shares is None
            or value is None
            or not (0 <= shares < 1e14 and shares.is_integer() and 0 <= value < 1e16)
            or (shares == 0 and value != 0)
        ):
            continue
        _record(result, code, [int(shares), value])
    return result


def parse_us(body, stocks, day):
    lines = [line.strip() for line in body.decode("utf-8-sig").splitlines() if line.strip()]
    if (
        len(lines) < 3
        or lines[0] != FINRA_HEADER
        or not lines[-1].isdigit()
        or int(lines[-1]) != len(lines) - 2
    ):
        raise FeedError("FINRA 文件头或记录总数不符")
    result = {}
    expected = day.strftime("%Y%m%d")
    for line in lines[1:-1]:
        parts = line.split("|")
        if len(parts) != 6 or parts[0] != expected:
            raise FeedError("FINRA 行结构或日期不符")
        name = parts[1].strip()
        # A class suffix is reported as e.g. BRK/B. Never merge warrants or preferred shares.
        code = name.replace("/", ".") if re.fullmatch(r"[A-Z]{1,5}/[A-Z]", name) else name
        if not _known(stocks, code, day):
            continue
        short, exempt, reported = map(clean, parts[2:5])
        if None in (short, exempt, reported) or not (
            0 <= exempt <= short <= reported < 1e13 and reported > 0
        ):
            continue
        # ShortVolume includes short-exempt trades and can contain fractional shares.
        _record(result, code, [short, exempt, reported, round(100 * short / reported, 6)])
    return result


def load_day(client, m, stocks, day, links=None):
    if m == "cn":
        records = rows(
            client,
            "RPTA_WEB_RZRQ_GGMX",
            "SECUCODE,DATE,RZYE,RZMRE,RZCHE,RZJME,RQYL,RQYE,RZRQYE,SPJ,SZ,RZYEZB",
            api=CN_DC,
            size=500,
            limit=22,
            where=f"(DATE='{day}')",
            sort="SECUCODE",
        )
        data = parse_cn(records, stocks, day)
        link = CN
    elif m == "hk":
        link = links[day]
        data = parse_hk(client.get(link, gap=1.4), stocks, day)
    else:
        link = FILES + day.strftime("%Y%m%d") + ".txt"
        data = parse_us(client.get(link, gap=1.2), stocks, day)
    floor = {"cn": 300, "hk": 60 if day < HK_EXPANSION else 180, "us": 1200}[m]
    if not data or len(data) < min(len(stocks) * 0.08, floor):
        raise FeedError("有效证券数量不足，维持上一期")
    return data, link


def save(db, m, day, link, data):
    with db.db() as con:
        con.execute("PRAGMA cache_size=-16384")
        con.execute("BEGIN IMMEDIATE")
        return save_sheet(con, m, day, link, data)


def save_sheet(con, m, day, link, data, *, fetched=None):
    """Write one date inside a caller-owned transaction."""
    if not data:
        raise FeedError("不能保存空文件")
    digest = hashlib.sha256(dump(sorted(data.items()))).hexdigest()
    venues = ",".join(sorted({s[-2:] for s in data})) if m == "cn" else m.upper()
    current = con.execute(
        "SELECT id,checksum,venues,total FROM activity_sheet WHERE market=? AND day=? ORDER BY id DESC LIMIT 1",
        (m, str(day)),
    ).fetchone()
    if current:
        if current["checksum"] == digest:
            return current["id"]
        if (
            not set(current["venues"].split(",")).issubset(venues.split(","))
            or len(data) < 0.9 * current["total"]
        ):
            raise FeedError("更正文件不完整，保留原版本")
    row = con.execute(
        """INSERT INTO activity_sheet(market,day,url,total,venues,checksum,fetched)
     VALUES(?,?,?,?,?,?,?)""",
        (m, str(day), link, len(data), venues, digest, fetched or stamp()),
    )
    key = row.lastrowid
    con.executemany(
        "INSERT INTO activity_line VALUES(?,?,?)", ((key, s, dump(v)) for s, v in data.items())
    )

    return key


def catalog(db, m, latest, limit=MAX_PERIODS):
    with db.db() as con:
        records = con.execute(
            """SELECT id,day,url,total,venues,fetched FROM activity_sheet WHERE id IN (
          SELECT max(id) FROM activity_sheet WHERE market=? AND day<=? GROUP BY day
          ORDER BY day DESC LIMIT ?) ORDER BY day DESC""",
            (m, str(latest), limit),
        ).fetchall()
    return [dict(r) for r in records]


def complete(m, sheet):
    if m != "cn":
        return True
    venues = {"SH", "SZ"}
    if sheet.get("day", BJ_MARGIN_START) >= BJ_MARGIN_START:
        venues.add("BJ")
    return venues.issubset(sheet["venues"].split(","))


def wanted(m, latest, count, links=None):
    if m == "hk":
        return sorted(links, reverse=True)[:count]
    mk = MARKETS[m]
    dates = []
    day = latest
    for _ in range(count):
        dates.append(day)
        day = mk.shift(day, -1)
    return dates


def default_day(m, sheets):
    if not sheets:
        return ""
    return next((x["day"] for x in sheets if complete(m, x)), sheets[0]["day"])


def _write_batch(con, m, batch, misses):
    if not batch:
        return 0
    checked = 0
    with con:
        con.execute("BEGIN IMMEDIATE")
        for day, link, data, fetched in batch:
            con.execute("SAVEPOINT activity_period")
            try:
                save_sheet(con, m, day, link, data, fetched=fetched)
                checked += 1
            except (FeedError, ValueError, OverflowError) as exc:
                con.execute("ROLLBACK TO activity_period")
                misses.append((str(day), str(exc)[:100]))
            finally:
                con.execute("RELEASE activity_period")
    return checked


def refresh_files(db, client, m, stocks, latest, *, count=2, force=False, progress=None):
    old = {d["day"]: d for d in catalog(db, m, latest, max(count, MAX_PERIODS))}
    links = sfc_links(client.get(HK, gap=1.4), latest) if m == "hk" else None
    misses = []
    dates = wanted(m, latest, count, links)
    checked = 0
    consecutive = 0
    # Older local databases have a secondary index by symbol. An individual
    # commit per day rewrites most of its leaf pages. Bound the in-memory
    # batch and don't hold a database write lock while waiting for a source.
    batch = []
    size = 12 if len(dates) > 10 else 1
    with db.db() as con:
        con.execute("PRAGMA cache_size=-49152" if size > 1 else "PRAGMA cache_size=-16384")
        if size > 1:
            con.execute("PRAGMA wal_autocheckpoint=16384")
        try:
            for i, day in enumerate(dates):
                client.check()
                prev = old.get(str(day))
                if prev and complete(m, prev) and not (force and i == 0):
                    continue
                try:
                    data, link = load_day(client, m, stocks, day, links)
                    client.check()
                except Cancelled:
                    raise
                except Exception as exc:
                    log.info("%s %s activity: %s", m, day, type(exc).__name__)
                    misses.append((str(day), str(exc)[:100]))
                    consecutive += 1
                    if progress:
                        progress(day, i + 1, len(dates), 0)
                    if consecutive >= 4 or client.blocked:
                        break
                    continue
                batch.append((day, link, data, stamp()))
                consecutive = 0
                if len(batch) >= size:
                    ready, batch = batch, []
                    checked += _write_batch(con, m, ready, misses)
                    del ready
                if progress:
                    progress(day, i + 1, len(dates), len(data))
        finally:
            # Cancel only the unfinished download. Preserve completed dates.
            checked += _write_batch(con, m, batch, misses)
    return checked, misses


def collect(db, client, m, stocks, latest, now, *, offline=False, refresh=False):
    attempted = False
    misses = []
    checked = 0
    if not offline:
        prior = db.updated("activity_check_v1", m)
        age = now - datetime.fromisoformat(prior) if prior else None
        if age is None or age < timedelta(0) or age >= timedelta(minutes=15 if refresh else 120):
            attempted = True
            try:
                checked, misses = refresh_files(
                    db, client, m, stocks, latest, count=3, force=refresh
                )
                if not misses:
                    db.put("activity_check_v1", m, {"day": str(latest)})
            except Cancelled:
                raise
            except Exception as exc:
                log.info("%s activity: %s", m, type(exc).__name__)
                misses = [(str(latest), "")]
    sheets = catalog(db, m, latest)
    if not sheets and offline:
        return [], None
    label = default_day(m, sheets)
    primary = next((x for x in sheets if x["day"] == label), None)
    state = "ok" if checked else "cached"
    if not primary:
        state = "failed"
    elif date.fromisoformat(label) < latest - timedelta(days=18 if m == "hk" else 6):
        state = "expired"
    elif misses:
        state = "partial" if checked else "fallback"
    elif not complete(m, sheets[0]):
        state = "partial"
    elif attempted and not checked:
        state = "cached"
    return sheets, {
        "kind": "activity",
        "name": NAMES[m],
        "url": LINKS[m],
        "state": state,
        "count": primary["total"] if primary else 0,
        "date": label,
        "fetched": primary["fetched"] if primary else "",
    }


def adjacent(m, current, previous, calendar=None):
    if not previous:
        return False
    if calendar and current in calendar:
        return calendar[current] == previous
    day = date.fromisoformat(current)
    before = date.fromisoformat(previous)
    if m == "hk":
        return not before < HK_EXPANSION <= day and 3 <= (day - before).days <= 10
    return MARKETS[m].shift(day, -1) == before


def gaps(m, sheets, calendar=None):
    """Count breaks between reports, not missing stocks or a definition change."""
    total = 0
    for current, prior in zip(sheets, sheets[1:]):
        now, before = current["day"], prior["day"]
        if m == "hk":
            total += int((date.fromisoformat(now) - date.fromisoformat(before)).days > 10)
        else:
            total += int(not adjacent(m, now, before, calendar))
    return total


def read(db, snapshot, *, symbol="", day="", archived=False):
    """Use frozen sheets by default. A separate, labeled view can include later backfills."""
    from . import activity_archive

    m = snapshot["market"]
    stocks = snapshot["rows"]
    if symbol and symbol not in stocks:
        raise ValueError("找不到证券")
    frozen = snapshot.get("activity", [])
    sheets = (activity_archive.combined(db, m, snapshot["asOf"]) or frozen) if archived else frozen
    calendar = (
        activity_archive.calendar(db, m, snapshot["asOf"])
        if archived and sheets and sheets[-1]["day"] < "2024-01-01"
        else None
    )
    changed = [r["id"] for r in sheets] != [r["id"] for r in frozen]
    dates = {s["day"]: s for s in sheets}
    if day and day not in dates:
        raise ValueError("日期未收录")
    choice = day or (sheets[0]["day"] if symbol and sheets else default_day(m, sheets))
    if symbol:
        sheets = [s for s in sheets if s["day"] <= choice]
    output = {
        "id": snapshot["id"],
        "market": m,
        "day": choice,
        "source": NAMES[m],
        "archive": archived,
        "different": changed,
        "breaks": gaps(m, sheets, calendar),
        "url": LINKS[m],
        "sheets": [
            {**{k: v for k, v in s.items() if k != "id"}, "complete": complete(m, s)}
            for s in sheets
        ],
        "items": [],
    }
    if not choice:
        return output
    selected = [s for s in sheets if s["day"] <= choice]
    if symbol:
        # A missing sheet or a reporting scope change is different from a
        # present sheet with no entry for this particular company.
        output["breakAfter"] = [
            newer["day"]
            for newer, older in zip(selected, selected[1:])
            if not adjacent(m, newer["day"], older["day"], calendar)
        ]
    if not symbol:
        selected = selected[:2]
    ids = [s["id"] for s in selected]
    values = activity_archive.rows(db, m, selected, symbol=symbol)
    codes = [symbol] if symbol else sorted(s for key, s in values if key == ids[0] and s in stocks)
    for i, header in enumerate(selected if symbol else selected[:1]):
        when = header["day"]
        prev = selected[i + 1] if i + 1 < len(selected) else None
        compare = prev and adjacent(m, when, prev["day"], calendar)
        for code in codes:
            v = values.get((header["id"], code))
            if not v or not _known(stocks, code, when):
                continue
            entry = dict(zip(FIELDS[m], v, strict=True))
            if compare and _known(stocks, code, prev["day"]):
                old = values.get((prev["id"], code))
                if old:
                    # Differences for CN and HK are in CNY and shares. US uses percentage points.
                    j = -1 if m == "us" else 0
                    entry["delta"] = round(v[j] - old[j], 6)
                    if old[j] > 0 and m != "us":
                        entry["change"] = round(100 * (v[j] / old[j] - 1), 6)
                    entry["previous"] = prev["day"]
            row = stocks[code]
            output["items"].append(
                {"symbol": code, "name": row["name"], "sector": row["sector"], "day": when, **entry}
            )
    return output


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Backfill public margin, short positions or off-exchange volume."
    )
    parser.add_argument("--root", default="data/studio")
    parser.add_argument("--markets", nargs="+", choices=tuple(MARKETS), default=list(MARKETS))
    parser.add_argument("--periods", type=int, default=60)
    parser.add_argument("--refresh", action="store_true")
    args = parser.parse_args(argv)
    if not 1 <= args.periods <= MAX_PERIODS:
        parser.error(f"--periods must be 1..{MAX_PERIODS}")
    db = Store(args.root)
    client = Client()
    failed = False
    for m in args.markets:
        state = db.latest(m)
        if not state:
            raise SystemExit("缺少市场名录，请先完成一次日常更新")
        latest = min(MARKETS[m].completed(datetime.now(UTC)), date.fromisoformat(state["asOf"]))

        def report(day, i, n, total):
            if i == 1 or i % 10 == 0 or i == n or not total:
                print(stamp(), m, i, n, str(day), total, client.stats, flush=True)

        got, misses = refresh_files(
            db,
            client,
            m,
            state["rows"],
            latest,
            count=args.periods,
            force=args.refresh,
            progress=report,
        )
        print(m, "新增或核对", got, "失败", misses, flush=True)
        failed |= bool(misses)
    return int(failed)


if __name__ == "__main__":
    raise SystemExit(main())
