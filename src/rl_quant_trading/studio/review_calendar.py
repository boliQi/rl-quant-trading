"""Read-only Beijing schedule for first editions, evaluated at each market's own close."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta

from . import batch_path
from .forward import MAX_EDITIONS, assess
from .markets import CALENDAR_YEARS, HORIZONS, MARKETS, SHANGHAI, UTC, date_id

RECENT_DAYS = 28


def _schedule(record, market, h, now):
    signal = date.fromisoformat(record["day"])
    entry = market.shift(signal, 1)
    created = datetime.fromisoformat(record["created"])
    opened = datetime.fromisoformat(record["opening"])
    if (
        record["market"] != market.code
        or record["horizon"] != h
        or signal.year not in CALENDAR_YEARS
        or not market.session(signal)
        or opened != datetime.combine(entry, time(9, 30), market.tz)
        or opened.utcoffset() is None
        or created.utcoffset() is None
        or created > now
        or created >= opened
        or record["entry"] != str(entry)
        or record["expires"] != str(market.shift(signal, h))
        or date.fromisoformat(record["expires"]).year not in CALENDAR_YEARS
    ):
        raise ValueError("首版日期与市场日历不一致")
    checkpoints = [("open", 1), ("first", 1), ("review", 3 if h == 5 else 21)]
    if h == 63:
        checkpoints.append(("second", 42))
    checkpoints.append(("expiry", h))
    stages = []
    for kind, step in checkpoints:
        day = market.shift(signal, step)
        at = opened if kind == "open" else market.close(day) + timedelta(minutes=45)
        stages.append((kind, step, day, at.astimezone(SHANGHAI)))
    expected = {
        "market": market.code,
        "horizon": h,
        "asOf": record["day"],
        "entry": str(entry),
        "opening": record["opening"],
        "midReview": str(stages[2][2]),
        "secondReview": str(stages[3][2]) if h == 63 else None,
        "expires": record["expires"],
    }
    seen = set()
    for item in record["items"]:
        code = item["symbol"]
        if (
            not isinstance(code, str)
            or not code
            or code in seen
            or any(item.get(k) != v for k, v in expected.items())
        ):
            raise ValueError("候选与首版不匹配")
        seen.add(code)
    return stages


def _check(record, stage, now, state, prices, marks):
    kind, step, day, at = stage
    data = {
        "kind": kind,
        "step": step,
        "day": str(day),
        "at": at.isoformat(timespec="seconds"),
        "state": "scheduled",
        "priced": None,
        "matched": None,
        "issues": [],
    }
    if at > now:
        return data
    if kind == "open":
        data["state"] = "opened"
    elif not record["items"]:
        data["state"] = "empty"
    elif state["asOf"] < str(day):
        data["state"] = "waiting"
    elif state["asOf"] == str(day) and state["coverage"].get("provisional"):
        data["state"] = "provisional"
    else:
        # Use exactly the same end-of-day evidence as the detailed replay. No later bar
        # can stand in for a missing milestone, including periods with no funded slots.
        market = MARKETS[record["market"]]
        snapshot = assess(record, prices, market.close(day))
        entry = date_id(date.fromisoformat(record["entry"]))
        points = []
        for item, paths in zip(snapshot["items"], marks, strict=True):
            point = batch_path._candidate(item, paths.get(entry), paths.get(date_id(day)), str(day))
            points.append(point)
            if point["net"] is None:
                data["issues"].append(
                    {"symbol": item["symbol"], "reason": item["observation"]["label"]}
                )
        counts = batch_path._combine(points)
        data.update(priced=counts["priced"], matched=counts["matched"])
        data["state"] = "check" if data["issues"] else "ready" if counts["known"] else "reference"
    return data


def _project(record, state, prices, h, now, since):
    market = MARKETS[state["market"]]
    stages = _schedule(record, market, h, now)
    today = market.completed(now)
    marks = batch_path._marks(record, prices, today)
    visible = [s for s in stages if s[3].date() >= since]
    if not visible:
        return None
    entry = date.fromisoformat(record["entry"])
    complete = 0
    day = entry
    while day <= today and complete < h:
        complete += 1
        day = market.shift(day, 1)
    return {
        "market": market.code,
        "h": str(h),
        "edition": record["id"],
        "day": record["day"],
        "entry": record["entry"],
        "expires": record["expires"],
        "completed": complete,
        "picks": [
            {"symbol": v["symbol"], "name": v["name"], "funded": v["sizing"]["shares"] > 0}
            for v in record["items"]
        ],
        "events": [_check(record, s, now, state, prices, marks) for s in visible],
    }


def read(view, now=None):
    now = now or datetime.now(UTC)
    if now.utcoffset() is None:
        raise ValueError("需要带时区的复核时间")
    current = now.astimezone(SHANGHAI)
    since = current.date() - timedelta(days=RECENT_DAYS)
    next_change = datetime.combine(current.date() + timedelta(days=1), time(), SHANGHAI)
    versions, skipped, batches = {}, {}, []
    for code, market in MARKETS.items():
        state = view.state(code, required=False)
        versions[code] = state["id"] if state else 0
        skipped[code] = 0
        if not state:
            continue
        # The cutoff is in Beijing. A US closing check can cross midnight.
        earliest = str(since - timedelta(days=1))
        records = [
            (h, record)
            for h in HORIZONS
            for record in view.db.editions(code, h, MAX_EDITIONS)
            if not isinstance(record.get("expires"), str) or record["expires"] >= earliest
        ]
        required = {
            item["symbol"]
            for _, record in records
            for item in (record.get("items") or [])
            if isinstance(item, dict) and isinstance(item.get("symbol"), str)
        }
        prices = view.db.read_market(code, required | {market.benchmark}) if required else {}
        today = current.astimezone(market.tz).date()
        if market.session(today) and now < market.close(today):
            next_change = min(next_change, market.close(today).astimezone(SHANGHAI))
        for h, record in records:
            try:
                batch = _project(record, state, prices, h, now, since)
            except (KeyError, TypeError, ValueError, OverflowError):
                skipped[code] += 1
                continue
            if batch:
                batches.append(batch)
                for event in batch["events"]:
                    at = datetime.fromisoformat(event["at"])
                    if now < at < next_change:
                        next_change = at
    if any(view.db.latest(m, version_only=True) != v for m, v in versions.items()):
        raise ValueError("复核期间行情版本已变化，请刷新日历")
    return {
        "created": current.isoformat(timespec="seconds"),
        "since": str(since),
        "nextChange": next_change.isoformat(timespec="seconds"),
        "versions": versions,
        "skipped": skipped,
        "batches": batches,
    }
