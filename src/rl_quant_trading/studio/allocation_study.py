"""Rebalance the same five price candidates with pre-open share quantities.

This isolates the budget constraints. Fractional adjusted units, one market and
one horizon at a time. Never reads private budgets or changes a published plan.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
from pathlib import Path

import numpy as np

from . import experiments, exchange_exits, long_range as lr, plans, rank_controls, rank_timing
from .markets import HORIZONS, MARKETS, iso
from .timing import INVALID_DISTANCE, OPEN_WINDOWS, STRESS

NAMES = (
    "full",
    "portion",
    "priority",
    "equal",
    "proportional",
    "matched",
    "rotate1",
    "rotate2",
    "rotate3",
    "rotate4",
)
SLOTS = 5


def weights(h, atr, cost):
    """Signal-close information only. The normal cost sets all assumed loss limits."""
    atr = np.asarray(atr, dtype=float)
    if (
        h not in HORIZONS
        or np.shape(atr) != (SLOTS,)
        or not np.all(np.isfinite(atr))
        or np.any(atr < 0)
        or not 0 <= cost < 0.1
    ):
        raise ValueError("波幅、名额或费用不符合仓位对照要求")
    prefs = plans.defaults()
    short = prefs["shortPct"] / 100
    portion = short if h == 5 else 1 - short
    limit = prefs["maxPct"] / 100
    risk = prefs["riskPct"] / 100
    cap = prefs["riskCapPct"] / 100
    low, right = OPEN_WINDOWS[h]
    distance = np.maximum(atr, 0.003)
    ceiling = 1 + right * distance
    floor = 1 + (low - INVALID_DISTANCE[h]) * distance
    if np.any(floor <= 0):
        raise ValueError("失效线不在有效范围")
    loss = (ceiling - floor) / ceiling + cost
    individual = np.minimum(limit, risk / loss)
    remaining, allowance = portion, cap
    priority = np.zeros(SLOTS)
    for i, target in enumerate(individual):
        priority[i] = min(target, remaining, allowance / loss[i])
        remaining = max(0.0, remaining - priority[i])
        allowance = max(0.0, allowance - priority[i] * loss[i])
    proportional = individual * min(1.0, portion / individual.sum(), cap / (individual @ loss))
    equal = np.full(SLOTS, 1 / SLOTS)
    result = {
        "full": equal,
        "portion": portion * equal,
        "priority": priority,
        "equal": priority.sum() * equal,
        "proportional": proportional,
        "matched": proportional.sum() * equal,
        **{f"rotate{i}": np.roll(priority, i) for i in range(1, SLOTS)},
    }
    return ceiling, loss, result


@dataclass
class Purchase:
    symbol: int
    ratio: float
    unit: lr.Account
    path: np.ndarray


def purchases(p, bands, cols, ceilings, t, h):
    """One unit at the observed first open, scaled later by the precommitted quantity.

    The price ratio merely computes what a fixed number of shares cost. If an
    open fails the upper bound, none of that slot can fund a different stock.
    """
    if (
        len(cols) != SLOTS
        or np.any(cols < 0)
        or np.any(cols >= len(p.symbols))
        or len(np.unique(cols)) != SLOTS
    ):
        raise ValueError("五个名额必须对应五个不同的证券")
    high = p.closes[t, cols].astype(float) * ceilings
    if np.shape(high) != (SLOTS,) or not np.all(np.isfinite(high) & (high > 0)):
        raise ValueError("缺少信号日价格")
    opened = p.opens[t + 1, cols].astype(float)
    accepted = bands.entry(p, t + 1, cols) & (opened > 0) & (opened <= high)
    fills = {}
    for i in np.flatnonzero(accepted):
        unit = lr.Account(p.market.cost_bps / 10000)
        curve, _ = unit.step(p, bands, t, h, cols[i : i + 1], 1.0, picks=1)
        if unit.entered != 1:
            raise ValueError("交易限制不一致")
        fills[i] = Purchase(int(cols[i]), float(opened[i] / high[i]), unit, curve)
    return fills


def cycle(book, p, bands, t, h, allocation, fills, receipts, paid):
    """Use starting cash, never cash from an exit during this same cycle."""
    before = book.nav.copy()
    held = set(book.locked)
    target = float(allocation.sum())
    if np.shape(allocation) != (SLOTS,) or not 0 <= target <= 1 + 1e-10 or np.any(allocation < 0):
        raise ValueError("目标仓位超出本金")
    reserved = np.minimum(book.cash, np.maximum(0.0, before * target - (before - book.cash)))
    nav, _ = book.step(p, bands, t, h, None, 0.0)
    spent = np.zeros(2)
    entries = 0
    if target > 0:
        for i, fill in fills.items():
            if fill.symbol in held or allocation[i] <= 1e-14:
                continue
            cost = reserved * (allocation[i] / target) * fill.ratio
            if not np.any(cost > 0):
                continue
            # Unit paths already include entry and any sale fees in each cost arm.
            nav += (fill.path - 1) * cost[0]
            book.nav += (fill.unit.nav - 1) * cost
            book.cash += (fill.unit.cash - 1) * cost
            if fill.symbol in fill.unit.locked:
                qty, mark = fill.unit.locked[fill.symbol]
                book.locked[fill.symbol] = (qty * cost, mark)
            spent += cost
            entries += int(cost[1] > 0)
    if receipts and book.locked:
        exchange_exits.credit(book, nav, t, receipts, paid)
    if (
        not np.all(np.isfinite(nav) & (nav > 0))
        or not np.all(np.isfinite(book.nav) & (book.nav > 0))
        or np.any(book.cash < -1e-9 * before)
        or np.any(spent > reserved + before * 1e-10)
    ):
        raise ValueError("组合资金核对异常")
    book.cash = np.maximum(book.cash, 0.0)
    if abs(nav[-1] - book.nav[0]) > 1e-8 * book.nav[0]:
        raise ValueError("收盘净值与现金不符")
    return nav, float(spent[1] / before[1]), entries


def _passive(p, first, last, funds):
    start = p.index[first, 1]
    end = p.index[last, 4]
    if not np.isfinite([start, end]).all() or min(start, end) <= 0:
        raise ValueError("缺少同日指数行情")
    begin, finish = iso(p.dates[first]), iso(p.dates[last])
    fund = None
    if funds and begin in funds and finish in funds:
        x, y = funds[begin], funds[finish]
        half = (p.market.cost_bps / 10000 + STRESS) / 2
        fund = float(y[6] / (x[1] * (x[6] / x[4])) * (1 - half) / (1 + half))
    return float(end / start), fund


def phase(p, s, bands, h, start, *, receipts=None, funds=None):
    seq = range(start, len(p.dates) - h, h)
    if not seq:
        raise ValueError("没有完整周期")
    last = seq[-1] + h
    days = lr.calendar_days(p.dates[start], p.dates[last])
    index, fund = _passive(p, start + 1, last, funds)
    cost = p.market.cost_bps / 10000
    accounts = {k: lr.Account(cost) for k in NAMES}
    records = {k: np.zeros((len(seq), 4)) for k in NAMES}
    values = {k: np.empty(len(seq) * h, float) for k in NAMES}
    paid = {k: set() for k in NAMES}
    blank = np.zeros(SLOTS)
    ready = 0
    for i, t in enumerate(seq):
        if s.ready[t]:
            ready += 1
            cols = s.top["blend"][t, :SLOTS]
            ceiling, loss, targets = weights(h, s.atr["blend"][t, :SLOTS], cost)
            fills = purchases(p, bands, cols, ceiling, t, h)
        else:
            targets, loss, fills = {}, blank, {}
        for name, book in accounts.items():
            allocation = targets.get(name, blank)
            path, spent, count = cycle(
                book, p, bands, t, h, allocation, fills, receipts, paid[name]
            )
            values[name][i * h : (i + 1) * h] = path
            records[name][i] = [allocation.sum(), spent, count, allocation @ loss]
    if not ready:
        raise ValueError("没有可比较的信号")

    def change(v):
        if v is None:
            return None
        return lr.annual(v, days) if days >= 365 else float(v - 1)

    result = {
        "start": iso(p.dates[start]),
        "entry": iso(p.dates[start + 1]),
        "end": iso(p.dates[last]),
        "days": days,
        "annual": days >= 365,
        "cycles": len(seq),
        "live": ready,
        "index": change(index),
        "fund": change(fund),
        "methods": {},
    }
    for name, book in accounts.items():
        metrics = records[name]
        used = float(metrics[:, 1].mean())
        result["methods"][name] = {
            "regular": change(book.nav[0]),
            "stress": change(book.nav[1]),
            "zero": change(book.cash[1]),
            "drawdown": lr.drawdown(values[name]),
            "held": len(book.locked),
            "credits": len(paid[name]),
            "target": float(metrics[:, 0].mean()),
            "used": used,
            "entries": int(metrics[:, 2].sum()),
            "maxEstimated": float(metrics[:, 3].max()),
            "index": change(1 + used * (index - 1)),
            "fund": change(1 + used * (fund - 1)) if fund is not None else None,
        }
    return result


def replay(p, s, h, wide, *, receipts=None, funds=None, progress=None):
    if h not in HORIZONS or s.atr is None:
        raise ValueError("缺少适用的周期或历史波幅")
    result = {}
    bands = lr.TradingBands(p)
    seen = {}
    for key, cut in rank_timing.cuts(wide).items():
        valid = np.flatnonzero(s.ready & (p.dates >= cut))
        if not len(valid) or valid[0] + 2 * h > len(p.dates):
            raise ValueError("缺少足够的完整周期")
        start = int(valid[0])
        rows = result[key] = []
        for t in range(start, start + h):
            if t not in seen:
                seen[t] = phase(p, s, bands, h, t, receipts=receipts, funds=funds)
            rows.append(seen[t])
        if progress:
            progress(h, key, len(rows))
    return result


def compare(rows):
    """Count paired wins by offset, including stressed exits and terminal write-downs.

    These are overlapping histories. No significance, probability of profit
    or investment decision is inferred from the number of winning starts.
    """
    if not rows or len({r["annual"] for r in rows}) != 1:
        raise ValueError("不能混合区间收益和年化结果")
    rotation = [f"rotate{i}" for i in range(1, SLOTS)]

    def field(name, metric):
        if name == "rotated":
            return np.median([field(k, metric) for k in rotation], axis=0)
        return np.array([r["methods"][name][metric] for r in rows], dtype=float)

    worst = {k: float(np.min(field(k, "drawdown"))) for k in NAMES}
    worst["rotated"] = float(np.median([worst[k] for k in rotation]))
    result = {}
    for method, peers in (
        ("priority", ("equal", "rotated")),
        ("proportional", ("matched", "priority")),
    ):
        checks = {}
        for metric in ("stress", "zero"):
            diff = {}
            for other in (*peers, "index", "fund"):
                passive = other in ("index", "fund")
                reference = field(method, other) if passive else field(other, metric)
                margin = field(method, metric) - reference
                if not np.all(np.isfinite(margin)) and other != "fund":
                    raise ValueError("缺少有效的同日对照结果")
                margin = margin[np.isfinite(margin)]
                diff[other] = {
                    "n": int(margin.size),
                    "wins": int(np.sum(margin > 1e-12)),
                    "median": float(np.median(margin)) if margin.size else None,
                }
            checks[metric] = diff
        checks["drawdown"] = {name: worst[name] for name in (method, *peers)}
        result[method] = checks
    return result


def main():
    from .store import Store

    parser = argparse.ArgumentParser(description="复核固定五名的模拟仓位和相同预算对照")
    parser.add_argument("--market", choices=MARKETS, required=True)
    parser.add_argument("--root", type=Path, default=Path("data/studio"))
    parser.add_argument("--wide", action="store_true")
    parser.add_argument("--chart", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("请指定新的结果路径")
    p, member = rank_timing.inputs(args.root, args.market, args.wide)
    funds = rank_controls.fund_bars(p, args.chart)
    books = {"base": None}
    if not args.wide and args.market == "us":
        books["lag5"] = exchange_exits.schedule(p, member, 5, Store(args.root / "history"))[0]
    signals = experiments.current_signals(p) if args.wide else lr.forecast(p, member, print)
    data = {
        arm: {
            str(h): replay(p, s, h, args.wide, receipts=schedule, funds=funds, progress=print)
            for h, s in signals.items()
        }
        for arm, schedule in books.items()
    }
    comparisons = {
        arm: {
            h: {scope: compare(rows) for scope, rows in cuts.items()} for h, cuts in paths.items()
        }
        for arm, paths in data.items()
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf8") as handle:
        json.dump(
            {"data": data, "comparisons": comparisons},
            handle,
            ensure_ascii=False,
            allow_nan=False,
            separators=(",", ":"),
        )


if __name__ == "__main__":
    main()
