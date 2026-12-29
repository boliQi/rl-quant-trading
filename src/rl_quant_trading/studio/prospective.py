"""First-published, point-in-time ranking lists. These contain no paper account information."""

from __future__ import annotations

from datetime import date, datetime, time

import numpy as np

from .markets import CALENDAR_YEARS, MARKETS, UTC, date_id, iso
from .store import unpack
from .timing import STRESS

KEY = "rank_observation_v1"
STAGES = "plan_comparison_v1"
PLACES = 5
NAMES = ("rule", "momentum", "blend", "rolling", "equal", "defensive", "pullback")
SLOTS = 10


def freeze(p, studies, rows):
    """Use exactly the price ranks used by the live engine. Do not reconstruct the past."""
    from .validation import limits

    market = p.market
    day = date.fromisoformat(iso(p.dates[-1]))
    if day.year not in CALENDAR_YEARS or not market.session(day):
        return []
    entry = market.shift(day, 1)
    opening = datetime.combine(entry, time(9, 30), market.tz)
    bands = limits(p)
    batches = []
    for h, study in studies.items():
        end = market.shift(day, h)
        signals = study.current
        if not signals or signals["total"] < 20 or end.year not in CALENDAR_YEARS:
            continue
        ranks = signals["places"]
        names = NAMES if h == 5 else NAMES[:-1]
        if any(name not in ranks for name in names):
            continue
        top, pool = {}, {}
        for name in names:
            values = np.asarray(ranks[name])
            ids = np.flatnonzero((values > 0) & (values <= SLOTS))
            ids = ids[values[ids].argsort()]
            if not np.array_equal(values[ids], np.arange(1, SLOTS + 1)):
                raise ValueError("前瞻名单名次不完整")
            top[name] = [p.symbols[j] for j in ids]
            for j in ids:
                code = p.symbols[j]
                pool[code] = {
                    "name": rows[code]["name"],
                    "price": float(p.raw[-1, j]),
                    "limit": float(bands[j]) if np.isfinite(bands[j]) else None,
                }
        batches.append(
            {
                "market": market.code,
                "horizon": h,
                "day": str(day),
                "entry": str(entry),
                "opening": opening.isoformat(),
                "expires": str(end),
                "method": study.summary["selected"],
                "universe": signals["total"],
                "cost": market.cost_bps,
                "extra": round(STRESS * 10000),
                "top": top,
                "pool": pool,
            }
        )
    return batches


def _diversified(ordered):
    sectors, issuers, names = set(), set(), []
    for item in ordered:
        if item["sector"] in sectors or item["issuer"] in issuers:
            continue
        names.append(item["symbol"])
        sectors.add(item["sector"])
        issuers.add(item["issuer"])
        if len(names) == PLACES:
            break
    return names


def stages(data, rankings, plans):
    """Four lists from ONE publication. Only retain identifiers and market data."""
    from .validation import cn_limit

    results = []
    for ranking in rankings:
        key = str(ranking["horizon"])
        method = ranking["method"]
        if method not in ranking["top"]:
            continue
        ratings = data["ratings"][key]
        included = []
        for plan in data["candidates"][key]:
            r = ratings[plan["symbol"]]
            comp = r.get("comparison")
            if (
                r.get("checked")
                and not r.get("blockers")
                and comp
                and comp["method"] == method
                and comp["places"].get(method)
            ):
                included.append(plan)

        by_price = sorted(
            included, key=lambda x: ratings[x["symbol"]]["comparison"]["places"][method]
        )
        top = {
            "primary": ranking["top"][method][:PLACES],
            "filtered": _diversified(by_price),
            "composite": _diversified(included),
            "planned": [item["symbol"] for item in plans[key]["items"][:PLACES]],
        }
        pool = {}
        for symbols in top.values():
            for code in symbols:
                if code in pool:
                    continue
                meta = data["rows"][code]
                pool[code] = {
                    "name": meta["name"],
                    "price": (
                        ranking["pool"][code]["price"]
                        if code in ranking["pool"]
                        else meta["quote"]["price"]
                    ),
                    "limit": cn_limit(code) if ranking["market"] == "cn" else None,
                }
        results.append(
            {**ranking, "reviewed": len(included), "slots": PLACES, "top": top, "pool": pool}
        )
    return results


def records(db, market, horizon, through, *, stages=False, holding=None):
    """Choose independent windows from inception, irrespective of how often the UI refreshes."""
    if holding is not None and holding != horizon:
        from .holding_periods import INTERVALS

        if not stages or holding not in INTERVALS.get(horizon, ()):
            raise ValueError("延长观察仅用于该周期的计划分步对照")
    with db.db() as con:
        rows = con.execute(
            """SELECT updated,payload FROM records
               WHERE kind=? AND market=? AND item LIKE ? ORDER BY item""",
            (STAGES if stages else KEY, market, f"{horizon}|%"),
        )
        history = []
        previous = ""
        for created, raw in rows:
            batch = unpack(raw)
            if batch["day"] > through or datetime.fromisoformat(created) >= datetime.fromisoformat(
                batch["opening"]
            ):
                continue
            if holding is not None and holding != horizon:
                # Inspect the same frozen names at a later close, never extend a live plan.
                later = MARKETS[market].shift(date.fromisoformat(batch["day"]), holding)
                if later.year not in CALENDAR_YEARS:
                    continue
                batch = {
                    **batch,
                    "originalExpiry": batch["expires"],
                    "expires": str(later),
                    "holdingDays": holding,
                }
            independent = batch["entry"] > previous
            if independent:
                previous = batch["expires"]
            history.append({**batch, "created": created, "independent": independent})
        return history


def _span(bars, first, last):
    if bars is None or not len(bars):
        return None
    left, right = np.searchsorted(bars[:, 0], [first, last])
    if right >= len(bars) or bars[left, 0] != first or bars[right, 0] != last:
        return None
    return bars[left : right + 1]


def _security(series, frozen, day, first, last, fee, extra, *, prior=None):
    """Exact opening and exit sessions. Pause rather than silently drop missing outcomes."""
    path = _span(series, day, last)
    if path is None or len(path) < 2 or path[1, 0] != first:
        return None
    if not np.isfinite(path[:, [1, 4, 5, 6]]).all() or not (path[:, [1, 4, 5, 6]] > 0).all():
        return None
    if frozen["price"] <= 0 or abs(path[0, 4] / frozen["price"] - 1) > 0.003:
        return None
    opening = path[1, 1] * path[1, 6] / path[1, 4]
    limit = frozen["limit"]
    if limit is not None and opening / path[0, 6] - 1 >= limit:
        return (0.0, 0.0, False)
    if limit is not None:
        if prior is not None and path[-2, 0] != prior:
            return None
        if path[-1, 6] / path[-2, 6] - 1 <= -limit:
            return None
    gross = path[-1, 6] / opening

    def net(bps):
        half = bps / 20000
        return float(gross * (1 - half) / (1 + half) - 1)

    return net(fee), net(fee + extra), True


def resolve(batch, prices, latest_rows):
    """Keep an incomplete offset out of every method, even if only one quote is missing."""
    market = MARKETS[batch["market"]]
    day, first, last = (date_id(date.fromisoformat(batch[k])) for k in ("day", "entry", "expires"))
    index = _span(prices.get(market.benchmark), first, last)
    if index is None or len(index) != batch.get("holdingDays", batch["horizon"]):
        return None
    cursor = date.fromisoformat(batch["day"])
    for bar in index:
        cursor = market.shift(cursor, 1)
        if (
            date_id(cursor) != bar[0]
            or not np.isfinite(bar[[1, 4]]).all()
            or min(bar[1], bar[4]) <= 0
        ):
            return None
    if len(index) < 2:
        return None
    positions = {}
    for s, stock in batch["pool"].items():
        if (latest_rows.get(s, {}).get("listed") or "") > batch["day"]:
            return None
        ret = _security(
            prices.get(s),
            stock,
            day,
            first,
            last,
            batch["cost"],
            batch["extra"],
            prior=index[-2, 0],
        )
        if ret is None:
            return None
        positions[s] = ret
    return {
        "index": float(index[-1, 4] / index[0, 1] - 1),
        "methods": {
            name: {
                "net": sum(positions[s][0] for s in group) / batch.get("slots", len(group)),
                "stress": sum(positions[s][1] for s in group) / batch.get("slots", len(group)),
                "filled": sum(int(positions[s][2]) for s in group),
            }
            for name, group in batch["top"].items()
        },
    }


def _summary(matured, missing):
    if not matured or missing:
        return None

    def average(key, method):
        return float(np.mean([r["methods"][method][key] for r in matured]))

    keys = matured[0]["methods"]
    return {
        "index": float(np.mean([r["index"] for r in matured])),
        "methods": {
            name: {
                "net": average("net", name),
                "stress": average("stress", name),
                "filled": sum(r["methods"][name]["filled"] for r in matured),
                "wins": sum(int(r["methods"][name]["stress"] > r["index"]) for r in matured),
            }
            for name in keys
        },
    }


def track(db, state, h, selected="", now=None, *, stages=False, holding=None):
    if h not in (5, 63):
        raise ValueError("请选择 5 日或 63 日")
    market = MARKETS[state["market"]]
    end = min(market.completed(now or datetime.now(UTC)), date.fromisoformat(state["asOf"]))
    if state["coverage"].get("provisional") and end.isoformat() == state["asOf"]:
        end = market.shift(end, -1)
    through = str(end)
    batches = records(db, market.code, h, through, stages=stages, holding=holding)
    if not batches:
        return None
    chosen = next((b for b in batches if b["day"] == selected), None) if selected else batches[-1]
    if not chosen:
        raise ValueError("本市场没有该日已记录的排序名单")
    # Read only the names needed by mature, independent periods and the chosen detail.
    required = set()
    for b in batches:
        if b["expires"] <= through and (b is chosen or b["independent"]):
            required.update(b["pool"])
    prices = db.read_market(market.code, required | {market.benchmark}) if required else {}
    completed = []
    periods = []
    missing = 0
    detail = None
    for b in batches:
        period = {k: b[k] for k in ("day", "entry", "expires", "independent")}
        status = "waiting" if through < b["entry"] else "active"
        if b["expires"] <= through:
            status = "overlap"
            if b["independent"] or b is chosen:
                result = resolve(b, prices, state["rows"])
                status = "complete" if result else "missing"
                if b is chosen:
                    detail = result
                if b["independent"]:
                    if result:
                        completed.append(result)
                    else:
                        missing += 1
        periods.append({**period, "status": status})
    chosen = {
        **chosen,
        "pool": {
            code: {
                **item,
                "available": code in state["rows"]
                and (state["rows"][code].get("listed") or "") <= chosen["day"],
            }
            for code, item in chosen["pool"].items()
        },
    }
    return {
        "through": through,
        "periods": periods,
        "selected": chosen,
        "detail": detail,
        "count": len(completed),
        "missing": missing,
        "summary": _summary(completed, missing),
    }
