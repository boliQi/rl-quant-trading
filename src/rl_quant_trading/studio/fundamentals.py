"""Reported financial measures. Keep period end, publication and first observation distinct."""

from __future__ import annotations

from datetime import date, datetime, timedelta
import math

from .markets import SHANGHAI, stamp
from .net import Client, FeedError

DC = "https://datacenter.eastmoney.com/securities/api/data/v1/get"
CN_DC = "https://datacenter-web.eastmoney.com/api/data/v1/get"


def number(x, fallback=None):
    try:
        v = float(x)
        return v if math.isfinite(v) else fallback
    except (ValueError, TypeError):
        return fallback


def rows(
    client: Client,
    name: str,
    columns: str,
    *,
    where: str = "",
    sort="SECURITY_CODE",
    api=DC,
    size=500,
    limit=80,
):
    order = ",".join("1" for _ in sort.split(","))
    for page in range(1, limit + 1):
        params = {
            "reportName": name,
            "columns": columns,
            "pageNumber": page,
            "pageSize": size,
            "sortColumns": sort,
            "sortTypes": order,
        }
        if where:
            params["filter"] = where
        raw = client.json(api, params=params, gap=0.54)
        if not raw.get("success"):
            if "暂无" in str(raw.get("message")) or raw.get("code") == 9201:
                return
            raise FeedError(f"{name} 无有效报表")
        result = raw["result"]
        yield from result.get("data") or []
        if page >= int(result.get("pages", 0)):
            return
    raise FeedError(f"{name} 分页数超过预期")


def profiles(client: Client, market: str) -> dict[str, dict]:
    if market == "cn":
        return {}
    columns = "SECUCODE,SECURITY_CODE,SECURITY_NAME_ABBR,BELONG_INDUSTRY,BELONG_MARKET,ORG_CODE"
    if market == "hk":
        columns += ",TRADE_UNIT,LISTING_DATE,ORG_EN_ABBR,CURRENCY"
        where = '(BELONG_MARKET in ("香港主板","香港创业板"))'
    else:
        columns += ",SECURITY_TYPE"
        where = '(SECURITY_TYPE in ("美股","美国存托凭证"))'
    records = {}
    for r in rows(client, f"RPT_{market.upper()}F10_INFO_ORGPROFILE", columns, where=where):
        code = r["SECURITY_CODE"]
        if market == "us" and not r["SECUCODE"].endswith((".N", ".O", ".A")):
            continue
        symbol = code + ".HK" if market == "hk" else code.replace("_", ".")
        records[symbol] = {
            "name": r["SECURITY_NAME_ABBR"],
            "sector": r["BELONG_INDUSTRY"],
            "orgCode": r.get("ORG_CODE"),
            "securityType": r.get("SECURITY_TYPE"),
            "listed": (r.get("LISTING_DATE") or "")[:10],
            "tradeLot": int(number(r.get("TRADE_UNIT"), 0)),
            **(
                {
                    "market": r.get("BELONG_MARKET"),
                    "currency": r.get("CURRENCY"),
                    "english": r.get("ORG_EN_ABBR"),
                }
                if market == "hk"
                else {}
            ),
        }
    return records


def _periods(today: date):
    day = date(today.year, (today.month - 1) // 3 * 3 + 1, 1) - timedelta(days=1)
    for _ in range(2):
        yield day
        day = date(day.year, day.month - 2, 1) - timedelta(days=1)


def _cn(client, today, *, periods=None):
    fields = (
        "SECUCODE,SECURITY_TYPE,ORG_CODE,REPORTDATE,NOTICE_DATE,UPDATE_DATE,WEIGHTAVG_ROE,YSTZ,"
        "SJLTZ,PARENT_NETPROFIT,XSMLL,PUBLISHNAME,BASIC_EPS,MGJYXJJE,TOTAL_OPERATE_INCOME"
    )
    for day in periods or _periods(today):
        if (today - day).days < 2:
            continue
        for r in rows(
            client,
            "RPT_LICO_FN_CPD",
            fields,
            api=CN_DC,
            sort="SECUCODE",
            where=f"(REPORTDATE='{day.isoformat()}')",
        ):
            if r["SECURITY_TYPE"] != "A股":
                continue
            yield (
                r["SECUCODE"],
                {
                    "orgCode": r.get("ORG_CODE"),
                    "period": r["REPORTDATE"][:10],
                    "published": (r.get("NOTICE_DATE") or "")[:10],
                    "updated": (r.get("UPDATE_DATE") or "")[:10],
                    "sector": r["PUBLISHNAME"],
                    "kind": "累计",
                    "roe": number(r["WEIGHTAVG_ROE"]),
                    "salesYoY": number(r["YSTZ"]),
                    "profitYoY": number(r["SJLTZ"]),
                    "profit": number(r["PARENT_NETPROFIT"]),
                    "sales": number(r["TOTAL_OPERATE_INCOME"]),
                    "grossMargin": number(r["XSMLL"]),
                    "eps": number(r["BASIC_EPS"]),
                    "cashPerShare": number(r["MGJYXJJE"]),
                    "ccy": "CNY",
                },
            )


def _other(client, market, today, *, start=None, end=None):
    is_us = market == "us"
    report = "RPT_USF10_FN_GMAININDICATOR" if is_us else "RPT_HKF10_FN_MAININDICATOR"
    profit = "PARENT_HOLDER_NETPROFIT" if is_us else "HOLDER_PROFIT"
    common = (
        f"SECUCODE,SECURITY_CODE,REPORT_DATE,DATE_TYPE_CODE,OPERATE_INCOME,OPERATE_INCOME_YOY,"
        f"{profit},{profit}_YOY,ROE_AVG,GROSS_PROFIT_RATIO,NET_PROFIT_RATIO,DEBT_ASSET_RATIO,BASIC_EPS"
    )
    fields = common + (
        ",NOTICE_DATE,CURRENCY_ABBR"
        if is_us
        else ",PER_NETCASH_OPERATE,CURRENCY,FISCAL_YEAR,REPORT_TYPE,START_DATE"
    )
    cutoff = today - timedelta(days=190 if is_us else 305)
    where = f"(REPORT_DATE>='{start or cutoff}')"
    if end:
        where += f"(REPORT_DATE<'{end}')"
    if is_us:
        where += '(DATE_TYPE_CODE in ("003","006","007","008","001"))'
    for r in rows(client, report, fields, where=where, sort="SECUCODE,REPORT_DATE,DATE_TYPE_CODE"):
        if is_us and not r["SECUCODE"].endswith((".N", ".O", ".A")):
            continue
        symbol = r["SECURITY_CODE"].replace("_", ".") if is_us else r["SECUCODE"]
        annual = r["DATE_TYPE_CODE"] == "001"
        yield (
            symbol,
            {
                "period": r["REPORT_DATE"][:10],
                "published": (r.get("NOTICE_DATE") or "")[:10],
                "kind": "年报" if annual else ("单季" if is_us else "累计"),
                "roe": number(r["ROE_AVG"]),
                "salesYoY": number(r["OPERATE_INCOME_YOY"]),
                "profitYoY": number(r[profit + "_YOY"]),
                "profit": number(r[profit]),
                "sales": number(r["OPERATE_INCOME"]),
                "grossMargin": number(r["GROSS_PROFIT_RATIO"]),
                "netMargin": number(r["NET_PROFIT_RATIO"]),
                "debt": number(r["DEBT_ASSET_RATIO"]),
                "eps": number(r["BASIC_EPS"]),
                "cashPerShare": number(r.get("PER_NETCASH_OPERATE")),
                "ccy": r.get("CURRENCY_ABBR") or r.get("CURRENCY") or "",
                **(
                    {
                        "periodType": r.get("REPORT_TYPE"),
                        "fiscalEnd": r.get("FISCAL_YEAR"),
                        "start": (r.get("START_DATE") or "")[:10],
                    }
                    if not is_us
                    else {}
                ),
            },
        )


def _us_financials(client, today, *, start=None, end=None):
    fields = (
        "SECUCODE,SECURITY_CODE,REPORT_DATE,DATE_TYPE_CODE,NOTICE_DATE,TOTAL_INCOME,"
        "TOTAL_INCOME_YOY,PARENT_HOLDER_NETPROFIT,PARENT_HOLDER_NETPROFIT_YOY,ROE,"
        "BASIC_EPS_CS,CURRENCY"
    )
    where = f"(REPORT_DATE>='{start or today - timedelta(days=190)}')"
    if end:
        where += f"(REPORT_DATE<'{end}')"
    where += '(DATE_TYPE_CODE in ("003","006","007","008","001"))'
    for kind in ("B", "I"):
        for r in rows(
            client,
            f"RPT_USF10_FN_{kind}MAININDICATOR",
            fields,
            where=where,
            sort="SECUCODE,REPORT_DATE,DATE_TYPE_CODE",
        ):
            if not r["SECUCODE"].endswith((".N", ".O", ".A")):
                continue
            yield (
                r["SECURITY_CODE"].replace("_", "."),
                {
                    "period": r["REPORT_DATE"][:10],
                    "published": (r.get("NOTICE_DATE") or "")[:10],
                    "kind": "年报" if r["DATE_TYPE_CODE"] == "001" else "单季",
                    "roe": number(r["ROE"]),
                    "salesYoY": number(r["TOTAL_INCOME_YOY"]),
                    "profitYoY": number(r["PARENT_HOLDER_NETPROFIT_YOY"]),
                    "profit": number(r["PARENT_HOLDER_NETPROFIT"]),
                    "sales": number(r["TOTAL_INCOME"]),
                    "eps": number(r["BASIC_EPS_CS"]),
                    "ccy": r["CURRENCY"] or "",
                },
            )


def _reports(client, market, today):
    if market == "cn":
        yield from _cn(client, today)
    else:
        yield from _other(client, market, today)
    if market == "us":
        yield from _us_financials(client, today)


def read_reports(client: Client, market: str, now: datetime) -> dict[str, dict]:
    today = now.astimezone(SHANGHAI).date()
    output = {}
    observed = stamp()
    for code, report in _reports(client, market, today):
        if (
            max(report["period"], report["published"], report.get("updated", ""))
            > today.isoformat()
        ):
            continue
        if report["published"] and report["published"] < report["period"]:
            continue
        if (today - date.fromisoformat(report["period"])).days > 305:
            continue
        if market != "hk" and not report["published"]:
            continue
        current = output.get(code)
        if current and (current["period"], current["kind"] == "单季") >= (
            report["period"],
            report["kind"] == "单季",
        ):
            continue
        # Never attach an inferred release date to records that lack one.
        output[code] = {**report, "observed": observed, "source": "东方财富 · 财务指标"}
    if len(output) < 10:
        raise FeedError("财报覆盖过少")
    return output
