"""Conditional research plans and local-currency, unlevered paper sizing."""

from __future__ import annotations

from collections import Counter
from datetime import date, datetime, time
import math

from .markets import MARKETS, Market, CALENDAR_YEARS
from .industry import evidence as industry_evidence
from .ranking import issuer, rounded
from .timing import INVALID_DISTANCE, OPEN_WINDOWS, sufficient


def defaults():
    return {
        "budget": {m: mk.default_budget for m, mk in MARKETS.items()},
        "riskPct": 0.5,
        "maxPct": 15,
        "shortPct": 35,
        "skipSectors": [],
        "sectorPct": 20,
        "riskCapPct": 2,
    }


def preferences(raw):
    data = defaults()
    if not isinstance(raw, dict):
        raise ValueError("设置格式错误")
    for key, lo, hi in (
        ("riskPct", 0.1, 2),
        ("maxPct", 1, 25),
        ("shortPct", 0, 100),
        ("sectorPct", 1, 50),
        ("riskCapPct", 0.1, 10),
    ):
        val = raw.get(key, data[key])
        if type(val) not in (int, float) or not lo <= val <= hi:
            raise ValueError("风险参数超出范围")
        data[key] = round(val, 2)
    if not isinstance(raw.get("budget", {}), dict):
        raise ValueError("预算格式错误")
    for m in MARKETS:
        value = raw.get("budget", {}).get(m, data["budget"][m])
        if type(value) not in (int, float) or not 0 <= value <= 100_000_000:
            raise ValueError("请检查本币模拟预算")
        data["budget"][m] = int(value)
    skip = raw.get("skipSectors", [])
    if (
        not isinstance(skip, list)
        or len(skip) > 100
        or any(not isinstance(i, str) or len(i) > 50 for i in skip)
    ):
        raise ValueError("行业过滤格式错误")
    data["skipSectors"] = sorted(set(skip))
    return data


def diagnostic(study: dict) -> dict:
    test = study["test"]
    selected = test.get("metrics", {}).get(study["selected"])
    concerns = []
    if not selected:
        return {"title": "仅观察", "notes": ["量价研究没有足够的完整周期"], "scale": 0.0}
    pause = ""
    if "timing" in study:
        trials = study["timing"].get(study["selected"], {})
        base = trials.get("open", {})
        if not study["validationSupported"] or not sufficient(base, study["horizon"]):
            pause = "起始日验证周期不足"
        elif base["positiveStressed"] <= 0.5:
            pause = f"提高成本后仅 {round(base['positiveStressed'] * base['count'])}/{base['count']} 组盈利"
        elif trials["range"]["positiveStressed"] <= 0.5:
            band = trials["range"]
            pause = f"按区间开盘并提高成本后仅 {round(band['positiveStressed'] * band['count'])}/{band['count']} 组盈利"
        elif base["stressedBeating"] <= 0.5:
            concerns.append("加压后多数起始组未超过基准")
    if test["periods"] < 12:
        concerns.append(f"样本外仅 {test['periods']} 期")
    if selected["return"] < test["index"]["return"]:
        concerns.append("净表现落后于同期指数")
    if selected["stressed"] < 0:
        concerns.append("额外增加 20 个基点成本后为负")
    if selected["drawdown"] <= -0.30:
        concerns.append("曾出现超过 30% 的回撤")
    if selected["ic"] is not None and selected["ic"] <= 0:
        concerns.append("平均排名相关性非正")
    if pause:
        return {"title": "仅观察", "notes": [pause, *concerns], "scale": 0.0}
    return {
        "title": "仅供模拟" if concerns else "持续观察",
        "notes": concerns,
        "scale": 0.5 if concerns else 1.0,
    }


def price_levels(market: Market, h: int, price: float, stat: dict) -> dict:
    """Volatility bands for monitoring. They are not an executable tick or a price forecast."""
    precision = 3 if market.code == "hk" else 2
    atr = max(price * stat["atr"], 0.003 * price, 2 * 10**-precision)
    left, right = OPEN_WINDOWS[h]
    low, high = price + left * atr, price + right * atr
    floor = low - INVALID_DISTANCE[h] * atr
    factor = 1.55 if h == 5 else 2.0
    low, high = round(low, precision), round(high, precision)
    floor = max(10**-precision, round(floor, precision))
    cost = high * market.cost_bps / 10000
    upper = round(high + (high - floor + cost) * factor, precision)
    return {
        "low": low,
        "high": high,
        "invalid": floor,
        "review": upper,
        "atr": rounded(atr, 4),
        "lossPerShare": rounded(high - floor + cost, 6),
        "risk": rounded((high - floor + cost) / high),
    }


def _support(row: dict, stat: dict, h: int, rating: dict, idx: dict) -> list[str]:
    q, rpt = row["quote"], row["report"]
    lines = []
    if h == 5:
        lines.append(
            f"近 5 日 {stat['r5']:+.1%}，相对{idx['name']} {(stat['r5'] - idx['r5']) * 100:+.1f} 个百分点"
        )
        if stat["volumePulse"] is not None:
            lines.append(
                f"近 3 日均量为 20 日均量的 {stat['volumePulse']:.2f} 倍，收盘较 20 日线 {stat['trend']:+.1%}"
            )
    else:
        lines.append(
            f"近 63 日 {stat['r63']:+.1%}，相对{idx['name']} {(stat['r63'] - idx['r63']) * 100:+.1f} 个百分点"
        )
    if stat["currentReport"]:
        values = []
        for field, title in (("salesYoY", "营收同比"), ("profitYoY", "净利同比"), ("roe", "ROE")):
            value = rpt.get(field)
            if value is not None:
                values.append(f"{title} {value:+.1f}%")
        if values:
            lines.append(f"{rpt['period'][:7]} {rpt['kind']}，" + "，".join(values))
    if h == 63:
        if q.get("pe") and q["pe"] > 0:
            lines.append(f"市盈率 {q['pe']:.1f} 倍，估值得分 {rating['parts']['value']:.0f} / 100")
        else:
            lines.append("缺少正市盈率，估值分按中性处理并额外扣分")
    return lines


def describe(
    market: Market,
    row: dict,
    stat: dict,
    rating: dict,
    ctx: dict,
    index: dict,
    risk: dict,
    evidence: dict,
    diag: dict,
    h: int,
    as_of: date,
    schedule=None,
) -> dict:
    """Freeze a plan for a single next opening. A missed opening is never backfilled."""
    q = row["quote"]
    levels = price_levels(market, h, q["price"], stat)
    entry = market.shift(as_of, 1)
    review = market.shift(as_of, h)
    blockers = list(rating["blockers"])
    if not rating.get("checked"):
        blockers.append("未完成公司公告核对")
    if rating["score"] < 60:
        blockers.append("综合分低于 60")
    if risk["factor"] <= 0:
        blockers.append("市场风险暂停新增模拟仓位")
    if not diag["scale"]:
        blockers.append(diag["notes"][0] if diag["notes"] else "量价历史样本过少")
    if any(d.year not in CALENDAR_YEARS for d in (as_of, entry, review)):
        blockers.append("交易日历超出已核实范围")
    if row.get("lotConfirmed") is False:
        blockers.append("每手股数待核对")
    alert = rating.get("alert")
    warnings = []
    scheduled = [e for e in (schedule or []) if str(as_of) < e["day"] <= str(review)]
    meetings = [e for e in ctx.get("agenda", []) if str(as_of) < e["day"] <= str(review)]
    actions = [event for event in scheduled if event.get("kind") == "exDate"]
    disclosures = [event for event in scheduled if event.get("kind") not in ("exDate", "unlock")]
    unlocks = [event for event in scheduled if event.get("kind") == "unlock"]
    near = any(e["day"] <= str(market.shift(as_of, 5)) for e in disclosures)
    if disclosures:
        warning = (
            "持有期内可能发布业绩，需向公司核实日期"
            if any(e.get("estimated") for e in disclosures)
            else "持有期有财报或董事会日程，复核披露时间"
        )
        warnings.append(warning + ("，临近披露，模拟风险额度减半" if near else ""))
        if len({e["day"] for e in disclosures if e.get("kind") == "earnings"}) > 1:
            warnings.append("来源提供的财报日期不一致，按发行人公告复核")
    if actions:
        if any(e["day"] == str(entry) for e in actions):
            blockers.append("观察日可能除权除息，暂停模拟并核对价格口径")
        warnings.append("跟踪期间有除权除息线索，按公司公告核对分配方案和价格口径")
    if unlocks:
        warnings.append(
            f"{unlocks[0]['day']} 有限售股解禁预告，请核实上市流通日和规模。解禁不代表实际减持"
        )
    if alert:
        warnings.append("标题出现风险词，先查看原文并核对是否仍有效")
    if evidence.get("filingsFallback"):
        warnings.append("公告来源暂时不可用，沿用较早记录，请到交易所核对")
    if not evidence.get("newsChecked"):
        warnings.append("个股新闻源未完成检查")
    if not stat["currentReport"]:
        warnings.append("财报缺失或已过期")
    elif row["report"].get("resultsNotice"):
        warnings.append("业绩公告日来自公告索引，财务指标可能事后修订，需与原文核对")
    elif not row["report"].get("published"):
        warnings.append("来源未提供准确披露日期，财报以本机采集时间为准")
    if market.code == "hk":
        warnings.append("请在披露易复核最新公告、董事会安排和除权除息日")
    warnings.extend(key for key in rating["deductions"] if key not in warnings)
    warnings.append(f"近 20 日年化波动 {stat['vol20']:.1%}，跳空可能使实际损失超过预算")
    linked = [r for r in ctx.get("policy", []) if set(r["topics"]).intersection(rating["topics"])]
    return {
        "market": market.code,
        "asOf": str(as_of),
        "symbol": row["symbol"],
        "name": row["name"],
        "issuer": issuer(row),
        "sector": row["sector"],
        "currency": market.currency,
        "lot": row["lot"],
        "horizon": h,
        "entry": str(entry),
        "opening": datetime.combine(entry, time(9, 30), market.tz).isoformat(),
        "midReview": str(market.shift(as_of, 3 if h == 5 else 21)),
        "secondReview": str(market.shift(as_of, 42)) if h == 63 else None,
        "expires": str(review),
        "price": q["price"],
        "change": q.get("change"),
        "score": rating["score"],
        "rank": rating["rank"],
        "comparison": rating.get("comparison"),
        "parts": rating["parts"],
        "deductions": rating["deductions"],
        "levels": levels,
        "status": "observe" if blockers else "paper" if diag["notes"] else "conditional",
        "style": "短线回踩" if h == 5 else "中期跟踪",
        "costBps": market.cost_bps,
        "blockers": list(dict.fromkeys(blockers)),
        "reason": _support(row, stat, h, rating, index),
        "warnings": warnings,
        "alert": alert,
        "policy": linked[:2],
        "industry": industry_evidence(row["sector"], ctx),
        "condition": "仅观察下个交易日开盘。开盘价在区间内、公告复核无异常时才纳入模拟，跳空越界则放弃。",
        "exit": (
            "收盘跌破失效线时重新评估，触及上方观察线先复核强度。第 5 个交易日结束跟踪。"
            if h == 5
            else "每月复核财报、行业与趋势，盈利假设变差或收盘跌破失效线时重新评估。第 63 个交易日结束跟踪。"
        ),
        "events": sorted(
            [*scheduled, *meetings[: max(0, 16 - len(scheduled))]], key=lambda e: e["day"]
        ),
        "scale": round(
            risk["factor"] * diag["scale"] * (0.5 if alert else 1.0) * (0.5 if near else 1.0), 4
        ),
    }


def make_plan(data: dict, code: str, h: int) -> dict:
    plan = describe(
        MARKETS[data["market"]],
        data["rows"][code],
        data["stats"][code],
        data["ratings"][str(h)][code],
        data["context"],
        data["index"],
        data["risk"],
        data["evidence"].get(code, {}),
        data["diagnostics"][str(h)],
        h,
        datetime.fromisoformat(data["asOf"]).date(),
        data.get("schedule", {}).get(code, []),
    )
    issues = data.get("dailyDifferences", {}).get(code)
    if issues:
        fields = {
            "open": "开盘价",
            "high": "最高价",
            "low": "最低价",
            "price": "收盘价",
            "shares": "成交量",
        }
        names = "、".join(fields[i["field"]] for i in issues)
        plan["warnings"].insert(0, f"{names}与收盘快照存在差异或缺值，请在数据中心核对日线")
    plan["baseline"] = {
        "method": data["studies"][str(h)]["selected"],
        "revision": data.get("revision"),
        "period": data["rows"][code]["report"].get("period"),
        "rated": data["coverage"]["rated"],
    }
    return plan


def size(
    plan: dict,
    prefs: dict,
    remaining: float | None = None,
    *,
    expired=False,
    risk_left=None,
    sector_left=None,
    inventory=None,
) -> dict:
    """The upper band includes a cost reserve. One slot may be smaller than a trading lot."""
    total = prefs["budget"][plan["market"]]
    portion = prefs["shortPct"] if plan["horizon"] == 5 else 100 - prefs["shortPct"]
    available = (inventory["free"] if inventory else total) * portion / 100
    if remaining is not None:
        available = min(available, max(0.0, remaining))
    sector_limit = total * prefs["sectorPct"] / 100
    if inventory:
        sector_limit = max(0.0, sector_limit - inventory["sectorValue"].get(plan["sector"], 0))
    room = sector_limit if sector_left is None else max(0.0, min(sector_limit, sector_left))
    cap = min(total * prefs["maxPct"] / 100, available, room)
    allowance = inventory["availableRisk"] if inventory else total * prefs["riskCapPct"] / 100
    room_risk = allowance if risk_left is None else max(0.0, min(allowance, risk_left))
    risk = min(total * prefs["riskPct"] / 100 * plan["scale"], room_risk)
    unit = plan["levels"]["high"] * (1 + plan["costBps"] / 10000)
    loss = max(plan["levels"]["lossPerShare"], 0.000001)
    lot = plan["lot"]
    step = (
        1
        if plan["symbol"].endswith(".BJ")
        or (plan["market"] == "cn" and plan["symbol"].startswith("68"))
        else lot
    )
    shares = math.floor(min(cap / unit, risk / loss) / step) * step
    reason = ""
    label = ""
    if expired:
        reason = "已过首次开盘窗口"
        label = "已过期"
    elif inventory and inventory["missing"]:
        reason = "已有仓位缺少同日估值"
        label = "待估值"
    elif inventory and any(p["issuer"] == plan["issuer"] for p in inventory["items"]):
        reason = "同一发行人已有仓位，暂不追加"
        label = "已有仓位"
    elif plan["blockers"]:
        reason = plan["blockers"][0]
        label = "仅观察"
    elif plan["sector"] in prefs["skipSectors"]:
        reason = "行业已排除"
        label = "已排除"
    elif available <= 0:
        reason = "该周期已无可用模拟预算"
        label = "无预算"
    elif room < lot * unit:
        reason = "行业剩余额度不足最小股数"
        label = "行业限额"
    elif room_risk < lot * loss:
        reason = "组合风险额度不足最小股数"
        label = "风险限额"
    elif shares < lot:
        reason = "单笔上限不足最小股数" if cap < lot * unit else "风险额度不足最小股数"
        label = "单笔限额" if cap < lot * unit else "风险限额"
    if reason:
        shares = 0
    return {
        "shares": shares,
        "cost": round(unit * shares, 2),
        "loss": round(loss * shares, 2),
        "exposure": rounded(unit * shares / total if total else 0),
        "riskBudget": 0.0 if expired else round(risk, 2),
        "oneLot": round(unit * lot, 2),
        "step": step,
        "reason": reason,
        "limitLabel": label,
    }


def expired(plan, now: datetime):
    return now >= datetime.fromisoformat(plan["opening"])


def allocate(snapshot: dict, prefs: dict, now: datetime, *, inventory=None):
    """Single-market plan. Respect a common cash pool and avoid dual-horizon overlap."""
    market = snapshot["market"]
    # At the first open, all slots in a dated plan expire together. Select
    # with the same cash and issuer priority as just before that instant.
    # Zeroing shares before selection would reshuffle watch-only and funded
    # names. Mixed-date inputs keep the individual per-plan guard below.
    openings = {p["opening"] for h in ("63", "5") for p in snapshot["candidates"].get(h, [])}
    closed = len(openings) == 1 and now >= datetime.fromisoformat(next(iter(openings)))
    used, sectors = {v["issuer"] for v in inventory["items"]} if inventory else set(), Counter()
    sector_cost = Counter()
    total = prefs["budget"][market]
    risk_left = inventory["availableRisk"] if inventory else total * prefs["riskCapPct"] / 100
    sector_limit = total * prefs["sectorPct"] / 100
    if inventory:
        sector_cost.update(inventory["sectorValue"])
    output = {}
    observations = {}
    for horizon in ("63", "5"):
        portion = prefs["shortPct"] if horizon == "5" else 100 - prefs["shortPct"]
        budget = (inventory["free"] if inventory else total) * portion / 100
        remaining, loss = budget, 0.0
        plans, watch = [], []
        for plan in snapshot["candidates"].get(horizon, []):
            if plan["issuer"] in used or sectors[plan["sector"]] >= 2:
                continue
            if plan["sector"] in prefs["skipSectors"]:
                continue
            if any(other["sector"] == plan["sector"] for other in plans):
                continue
            allocation = size(
                plan,
                prefs,
                remaining,
                expired=not closed and expired(plan, now),
                risk_left=risk_left,
                sector_left=sector_limit - sector_cost[plan["sector"]],
                inventory=inventory,
            )
            item = {**plan, "sizing": allocation}
            if not allocation["shares"]:
                watch.append(item)
                continue
            plans.append(item)
            remaining -= allocation["cost"]
            loss += allocation["loss"]
            risk_left -= allocation["loss"]
            sector_cost[plan["sector"]] += allocation["cost"]
            used.add(plan["issuer"])
            sectors[plan["sector"]] += 1
            if len(plans) >= 5:
                break
        observations[horizon] = watch
        output[horizon] = {
            "budget": round(budget, 2),
            "remaining": round(max(0.0, remaining), 2),
            "loss": round(loss, 2),
            "items": plans,
            "diagnostic": snapshot["diagnostics"][horizon],
        }
    # Zero-share observations cannot prevent a funded position in the other horizon.
    for horizon, watch in observations.items():
        plans = output[horizon]["items"]
        for item in watch:
            if len(plans) >= 5:
                break
            if item["issuer"] in used or any(p["sector"] == item["sector"] for p in plans):
                continue
            used.add(item["issuer"])
            sectors[item["sector"]] += 1
            plans.append(item)
    if closed:
        for basket in output.values():
            basket["remaining"] = basket["budget"]
            basket["loss"] = 0.0
            for item in basket["items"]:
                item["sizing"] = size(item, prefs, expired=True, inventory=inventory)
    return output
