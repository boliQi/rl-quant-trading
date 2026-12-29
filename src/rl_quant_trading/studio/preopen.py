"""Market-local opening checks and comparisons to immutable published plans."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from .events import dedup
from .markets import CALENDAR_YEARS, HORIZONS, MARKETS


def _difference(data: dict, h: str, current: dict, prior: dict):
    old = {p["symbol"]: p for p in prior["items"]}
    fresh = {p["symbol"]: p for p in current["items"]}
    same_day = prior["day"] == data["asOf"]
    rows = []
    for code in dict.fromkeys([*fresh, *old]):
        a, b = old.get(code), fresh.get(code)
        before = a["sizing"]["shares"] if a else None
        after = b["sizing"]["shares"] if b else None
        reason = ""
        if not a:
            kind = "added"
        elif not b:
            kind = "removed"
            report = data.get("ratings", {}).get(h, {}).get(code, {})
            blocked = report.get("blockers", [])
            reason = data.get("reasons", {}).get(code) or (
                blocked[0] if blocked else "本轮未列入组合"
            )
            if code not in data["rows"]:
                reason = "当前名录中没有该证券"
        elif before != after:
            kind = "resized"
        elif a.get("score") != b.get("score"):
            kind = "rescored"
        else:
            continue
        if b:
            reason = b["sizing"].get("reason", "")
        rows.append(
            {
                "symbol": code,
                "name": (b or a)["name"],
                "available": code in data["rows"],
                "kind": kind,
                "before": before,
                "after": after,
                "oldScore": a.get("score") if a else None,
                "score": b.get("score") if b else None,
                "reason": reason,
            }
        )
    return {
        "horizon": h,
        "day": prior["day"],
        "sameDay": same_day,
        "previousRated": prior.get("rated"),
        "currentRated": data.get("coverage", {}).get("rated"),
        "budgetChanged": prior["budget"] != current["budget"],
        "modelChanged": prior.get("revision") != data.get("revision")
        or prior.get("method") != data["studies"][h]["selected"],
        "retained": len(old.keys() & fresh.keys()),
        "rows": rows,
    }


def checklist(db, data, view, now: datetime):
    """Use only the current snapshot, current holdings and the last two published editions."""
    code = data["market"]
    market = MARKETS[code]
    day = date.fromisoformat(data["asOf"])
    entry = market.shift(day, 1)
    opening = datetime.combine(entry, time(9, 30), market.tz)
    if not {day.year, entry.year}.issubset(CALENDAR_YEARS):
        status = "unverified"
    elif view["stale"]:
        status = "stale"
    elif data.get("coverage", {}).get("provisional"):
        status = "provisional"
    elif now >= opening:
        status = "closed"
    else:
        status = "ready"

    roles = defaultdict(list)
    for row in view["holdings"]["items"]:
        roles[row["symbol"]].append("持仓")
    changes = []
    for h in HORIZONS:
        key = str(h)
        basket = view["plans"][key]
        for plan in basket["items"]:
            roles[plan["symbol"]].append(
                ("短期" if h == 5 else "长期") + ("模拟" if plan["sizing"]["shares"] else "观察")
            )
        # When the opening has passed, zero-size display guards are not portfolio changes.
        if status != "ready":
            continue
        records = db.editions(code, h, limit=2)
        for previous in reversed(records):
            if previous["day"] > data["asOf"] or datetime.fromisoformat(previous["created"]) > now:
                continue
            diff = _difference(data, key, basket, previous)
            if not diff["sameDay"] or diff["rows"] or diff["budgetChanged"] or diff["modelChanged"]:
                changes.append(diff)
            if not diff["sameDay"]:
                break
    for row in view["watch"]:
        roles[row["symbol"]].append("自选")
    flags = []
    missing = []
    for symbol, kinds in roles.items():
        name = data["rows"].get(symbol, {}).get("name", symbol)
        feed = data.get("evidence", {}).get(symbol, {})
        meta = {"name": name, "symbol": symbol, "roles": kinds}
        if not feed.get("filingsChecked") or feed.get("filingsFallback"):
            missing.append(
                {
                    **meta,
                    "fallback": bool(feed.get("filingsFallback")),
                    "available": symbol in data["rows"],
                }
            )
        for item in feed.get("items", []):
            meeting = "董事會召開日期" in item.get("category", "")
            if item["kind"] != "filing" or (
                not meeting and item.get("level") not in ("hold", "review")
            ):
                continue
            if now - timedelta(days=7) <= datetime.fromisoformat(item["published"]) <= now:
                flags.append({**item, **meta})
    flags = dedup(flags, limit=len(flags) + 1)
    flags.sort(key=lambda row: row["level"] != "hold")
    upcoming = []
    for event in view["context"].get("agenda", []):
        zone = (
            ZoneInfo(event["timezone"])
            if event.get("timezone") in ("America/New_York", "Asia/Hong_Kong", "Asia/Shanghai")
            else market.tz
        )
        today = now.astimezone(zone).date()
        if today <= date.fromisoformat(event["day"]) <= today + timedelta(days=6):
            upcoming.append({**event, "roles": roles.get(event.get("symbol"), [])})
    return {
        "opening": opening.isoformat(timespec="minutes"),
        "status": status,
        "changes": changes,
        "upcoming": upcoming,
        "filings": flags,
        "missing": missing,
        "monitored": len(roles),
    }
