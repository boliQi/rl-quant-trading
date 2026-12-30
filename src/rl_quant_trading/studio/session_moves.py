"""Read-only return decomposition on adjacent local sessions.

Use the same adjustment factor for today's opening and closing prints.
Nothing here scores a ticker or changes a published record.
"""

from __future__ import annotations

from datetime import date
import math

import numpy as np

from .basket_risk import describe as basket_presets
from .market_component import WINDOW, describe
from .markets import CALENDAR_YEARS, MARKETS, date_id
from .prices import opening_price
from .rank_groups import QUOTES
from .store import unpack
from .views import _price_window

MAX_DAYS = WINDOW
MAX_NAMES = 10


def calendar(state):
    """Use the exchange calendar to retain known gaps in the index itself."""
    index = state.get("index", {}).get("series", [])
    if len(index) < 2 or index[-1][0] != state["asOf"]:
        raise ValueError("没有与本期对应的指数日历")
    labels = [d for d, _ in index[-MAX_DAYS - 1 :]]
    if sorted(set(labels)) != labels:
        raise ValueError("指数日期重复或顺序异常")
    market = MARKETS[state["market"]]
    first = date.fromisoformat(labels[0])
    last = date.fromisoformat(labels[-1])
    if first.year in CALENDAR_YEARS and last.year in CALENDAR_YEARS:
        if not market.session(last):
            raise ValueError("缺少收盘日历")
        recent = [last]
        while recent[-1] > first and len(recent) <= MAX_DAYS:
            recent.append(market.shift(recent[-1], -1))
        labels = [d.isoformat() for d in reversed(recent) if d >= first]
    if len(labels) < 2:
        raise ValueError("日历长度不足")
    return labels


def _checks(db, state, days, symbols):
    """Load only existing quote snapshots, retaining only the requested tickers."""
    by_symbol = {s: {} for s in symbols}
    with db.db() as con:
        cursor = con.execute(
            """SELECT item,payload FROM records
            WHERE kind=? AND market=? AND item BETWEEN ? AND ?""",
            (QUOTES, state["market"], days[0], days[-1]),
        )
        for d, data in cursor:
            entries = unpack(data)
            for symbol in symbols:
                if symbol in entries:
                    by_symbol[symbol][d] = entries[symbol]
    return by_symbol


def _near(x, y):
    return y is not None and math.isclose(x, y, rel_tol=1.0e-6, abs_tol=1.0e-8)


def _numbers(row):
    return bool(
        np.isfinite(row[1:]).all()
        and row[1:5].min() > 0
        and row[6] > 0
        and row[3] <= row[4] <= row[2]
    )


def paired(m, prev, curr, *, equity=True, last=None, ref=None):
    """Returns are fractional, with dividends and splits reflected in the gap."""
    if equity and (prev[5] <= 0 or curr[5] <= 0):
        return {"reason": "idle"}
    if not (_numbers(prev) and _numbers(curr) and curr[3] <= curr[1] <= curr[2]):
        return {"reason": "invalid"}
    prior = opening_price(prev[4], m)
    start = opening_price(curr[1], m)
    close = opening_price(curr[4], m)
    if last is not None and not _near(prior, last[2]):
        return {"reason": "conflict"}
    # Indices are price benchmarks. Their volume may not be published.
    prev_adj, adj = map(float, (prev[6], curr[6])) if equity else (prior, close)
    ratio = (adj / close) / (prev_adj / prior)
    if not math.isfinite(ratio) or ratio <= 0:
        return {"reason": "invalid"}
    if ref is not None:
        if not (_near(start, ref[1]) and _near(close, ref[2])):
            return {"reason": "conflict"}
        if ref[0] is not None and min(abs(ref[0] / p - 1) for p in (prior, prior / ratio)) > 0.003:
            return {"reason": "base"}
    gap = start / prior * ratio
    session = close / start
    total = adj / prev_adj
    if not all(math.isfinite(z) and z > 0 for z in (gap, session, total)):
        return {"reason": "invalid"}
    return {
        "gap": gap - 1,
        "session": session - 1,
        "total": total - 1,
        "adjusted": bool(abs(ratio - 1) > 0.0001),
        "verified": bool(ref),
    }


def series(m, days, bars, refs, *, listed=None, excluded=None, index=None):
    """Missing dates keep their slots. Never transfer a multi-day move to the next open."""
    if bars is None:
        return [{"reason": "missing"} for _ in days[1:]]
    if not np.all(np.diff(bars[:, 0]) > 0):
        raise ValueError("日线日期顺序异常")
    positions = {int(row[0]): j for j, row in enumerate(bars)}
    out = []
    for a, b in zip(days, days[1:]):
        i = positions.get(date_id(date.fromisoformat(a)))
        j = positions.get(date_id(date.fromisoformat(b)))
        issue = None
        if listed and a < listed:
            issue = "listing"
        elif excluded and b in excluded:
            issue = excluded[b]
        elif i is None or j is None:
            issue = "missing"
        elif j != i + 1:
            issue = "calendar"
        elif index is not None and (
            not _near(bars[i, 4], index.get(a)) or not _near(bars[j, 4], index.get(b))
        ):
            issue = "conflict"
        if issue:
            out.append({"reason": issue})
        else:
            out.append(
                paired(m, bars[i], bars[j], equity=index is None, last=refs.get(a), ref=refs.get(b))
            )
    return out


def read(db, state, symbols, version):
    if (
        not 1 <= len(symbols) <= MAX_NAMES
        or any(not isinstance(s, str) or not s or s not in state["rows"] for s in symbols)
        or len(set(symbols)) != len(symbols)
    ):
        raise ValueError("请选择 1 至 10 只不同的同市场证券")
    if type(version) is not int or version != state["id"]:
        raise ValueError("行情已更新，请重新打开涨跌拆解")
    m = state["market"]
    market = MARKETS[m]
    days = calendar(state)
    refs = _checks(db, state, days, symbols)
    through = state["asOf"]
    provisional = bool(state.get("coverage", {}).get("provisional"))
    blocked = {through: "pending"} if provisional else {}
    benchmark = series(
        m,
        days,
        db.series(m, market.benchmark),
        {},
        excluded=blocked,
        index=dict(state["index"]["series"]),
    )
    results = []
    for symbol in symbols:
        row = state["rows"][symbol]
        bars, source = _price_window(db, state, symbol, full=False, require_snapshot=True)
        q = row.get("quote") or {}
        blocked = {}
        if provisional:
            blocked[through] = "pending"
        elif q.get("date") != through or not (q.get("amount") or 0) > 0:
            blocked[through] = "idle"
        elif any(
            d["field"] in ("open", "price", "high", "low", "prev")
            for d in state.get("dailyDifferences", {}).get(symbol, ())
        ):
            blocked[through] = "conflict"
        elif q.get("open") and q.get("price"):
            # Today's reference and the first archived edition must both agree.
            live = [q.get("prev"), q["open"], q["price"]]
            frozen = refs[symbol].get(through)
            if frozen and (not _near(live[1], frozen[1]) or not _near(live[2], frozen[2])):
                blocked[through] = "conflict"
            else:
                refs[symbol][through] = live
        rows = series(m, days, bars, refs[symbol], listed=row.get("listed"), excluded=blocked)
        results.append(
            {
                "symbol": symbol,
                "name": row["name"],
                "source": source,
                "values": rows,
                "impact": describe(rows, benchmark),
            }
        )
    if db.latest(m, version_only=True) != version:
        raise ValueError("行情已更新，请重新打开涨跌拆解")
    return {
        "id": version,
        "market": m,
        "asOf": through,
        "days": days,
        "index": {"name": market.index_name, "values": benchmark},
        "items": results,
        "basket": basket_presets(results),
    }
