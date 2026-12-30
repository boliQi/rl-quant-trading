"""Offline timing comparison. Split initial cash, never rebalance across accounts."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

from . import exchange_exits, long_range as lr, rank_timing
from .markets import HORIZONS, MARKETS, iso
from .store import Store

METRICS = ("terminal", "annual", "drawdown", "tail", "cash")
COSTS = ("net", "stress")


def schedules(h):
    """Rows are preassigned calendars. A repeated rotation is not another observation."""
    if type(h) is not int or h not in HORIZONS:
        raise ValueError("仅支持 5 或 63 个交易日")
    phases = np.arange(h)[:, None]
    n = 2 if h == 5 else 3
    steps = np.arange(n)
    return {
        "single": phases,
        "adjacent": np.sort((phases + steps) % h, axis=1),
        "spaced": np.sort((phases + steps * (h // n)) % h, axis=1),
        "all": phases.T,
    }


def _advance(books, paid, p, bands, t, span, picks, receipts):
    paths = []
    for book, credited in zip(books, paid, strict=True):
        nav, _ = book.step(p, bands, t, span, picks, 1.0, picks=5)
        if receipts and book.locked:
            exchange_exits.credit(book, nav, t, receipts, credited)
        paths.append(nav)
    # The first book also tracks the stressed value at every cycle boundary.
    low, high = books
    if (
        low.locked.keys() != high.locked.keys()
        or low.entered != high.entered
        or paid[0] != paid[1]
        or not np.isclose(low.nav[1], high.nav[0], rtol=1e-9, atol=1e-11)
        or not np.isclose(low.cash[1], high.cash[0], rtol=1e-9, atol=1e-11)
    ):
        raise ValueError("费用对照的交易或结算不一致")
    return paths


def _account(p, h, first, start, ranks, bands, receipts):
    cost = p.market.cost_bps / 10000
    books = lr.Account(cost), lr.Account(cost + lr.STRESS)
    paid = set(), set()
    path = np.ones((2, len(p.dates) - first))
    days = range(start, len(p.dates) - h, h)
    book = books[0]
    for t in days:
        picks = None
        if t in ranks:
            picks = np.asarray(ranks[t][:5])
            if (
                picks.shape != (5,)
                or picks.dtype.kind not in "iu"
                or len(set(picks)) != 5
                or (picks < 0).any()
                or (picks >= p.opens.shape[1]).any()
            ):
                raise ValueError("前五名必须是五个不同的有效证券列")
        i = t - first + 1
        path[:, i : i + h] = _advance(books, paid, p, bands, t, h, picks, receipts)
    end = days[-1] + h
    length = lr.calendar_days(p.dates[start], p.dates[end])

    def rate(x):
        return lr.annual(x, length) if length >= 365 else float(x - 1)

    # Keep the old, unpadded endpoint for a direct reconciliation with session_trial.
    original = {
        "start": iso(p.dates[start]),
        "entry": iso(p.dates[start + 1]),
        "end": iso(p.dates[end]),
        "days": length,
        "annual": length >= 365,
        "cycles": len(days),
        "signals": sum(t in ranks for t in days),
        "values": [
            rate(book.nav[0]),
            rate(book.nav[1]),
            rate(book.cash[1]),
            lr.drawdown(path[0, start - first + 1 : end - first + 1]),
            len(book.locked),
            book.entered,
            len(paid[0]),
        ],
    }
    # Never buy a new position that cannot mature in this sample. Delayed sales
    # and verified cash receipts may still occur before the common end date.
    left = len(p.dates) - end - 1
    if left:
        path[:, -left:] = _advance(books, paid, p, bands, end, left, None, receipts)
    return path, np.array([b.cash[0] for b in books]), original


def _measure(curves, days, cash):
    ratios = curves / curves[:, :1]
    if not np.isfinite(ratios).all() or not (ratios > 0).all():
        raise ValueError("分批净值缺少正值")
    changes = ratios[:, 1:] / ratios[:, :-1] - 1
    count = (changes.shape[1] + 19) // 20
    dd = (ratios / np.maximum.accumulate(ratios, axis=1) - 1).min(axis=1)
    tail = np.sort(changes, axis=1)[:, :count].mean(axis=1)
    terminal = ratios[:, -1]
    annual = terminal ** (365.2425 / days) - 1 if days >= 365 else [None] * len(dd)
    liquid = cash / curves[:, 0] if cash is not None else [None] * len(dd)
    return [
        dict(zip(METRICS, row, strict=True))
        for row in zip(terminal, annual, dd, tail, liquid, strict=True)
    ]


def summary(values):
    result = {}
    for key in METRICS:
        data = [v[key] for v in values]
        if any(x is None for x in data):
            continue
        a, b, c = np.percentile(data, [10, 50, 90])
        result[key] = dict(low=a, median=b, high=c, width=c - a)
    return result


def _beats(x, y):
    if "annual" not in x or "annual" not in y:
        return None
    return bool(
        x["annual"]["median"] >= y["annual"]["median"] - 1e-12
        and x["annual"]["width"] < y["annual"]["width"] - 1e-12
        and all(x[k]["median"] > y[k]["median"] + 1e-12 for k in ("drawdown", "tail"))
    )


def compare(dates, paths, cash, groups):
    """Include the waiting period, then check the common interior separately."""
    h = len(paths)
    if paths.shape != (h, 2, len(dates)) or len(dates) <= 2 * h or cash.shape != (h, 2):
        raise ValueError("共同区间不足或净值维度不一致")
    if (np.diff(dates.astype(np.int64)) <= 0).any() or not np.all(paths[:, :, 0] == 1):
        raise ValueError("日期或起始资金错误")
    if not np.isfinite(cash).all() or (cash < 0).any() or (cash > paths[:, :, -1] + 1e-10).any():
        raise ValueError("期末现金超出净值")
    n = len(dates)
    output = {}
    for key, lo, end in [("whole", 0, n), ("middle", h - 1, n - h + 1)]:
        length = lr.calendar_days(dates[lo], dates[end - 1])
        result = output[key] = {
            "start": iso(dates[lo]),
            "end": iso(dates[end - 1]),
            "days": length,
            "sessions": end - lo - 1,
            "arms": {},
        }
        for name, ids in groups.items():
            # Scale each account once. Rebase the combined value only after slicing.
            pooled = paths[ids].mean(axis=1)[:, :, lo:end]
            if not np.allclose(
                pooled.mean(axis=0), paths[:, :, lo:end].mean(axis=0), rtol=1e-11, atol=1e-12
            ):
                raise ValueError("合并前后全体平均净值不相等")
            final = cash[ids].mean(axis=1) if key == "whole" else None
            arm = result["arms"][name] = {}
            for j, cost in enumerate(COSTS):
                values = _measure(pooled[:, j], length, final[:, j] if final is not None else None)
                arm[cost] = {"rows": values, "summary": summary(values)}
        arms = result["arms"]
        result["checks"] = {
            a: _beats(arms["spaced"]["stress"]["summary"], arms[a]["stress"]["summary"])
            for a in ("single", "adjacent")
        }
    return output


def _same_start(p, h, first, ranks, bands, receipts, curves, terminal):
    """Pair the dates of the first trade. No part of the budget gets an earlier start."""
    dates = p.dates[first:]
    if len(dates) < 3 * h:
        return {"reason": "short", "passed": None}
    n = 2 if h == 5 else 3
    offsets = {
        "single": [0],
        "adjacent": list(range(n)),
        "spaced": [j * (h // n) for j in range(n)],
    }
    # Starts in the second round must start with cash, never with accrued profits
    # or unliquidated positions from an earlier, hypothetical holding period.
    paths = list(curves[:, 1])
    funds = list(terminal[:, 1])
    for j in range(h, h + offsets["spaced"][-1]):
        history, free, _ = _account(p, h, first, first + j, ranks, bands, receipts)
        paths.append(history[1])
        funds.append(free[1])
    output = {"offsets": offsets}
    tests = []
    for window, trim in [("whole", 0), ("middle", h - 1)]:
        end = len(dates) - trim
        starts = []
        rows = {key: [] for key in offsets}
        for j in range(h):
            begin = j + trim
            length = lr.calendar_days(dates[begin], dates[end - 1])
            starts.append(
                {
                    "entry": iso(dates[j + 1]),
                    "start": iso(dates[begin]),
                    "days": length,
                    "scheduled": {
                        k: [iso(dates[j + shift + 1]) for shift in shifts]
                        for k, shifts in offsets.items()
                    },
                }
            )
            for key, steps in offsets.items():
                ids = [j + shift for shift in steps]
                values = np.mean([paths[i][begin:end] for i in ids], axis=0, keepdims=True)
                cash = None if trim else np.array([np.mean([funds[i] for i in ids])])
                rows[key].append(_measure(values, length, cash)[0])
        stats = {k: summary(v) for k, v in rows.items()}
        checks = {k: _beats(stats["spaced"], stats[k]) for k in ("single", "adjacent")}
        tests.extend(checks.values())
        output[window] = {
            "end": iso(dates[end - 1]),
            "starts": starts,
            "stress": rows,
            "summary": stats,
            "checks": checks,
        }
    output["passed"] = None if None in tests else all(tests)
    return output


def study(p, h, ranks, wide, *, receipts=None, observe=None, progress=None, same_start=False):
    groups = schedules(h)
    bands = lr.TradingBands(p)
    collection = {}
    seen = {}
    for name, cut in rank_timing.cuts(wide).items():
        first = min((t for t in ranks if p.dates[t] >= cut and t + h < len(p.dates)), default=None)
        if first is None or first + 2 * h >= len(p.dates):
            raise ValueError("缺少足够的完整起点")
        if first in seen:
            collection[name] = {"sameAs": seen[first]}
            continue
        seen[first] = name
        if progress:
            progress(p.market.code, h, name)
        paths, cash, records = zip(
            *(_account(p, h, first, t, ranks, bands, receipts) for t in range(first, first + h)),
            strict=True,
        )
        curves, terminal = np.stack(paths), np.stack(cash)
        dates = p.dates[first:]
        segments = compare(dates, curves, terminal, groups)
        checks = [v for s in segments.values() for v in s["checks"].values()]
        collection[name] = {
            "offsets": list(records),
            **segments,
            "passed": None if None in checks else all(checks),
        }
        if same_start:
            collection[name]["sameStart"] = _same_start(
                p, h, first, ranks, bands, receipts, curves, terminal
            )
        if observe:
            observe(name, dates, curves, terminal)
    return {
        "schedules": {key: ids.tolist() for key, ids in groups.items()},
        "windows": collection,
    }


def main():
    cli = argparse.ArgumentParser(description="保持原量价前五，比较分批与一次投入")
    cli.add_argument("--root", type=Path, default=Path("data/studio"))
    cli.add_argument("--market", choices=MARKETS, required=True)
    cli.add_argument("--wide", action="store_true", help="按当前股票池回看")
    cli.add_argument("--settlements", action="store_true", help="美股历史并购到账额外对照")
    cli.add_argument("--output", type=Path, required=True)
    cli.add_argument(
        "--same-start", action="store_true", help="额外检验首笔同一天投入，后续只向后排"
    )
    args = cli.parse_args()
    if args.output.exists():
        cli.error("请提供新的结果文件名")
    if args.settlements and (args.market != "us" or args.wide):
        cli.error("并购结算只用于美股历史成分")
    p, member = rank_timing.inputs(args.root, args.market, args.wide)
    _, orders = rank_timing.capture(p, member)
    ledgers = {"base": None}
    if args.settlements:
        ledgers["lag5"] = exchange_exits.schedule(p, member, 5, Store(args.root / "history"))[0]
    result = {
        "market": args.market,
        "wide": args.wide,
        "through": iso(p.dates[-1]),
        "costBps": p.market.cost_bps,
        "extraBps": round(lr.STRESS * 10000),
        "ledgers": {
            key: {
                str(h): study(
                    p,
                    h,
                    orders[h],
                    args.wide,
                    receipts=receipts,
                    progress=print,
                    same_start=args.same_start,
                )
                for h in HORIZONS
            }
            for key, receipts in ledgers.items()
        },
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf8") as handle:
        json.dump(result, handle, ensure_ascii=False, allow_nan=False)


if __name__ == "__main__":
    main()
