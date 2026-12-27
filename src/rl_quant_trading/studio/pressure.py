"""Reprice the current local book under past, simultaneous close-to-close paths.

These are static exposures chosen today. No historic stock-selection performance,
inferred fills or return forecasts. Missing positions or prices are never reweighted.
"""

from __future__ import annotations

from datetime import date

import numpy as np

from . import holdings, indices, plans, replay_archive
from .markets import MARKETS, date_id, iso
from .net import FeedError
from .replay import MAX_GAP, MAINLAND_BREAKS

SCOPES = ("all", "held", "new", "5", "63")
SPANS = (1, 3, 5, 10, 0)


def _number(v):
    return round(float(v), 10)


def _summary(values):
    return {
        "median": _number(np.median(values)),
        "lowest": _number(np.min(values)),
        "negative": int(np.count_nonzero(values < -1e-10)),
    }


def positions(own, baskets, scope):
    if scope not in SCOPES:
        raise ValueError("请选择可用的仓位范围")
    items = []
    if scope in ("all", "held"):
        if own["missing"]:
            return [], "登记持仓缺少同日有效收盘价，无法计算完整的组合情景。"
        for row in own["items"]:
            items.append((row, "held", row["shares"], row["price"]))
    for h in ("5", "63"):
        if scope not in ("all", "new", h):
            continue
        for row in baskets[h]["items"]:
            shares = row["sizing"]["shares"]
            if shares > 0:
                items.append((row, h, shares, row["levels"]["high"]))
    if not items:
        return [], "该范围没有已登记或分配了模拟股数的证券。仅观察的股票不占资金。"
    return [
        {
            "symbol": row["symbol"],
            "name": row["name"],
            "kind": kind,
            "amount": _number(shares * price),
            "shares": shares,
        }
        for row, kind, shares, price in items
    ], ""


def _index(db, market, end):
    code = MARKETS[market].benchmark
    _, archive = db.archive_series("bench_" + market, code)
    local = db.series(market, code)
    options = []
    for values in (local, db.series(indices.key(market), code), archive):
        if values is None:
            continue
        a = values[values[:, 0] <= end]
        if (
            len(a)
            and a[-1, 0] == end
            and np.isfinite(a[:, [0, 4]]).all()
            and np.all(a[:, 4] > 0)
            and np.all(np.diff(a[:, 0]) > 0)
        ):
            options.append(a)
    if not options:
        return None
    # Keep one coherent index series, requiring agreement on its most recent overlap.
    recent = options[0][-20:]
    usable = []
    for a in options:
        tail = a[-len(recent) :]
        if (
            len(tail) == len(recent)
            and np.array_equal(tail[:, 0], recent[:, 0])
            and np.allclose(tail[:, 4], recent[:, 4], rtol=0.0001, atol=0.02)
        ):
            usable.append(a)
    return max(usable, key=len)


def _cutoff(day, years):
    try:
        return day.replace(year=day.year - years)
    except ValueError:
        return day.replace(year=day.year - years, day=28)


def _crosses(bad, days):
    """Which windows include at least one flagged observation?"""
    count = np.cumsum(np.r_[0, bad], dtype=np.int32)
    return count[days:] - count[:-days] > 0


def _breaks(days, market):
    ordinals = np.fromiter((date.fromisoformat(iso(z)).toordinal() for z in days), dtype=int)
    breaks = np.diff(ordinals) > MAX_GAP
    if market == "cn":
        for i in np.flatnonzero(breaks):
            if (days[i], days[i + 1]) in MAINLAND_BREAKS:
                breaks[i] = False
    return breaks


def _match(days, bars):
    pos = np.searchsorted(bars[:, 0], days)
    found = (pos < len(bars)) & (bars[np.minimum(pos, len(bars) - 1), 0] == days)
    prices = np.full(len(days), np.nan)
    prices[found] = bars[pos[found], 6]
    # Do not collapse a missing benchmark date into its neighbour.
    extra = np.diff(pos) > found[:-1].astype(int)
    # Compare consecutive actual prints even across a missing interior date.
    ratio = prices[1:] / bars[np.maximum(pos[1:] - 1, 0), 6]
    jump = (ratio > 4) | (ratio < 0.15)
    return prices, extra, jump


def _changes(prices, starts, h, stop):
    end = starts[:, None] + np.minimum(np.arange(h + 1), stop)
    return prices[end] / prices[starts, None] - 1


def _paths(cursor, aligned, index, picks, h, budget):
    paths = np.zeros((len(cursor), h + 1))
    amounts = {5: 0.0, 63: 0.0}
    for p, price in zip(picks, aligned):
        paths += _changes(price, cursor, h, p["stop"]) * (p["amount"] / budget)
        amounts[p["stop"]] += p["amount"]
    base = np.zeros_like(paths)
    for stop, amount in amounts.items():
        if amount:
            base += _changes(index[:, 4], cursor, h, stop) * (amount / budget)
    return paths, base


def _scenario(v, cursor, paths, base, draw, aligned, days, picks, horizon, budget):
    start = int(cursor[v])
    line = paths[v]
    complete = draw is not None
    trough = int(np.argmin(draw[v])) if complete else 0
    peak = int(np.argmax(line[: trough + 1]))
    parts = []
    for p, price in zip(picks, aligned):
        stop = p["stop"]
        change = price[start + stop] / price[start] - 1
        shock = (price[start + min(trough, stop)] - price[start + min(peak, stop)]) / price[start]
        parts.append(
            {
                "symbol": p["symbol"],
                "exit": iso(days[start + stop]),
                "move": _number(change),
                "pnl": _number(p["amount"] * change),
                "fall": _number(p["amount"] * shock) if complete else None,
                "absent": int(np.count_nonzero(~np.isfinite(price[start : start + stop + 1]))),
            }
        )
    stamps = [iso(d) for d in days[start : start + horizon + 1]]
    return {
        "start": stamps[0],
        "end": stamps[-1],
        "peak": stamps[peak] if complete else None,
        "trough": stamps[trough] if complete else None,
        "drawdown": _number(draw[v, trough]) if complete else None,
        "change": _number(line[-1]),
        "lossFromPeak": _number((line[trough] - line[peak]) * budget) if complete else None,
        "pnl": _number(line[-1] * budget),
        "reference": _number(base[v, -1]),
        "parts": parts,
        "path": [
            [d, _number(a) if np.isfinite(a) else None, _number(b)]
            for d, a, b in zip(stamps, line, base[v])
        ],
    }


def _endpoints(valid, absent, aligned, days, index, picks, h, budget):
    """Sensitivity to skipping interior gaps. Never impute a missing price or drawdown."""
    rows = np.flatnonzero(valid)
    if not len(rows):
        return None, []
    end = np.zeros(len(rows))
    ref = np.zeros(len(rows))
    for p, price in zip(picks, aligned):
        exit_at = rows + p["stop"]
        weight = p["amount"] / budget
        end += weight * (price[exit_at] / price[rows] - 1)
        ref += weight * (index[exit_at, 4] / index[rows, 4] - 1)
    extra = np.flatnonzero(absent[rows])
    worst = int(rows[np.argmin(end)])
    return {
        **_summary(end),
        "count": len(rows),
        "added": len(extra),
        "last": iso(days[rows[-1] + h]),
        "start": iso(days[worst]),
        "end": iso(days[worst + h]),
        "gap": bool(absent[worst]),
    }, [
        [
            int(days[rows[i]]),
            int(days[rows[i] + h]),
            _number(end[i]),
            _number(ref[i]),
            None,
            _number(end[i] * budget),
        ]
        for i in extra
    ]


def evaluate(index, history, items, budget, horizon, years, market):
    """Fixed notional at start. A five-session sleeve becomes cash after session five."""
    h = horizon
    if h not in (5, 63) or years not in SPANS or market not in MARKETS:
        raise ValueError("无效的情景区间")
    if not items or not np.isfinite(budget) or budget <= 0:
        raise ValueError("缺少仓位或有效预算")
    if len({p["symbol"] for p in items}) != len(items):
        raise ValueError("仓位中存在重复代码，请先复查")
    if not all(np.isfinite(p["amount"]) and p["amount"] > 0 for p in items):
        raise ValueError("仓位市值无效")
    if sum(p["amount"] for p in items) > budget + 1e-7:
        return {
            "reason": "所选仓位市值超过市场预算，无法假定无杠杆的历史情景。请先核对预算和持仓。"
        }
    if index is None or len(index) <= h:
        return {"reason": "本机缺少截至本次收盘的完整基准日历。"}
    if years:
        last = date.fromisoformat(iso(index[-1, 0]))
        index = index[index[:, 0] >= date_id(_cutoff(last, years))]
    total = len(index) - h
    if total < 1:
        return {"reason": "所选时段不足一个持有窗口，请扩大范围。"}
    days = index[:, 0].astype(int)
    picks = []
    for row in items:
        bars = history.get(row["symbol"])
        if (
            bars is None
            or not len(bars)
            or not np.isfinite(bars[:, [0, 6]]).all()
            or np.any(bars[:, 6] <= 0)
            or np.any(np.diff(bars[:, 0]) <= 0)
            or int(bars[-1, 0]) != days[-1]
        ):
            return {
                "reason": row["symbol"]
                + " 缺少可靠的同日完整价格，保留原仓位，不按其余证券重新分配。"
            }
        picks.append({**row, "stop": 5 if row["kind"] == "5" else h, "first": iso(bars[0, 0])})
    first = max(history[p["symbol"]][0, 0] for p in picks)
    left = min(total, int(np.searchsorted(days, first)))
    report = {
        "start": iso(days[0]),
        "end": iso(days[-1]),
        "picks": picks,
        "total": total,
        "early": left,
        "missing": 0,
        "calendar": 0,
        "jumps": 0,
        "count": 0,
    }
    if left == total:
        return {**report, "reason": "所有仓位的共同历史不足一个完整窗口。"}
    days = days[left:]
    index = index[left:]
    n = total - left
    bad_clock = _crosses(_breaks(days, market), h)
    absent = np.zeros(n, dtype=bool)
    ends_missing = np.zeros(n, dtype=bool)
    suspect = np.zeros(n, dtype=bool)
    aligned = []
    for row in picks:
        price, extra, jump = _match(days, history[row["symbol"]])
        aligned.append(price)
        stop = row["stop"]
        unavailable = ~np.isfinite(price)
        affected = _crosses(unavailable, stop + 1)[:n]
        endpoints = unavailable[:n] | unavailable[stop : stop + n]
        row.update(affected=int(affected.sum()), endsMissing=int(endpoints.sum()))
        absent |= affected
        ends_missing |= endpoints
        bad_clock |= _crosses(extra, stop)[:n]
        suspect |= _crosses(jump, stop)[:n]
    cursor = np.flatnonzero(~(bad_clock | absent | suspect))
    report["endpoints"], report["gaps"] = _endpoints(
        ~(bad_clock | ends_missing | suspect), absent, aligned, days, index, picks, h, budget
    )
    report.update(
        count=len(cursor),
        calendar=int(bad_clock.sum()),
        missing=int((absent & ~bad_clock & ~suspect).sum()),
        jumps=int((suspect & ~bad_clock).sum()),
    )
    cases = report["examples"] = {}
    edge = report["endpoints"]
    if edge and edge["gap"]:
        chosen_start = np.array([np.searchsorted(days, int(edge["start"].replace("-", "")))])
        gross, ref = _paths(chosen_start, aligned, index, picks, h, budget)
        cases["gap"] = _scenario(0, chosen_start, gross, ref, None, aligned, days, picks, h, budget)
    if not len(cursor):
        return {**report, "reason": "所选范围内没有逐日价格齐全、交易日历可核对的窗口。"}
    paths, base = _paths(cursor, aligned, index, picks, h, budget)
    draw = (1 + paths) / np.maximum.accumulate(1 + paths, axis=1) - 1
    minima = np.min(draw, axis=1)
    f = paths[:, -1]
    # Maximum number of disjoint return intervals (sharing the boundary close is allowed).
    separate = []
    next_start = 0
    for i, offset in enumerate(cursor):
        if offset >= next_start:
            separate.append(i)
            next_start = offset + h
    chosen = {"end": int(np.argmin(f)), "draw": int(np.argmin(minima)), "latest": len(f) - 1}
    for k, v in chosen.items():
        cases[k] = _scenario(v, cursor, paths, base, draw, aligned, days, picks, h, budget)
    report.update(
        reason="",
        distinct=len(separate),
        first=iso(days[cursor[0]]),
        last=iso(days[cursor[-1] + h]),
        summary=_summary(f),
        drawdown=_number(minima.min()),
        separate={**_summary(f[separate]), "last": iso(days[cursor[separate[-1]] + h])},
        windows=[
            [
                int(days[j]),
                int(days[j + h]),
                _number(f[i]),
                _number(base[i, -1]),
                _number(minima[i]),
                _number(f[i] * budget),
            ]
            for i, j in enumerate(cursor)
        ],
    )
    return report


def read(workspace, query, now):
    revision = workspace.revision
    m = query.get("m", "")
    s = workspace.state(m)
    if query.get("id") != str(s["id"]) or query.get("revision") != str(revision):
        raise ValueError("数据、预算或持仓已更新，请刷新三地计划。")
    if (
        query.get("h") not in ("5", "63")
        or query.get("years") not in {str(x) for x in SPANS}
        or query.get("scope") not in SCOPES
    ):
        raise ValueError("请重新选择市场、周期和范围")
    h, years, scope = int(query["h"]), int(query["years"]), query["scope"]
    prefs = workspace.prefs()
    db = workspace.db
    budget = prefs["budget"][m]
    own = holdings.evaluate(s, prefs, db.holdings(m))
    baskets = plans.allocate(s, prefs, now, inventory=own)
    picks, reason = positions(own, baskets, scope)
    result = {
        "id": s["id"],
        "revision": revision,
        "market": m,
        "h": h,
        "scope": scope,
        "years": years,
        "asOf": s["asOf"],
        "budget": budget,
        "benchmark": MARKETS[m].index_name,
        "notional": _number(sum(p["amount"] for p in picks)),
        "picks": picks,
        "reason": reason,
        "count": 0,
        "windows": [],
    }
    if reason:
        return result
    history = {}
    for p in picks:
        try:
            row = replay_archive.price_file(db, s, "live", p["symbol"])
        except (FeedError, ValueError):
            result["reason"] = p["symbol"] + " 的完整历史尚未核对，不能忽略该仓位测算。"
            return result
        p["source"] = row["source"]
        history[p["symbol"]] = row["bars"]
    benchmark = _index(db, m, int(s["asOf"].replace("-", "")))
    report = evaluate(benchmark, history, picks, budget, h, years, m)
    if workspace.revision != revision or s["id"] != db.latest(m, version_only=True):
        raise ValueError("计算时研究数据或持仓已变动，请重试。")
    return {**result, **report}
