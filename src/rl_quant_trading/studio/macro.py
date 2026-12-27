"""Public economic indicators with their own effective dates and units."""

from __future__ import annotations

import csv
from calendar import monthrange
from datetime import datetime, timedelta
from functools import partial
from xml.etree import ElementTree

from .fundamentals import CN_DC, number
from .markets import SHANGHAI, stamp
from .net import FeedError

SHIBOR = "https://www.chinamoney.com.cn/ags/ms/cm-u-bk-shibor/ShiborHis"
NYFED = "https://markets.newyorkfed.org/api/rates/"
LPR = "https://www.chinamoney.com.cn/chinese/bklpr/"
PMI = "https://www.stats.gov.cn/sj/zxfb/"
HKMA = (
    "https://api.hkma.gov.hk/public/market-data-and-statistics/daily-monetary-statistics/"
    "daily-figures-interbank-liquidity"
)
HKMA_DOCS = (
    "https://apidocs.hkma.gov.hk/documentation/market-data-and-statistics/"
    "daily-monetary-statistics/daily-figures-interbank-liquidity/"
)
YIELDS = "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/pages/xml"
UST = (
    "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/"
    "TextView?type=daily_treasury_yield_curve"
)
VIX = "https://cdn.cboe.com/api/global/us_indices/daily_prices/VIX_History.csv"
HK_MONETARY = (
    "market-data-and-statistics/monthly-statistical-bulletin/financial/monetary-statistics"
)
HK_MONTHLY = "https://apidocs.hkma.gov.hk/documentation/" + HK_MONETARY + "/"
EM_ECONOMY = "https://data.eastmoney.com/cjsj/"
MAINLAND = (
    (
        "货币供应",
        "hbgyl",
        "CURRENCY_SUPPLY",
        [("BASIC_CURRENCY_SAME", "国内 M2 同比", "%"), ("CURRENCY_SAME", "国内 M1 同比", "%")],
    ),
    ("新增信贷", "xzxd", "RMB_LOAN", [("RMB_LOAN", "人民币新增信贷", "亿元")]),
    ("社会消费", "xfp", "TOTAL_RETAIL", [("RETAIL_TOTAL_SAME", "社零总额同比", "%")]),
    ("工业生产", "gyzjz", "INDUS_GROW", [("BASE_SAME", "规上工业增加值同比", "%")]),
    (
        "海关进出口",
        "hgjck",
        "CUSTOMS",
        [
            ("EXIT_BASE_SAME", "出口金额同比（美元）", "%"),
            ("IMPORT_BASE_SAME", "进口金额同比（美元）", "%"),
        ],
    ),
)


def _readings(rows, time_field, keys, source, link, now, *, monthly=False):
    today = now.astimezone(SHANGHAI).date()
    out = []
    for field, name, unit in keys:
        observations = {}
        for row in rows:
            raw = row.get(field)
            if not row.get(time_field) or number(raw) is None:
                continue
            day = datetime.fromisoformat(row[time_field][:10]).date()
            if day <= today:
                observations[day] = float(raw)
        days = sorted(observations, reverse=True)
        if not days:
            continue
        dt = days[0]
        recent = observations[dt]
        previous = observations[days[1]] if len(days) >= 2 else None
        delta = recent - previous if previous is not None else None
        out.append(
            {
                "key": field,
                "name": name,
                "value": round(recent, 4),
                "unit": unit,
                "change": round(delta, 5) if delta is not None else None,
                "day": str(dt),
                "stale": (today - dt).days > (65 if monthly else 10),
                "monthly": monthly,
                "source": source,
                "url": link,
                "history": [
                    [str(d), round(observations[d], 5)]
                    for d in reversed(days[: 24 if monthly else 63])
                ],
                "observed": stamp(),
            }
        )
    if not out:
        raise FeedError("无有效经济指标")
    return out


def _em(client, name, field):
    raw = client.json(
        CN_DC,
        params={
            "reportName": name,
            "columns": "ALL",
            "pageSize": 24,
            "pageNumber": 1,
            "sortColumns": field,
            "sortTypes": "-1",
        },
    )
    return raw["result"]["data"]


def domestic(client, now, *, entry):
    label, slug, key, fields = entry
    data = _em(client, "RPT_ECONOMY_" + key, "REPORT_DATE")
    values = _readings(
        data,
        "REPORT_DATE",
        fields,
        "东方财富 · " + label,
        EM_ECONOMY + slug + ".html",
        now,
        monthly=True,
    )
    for value in values:
        # e.g. industrial production and PPI both use the raw field BASE_SAME.
        value["key"] = key + "_" + value["key"]
    return values


def hk_monthly(client, now):
    data = client.json(
        "https://api.hkma.gov.hk/public/" + HK_MONETARY, params={"pagesize": 42}, gap=1.2
    )
    # The bulletin includes YYYY-00 annual summaries alongside monthly observations.
    records = {}
    for record in data["result"]["records"]:
        period = record.get("end_of_month") or ""
        try:
            datetime.strptime(period, "%Y-%m")
        except (ValueError, TypeError):
            continue
        records[period] = record
    rows = []
    for period, x in records.items():
        y, m = map(int, period.split("-"))
        previous = records.get(f"{y - 1}-{m:02d}", {})
        row = {
            "month": period + f"-{monthrange(y, m)[1]:02d}",
            "yield_govbond_10y": x.get("yield_govbond_10y"),
            "best_lending_rate": x.get("best_lending_rate"),
        }
        for field in ["m2_total", "m2_hkd"]:
            before = number(previous.get(field))
            current = number(x.get(field))
            if before and before > 0 and current is not None and current > 0:
                row[field + "_yoy"] = 100 * (current / before - 1)
        if number(x.get("aggr_balance")) is not None:
            row["hk_balance"] = float(x["aggr_balance"]) / 100
        rows.append(row)
    return _readings(
        rows,
        "month",
        [
            ("m2_total_yoy", "香港 M2 同比", "%"),
            ("m2_hkd_yoy", "港元 M2 同比", "%"),
            ("hk_balance", "银行体系总结余", "亿港元"),
            ("yield_govbond_10y", "港元 10 年债息", "%"),
            ("best_lending_rate", "最优惠贷款利率", "%"),
        ],
        "香港金管局 · 月报",
        HK_MONTHLY,
        now,
        monthly=True,
    )


def lpr(client, now):
    return _readings(
        _em(client, "RPTA_WEB_RATE", "TRADE_DATE"),
        "TRADE_DATE",
        [("LPR1Y", "1 年期 LPR", "%"), ("LPR5Y", "5 年期以上 LPR", "%")],
        "东方财富 · LPR",
        LPR,
        now,
        monthly=True,
    )


def pmi(client, now):
    return _readings(
        _em(client, "RPT_ECONOMY_PMI", "REPORT_DATE"),
        "REPORT_DATE",
        [("MAKE_INDEX", "制造业 PMI", ""), ("NMAKE_INDEX", "非制造业商务活动", "")],
        "东方财富 · 宏观",
        PMI,
        now,
        monthly=True,
    )


def shibor(client, now):
    today = now.astimezone(SHANGHAI).date()
    raw = client.json(
        SHIBOR,
        params={
            "lang": "CN",
            "startDate": str(today - timedelta(days=30)),
            "endDate": str(today),
            "pageSize": 30,
            "pageNum": 1,
        },
    )
    return _readings(
        raw["records"],
        "showDateCN",
        [("1W", "Shibor 1 周", "%"), ("3M", "Shibor 3 个月", "%")],
        "中国货币网",
        "https://www.chinamoney.com.cn/chinese/bkshibor/",
        now,
    )


def hkma(client, now):
    raw = client.json(HKMA, params={"pagesize": 63}, gap=1.2)
    fields = [
        ("hibor_fixing_1m", "1 个月 HIBOR", "%"),
        ("hibor_overnight", "隔夜 HIBOR", "%"),
        ("disc_win_base_rate", "基本利率", "%"),
    ]
    return _readings(raw["result"]["records"], "end_of_date", fields, "香港金管局", HKMA_DOCS, now)


def treasury(client, now, *, real=False):
    items = []
    for year in [now.year, now.year - 1]:
        xml = client.get(
            YIELDS,
            params={
                "data": "daily_treasury_real_yield_curve" if real else "daily_treasury_yield_curve",
                "field_tdr_date_value": year,
            },
            max_bytes=2_000_000,
        )
        if b"<!ENTITY" in xml.upper() or b"<!DOCTYPE" in xml.upper():
            raise FeedError("不支持的 XML 格式")
        doc = ElementTree.fromstring(xml)
        for row in doc.findall(".//{*}properties"):
            values = {el.tag.split("}")[-1]: el.text for el in row}
            if (
                number(values.get("BC_2YEAR")) is not None
                and number(values.get("BC_10YEAR")) is not None
            ):
                values["spread"] = (float(values["BC_10YEAR"]) - float(values["BC_2YEAR"])) * 100
            items.append(values)
        if len(items) >= 63:
            break
    if real:
        return _readings(
            items,
            "NEW_DATE",
            [("TC_5YEAR", "美国 5 年实际利率", "%"), ("TC_10YEAR", "美国 10 年实际利率", "%")],
            "美国财政部 · TIPS",
            UST.replace("treasury_yield", "treasury_real_yield"),
            now,
        )
    return _readings(
        items,
        "NEW_DATE",
        [
            ("BC_10YEAR", "美国 10 年期国债", "%"),
            ("BC_3MONTH", "美国 3 个月国债", "%"),
            ("BC_30YEAR", "美国 30 年期国债", "%"),
            ("BC_2YEAR", "美国 2 年期国债", "%"),
            ("spread", "10 年与 2 年利差", "bp"),
        ],
        "美国财政部",
        UST,
        now,
    )


def vix(client, now):
    raw = client.get(VIX)
    entries = list(csv.DictReader(raw.decode("utf-8-sig").splitlines()))[-63:]
    for row in entries:
        row["day"] = datetime.strptime(row["DATE"], "%m/%d/%Y").date().isoformat()
    return _readings(entries, "day", [("CLOSE", "VIX 波动率指数", "")], "Cboe", VIX, now)


BLS = "https://api.bls.gov/publicAPI/v1/timeseries/data/"
BLS_OVERVIEW = "https://www.bls.gov/"
ECB = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist-90d.xml"
ECB_PAGE = "https://www.ecb.europa.eu/stats/policy_and_exchange_rates/euro_reference_exchange_rates/html/index.en.html"


def china_prices(client, now):
    output = []
    for report, field, label in [
        ("CPI", "NATIONAL_SAME", "国内 CPI 同比"),
        ("PPI", "BASE_SAME", "国内 PPI 同比"),
    ]:
        rows = _em(client, "RPT_ECONOMY_" + report, "REPORT_DATE")
        output.extend(
            _readings(
                rows,
                "REPORT_DATE",
                [(field, label, "%")],
                "东方财富 · 物价",
                PMI,
                now,
                monthly=True,
            )
        )
    return output


def bls(client, now, series):
    """Use unadjusted CPI-U for YoY, not an alternative seasonally adjusted monthly change."""
    result = client.json(BLS + series, gap=1.2, max_bytes=300_000)
    data = result["Results"]["series"][0]
    if data["seriesID"] != series or result["status"] != "REQUEST_SUCCEEDED":
        raise FeedError("BLS 序列不匹配")
    by_month = {}
    for point in data["data"]:
        key = point["period"]
        if not (key.startswith("M") and key[1:].isdigit() and 1 <= int(key[1:]) <= 12):
            continue
        if number(point["value"]) is not None:
            by_month[int(point["year"]), int(key[1:])] = float(point["value"])
    rows = []
    label, unit, slug = {
        "CUUR0000SA0": ("美国 CPI 同比", "%", "cpi/"),
        "LNS14000000": ("美国失业率", "%", "cps/"),
        "CES0000000001": ("非农就业月增", "万人", "ces/"),
        "CES0500000003": ("美国私营时薪同比", "%", "ces/"),
        "LNS11300000": ("美国劳动参与率", "%", "cps/"),
    }[series]
    for (year, month), value in by_month.items():
        if series in ("CUUR0000SA0", "CES0500000003"):
            prior = by_month.get((year - 1, month))
            if not prior:
                continue
            value = 100 * (value / prior - 1)
        elif series == "CES0000000001":
            prior = by_month.get((year, month - 1) if month > 1 else (year - 1, 12))
            if prior is None:
                continue
            value = (value - prior) / 10
        rows.append(
            {
                "date": f"{year:04d}-{month:02d}-01",
                series: value,
            }
        )
    return _readings(
        rows,
        "date",
        [(series, label, unit)],
        "美国劳工统计局",
        BLS_OVERVIEW + slug,
        now,
        monthly=True,
    )


def exchange(client, now, market):
    content = client.get(ECB, max_bytes=600_000)
    if b"<!ENTITY" in content.upper() or b"<!DOCTYPE" in content.upper():
        raise FeedError("不支持的汇率格式")
    rows = []
    for point in ElementTree.fromstring(content).findall(".//{*}Cube[@time]"):
        rel = {r.get("currency"): number(r.get("rate")) for r in point}
        if all(rel.get(k) and rel[k] > 0 for k in ("USD", "CNY", "HKD")):
            rows.append(
                {
                    "day": point.get("time"),
                    "USDCNY": rel["CNY"] / rel["USD"],
                    "USDHKD": rel["HKD"] / rel["USD"],
                    "CNYHKD": rel["HKD"] / rel["CNY"],
                    "EURUSD": rel["USD"],
                }
            )
    fields = {
        "cn": [("USDCNY", "美元 / 人民币", "")],
        "hk": [("USDHKD", "美元 / 港元", ""), ("CNYHKD", "人民币 / 港元", "")],
        "us": [("EURUSD", "欧元 / 美元", ""), ("USDCNY", "美元 / 人民币", "")],
    }
    return _readings(rows, "day", fields[market], "欧洲央行 · 参考汇率", ECB_PAGE, now)


def overnight(client, now, kind):
    segment, label = {
        "sofr": ("secured", "隔夜担保融资利率"),
        "effr": ("unsecured", "有效联邦基金利率"),
    }[kind]
    url = f"{NYFED}{segment}/{kind}/last/10.json"
    values = client.json(url, gap=1.0)["refRates"]
    rows = [
        {"day": r["effectiveDate"], kind: r["percentRate"]}
        for r in values
        if r["type"] == kind.upper()
    ]
    return _readings(rows, "day", [(kind, label, "%")], "纽约联储", url, now)


def indicators(market):
    return (
        {
            "cn": [
                ("中国货币网", SHIBOR, shibor),
                ("贷款市场报价利率", LPR, lpr),
                ("采购经理指数", PMI, pmi),
                ("中国 CPI / PPI", PMI, china_prices),
            ],
            "hk": [
                ("香港金管局 · 拆息", HKMA_DOCS, hkma),
                ("香港金管局 · 货币统计", HK_MONTHLY, hk_monthly),
                ("美国财政部", UST, treasury),
                ("采购经理指数", PMI, pmi),
                ("中国 CPI / PPI", PMI, china_prices),
            ],
            "us": [
                ("美国财政部", UST, treasury),
                ("Cboe · VIX", VIX, vix),
                (
                    "美国劳工统计局 · 非农",
                    BLS_OVERVIEW + "ces/",
                    lambda c, t: bls(c, t, "CES0000000001"),
                ),
                (
                    "美国劳工统计局 · 工资",
                    BLS_OVERVIEW + "ces/",
                    lambda c, t: bls(c, t, "CES0500000003"),
                ),
                (
                    "美国劳工统计局 · 参与率",
                    BLS_OVERVIEW + "cps/",
                    lambda c, t: bls(c, t, "LNS11300000"),
                ),
                (
                    "美国劳工统计局 · CPI",
                    BLS_OVERVIEW + "cpi/",
                    lambda c, t: bls(c, t, "CUUR0000SA0"),
                ),
                (
                    "美国劳工统计局 · 就业",
                    BLS_OVERVIEW + "cps/",
                    lambda c, t: bls(c, t, "LNS14000000"),
                ),
            ],
        }[market]
        + (
            [
                (
                    "中国 · " + entry[0],
                    EM_ECONOMY + entry[1] + ".html",
                    partial(domestic, entry=entry),
                )
                for entry in MAINLAND
            ]
            if market in {"cn", "hk"}
            else []
        )
        + [("欧洲央行 · 参考汇率", ECB_PAGE, lambda c, t: exchange(c, t, market))]
        + (
            [
                (
                    "美国财政部 · 实际利率",
                    UST.replace("treasury_yield", "treasury_real_yield"),
                    partial(treasury, real=True),
                ),
                (
                    "纽约联储 · SOFR",
                    NYFED + "secured/sofr/last/10.json",
                    lambda c, t: overnight(c, t, "sofr"),
                ),
                (
                    "纽约联储 · EFFR",
                    NYFED + "unsecured/effr/last/10.json",
                    lambda c, t: overnight(c, t, "effr"),
                ),
            ]
            if market in {"hk", "us"}
            else []
        )
    )
