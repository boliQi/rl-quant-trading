"""Transparent current-only scores. Do not call these in a historical evaluation."""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
import math
import re
from typing import TYPE_CHECKING

import numpy as np

from .events import tags
from .markets import HORIZONS, Market, iso
from .prices import PRICE_EPS
from .universe import non_equity

if TYPE_CHECKING:
    import pandas as pd
    from .factors import Panel, Factors, LatestFactors
    from .validation import Study

# Scores are descriptive percentiles and weighted sums, never win probabilities.
WEIGHTS = {
    5: {"price": 62, "quality": 8, "growth": 5, "value": 4, "industry": 10, "resilience": 11},
    63: {"price": 31, "quality": 20, "growth": 18, "value": 14, "industry": 7, "resilience": 10},
}


def report_age_limit(market: str) -> int:
    """Maximum days from period end for the live score, independent of archive tests."""
    return 245 if market == "hk" else 180


def rounded(x, precision=5):
    if x is None or not math.isfinite(x):
        return None
    return round(float(x), precision)


def combined_score(parts, deductions, horizon):
    """Score before alert screening, or replay a saved score including its later review."""
    review = deductions.get("近期公告待复核", 0)
    total = sum(val * WEIGHTS[horizon][key] / 100 for key, val in parts.items())
    total -= sum(deductions.values()) - review
    score = rounded(max(0, total), 1)
    return round(max(0, score - review), 1) if review else score


def benchmark(p: Panel) -> dict:
    series = p.index[:, 4]
    close = float(series[-1])
    ma20, ma60 = series[-20:].mean(), series[-60:].mean()
    return {
        "name": p.market.index_name,
        "symbol": p.market.benchmark,
        "price": rounded(close, 2),
        **{f"r{n}": rounded(close / series[-n - 1] - 1) for n in (1, 5, 20, 63)},
        "ma20": rounded(ma20, 2),
        "ma60": rounded(ma60, 2),
        "trend": "上行" if close > ma20 > ma60 else "下行" if close < ma20 < ma60 else "震荡",
        "series": [[iso(d), rounded(price, 2)] for d, price in zip(p.dates[-253:], series[-253:])],
    }


def daily_universe(rows: dict, day: date) -> dict:
    """The denominator is stocks reporting nonzero turnover on the same session."""
    sectors = defaultdict(list)
    current = []
    for row in rows.values():
        q = row["quote"]
        if not (
            q.get("date") == str(day) and q.get("amount", 0) > 0 and q.get("change") is not None
        ):
            continue
        current.append(q)
        sectors[row["sector"]].append(q)

    def breadth(group):
        changes = [q["change"] for q in group]
        rising, falling = sum(a > 0 for a in changes), sum(a < 0 for a in changes)
        return {
            "up": rising,
            "down": falling,
            "flat": len(group) - rising - falling,
            "count": len(group),
            "amount": round(sum(q["amount"] for q in group)),
            "median": round(float(np.median(changes)) / 100, 5) if changes else None,
            "advance": round(rising / len(group), 4) if group else None,
        }

    sector_list = [
        {"name": name, **breadth(group)}
        for name, group in sectors.items()
        if len(group) >= 5 and name != "未分类"
    ]
    return {**breadth(current), "sectors": sorted(sector_list, key=lambda v: -v["median"])}


def macro_risk(market: Market, idx: dict, breadth: dict, metrics: list) -> dict:
    """Conservative scenario cut, not a return forecast."""
    reasons = []
    if idx["trend"] == "下行":
        reasons.append("指数低于 20 日均线，且短均线低于 60 日均线")
    if breadth["advance"] is not None and breadth["advance"] < 0.25:
        reasons.append("同日上涨股票不足四分之一")
    sources = {x["key"]: x for x in metrics if not x["stale"]}
    if not sources:
        reasons.append("宏观数据缺失或已过期")
    if market.code == "us" and sources.get("CLOSE", {}).get("value", 0) >= 25:
        reasons.append("VIX 达到 25，期权市场隐含波动偏高")
    if market.code in {"hk", "us"} and (sources.get("BC_10YEAR", {}).get("change") or 0) >= 0.12:
        reasons.append("美国 10 年期收益率单次上升至少 12 个基点")
    if market.code in {"cn", "hk"} and sources.get("MAKE_INDEX", {}).get("value", 50) < 48:
        reasons.append("制造业 PMI 低于情景阈值 48")
    if market.code == "cn" and (sources.get("1W", {}).get("change") or 0) >= 0.20:
        reasons.append("一周 Shibor 单次上升至少 20 个基点")
    if market.code == "hk" and (sources.get("hibor_fixing_1m", {}).get("change") or 0) >= 0.20:
        reasons.append("一个月 HIBOR 单次上升至少 20 个基点")
    return {
        "state": ("平稳", "谨慎", "收缩", "暂停")[min(3, len(reasons))],
        "factor": (1.0, 0.75, 0.5, 0.0)[min(3, len(reasons))],
        "reasons": reasons,
    }


def _missing(market: Market, row: dict, day: date, has_prices=False):
    q = row["quote"]
    if q.get("date") != str(day):
        return "缺少当日收盘报价"
    if q.get("amount", 0) <= 0 or q.get("shares", 0) <= 0:
        return "无有效成交"
    if reason := non_equity(market.code, row):
        return reason
    if market.code == "cn" and re.search(r"^(?:S?\*?ST|退)", row["name"], re.I):
        return "风险警示或退市标签"
    if market.code == "hk" and not row.get("lotConfirmed"):
        return "每手股数待核对"
    if q.get("price", 0) < market.min_price:
        return "低价证券风控"
    if q.get("cap", 0) < market.research_cap:
        return "低于市值门槛或市值缺失"
    if not has_prices:
        return "尚未载入历史"
    return ""


def _rank(series: pd.Series, by: pd.Series | None = None, *, minimum=8):
    # Center ties at 50. For underpopulated groups, shrink back to the overall rank.
    rank = series.rank()
    base = (rank - 1) / max(1, int(series.count()) - 1) if series.count() > 1 else rank * 0 + 0.5
    if by is not None:
        groups = series.groupby(by)
        sizes = groups.transform("count")
        peer = (groups.rank() - 1) / (sizes - 1).clip(lower=1)
        base = base.where(sizes < minimum, 0.65 * peer + 0.35 * base)
    return (base * 100).fillna(50)


def _current_scores(rows: dict, metrics: dict, eligible: list[str]):
    import pandas as pd

    frame = []
    for code in eligible:
        row, stat = rows[code], metrics[code]
        report = row["report"] if stat["currentReport"] else {}
        pe = row["quote"].get("pe")
        frame.append(
            {
                "code": code,
                "sector": row["sector"],
                "roe": report.get("roe"),
                "period": (report.get("period") or "")[:7] + (report.get("kind") or ""),
                "sales": report.get("salesYoY"),
                "earn": report.get("profitYoY"),
                "pe": -pe if pe and pe > 0 else None,
                "resilience": -stat["vol20"],
                "downside": -stat["downside"],
                "r5": stat["r5"],
                "r63": stat["r63"],
            }
        )
    if not frame:
        return {}
    df = pd.DataFrame(frame).set_index("code")
    for field in ("roe", "sales", "earn", "pe"):
        df[field] = pd.to_numeric(df[field], errors="coerce")
    # Earnings growth can be distorted near a zero base. Winsorize before ranking.
    growth = (
        _rank(df.sales.clip(-50, 100), df.sector) * 0.55
        + _rank(df.earn.clip(-80, 120), df.sector) * 0.45
    )
    # Compare like periods first so that a cumulative ROE is not treated as quarterly ROE.
    quality = _rank(df.roe.clip(-30, 60), df.period)
    value = _rank(df.pe.clip(-200, -2), df.sector)
    resilience = 0.55 * _rank(df.resilience) + 0.45 * _rank(df.downside)
    members = df.groupby("sector", sort=True)
    industries = {}
    for h in HORIZONS:
        field = "r" + str(h)
        strength = members[field].median().where(members[field].count() >= 5)
        industries[h] = _rank(strength)
    components = {}
    for code in eligible:
        sector = rows[code]["sector"]
        components[code] = {
            "quality": quality[code],
            "growth": growth[code],
            "value": value[code],
            "resilience": resilience[code],
            **{
                f"industry{h}": industries[h].get(sector, 50.0) if sector != "未分类" else 50.0
                for h in HORIZONS
            },
        }
    return components


def analyse(p: Panel, f: Factors | LatestFactors, studies: dict[int, Study], rows: dict, day: date):
    """Screen every listing. Score only the matched, liquid, sufficiently seasoned subset."""
    from .challengers import comparison

    reason = {s: _missing(p.market, r, day) for s, r in rows.items()}
    stats, eligible = {}, []
    positions = {symbol: i for i, symbol in enumerate(p.symbols)}
    for j, code in enumerate(p.symbols):
        if code not in rows:
            continue
        row = rows[code]
        why = _missing(p.market, row, day, True)
        q, report = row["quote"], row["report"]
        latest = p.raw[-1, j]
        valid = bool(f.valid[-1, j])
        stat = {key: rounded(x[-1, j], 6) for key, x in f.raw.items()}
        if not why:
            if not math.isfinite(latest) or abs(latest / q["price"] - 1) > PRICE_EPS:
                why = "日线与最新报价不一致"
            elif (stat["sessions126"] or 0) < 112 or (stat["sessions20"] or 0) < 18:
                why = "历史不足或连续交易天数过少"
            elif (stat["amount20"] or 0) < p.market.min_turnover:
                why = "20 日成交额中位数不足"
            elif not valid or not all(
                stat[k] is not None
                for k in ("vol20", "downside", "ma20", "ma60", "r5", "r63", "trend")
            ):
                why = "波动异常或关键数据不完整"
        reason[code] = why
        if not why:
            eligible.append(code)
        # Convert adjusted moving averages to the last quote's nominal scale.
        if np.isfinite(p.closes[-1, j]) and q.get("price"):
            for key in ("ma5", "ma20", "ma60", "ma120", "high20", "low20"):
                if stat[key] is not None:
                    stat[key] = rounded(stat[key] * q["price"] / p.closes[-1, j], 4)
        period = report.get("period")
        current = bool(
            period
            and 0 <= (day - date.fromisoformat(period)).days <= report_age_limit(p.market.code)
        )
        stat["currentReport"] = current
        stats[code] = stat
    factors = _current_scores(rows, stats, eligible)
    ratings, order = {}, {}
    for h in HORIZONS:
        ratings[h] = {}
        for code in eligible:
            stat, row = stats[code], rows[code]
            report, q = row["report"], row["quote"]
            other = factors[code]
            idx = positions[code]
            parts = {
                key: rounded(val, 2)
                for key, val in {
                    "price": studies[h].score[idx],
                    "quality": other["quality"],
                    "growth": other["growth"],
                    "value": other["value"],
                    "industry": other[f"industry{h}"],
                    "resilience": other["resilience"],
                }.items()
            }
            deductions = {}
            blockers = []
            if q["cap"] < p.market.min_cap:
                blockers.append("市值在扩展观察范围，暂不分配模拟额度")
            if not stat["currentReport"]:
                deductions["财报缺失或陈旧"] = 8 if h == 63 else 3
                if h == 63:
                    blockers.append("缺少近期财报")
            else:
                if report.get("profit") is None or (report.get("profit") or 0) <= 0:
                    deductions["利润缺失或为负"] = 12 if h == 63 else 5
                    if h == 63:
                        blockers.append("报告期盈利待确认")
                if (report.get("profitYoY") or 0) < -30:
                    deductions["净利润同比降幅超过 30%"] = 8 if h == 63 else 3
                if (report.get("salesYoY") or 0) < -15:
                    deductions["营收同比降幅超过 15%"] = 6 if h == 63 else 2
                if (
                    h == 63
                    and sum(report.get(k) is not None for k in ("roe", "salesYoY", "profitYoY")) < 2
                ):
                    blockers.append("基本面字段不足")
            if not q.get("pe") or q["pe"] <= 0:
                deductions["缺少正市盈率"] = 5 if h == 63 else 1
            if stat["trend"] > max(0.10, 2.5 * stat["atr"]):
                deductions["偏离均线"] = 9 if h == 5 else 4
            if stat["atr"] > (0.065 if h == 5 else 0.075) or stat["vol20"] > 0.9:
                blockers.append("近期波动过高")
            if stat["r5"] >= 0.25 or stat["trend"] > 0.25 or (h == 5 and stat["r1"] >= 0.095):
                blockers.append("近期涨幅过快")
            if h == 5 and (stat["trend"] < -0.06 or stat["r5"] < -0.09):
                blockers.append("短期趋势转弱")
            if h == 63 and (stat["r63"] < -0.10 or q["price"] < 0.9 * stat["ma60"]):
                blockers.append("中期趋势转弱")
            if row["sector"] == "未分类":
                blockers.append("行业待确认")
            ratings[h][code] = {
                "score": combined_score(parts, deductions, h),
                "comparison": comparison(studies[h].current, idx, studies[h].summary["selected"]),
                "parts": parts,
                "deductions": deductions,
                "blockers": blockers,
            }
        order[h] = sorted(eligible, key=lambda c: (-ratings[h][c]["score"], c))
        for i, code in enumerate(order[h], 1):
            ratings[h][code]["rank"] = i
    return stats, reason, ratings, order


def issuer(row: dict) -> str:
    return row.get("issuerKey") or row.get("cik") or re.sub(r"\.[AB]$", "", row["symbol"])


def shortlist(rows: dict, ratings: dict, order: dict, *, per_horizon=24, disclosures=None) -> list:
    """Overselect for diligence. Sector limit keeps a crowded trade from taking every slot."""
    chosen = []
    held = {
        symbol
        for symbol, items in (disclosures or {}).items()
        if any(r["level"] == "hold" for r in items)
    }
    for h in HORIZONS:
        sectors, issuers = Counter(), set()
        for code in order[h]:
            row, rating = rows[code], ratings[h][code]
            if (
                code in held
                or rating["blockers"]
                or sectors[row["sector"]] >= 3
                or issuer(row) in issuers
            ):
                continue
            sectors[row["sector"]] += 1
            issuers.add(issuer(row))
            chosen.append(code)
            if len(issuers) >= per_horizon:
                break
    return list(dict.fromkeys(chosen))


def apply_context(exchange, companies, rows, ratings, order, now: datetime):
    """Screen risk disclosures before final selection. Never treat missing as good news."""
    for code in order[5]:
        feed = companies.get(code, {})
        history = feed.get("items", []) + exchange.get(code, [])
        flags = [
            row
            for row in history
            if row["level"] != "info"
            and now - timedelta(days=21) <= datetime.fromisoformat(row["published"]) <= now
        ]
        hold = next((row for row in flags if row["level"] == "hold"), None)
        review = next((row for row in flags if row["kind"] == "filing"), None)
        for h in HORIZONS:
            rating = ratings[h][code]
            if hold:
                rating["blockers"].append("公告命中重大风险词，暂停入选")
            if flags:
                rating["alert"] = hold or review or flags[0]
                # Headlines are prompts. Penalize only first-party disclosure categories.
                if review and not hold:
                    rating["deductions"]["近期公告待复核"] = 3
                    rating["score"] = round(max(0, rating["score"] - 3), 1)
            rating["checked"] = bool(feed.get("filingsChecked"))
            rating["topics"] = tags(rows[code]["sector"])
    for h in HORIZONS:
        order[h].sort(key=lambda c: (-ratings[h][c]["score"], c))
        for i, code in enumerate(order[h], 1):
            ratings[h][code]["rank"] = i
