"""Replay intraday and overnight rank signals on common historical calendars.

The historical and current-pool paths use the same training boundaries as the
other standalone studies. No account data is read and no rating is published.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

from . import (
    allocation_study as sizing,
    exchange_exits,
    experiments,
    long_range as lr,
    rank_controls,
    rank_timing as rt,
    session_factors as sf,
)
from .factors import factors
from .learning import rolling_scores
from .markets import HORIZONS, MARKETS, iso
from .validation import labels, PICKS

METHODS = ("blend", *sf.DESIGNS)
PERIODS = ("gap", "session", "remaining", "holding")
ACCOUNTS = ("five", "ten", "ceiling")
CONTROLS = METHODS[:-1]


class Builder:
    """Collect the full order, validating rolling controls against original signals."""

    def __init__(self, check=None, *, price_only=False):
        self.check = check
        self.designs = ("rolling",) if price_only else sf.DESIGNS
        self.boards = {h: {name: {} for name in ("blend", *self.designs)} for h in HORIZONS}

    def record(self, name, h, t, columns, valid, scores):
        if self.check:
            self.check()
        if not np.isfinite(scores[valid]).all():
            raise ValueError("时段排序存在无效值")
        order = lr._leaders(scores, valid, len(columns))
        target = self.boards[h][name]
        for day, n, idx in zip(t, valid.sum(axis=1), order, strict=True):
            if day in target or n < lr.POOL:
                raise ValueError("时段排序日期重复或范围过小")
            target[int(day)] = columns[idx[:n]].astype(np.int32)

    def blend(self, h, t, columns, valid, scores, atr):
        self.record("blend", h, t, columns, valid, scores)

    def capture(self, p, cols, f, t, first, signals, *, wide=False):
        offset = int(t[0] - f.days[0])
        if not np.array_equal(t, f.days + offset):
            raise ValueError("训练日期偏移不一致")
        parts = sf.extra(p, f) if len(self.designs) > 1 else {}
        for h, s in signals.items():
            rows = np.flatnonzero((t >= first) & s.ready[t])
            if not len(rows):
                continue
            target, end = labels(p, f, h) if wide else lr._training_target(p, f, h)
            kw = {} if wide else {"since": 0, "anchor": -offset}
            for name in self.designs:
                trained = np.zeros(len(rows), bool)
                features = sf.extended(f, parts, name)
                rank, _ = rolling_scores(p, features, target, end, h, rows, trained=trained, **kw)
                del features
                if not trained.all():
                    raise ValueError("可比较的训练日不完整")
                self.record(name, h, t[rows], cols, f.valid[rows], rank)

    def finish(self, p, signals):
        for h, by_method in self.boards.items():
            s = signals[h]
            valid = set(np.flatnonzero(s.ready))
            if not valid or any(b.keys() != valid for b in by_method.values()):
                raise ValueError("信号日不同")
            for t in valid:
                cols = by_method["blend"][t]
                reference = np.sort(cols)
                if (
                    s.count[t] != len(cols)
                    or np.any(cols < 0)
                    or np.any(cols >= len(p.symbols))
                    or np.any(np.diff(reference) <= 0)
                ):
                    raise ValueError("合格范围有缺失或重复")
                for name, b in by_method.items():
                    if name != "blend" and not np.array_equal(reference, np.sort(b[t])):
                        raise ValueError("时段对照使用了不同候选范围")
                    if name in ("blend", "rolling") and not np.array_equal(
                        b[t][:PICKS], s.top[name][t]
                    ):
                        raise ValueError("没有复现原始排序")
        return self.boards


def collect(p, membership=None, *, progress=None, check=None, price_only=False):
    b = Builder(check, price_only=price_only)
    if membership is None:
        f = factors(p)
        signals = {}
        for h in HORIZONS:
            if check:
                check()
            signals[h] = experiments._current_signals(p, f, h, observe_scores=b.blend)
        b.capture(p, np.arange(len(p.symbols)), f, f.days, 0, signals, wide=True)
    else:
        signals = lr.forecast(p, membership, progress, observer=b, observe_scores=b.blend)
    return b.finish(p, signals)


def decompose(p, h, t, cols):
    """One shared observation mask makes the two log holding legs additive."""
    if h not in HORIZONS or t < 0 or t + h >= len(p.dates):
        raise ValueError("时段检验需要完整周期")
    prior, opened, first, last = (
        v.astype(float)
        for v in (
            p.closes[t, cols],
            p.opens[t + 1, cols],
            p.closes[t + 1, cols],
            p.closes[t + h, cols],
        )
    )
    lo = p.lows[t + 1, cols]
    hi = p.highs[t + 1, cols]
    ok = (lo <= first) & (lo <= opened) & (hi >= first) & (hi >= opened)
    for val in (
        prior,
        opened,
        first,
        last,
        lo,
        hi,
        p.volume[t, cols],
        p.volume[t + 1, cols],
        p.volume[t + h, cols],
    ):
        ok &= np.isfinite(val) & (val > 0)
    changes = np.full((len(PERIODS), len(cols)), np.nan)
    for j, (a, b) in enumerate(((prior, opened), (opened, first), (first, last), (opened, last))):
        changes[j, ok] = np.log(b[ok] / a[ok])
    return changes


def measurement(p, h, boards, *, check=None):
    """Axes are signal date, method, period, then IC and log decile spread."""
    result = np.full((len(p.dates), len(METHODS), len(PERIODS), 2), np.nan)
    coverage = np.zeros((len(p.dates), 2), np.int32)
    positions = np.empty(len(p.symbols), np.int32)
    for count, (day, ref) in enumerate(boards["blend"].items()):
        if check and count % 50 == 0:
            check()
        moves = decompose(p, h, day, ref)
        coverage[day] = len(ref), np.isfinite(moves[0]).sum()
        positions[ref] = np.arange(len(ref))
        for i, name in enumerate(METHODS):
            order = positions[boards[name][day]]
            for j, leg in enumerate(moves):
                _, _, _, ic, spread = rt.measure(order, leg[order])
                result[day, i, j] = (ic, spread)
    if not np.allclose(
        result[:, :, 3, 1], result[:, :, 1, 1] + result[:, :, 2, 1], equal_nan=True, atol=1e-12
    ):
        raise ValueError("时段归因与整段差异不一致")
    return result, coverage


def summary(x, h):
    y = x[np.isfinite(x)]
    return {"n": len(y), "mean": float(y.mean()) if len(y) else None, "interval": rt.interval(x, h)}


def segment(result, coverage, h, first):
    days = np.flatnonzero(coverage[:, 0])
    if not len(days) or first > days[-1]:
        raise ValueError("没有完整的时段检验信号")
    scope = slice(first, days[-1] + 1)
    block = result[scope]
    eligible, seen = coverage[scope].sum(axis=0)
    out = {
        "eligible": int(eligible),
        "seen": int(seen),
        "sessions": int(np.sum(coverage[scope, 0] > 0)),
        "methods": {},
    }
    for i, name in enumerate(METHODS):
        stats = out["methods"][name] = {}
        for j, leg in enumerate(PERIODS):
            row = stats[leg] = {}
            for k, field in enumerate(("ic", "spread")):
                v = block[:, i, j, k]
                row[field] = summary(v, h)
                if name == "split":
                    for a, c in enumerate(CONTROLS):
                        row[field + "Vs" + c.capitalize()] = summary(v - block[:, a, j, k], h)
    return out


def opening_limits(p, h, boards):
    """Same 14-day adjusted true range as the original price model."""
    from .factors import rolling, shift

    previous = shift(p.closes, 1)
    daily = (np.maximum(p.highs, previous) - np.minimum(p.lows, previous)) / previous
    atr = rolling(daily, 14, minimum=12)
    cost = p.market.cost_bps / 10000
    return {
        method: {t: sizing.weights(h, atr[t, cols[:5]], cost)[0] for t, cols in board.items()}
        for method, board in boards.items()
    }


def path(p, h, bands, days, board, rule, ceiling, receipts, *, check=None):
    """Use only the target names, never purchase replacements after the open."""
    if rule not in ACCOUNTS:
        raise ValueError("无效组合口径")
    cost = p.market.cost_bps / 10000
    book = lr.Account(cost)
    curve = np.empty(len(days) * h)
    paid = set()
    entries = 0
    cap = np.full(5, 0.2)
    n = PICKS if rule == "ten" else 5
    for i, t in enumerate(days):
        if check and i % 50 == 0:
            check()
        cols = board[t][:n] if t in board else None
        if rule == "ceiling" and cols is not None:
            fills = sizing.purchases(p, bands, cols, ceiling[t], t, h)
            nav, _, new = sizing.cycle(book, p, bands, t, h, cap, fills, receipts, paid)
            entries += new
        else:
            nav, _ = book.step(p, bands, t, h, cols, 1.0, picks=n)
            if receipts and book.locked:
                exchange_exits.credit(book, nav, t, receipts, paid)
        curve[i * h : (i + 1) * h] = nav
    return (
        book.nav[0],
        book.nav[1],
        book.cash[1],
        lr.drawdown(curve),
        len(book.locked),
        entries + book.entered,
        len(paid),
    )


def phase(p, h, boards, limits, bands, start, funds, receipts, *, check=None):
    days = range(start, len(p.dates) - h, h)
    if not days:
        raise ValueError("无完整周期")
    first = days[0] + 1
    last = days[-1] + h
    length = lr.calendar_days(p.dates[start], p.dates[last])

    def ret(x):
        if x is None:
            return None
        return lr.annual(x, length) if length >= 365 else float(x - 1)

    index, fund = sizing._passive(p, first, last, funds)
    row = {
        "start": iso(p.dates[start]),
        "entry": iso(p.dates[first]),
        "end": iso(p.dates[last]),
        "days": length,
        "annual": length >= 365,
        "cycles": len(days),
        "signals": sum(t in boards["blend"] for t in days),
        "index": ret(index),
        "fund": ret(fund),
        "arms": {},
    }
    for key, events in receipts.items():
        for rule in ACCOUNTS:
            arm = row["arms"].setdefault(key, {})[rule] = {}
            for name, board in boards.items():
                raw = path(p, h, bands, days, board, rule, limits[name], events, check=check)
                arm[name] = [ret(v) for v in raw[:3]] + list(raw[3:])
    return row


def run(
    p,
    boards,
    wide,
    *,
    funds=None,
    receipts=None,
    observe=None,
    progress=None,
    check=None,
    step=None,
):
    trials = {}
    for h, methods in boards.items():
        if step:
            step(h, None, 0)
        by_date, coverage = measurement(p, h, methods, check=check)
        if observe:
            observe(h, by_date, coverage)
        limits = opening_limits(p, h, methods)
        bands = lr.TradingBands(p)
        saved = {}
        out = trials[str(h)] = {}
        for key, cut in rt.cuts(wide).items():
            eligible = np.flatnonzero((p.dates >= cut) & (coverage[:, 0] > 0))
            if not len(eligible) or eligible[0] + 2 * h > len(p.dates):
                raise ValueError("可比较的完整起点不足")
            first = int(eligible[0])
            size = segment(by_date, coverage, h, first)
            rows = []
            for t in range(first, first + h):
                if step:
                    step(h, key, t - first)
                if t not in saved:
                    saved[t] = phase(
                        p,
                        h,
                        methods,
                        limits,
                        bands,
                        t,
                        funds,
                        receipts or {"base": None},
                        check=check,
                    )
                rows.append(saved[t])
            out[key] = {"pool": size, "offsets": rows}
            if progress:
                progress(h, key, len(rows))
    return {
        "market": p.market.code,
        "wide": wide,
        "through": iso(p.dates[-1]),
        "columns": list(rank_controls.STATISTICS),
        "windows": trials,
    }


def main():
    from .store import Store

    parser = argparse.ArgumentParser(description="本地检验隔夜和日内变动对排名的作用")
    parser.add_argument("--market", choices=MARKETS, required=True)
    parser.add_argument("--root", type=Path, default=Path("data/studio"))
    parser.add_argument("--wide", action="store_true")
    parser.add_argument("--chart", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("请指定新的结果文件")
    p, member = rt.inputs(args.root, args.market, args.wide)
    funds = rank_controls.fund_bars(p, args.chart)
    books = {"base": None}
    if args.market == "us" and not args.wide:
        books["lag5"] = exchange_exits.schedule(p, member, 5, Store(args.root / "history"))[0]
    ranks = collect(p, member, progress=print)
    result = run(p, ranks, args.wide, funds=funds, receipts=books, progress=print)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf8") as stream:
        json.dump(result, stream, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


if __name__ == "__main__":
    main()
