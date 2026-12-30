"""Small, read-only market brief. Never serialize the user's portfolio or settings."""

from __future__ import annotations

from datetime import date, datetime, timedelta
import math
from urllib.parse import urlsplit

from . import pocket_checks
from .markets import CALENDAR_YEARS, HORIZONS, MARKETS, UTC, iso
from .plans import allocate, defaults, expired
from .prices import _agrees
from .views import plan_references


def _link(value):
    """No local paths, credentials, non-public hosts or free-form query strings."""
    if not isinstance(value, str) or len(value) > 800 or "\\" in value:
        return ""
    try:
        parsed = urlsplit(value)
        if parsed.scheme != "https" or parsed.username or parsed.password or parsed.port:
            return ""
        host = (parsed.hostname or "").lower()
    except ValueError:
        return ""
    # Only provide source links to the market and disclosure sites used in this app.
    if host not in {
        "www.sec.gov",
        "www.cninfo.com.cn",
        "static.cninfo.com.cn",
        "hk.finance.yahoo.com",
        "www1.hkexnews.hk",
        "www.hkexnews.hk",
        "data.eastmoney.com",
        "finance.eastmoney.com",
        "finance.yahoo.com",
        "www.federalreserve.gov",
        "www.hkma.gov.hk",
        "www.gov.cn",
        "www.pbc.gov.cn",
        "www.csrc.gov.cn",
        "www.stats.gov.cn",
        "www.hkex.com.hk",
    }:
        return ""
    if parsed.query or parsed.fragment or any(ord(s) < 32 for s in value):
        return ""
    return value


def _lead(item):
    return {
        "day": item.get("day", ""),
        "source": item.get("source", "")[:64],
        "title": item["title"][:160],
        "url": _link(item.get("url")),
    }


def _trail(view, data, plan):
    """Keep the plot on the same snapshot. A concurrent refresh may have replaced the tape."""
    seq = view.db.series(data["market"], plan["symbol"])
    if seq is None or len(seq) < 2 or seq[-1, 0] != int(data["asOf"].replace("-", "")):
        return []
    if not _agrees(seq[-1, 4], plan["price"]):
        return []
    last = seq[-121:]  # Include the prior close for a full 120-session change.
    if not all(math.isfinite(v) and v > 0 for v in last[:, 6]):
        return []
    factor = last[-1, 4] / last[-1, 6]
    return [[iso(day), float(adjusted * factor)] for day, adjusted in last[:, [0, 6]]]


def _places(data, plan):
    """Expose only numeric places for the four established models, never a whole rating."""
    rating = data["ratings"][str(plan["horizon"])][plan["symbol"]]
    profile = rating.get("comparison")
    methods = ("rule", "momentum", "blend", "rolling")
    if not profile or profile.get("method") not in methods:
        return None
    places = {k: profile["places"].get(k) for k in methods}
    total = profile["total"]
    if not all(isinstance(n, int) and 1 <= n <= total for n in places.values()):
        return None
    return {"total": total, "method": profile["method"], "places": places}


def _card(view, data, plan, stale, now, position):
    symbol = plan["symbol"]
    reference = plan_references(data, symbol)
    report = pocket_checks.financial(data, symbol, reference)
    if report and report["noticeDay"]:
        report["noticeUrl"] = _link(reference["report"]["resultsNotice"].get("url"))
    leads, checks = [], {}
    for kind in ("filing", "news"):
        record = reference[kind]
        checks[kind] = {k: record[k] for k in ("status", "count", "priority")}
        if record["lead"]:
            leads.append({**_lead(record["lead"]), "kind": "公告" if kind == "filing" else "新闻"})
    if plan.get("policy"):
        leads.append({**_lead(plan["policy"][0]), "kind": "政策"})
    blocked = list(plan["blockers"])
    if data["coverage"].get("provisional"):
        blocked.insert(0, "收盘报价尚未核定，请在电脑上更新后重新领取")
    elif stale:
        blocked.insert(0, "当前收盘行情尚未更新")
    elif expired(plan, now):
        blocked.insert(0, "本次开盘观察时间已过")
    elif not plan["sizing"]["shares"] and not blocked:
        blocked.append("未通过默认模拟组合约束")
    closes = _trail(view, data, plan)
    last = [x[1] for x in closes[-40:]]
    return {
        **{
            k: plan[k]
            for k in (
                "name",
                "symbol",
                "sector",
                "price",
                "change",
                "score",
                "rank",
                "entry",
                "opening",
                "midReview",
                "secondReview",
                "expires",
                "condition",
                "exit",
            )
        },
        "levels": {k: plan["levels"][k] for k in ("low", "high", "invalid", "review")},
        "spark": [round(v / last[0], 5) for v in last] if last and min(last) > 0 else [],
        "closes": closes,
        "comparison": _places(data, plan),
        "position": position,
        "checks": checks,
        "financial": report,
        "reason": plan["reason"][:3],
        "blockers": blocked,
        "warnings": plan["warnings"],
        "leads": leads,
        "events": [_lead(x) for x in plan.get("events", ())[:4]],
    }


def checkpoints(market, groups, now):
    """Only the dates in the visible cards, converted using the exchange clock."""
    times = {}
    for h, group in groups.items():
        if not group["items"]:
            continue
        p = group["items"][0]
        for key in ("entry", "midReview", "secondReview", "expires"):
            if not p.get(key) or any(row.get(key) != p[key] for row in group["items"]):
                continue
            d = date.fromisoformat(p[key])
            if d.year not in CALENDAR_YEARS or not market.session(d):
                continue
            at = (
                datetime.fromisoformat(p["opening"])
                if key == "entry"
                else market.close(d) + timedelta(minutes=45)
            )
            if at <= now or at.astimezone(market.tz).date() != d:
                continue
            item = times.setdefault(
                at,
                {"day": str(d), "at": at.astimezone(UTC).isoformat(), "steps": []},
            )
            item["steps"].append({"h": h, "key": key})
    return [times[t] for t in sorted(times)]


def snapshot(view, now=None):
    """Build separate default baskets without reading watchlists, journals or actual holdings."""
    now = now or datetime.now(UTC)
    markets = []
    for m, mk in MARKETS.items():
        state = view.state(m, required=False)
        if not state:
            continue
        baskets = allocate(state, defaults(), now)
        positions = pocket_checks.positions(view.db, state, baskets)
        provisional = bool(state["coverage"].get("provisional"))
        stale = str(mk.completed(now)) != state["asOf"] or provisional
        index = state["index"]
        risk = state["risk"]
        groups = {}
        for h in map(str, HORIZONS):
            basket = baskets[h]
            groups[h] = {
                "notes": basket["diagnostic"]["notes"],
                "items": [
                    _card(view, state, p, stale, now, positions[h].get(p["symbol"]))
                    for p in basket["items"][:5]
                ],
            }
        markets.append(
            {
                "market": m,
                "name": mk.name,
                "currency": mk.currency,
                "asOf": state["asOf"],
                "created": state["created"],
                "stale": stale,
                "provisional": provisional,
                "index": {
                    "name": mk.index_name,
                    "price": index["price"],
                    "r1": index["r1"],
                    "series": [[d, v] for d, v in index.get("series", [])[-253:] if v and v > 0],
                },
                "breadth": {key: state["breadth"][key] for key in ("up", "down", "flat")},
                "rated": state["coverage"]["rated"],
                "risk": {"state": risk["state"], "reasons": risk["reasons"][:3]},
                "groups": groups,
                "checkpoints": [] if stale else checkpoints(mk, groups, now),
            }
        )
    if not markets:
        raise ValueError("还没有可供查看的收盘研究，请先更新行情")
    return {"created": now.isoformat(timespec="seconds"), "markets": markets}
