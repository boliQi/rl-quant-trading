"""Listed directories, named index panels and batched quotes for the discovery screen."""

from __future__ import annotations

from datetime import date
from io import BytesIO, StringIO
import re


from .fundamentals import number
from .markets import Market
from .net import Client, FeedError, restricted_hkex

CSI = "https://oss-ch.csindex.com.cn/static/html/csindex/public/uploads/file/autofile/cons/"
CN_INFO = "https://www.cninfo.com.cn/new/data/szse_stock.json"
HKEX = (
    "https://www.hkex.com.hk/eng/services/trading/securities/securitieslists/ListOfSecurities.xlsx"
)
SP500 = (
    "https://raw.githubusercontent.com/datasets/s-and-p-500-companies/main/data/constituents.csv"
)
NASDAQ = "https://www.nasdaqtrader.com/dynamic/SymDir/"
TENCENT = "https://qt.gtimg.cn/q="
US_SECTORS = {
    "Communication Services": "通信服务",
    "Consumer Discretionary": "非必需消费",
    "Consumer Staples": "必需消费",
    "Energy": "能源",
    "Financials": "金融",
    "Health Care": "医疗保健",
    "Industrials": "工业",
    "Information Technology": "信息技术",
    "Materials": "原材料",
    "Real Estate": "房地产",
    "Utilities": "公用事业",
}


def _cn(client: Client, day: date) -> tuple[dict, list]:
    import pandas as pd

    out, logs = {}, []
    try:
        for record in client.json(CN_INFO, timeout=18)["stockList"]:
            code, name = record["code"], record["zwjc"]
            if not re.fullmatch(r"(?:00|30|60|68|92)\d{4}", code) or "退" in name:
                continue
            suffix = "BJ" if code.startswith("92") else "SH" if code.startswith("6") else "SZ"
            symbol = code + "." + suffix
            out[symbol] = {
                "name": name,
                "pinyin": record.get("pinyin"),
                "org": record.get("orgId"),
                "board": suffix,
                "lot": 200 if code.startswith("68") else 100,
            }
        logs.append({"name": "巨潮资讯 · A 股名录", "count": len(out), "url": CN_INFO})
    except (FeedError, KeyError, ValueError):
        logs.append({"name": "巨潮资讯 · A 股名录", "count": 0, "url": CN_INFO})
    for index, label in (("000300", "沪深300"), ("000905", "中证500"), ("000852", "中证1000")):
        url = f"{CSI}{index}cons.xls"
        try:
            df = pd.read_excel(BytesIO(client.get(url)), dtype=str, engine="xlrd")
            as_of = pd.to_datetime(df.iloc[0, 0], format="%Y%m%d").date()
            if as_of > day or (day - as_of).days > 15 or not 285 <= len(df) <= 1050:
                raise FeedError("成分名单不在有效期")
            for row in df.itertuples(index=False, name=None):
                code = str(row[4]).zfill(6)
                suffix = "SH" if code.startswith("6") else "SZ"
                symbol = code + "." + suffix
                info = out.setdefault(
                    symbol,
                    {"name": row[5], "board": suffix, "lot": 200 if code.startswith("68") else 100},
                )
                info.update(group=label, english=row[6])
            logs.append(
                {"name": f"中证指数 · {label}", "date": str(as_of), "count": len(df), "url": url}
            )
        except (FeedError, ImportError, IndexError, TypeError, ValueError):
            logs.append({"name": f"中证指数 · {label}", "count": 0, "url": url})
    return out, logs


def hk_profiles(profiles: dict, day: date) -> tuple[dict, list]:
    """Candidate codes from company profiles, independently checked against the quote."""
    out = {}
    for code, info in profiles.items():
        if (
            not re.fullmatch(r"0[0-9]{4}\.HK", code)
            or info.get("currency") not in {"港元", "港币", "HKD"}
            or info.get("market") not in {"香港主板", "香港创业板"}
            or re.search(
                r"(?:基金|信托|信託|[- ](?:DRS|REITS?|ETF|R))$", info.get("name") or "", re.I
            )
            or not info.get("listed")
            or info["listed"] > str(day)
            or not info.get("tradeLot", 0) > 0
        ):
            continue
        out[code] = {
            "name": info.get("name") or code,
            "english": info.get("english") or "",
            "lot": info["tradeLot"],
            "board": "GEM" if info["market"] == "香港创业板" else "HKEX",
            "profileOnly": True,
        }
    return out, [
        {
            "name": "东方财富 · 港元股票初选",
            "count": len(out),
            "url": "https://hk.eastmoney.com/",
        }
    ]


def _hk(client: Client, day: date) -> tuple[dict, list]:
    # The HKEX file is often already labelled for the upcoming trading day.
    # It is a reference list. Eligibility also requires an independent dated close.
    from openpyxl import load_workbook

    book = load_workbook(BytesIO(client.get(HKEX, timeout=24)), read_only=True, data_only=True)
    # HKEX sometimes stores a truncated worksheet dimension in the header.
    book.active.reset_dimensions()
    rows = book.active.iter_rows(values_only=True, max_col=18)
    next(rows)
    header = str(next(rows)[0])
    match = re.search(r"(\d{1,2})/(\d{1,2})/(\d{4})", header)
    as_of = date(*map(int, reversed(match.groups()))) if match else None
    next(rows)
    out = {}
    for row in rows:
        if (
            row[2] != "Equity"
            or not str(row[3]).startswith("Equity Securities")
            or row[16] != "HKD"
        ):
            continue
        code = str(row[0]).zfill(5)
        lot = int(number(str(row[4]).replace(",", ""), 0))
        if not re.fullmatch(r"\d{5}", code) or lot <= 0:
            continue
        out[code + ".HK"] = {
            "name": row[1],
            "english": row[1],
            "lot": lot,
            "board": "GEM" if "GEM" in str(row[3]) else "HKEX",
        }
    book.close()
    return out, [
        {
            "name": "港交所 · 港元股票名录",
            "count": len(out),
            "date": str(as_of) if as_of else None,
            "url": HKEX,
            "forward": bool(as_of and as_of > day),
        }
    ]


def _us(client: Client, day: date, profiles=None) -> tuple[dict, list]:
    import pandas as pd

    out, logs = {}, []
    for filename, column in (("nasdaqlisted.txt", "Symbol"), ("otherlisted.txt", "ACT Symbol")):
        url = NASDAQ + filename
        count = 0
        try:
            df = pd.read_csv(BytesIO(client.get(url)), sep="|", dtype=str, keep_default_na=False)
            for row in df.to_dict("records"):
                code = row[column]
                name = row["Security Name"]
                if (
                    row.get("Test Issue") != "N"
                    or row.get("ETF") != "N"
                    or (not re.fullmatch(r"[A-Z]{1,5}(?:\.[AB])?", code))
                ):
                    continue
                if re.search(
                    r"\b(?:warrants?|units?|rights?|preferred|debentures?|notes?|fund|etf|etn)\b",
                    name,
                    re.I,
                ):
                    continue
                # Nasdaq Trader sometimes lists just the legal name, e.g. TSM. In those
                # cases insist on an independent common equity / depositary receipt record.
                confirmed = (profiles or {}).get(code, {}).get("securityType") in (
                    "美股",
                    "美国存托凭证",
                )
                if not confirmed and not re.search(
                    r"\b(?:common|ordinary|shares?|depositary|ADSs?|ADRs?|stock)\b", name, re.I
                ):
                    continue
                if column != "Symbol" and row.get("Exchange") not in {"N", "A", "Z"}:
                    continue
                out[code] = {
                    "name": name,
                    "english": name,
                    "lot": 1,
                    "board": "NASDAQ" if column == "Symbol" else row["Exchange"],
                }
                count += 1
        except (FeedError, ValueError, KeyError):
            pass
        logs.append(
            {
                "name": "Nasdaq Trader · " + ("纳斯达克" if column == "Symbol" else "其他交易所"),
                "count": count,
                "url": url,
            }
        )
    for size in (500, 400, 600):
        url = (
            SP500
            if size == 500
            else f"https://en.wikipedia.org/wiki/List_of_S%26P_{size}_companies"
        )
        count = 0
        try:
            content = client.get(url)
            if size == 500:
                panel = pd.read_csv(BytesIO(content), dtype=str, keep_default_na=False)
            else:
                panel = pd.read_html(StringIO(content.decode()), keep_default_na=False)[0]
            for row in panel.to_dict("records"):
                code = str(row["Symbol"]).strip().replace("-", ".")
                if not re.fullmatch(r"[A-Z]{1,5}(?:\.[AB])?", code):
                    continue
                if row.get("Date added", "")[:10] > day.isoformat():
                    continue
                info = out.setdefault(
                    code, {"name": row["Security"], "board": row.get("Exchange", "US"), "lot": 1}
                )
                info.update(
                    english=row["Security"],
                    group=f"标普{size}",
                    sector=US_SECTORS.get(row["GICS Sector"], row["GICS Sector"]),
                )
                if number(row.get("CIK")):
                    info["cik"] = str(int(float(row["CIK"]))).zfill(10)
                count += 1
        except (FeedError, ImportError, ValueError, KeyError, IndexError):
            pass
        logs.append({"name": f"标普 {size} · 公开成分参考", "count": count, "url": url})
    return out, logs


def directory(client: Client, market: Market, day: date, profiles=None) -> tuple[dict, list]:
    if market.code == "us":
        listings, logs = _us(client, day, profiles)
    elif market.code == "hk" and restricted_hkex(HKEX):
        listings, logs = hk_profiles(profiles or {}, day)
    else:
        listings, logs = {"cn": _cn, "hk": _hk}[market.code](client, day)
    if len(listings) < 100:
        raise FeedError("股票名录异常，使用历史缓存")
    return listings, logs


def vendor_code(market: str, symbol: str) -> str:
    if market == "us":
        return "us" + symbol
    return symbol[-2:].lower() + symbol.split(".")[0]


def parse_quotes(content: bytes, requested: dict[str, str], market: str, until: date) -> dict:
    quotes = {}
    for name, fields in re.findall(
        r'v_([a-zA-Z0-9.]+)="([^"]+)"', content.decode("gb18030", "replace")
    ):
        key = requested.get(name)
        v = fields.split("~")
        if not key or len(v) < 46 or not v[1] or not number(v[3], 0) > 0:
            continue
        try:
            dt = date.fromisoformat(re.sub(r"\D", "", v[30])[:8])
        except ValueError:
            continue
        if dt > until:
            continue
        amount = number(v[37], 0) * (10000 if market == "cn" else 1)
        pe = number(v[39])
        pb = number(v[46]) if market == "cn" and len(v) > 46 else None
        quotes[key] = {
            "name": v[1].strip(),
            "date": dt.isoformat(),
            "price": number(v[3]),
            "change": number(v[32]),
            "prev": number(v[4]),
            "amount": amount,
            "cap": number(v[45], 0) * 100_000_000,
            "pe": pe if pe and abs(pe) < 1e4 else None,
            "pb": pb if pb and abs(pb) < 1000 else None,
            "id": v[2],
            "shares": number(v[6], 0) * (100 if market == "cn" and not key.startswith("68") else 1),
            "open": number(v[5]),
            "high": number(v[33]),
            "low": number(v[34]),
        }
        if market == "hk" and len(v) > 75 and v[2] == key[:5]:
            quotes[key].update(
                tradeLot=int(v[60]) if re.fullmatch(r"[1-9]\d{0,6}", v[60]) else None,
                securityClass=v[63],
                currency=v[75],
            )
    return quotes


def quotes(client: Client, market: Market, symbols: list[str], until: date, *, chunk=75) -> dict:
    result = {}
    symbols = list(dict.fromkeys(symbols))
    for offset in range(0, len(symbols), chunk):
        codes = {vendor_code(market.code, s): s for s in symbols[offset : offset + chunk]}
        try:
            data = client.get(TENCENT + ",".join(codes), gap=0.42)
            result.update(parse_quotes(data, codes, market.code, until))
        except FeedError:
            if "qt.gtimg.cn" in client.blocked:
                break
        client.report(market.code, "quotes", min(offset + chunk, len(symbols)), len(symbols))
    return result


def join_listings(
    market: Market, listing: dict, quotes_by_code: dict, profiles: dict, reports: dict, day: date
) -> dict:
    result = {}
    for code, row in listing.items():
        report = reports.get(code, {})
        info = profiles.get(code, {})
        if (
            info.get("orgCode")
            and report.get("orgCode")
            and str(info["orgCode"]) != str(report["orgCode"])
        ):
            report = {}
        q = quotes_by_code.get(code, {})
        if info.get("listed", "") > day.isoformat():
            continue
        if (
            market.code == "hk"
            and row.get("profileOnly")
            and (q.get("currency") != "HKD" or q.get("securityClass") != "GP")
        ):
            continue
        sector = row.get("sector") or report.get("sector") or info.get("sector") or "未分类"
        name = q.get("name") or info.get("name") or row.get("name") or code
        group = row.get("group")
        if not group:
            if market.code == "cn":
                group = {"BJ": "北交所"}.get(row["board"], "其他 A 股")
            elif market.code == "hk":
                group = "港股创业板" if row.get("board") == "GEM" else "港股主板"
            else:
                group = "其他美股"
        lot_confirmed = market.code != "hk" or row.get("lot") == info.get("tradeLot")
        if market.code == "hk" and (row.get("profileOnly") or "tradeLot" in q):
            lot_confirmed = lot_confirmed and row.get("lot") == q.get("tradeLot")
        org = str(info.get("orgCode") or report.get("orgCode") or "")
        issuer_key = "em:" + org if re.fullmatch(r"[1-9]\d{6,11}", org) else ""
        result[code] = {
            **row,
            "lotConfirmed": lot_confirmed,
            "symbol": code,
            "name": name,
            "group": group,
            "sector": sector,
            "issuerKey": issuer_key,
            "securityType": info.get("securityType"),
            "quote": q,
            "listed": info.get("listed"),
            "company": info.get("company") or {},
            "report": report,
        }
    return result


def non_equity(market: str, row: dict) -> str:
    """Keep rights, temporary counters and known fund / debt issues searchable only."""
    name = row.get("name") or row.get("quote", {}).get("name") or ""
    english = row.get("english") or ""
    if market == "hk" and re.search(r"(?:股[权權]|[（(][旧舊][)）])$", name):
        return "供股权或临时证券代码"
    if market != "us":
        return ""
    if re.search(r"基金|[优優]先股|\b(?:ETF|ETN|Pfd|Prf|Pref|warrants?|ADW|bonds?)\b", name, re.I):
        return "基金、优先股或其他非普通股"
    # Some issuer names include 'Preferred' or even 'Pfd' in the directory.
    # A corroborated ordinary share is not excluded just for that string.
    if re.search(
        r"\b(?:warrants?|ADW|(?:preferred|preference)\s+(?:shares?|stock))\b", english, re.I
    ):
        return "权证或优先股"
    if not row.get("securityType") and re.search(
        r"\b(?:income|municipal|debt|term)\b.*\btrust\b|\bbeneficial interest\b", english, re.I
    ):
        return "信托证券类别待核实"
    return ""


def research_histories(market: str, rows: dict, histories: dict) -> dict:
    """Keep ticker re-use before a confirmed listing out of the training data."""
    result = {}
    for code, bars in histories.items():
        row = rows.get(code) or {}
        if non_equity(market, row):
            continue
        listed = row.get("listed") or ""
        if re.fullmatch(r"\d{4}-\d{2}-\d{2}", listed):
            bars = bars[bars[:, 0] >= int(listed.replace("-", ""))]
        if len(bars):
            result[code] = bars
    return result


def discovery_key(row: dict) -> tuple:
    q = row["quote"]
    return (
        q.get("date", ""),
        (max(0, q.get("cap", 0)) ** 0.6) * (max(0, q.get("amount", 0)) ** 0.4),
        row["symbol"],
    )


def choose(market: Market, rows: dict, day: date, count: int, watched=()) -> list[str]:
    """Build a bounded historical panel from the liquid portion of the larger directory."""
    preferred = {"沪深300", "中证500", "标普500"}
    stock = sorted(rows.values(), key=discovery_key, reverse=True)
    fresh = [
        r
        for r in stock
        if r["quote"].get("date") == day.isoformat()
        and r["quote"].get("amount", 0) > 0
        and not (market.code == "cn" and re.search(r"^(?:\*?ST|退)", r["name"], re.I))
    ]
    base = [r["symbol"] for r in fresh if r["group"] in preferred]
    eligible = [r["symbol"] for r in fresh if r["quote"]["cap"] >= market.min_cap * 0.5]
    rest = [r["symbol"] for r in fresh]
    priority = [s for s in watched if s in rows]
    ordered = list(dict.fromkeys(priority + base + eligible + rest))
    return ordered[: max(len(priority), count)]
