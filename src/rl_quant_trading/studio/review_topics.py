"""Grounded review prompts. The local model selects a check, never the text or a number.

Each option is available only with its two cited materials. Numbered options
are rebuilt from the exact same published snapshot after the model exits.
"""

from __future__ import annotations

import re
from datetime import date
from math import isfinite


def finite(v):
    return type(v) in (float, int) and isfinite(v)


def gap(later, earlier):
    try:
        return (date.fromisoformat(later) - date.fromisoformat(earlier)).days
    except (ValueError, TypeError):
        return None


def measure(stats, index, rpt, h):
    """Only compare the same horizons and units. Report YOY is already in %."""
    metrics = {}
    stock = stats.get(f"r{h}")
    market = index.get(f"r{h}")
    if finite(stock) and finite(market):
        metrics["relative"] = round(100 * (stock - market), 2)
    net, revenue = rpt.get("profitYoY"), rpt.get("salesYoY")
    if finite(net) and finite(revenue):
        metrics["growthGap"] = round(net - revenue, 2)
    roe = rpt.get("roe")
    if any(finite(v) and abs(v) >= limit for v, limit in [(net, 200), (revenue, 200), (roe, 100)]):
        metrics["outlier"] = True
    return metrics


def topics(case):
    rows = {}
    for v in case["evidence"]:
        rows.setdefault(v["kind"], v)
    stock, market = rows.get("量价"), rows.get("市场")
    filing, news, books = rows.get("公告"), rows.get("新闻"), rows.get("财报")
    calendar = rows.get("日历")
    checks = {}
    date_key = case.get("asOf")
    h = case.get("h")
    metrics = case.get("metrics", {})
    ref = metrics.get("relative")
    spread = metrics.get("growthGap")

    def add(code, one, two, category, question, check, observation=""):
        if not one or not two or one["id"] == two["id"]:
            return
        checks[code] = {
            "refs": [one["id"], two["id"]],
            "focus": category,
            "question": question,
            "check": check,
            "observation": observation,
        }

    add(
        "relative",
        stock,
        market,
        "持续性",
        "扣除市场整体涨跌后，个股的相对表现是否只集中在少数交易日？",
        "在同一段日线中对比个股、所属行业和指数，移除波动最大的一天后再核对累计差异。",
        f"近 {h} 个交易日，个股与指数的涨跌幅相差 {ref:+.2f} 个百分点。" if finite(ref) else "",
    )
    if books:
        if metrics.get("outlier"):
            add(
                "base",
                books,
                stock or market,
                "盈利质量",
                "财务比率是否受上期低基数、净资产偏小或非经常项目影响？",
                "查原币报表中的上期数、本期数、归母权益和现金流，再与同一公司的历史区间比较。",
                "至少一项财报比率的绝对值较高，需先核对分母与单位。",
            )
        if finite(spread):
            add(
                "earnings",
                books,
                stock or market,
                "盈利质量",
                "净利润和营收增速的差异能否延续，近期价格表现又隐含了哪些预期？",
                "在相同报告口径下拆开毛利率、费用、税项和一次性损益，核对经营现金流，再看实际披露后的行情。",
                f"报告期内净利润同比减去营收同比为 {spread:+.2f} 个百分点。",
            )
        else:
            add(
                "period",
                books,
                stock or market,
                "盈利质量",
                "报告期与当前行情窗口是否可比，最新盈利情况还有哪些空白？",
                "先核对报告期、币种和实际披露时点，再找同口径的上一期数据。",
            )
    if filing:
        title = filing.get("text", "")
        age = gap(date_key, filing.get("day"))
        if age is not None and age < 0:
            add(
                "future",
                filing,
                stock or market,
                "事件影响",
                "公告晚于行情截止日，下一交易日能观察到哪些变化？",
                "查交易所实际披露时间，等后续完整收盘后再比对个股、行业和市场。",
                f"公告日期在行情截止日之后 {-age} 天。",
            )
        elif age is not None:
            add(
                "event",
                filing,
                stock or market,
                "事件影响",
                "公告的实际披露时点和价格变动的先后顺序是什么？",
                "先读原文，区分盘前、盘中与盘后。再检查首个可反应交易日的成交量和相对指数表现。",
                f"公告日期距行情截止日 {age} 个自然日。",
            )
        if re.search(
            "持股变动|持倉變動|持仓变动|持股變動|拟议出售证券|减持|增持|減持|回购|回購|form.?4",
            title,
            re.I,
        ):
            add(
                "ownership",
                filing,
                stock or market,
                "事件影响",
                "这份权益变动披露对应的是什么行为，实际发生日和披露日相隔多久？",
                "核对交易主体、变动原因、实际日期与股数。区分计划、已执行、股权激励和被动变化，避免从标题推断交易方向。",
            )
        if re.search(
            "担保|擔保|债券|債券|融資|融资|借款|贷款|貸款|可转债|發債|notes? offering|debt",
            title,
            re.I,
        ):
            add(
                "funding",
                filing,
                books,
                "风险暴露",
                "这项融资或担保的责任主体、规模和期限，会不会改变后续现金流风险？",
                "从公告正文查生效条件、币种和期限。用同一主体报表中的现金、短债和利息费用作参照，区分授信额度与已使用金额。",
            )
        if re.search(
            "季报|季報|年度报告|年度報告|业绩|業績|财务报告|財務報告|10-[QK]|20-F|earnings",
            title,
            re.I,
        ):
            add(
                "published",
                filing,
                books,
                "盈利质量",
                "公告与财报指标对应的报告期和披露版本是否一致？",
                "区分预告、快报、正式披露和更正版本，按同一币种和期间重算同比。",
            )
    if news:
        add(
            "headline",
            news,
            stock or market,
            "事件影响",
            "这条报道指向的是新事实还是已知信息，发布时间与行情窗口是否重合？",
            "顺着原文找到最早的一手披露，核实公司主体和事件时间。若只有转载或行情综述，保留为线索。",
        )
        if filing:
            # Only offer a double-counting check, never imply causation
            # between events just because their timestamps are close.
            def terms(row):
                text = re.sub(r"[\W_]+", "", row.get("text", "").casefold())
                name = case.get("name", "").casefold()
                if name:
                    text = text.replace(name, "")
                return {text[i : i + 5] for i in range(len(text) - 4)}

            if terms(filing) & terms(news):
                add(
                    "repeat",
                    filing,
                    news,
                    "证据独立性",
                    "新闻和公告是否都来自同一份披露，报道有没有新增的可核实信息？",
                    "核对原始链接、首次发布时间和主体。相同事件的转载只算一条线索。",
                    "两条标题存在相同的连续文字，尚未确认涉及同一事件。",
                )
    if calendar and (distance := gap(calendar.get("day"), date_key)) is not None and distance >= 0:
        add(
            "calendar",
            calendar,
            stock or market,
            "风险暴露",
            "预告日期会不会落在观察期内，若日期变更要重新核对哪些假设？",
            "先查发行人的最新安排和当地休市日，再核查事件发生前后首个完整交易日的行情。",
            f"预告日距行情截止日 {distance} 个自然日。",
        )
    for i, event in enumerate(r for r in case["evidence"] if r["kind"] == "产业"):
        add(
            f"industry{i + 1}",
            event,
            books,
            "行业传导",
            "这项行业指标能通过哪些收入或成本项目影响公司，合同约定会让影响滞后多久？",
            "先确认实际业务敞口、定价方式和结算币种，再对照后续财报。单个观测值不足以判断趋势。",
        )
    if len(case["evidence"]) >= 2:
        first, second = case["evidence"][:2]
        add(
            "uncertain",
            first,
            second,
            "证据不足",
            "两条资料的时间、口径和来源是否足以支持同一个判断？",
            "先补充原始数据及实际披露时间。若仍无法交叉验证，保持观察。",
        )
    return checks


def relevant(case):
    """Prioritize evidence within this horizon. All checks remain available manually."""
    checks = topics(case)
    lookup = {v["id"]: v for v in case["evidence"]}
    since, until = case.get("since"), case.get("until")
    for name, item in list(checks.items()):
        refs = [lookup[key] for key in item["refs"]]
        if name == "uncertain":
            continue
        if any(
            (v["kind"] in {"公告", "新闻"} and since and (v.get("day") or "") < since)
            or (v["kind"] == "日历" and until and (v.get("day") or "") > until)
            for v in refs
        ):
            del checks[name]
    if {"funding", "published", "ownership"} & checks.keys():
        checks.pop("event", None)
    if "repeat" in checks:
        checks.pop("headline", None)
        checks.pop("event", None)
    if case.get("h") == 63 and ("period" in checks or "earnings" in checks):
        for k in ("event", "headline", "relative"):
            checks.pop(k, None)
        if "base" in checks:
            for k in list(checks):
                if k.startswith("industry") or k in ("period", "earnings", "ownership"):
                    del checks[k]
    elif case.get("h") == 5 and any(
        k in checks for k in ("relative", "event", "future", "ownership", "funding", "calendar")
    ):
        # The market-relative change is already printed in the rule panel.
        # Prefer a timely primary disclosure or scheduled event if available.
        if {
            "event",
            "future",
            "ownership",
            "funding",
            "calendar",
            "published",
            "repeat",
        } & checks.keys():
            checks.pop("relative", None)
        for k in list(checks):
            if k.startswith("industry") or k in ("period", "earnings"):
                del checks[k]
    return checks
