"""Replay one published batch at each completed market close from the current local bars."""

from __future__ import annotations

from datetime import date, datetime
from statistics import mean

import numpy as np

from .forward import MAX_EDITIONS, assess
from .markets import HORIZONS, MARKETS, UTC, date_id, stamp
from .prices import opening_price
from .ranking import rounded


def _marks(record, prices, today):
    # Preserve the published entry and exit dates even across calendar corrections.
    entry, expiry = (date.fromisoformat(record[k]) for k in ("entry", "expires"))
    market = MARKETS[record["market"]]
    signal = date.fromisoformat(record["day"])
    if (
        entry > expiry
        or not market.session(signal)
        or market.shift(signal, 1) != entry
        or datetime.fromisoformat(record["opening"]).astimezone(market.tz).date() != entry
        or not market.session(entry)
        or market.shift(entry, record["horizon"] - 1) != expiry
    ):
        raise ValueError("批次日期与当前交易日历不符，请核对原始记录")
    observations = []
    for plan in record["items"]:
        if any(
            plan.get(k) != v
            for k, v in (
                ("opening", record["opening"]),
                ("asOf", record["day"]),
                ("market", record["market"]),
                ("expires", record["expires"]),
            )
        ):
            raise ValueError("批次日期与候选记录不符，请核对原始记录")
        rows = prices.get(plan["symbol"])
        path = {}
        if rows is not None:
            dates = rows[:, 0]
            for bar in rows[(dates >= date_id(entry)) & (dates <= date_id(min(expiry, today)))]:
                key = int(bar[0])
                if key in path:
                    raise ValueError("同一股票存在重复报价，请核对原始日线")
                if key == date_id(entry):
                    bar = bar.copy()
                    bar[1] = opening_price(bar[1], market.code)
                path[key] = bar
        observations.append(path)
    return observations


def _candidate(item, opening, current, day):
    observation = item["observation"]
    state = observation["state"]
    present = (
        state in ("active", "complete")
        and observation.get("last") == day
        and opening is not None
        and current is not None
        and np.isfinite(current[[4, 6]]).all()
        and np.all(current[[4, 6]] > 0)
    )
    gross = later = None
    if present:
        later = current[6] / opening[6] - 1
        gross = (1 + later) * opening[4] / opening[1] - 1
    return {
        "state": state,
        "close": float(current[4]) if present else None,
        "net": observation.get("return") if present else None,
        "stressed": observation.get("stressed") if present else None,
        "gross": rounded(gross, 8) if present else None,
        "sinceFirst": rounded(later, 8) if present else None,
        "index": observation.get("index") if present else None,
        "inside": observation.get("inside") if present else None,
        "invalidOn": observation.get("invalidOn") if present else None,
        "reviewOn": observation.get("reviewOn") if present else None,
    }


def _combine(items):
    valid = [v for v in items if v["net"] is not None]
    known = bool(items and len(valid) == len(items) and all(v["index"] is not None for v in valid))

    def equal(key, condition=False):
        if not known:
            return None
        return rounded(mean(x[key] if not condition or x["inside"] else 0 for x in items), 8)

    return {
        "known": known,
        "priced": len(valid),
        "matched": sum(v["index"] is not None for v in valid),
        "all": equal("net"),
        "index": equal("index"),
        "band": equal("net", True),
        "bandIndex": equal("index", True),
        "stressed": equal("stressed"),
        "bandStressed": equal("stressed", True),
    }


def replay(record, prices, now):
    market = MARKETS[record["market"]]
    first = date.fromisoformat(record["entry"])
    today = market.completed(now)
    opening = _marks(record, prices, today)
    rows = []
    items = []
    if datetime.fromisoformat(record["created"]) >= datetime.fromisoformat(record["opening"]):
        raise ValueError("只复核开盘前生成的首版记录")
    for t in range(record["horizon"]):
        day = market.shift(first, t)
        if day > today:
            break
        view = assess(record, prices, market.close(day))
        points = []
        for plan, item, marks in zip(record["items"], view["items"], opening, strict=True):
            quote = marks.get(date_id(first))
            point = _candidate(item, quote, marks.get(date_id(day)), str(day))
            points.append(point)
            if not t:
                known = point["net"] is not None
                items.append(
                    {
                        "symbol": item["symbol"],
                        "previous": plan["price"],
                        "open": float(quote[1]) if known else None,
                        "firstClose": float(quote[4]) if known else None,
                        "gap": rounded(quote[1] / plan["price"] - 1, 8) if known else None,
                        "session": rounded(quote[4] / quote[1] - 1, 8) if known else None,
                        "inside": point["inside"],
                    }
                )
        rows.append(
            {
                "day": str(day),
                "sequence": t + 1,
                "items": points,
                "portfolio": view["net"],
                "benchmark": view["index"],
                "exposure": view["deployed"],
                "funded": view["funded"],
                "triggered": view["triggered"],
                "label": view["label"],
                **_combine(points),
            }
        )
    return {
        "market": record["market"],
        "horizon": record["horizon"],
        "edition": record["id"],
        "day": record["day"],
        "entry": str(first),
        "expires": record["expires"],
        "opened": now >= datetime.fromisoformat(record["opening"]),
        "through": str(today),
        "items": items,
        "rows": rows,
    }


def read(db, m, h, version, day, edition, now=None):
    if (
        m not in MARKETS
        or h not in HORIZONS
        or any(type(x) is not int or x <= 0 for x in (version, edition))
    ):
        raise ValueError("市场、周期或版本无效")
    if db.latest(m, version_only=True) != version:
        raise ValueError("行情版本已变化，请刷新后查看")
    record = next(
        (v for v in db.editions(m, h, MAX_EDITIONS) if v["day"] == day and v["id"] == edition),
        None,
    )
    if not record:
        raise ValueError("未找到该日开盘前的首版记录")
    symbols = {plan["symbol"] for plan in record["items"]} | {MARKETS[m].benchmark}
    prices = db.read_market(m, symbols)
    out = replay(record, prices, now or datetime.now(UTC))
    if db.latest(m, version_only=True) != version:
        raise ValueError("行情版本已变化，请刷新后查看")
    return {**out, "version": version, "computed": stamp()}
