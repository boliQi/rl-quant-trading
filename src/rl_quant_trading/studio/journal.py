"""Forward-only plan reviews. Never count a quote seen before the plan was saved."""

from __future__ import annotations

from datetime import date, datetime

import numpy as np

from .markets import MARKETS, date_id, iso
from .prices import opening_price, same_entry_basis
from .ranking import rounded
from .timing import STRESS


def observe(
    plan: dict,
    created: str,
    prices: np.ndarray | None,
    now: datetime,
    index: np.ndarray | None = None,
) -> dict:
    """Trace a frozen candidate from the scheduled open without assuming any funded trade."""
    market = MARKETS[plan["market"]]
    today = market.completed(now)
    opened = datetime.fromisoformat(plan["opening"])
    if datetime.fromisoformat(created) >= opened:
        return {"state": "late", "label": "窗口后保存，仅留档"}
    if now < opened:
        return {"state": "pending", "label": "等待开盘"}
    if today < opened.date():
        return {"state": "pending", "label": "等待收盘数据"}
    start = date_id(opened.date())
    end = date_id(date.fromisoformat(plan["expires"]))
    limit = min(date_id(today), end)
    if prices is None or not len(prices) or prices[-1, 0] < start:
        return {"state": "missing", "label": "待更新行情"}
    original = prices[prices[:, 0] == date_id(date.fromisoformat(plan["asOf"]))]
    if len(original) != 1:
        return {"state": "adjusted", "label": "原收盘价待复核"}
    path = prices[(prices[:, 0] >= start) & (prices[:, 0] <= limit)]
    if not len(path) or path[0, 0] != start:
        return {"state": "missing", "label": "未取得首日开盘"}
    if not same_entry_basis(original[0], path[0], plan["price"]):
        return {"state": "adjusted", "label": "前收或复权比例变化，待复核"}
    if any(
        e.get("kind") == "exDate" and e.get("day") == str(opened.date())
        for e in plan.get("events", [])
    ):
        return {"state": "adjusted", "label": "首日有除权除息线索，待复核"}
    entry = opening_price(path[0, 1], market.code)
    levels = plan["levels"]
    inside = bool(levels["low"] <= entry <= levels["high"])
    closes = path[:, [4, 6]]
    if not np.isfinite(entry) or entry <= 0 or not np.all(np.isfinite(closes) & (closes > 0)):
        return {"state": "missing", "label": "价格无效，待核对"}
    ratio = path[0, 6] / path[0, 4]
    marks = path[:, 6] / ratio
    costs = plan["costBps"] / 10000
    net = marks / entry * (1 - costs) - 1
    unit_gain = float(marks[-1] * (1 - costs) - entry)
    issues = np.flatnonzero(marks <= levels["invalid"])
    targets = np.flatnonzero(marks >= levels["review"])
    last = int(path[-1, 0])
    complete = last == end
    state = "complete" if complete else "active" if last == limit else "stale"
    label = {"complete": "到期复盘", "active": "观察中", "stale": "缺少近期价格"}[state]
    benchmark = None
    if index is not None:
        base = index[(index[:, 0] >= start) & (index[:, 0] <= last)]
        if (
            len(base)
            and base[0, 0] == start
            and base[-1, 0] == last
            and base[0, 1] > 0
            and base[-1, 4] > 0
        ):
            benchmark = rounded(base[-1, 4] / base[0, 1] - 1, 8)
    return {
        "state": state,
        "label": label,
        "opening": rounded(entry, 4),
        "last": iso(last),
        "return": rounded(net[-1], 8),
        "inside": inside,
        "stressed": rounded(marks[-1] / entry * (1 - costs - STRESS) - 1, 8),
        "index": benchmark,
        "_unitGain": unit_gain,
        "invalidOn": iso(path[issues[0], 0]) if issues.size else None,
        "reviewOn": iso(path[targets[0], 0]) if targets.size else None,
        "worst": rounded(net.min()),
        "best": rounded(net.max()),
        "sessions": len(path),
    }


def paper_result(plan: dict, observation: dict) -> dict:
    """Only funded plans meeting the original conditions can contribute to paper capital."""
    if observation["state"] == "late":
        return observation
    if plan.get("blockers") or not plan["sizing"]["shares"]:
        return {"state": "watch", "label": "观察记录"}
    if observation.get("inside") is False:
        return {"state": "missed", "label": "开盘未进区间", "opening": observation["opening"]}
    if "_unitGain" not in observation:
        return observation
    result = {k: v for k, v in observation.items() if k not in ("_unitGain", "stressed", "inside")}
    if result["state"] == "active":
        result["label"] = "模拟跟踪"
    result["gain"] = rounded(observation["_unitGain"] * plan["sizing"]["shares"], 2)
    return result


def review(
    plan: dict,
    created: str,
    prices: np.ndarray | None,
    now: datetime,
    index: np.ndarray | None = None,
) -> dict:
    """Mechanical paper test. Threshold crossings never assume a fill at that price."""
    return paper_result(plan, observe(plan, created, prices, now, index))


def follow_up(
    snapshot: dict | None, plan: dict, saved: str, review_result: dict, now: datetime
) -> dict:
    """Current evidence is separate from the frozen price test and is never marked as historical."""
    market = MARKETS[plan["market"]]
    day = date.fromisoformat(plan["asOf"])
    closed = market.completed(now)
    stamp = datetime.fromisoformat(saved)
    ticker = plan["symbol"]
    horizon = plan["horizon"]
    checkpoints = []
    # Past saved plans keep their original first, mid-period and end dates.
    for step in (1, 3, 5) if horizon == 5 else (1, 21, 42, 63):
        due = market.shift(day, step).isoformat()
        if step == 1:
            due = plan["entry"]
        elif step == horizon:
            due = plan["expires"]
        elif step in (3, 21):
            due = plan.get("midReview") or due
        elif step == 42:
            due = plan.get("secondReview") or due
        checkpoints.append({"step": step, "day": due, "closed": due <= str(closed)})
    info = {
        "steps": checkpoints,
        "score": None,
        "notices": 0,
        "change": None,
        "risks": [],
        "upcoming": [],
        "unavailable": True,
        "newReport": False,
        "changedModel": False,
        "reason": "",
        "asOf": None,
        "alert": None,
        "currentPeriod": None,
        "latest": None,
        "attention": False,
    }
    snapshot = snapshot or {}
    row = snapshot.get("rows", {}).get(ticker)
    if row:
        key = str(horizon)
        new = snapshot.get("ratings", {}).get(key, {}).get(ticker, {})
        current = new.get("score")
        baseline = plan.get("baseline", {})
        method = snapshot.get("studies", {}).get(key, {}).get("selected")
        source = snapshot.get("evidence", {}).get(ticker, {})
        operations = []
        published = stamp.astimezone(market.tz).date()
        for item in source.get("items", []):
            if item.get("kind") != "filing":
                continue
            if item.get("precision") in {"date", "day"}:
                # No time of day. A same-day document might predate the personal decision.
                if not str(published) < item["day"] <= str(now.astimezone(market.tz).date()):
                    continue
            elif not stamp < datetime.fromisoformat(item["published"]) <= now:
                continue
            operations.append(item)
        operations.sort(key=lambda x: x["published"], reverse=True)
        period = row.get("report", {}).get("period")
        original = baseline.get("period")
        alert = next((x for x in operations if x["level"] == "hold"), None)
        warnings = [x for x in operations if x["level"] != "info"]
        if not alert and warnings:
            alert = warnings[0]
        latest = alert or (operations[0] if operations else None)
        upcoming = [
            x
            for x in snapshot.get("schedule", {}).get(ticker, [])
            if str(now.astimezone(market.tz).date()) <= x["day"] <= plan["expires"]
        ]
        changed = bool(
            baseline
            and (
                baseline.get("method") != method
                or baseline.get("revision") != snapshot.get("revision")
            )
        )
        info.update(
            asOf=snapshot.get("asOf"),
            unavailable=False,
            score=current,
            change=rounded(current - plan["score"], 1)
            if current is not None and not changed
            else None,
            notices=len(operations),
            risks=warnings[:3],
            alert=alert,
            latest=latest,
            upcoming=sorted(upcoming, key=lambda x: x["day"])[:3],
            changedModel=changed,
            currentPeriod=period,
            newReport=bool(
                period
                and (("period" in baseline and not original) or (original and period > original))
            ),
            reason=snapshot.get("reasons", {}).get(ticker) or "",
            checked=bool(source.get("filingsChecked")),
        )
    state = review_result["state"]
    labels = []
    if state not in {"late", "missed"}:
        if review_result.get("invalidOn"):
            labels.append("已触及失效线")
        if review_result.get("reviewOn"):
            labels.append("已触及上方复核线")
        if state in {"missing", "adjusted", "stale"}:
            labels.append(review_result.get("label") or "价格信息待核对")
        if info["unavailable"]:
            labels.append("当前名录缺少证券")
        if info["asOf"] and info["asOf"] < str(closed) and info["asOf"] < plan["expires"]:
            labels.append("行情待更新")
        if str(closed) >= plan["expires"]:
            labels.append("计划已到期")
        elif any(point["day"] == str(closed) and point["step"] > 1 for point in checkpoints):
            labels.append("阶段复核日")
        if info["alert"]:
            labels.append("新公告待核对")
        if info["newReport"]:
            labels.append("财报期有更新")
    info["attention"] = bool(labels)
    info["labels"] = labels
    return info
