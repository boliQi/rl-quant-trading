"""Compare the same frozen ranks with different first possible purchases.

Accounts start with cash, have their own untradeable holdings and share only
the dated input arrays. Never substitute a later signal for a missed order.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from statistics import median

import numpy as np

from .experiments import REFERENCE, SCOPES
from .long_range import Account, TradingBands, annual, calendar_days, drawdown
from .markets import MARKETS, iso
from .timing import OPEN_WINDOWS, STRESS, in_opening_window

TIMING = ("direct", "window", "ceiling", "later", "confirm")
RANKS = ("leader", "direct", "second", "third", "fourth")
SHIFTS = ("shift1", "shift2", "shift3", "shift4")
ARMS = tuple(dict.fromkeys(TIMING + RANKS + SHIFTS))
DELAYED = ("later", "confirm", *SHIFTS)


def orders(p, signal, t, h):
    """Return frozen nominations, without seeing the second open, subsequent marks or sales."""
    if not signal.ready[t]:
        return {arm: None for arm in ARMS}
    top = signal.top[REFERENCE][t]
    reserve = signal.reserve[t]
    if (
        len(top) != 10
        or len(reserve) != 10
        or np.any(top < 0)
        or np.any(reserve < 0)
        or len(np.unique(np.r_[top, reserve])) != 20
    ):
        raise ValueError("量价融合前二十名不完整或重复")
    chosen = top[:5]
    price = p.closes[t, chosen]
    atr = signal.atr[REFERENCE][t, :5].astype(float)
    if (
        not np.isfinite(atr).all()
        or not np.all(atr >= 0)
        or not np.all(np.isfinite(price) & (price > 0))
    ):
        raise ValueError("观察区间缺少有效历史价格")
    at_open = p.opens[t + 1, chosen].astype(float) / price - 1
    at_close = p.closes[t + 1, chosen].astype(float) / price - 1
    ceiling = OPEN_WINDOWS[h][1] * np.maximum(atr, 0.003)
    closing = in_opening_window(at_close, atr, h)
    return {
        "direct": chosen,
        "window": chosen[in_opening_window(at_open, atr, h)],
        "ceiling": chosen[np.isfinite(at_open) & (at_open <= ceiling)],
        "later": chosen,
        "confirm": chosen[closing],
        **{k: chosen[np.roll(closing, d)] for d, k in enumerate(SHIFTS, 1)},
        "leader": top[:1],
        "second": top[5:],
        "third": reserve[:5],
        "fourth": reserve[5:],
    }


def phase(p, signal, bands, h, start, *, check=None):
    signals = range(start, len(p.dates) - h, h)
    if not signals:
        raise ValueError("持有期不足")
    end = signals[-1] + h
    days = calendar_days(p.dates[start], p.dates[end])
    first = p.index[start + 1, 1]
    if not np.isfinite(first) or first <= 0:
        raise ValueError("缺少可核对的指数开盘")
    values = {name: np.empty(len(signals) * h, float) for name in ARMS}
    books = {name: Account(p.market.cost_bps / 10000) for name in ARMS}
    for i, t in enumerate(signals):
        if check and i % 50 == 0:
            check()
        candidates = orders(p, signal, t, h)
        for name, book in books.items():
            where = values[name][i * h : (i + 1) * h]
            delay = int(name in DELAYED)
            if delay:
                # Existing locked positions can still be sold on the first day.
                # Reserving cash must not discard those sales or use day two's data.
                cash, _ = book.step(p, bands, t, 1, None, 0.0, picks=5)
                where[0] = cash[0]
            path, _ = book.step(
                p,
                bands,
                t + delay,
                h - delay,
                candidates[name],
                1.0,
                picks=1 if name == "leader" else 5,
            )
            where[delay:] = path

    eligible = int(np.sum(signal.ready[list(signals)]))
    results = {}
    for name, book in books.items():
        offered = eligible * (1 if name == "leader" else 5)
        results[name] = {
            "annual": annual(book.nav[0], days),
            "stress": annual(book.nav[1], days),
            "hard": annual(book.cash[1], days),
            "drawdown": drawdown(values[name]),
            "net": float(book.nav[0] - 1),
            "stressedNet": float(book.nav[1] - 1),
            "hardNet": float(book.cash[1] - 1),
            "entered": book.entered,
            "offered": offered,
            "locked": len(book.locked),
        }
    index = p.index[end, 4] / first
    return {
        "start": iso(p.dates[start]),
        "entry": iso(p.dates[start + 1]),
        "late": iso(p.dates[start + 2]),
        "end": iso(p.dates[end]),
        "days": days,
        "cycles": len(signals),
        "eligible": eligible,
        "hold": annual(index, days),
        "holdNet": float(index - 1),
        "arms": results,
    }


def compare(p, signals, scope, progress=None, *, check=None):
    bands = TradingBands(p)
    result = {}
    for h, s in signals.items():
        if progress:
            progress(scope, h)
        first = np.flatnonzero(s.ready & (p.dates >= SCOPES[scope]))
        if not len(first) or first[0] + 2 * h > len(p.dates):
            raise ValueError("没有足够的完整持有期")
        if s.reserve is None or s.atr is None or REFERENCE not in s.atr:
            raise ValueError("需要重新生成完整量价排名和观察区间")
        result[str(h)] = [phase(p, s, bands, h, int(first[0]) + i, check=check) for i in range(h)]
    return result


def summarize(rows):
    """All offsets must have at least one year to switch the whole table to annual rates."""
    annualized = all(row["days"] >= 365 for row in rows)
    a, s, z, b = (
        ("annual", "stress", "hard", "hold")
        if annualized
        else ("net", "stressedNet", "hardNet", "holdNet")
    )
    arms = {}
    for name in ARMS:
        data = [r["arms"][name] for r in rows]
        edge = [r["arms"][name][s] - r["arms"]["direct"][s] for r in rows]
        entries = sum(x["entered"] for x in data)
        offered = sum(x["offered"] for x in data)
        arms[name] = {
            "regular": median(x[a] for x in data),
            "stress": median(x[s] for x in data),
            "hard": median(x[z] for x in data),
            "worst": min(x["drawdown"] for x in data),
            "count": entries,
            "offered": offered,
            "fill": entries / offered if offered else None,
            "locked": max(x["locked"] for x in data),
            "edge": median(edge),
            "better": sum(int(v > 0) for v in edge),
            "beats": sum(int(r["arms"][name][s] > r[b]) for r in rows),
        }
    change = [r["arms"]["confirm"][s] - r["arms"]["later"][s] for r in rows]
    matched = [r["arms"]["confirm"][s] - median(r["arms"][k][s] for k in SHIFTS) for r in rows]
    return {
        "annualized": annualized,
        "start": rows[0]["start"],
        "end": max(r["end"] for r in rows),
        "hold": median(r[b] for r in rows),
        "n": len(rows),
        "cycles": min(r["eligible"] for r in rows),
        "arms": arms,
        "confirmation": median(change),
        "confirmWins": sum(int(v > 0) for v in change),
        "matched": median(matched),
        "matchedWins": sum(int(v > 0) for v in matched),
        "ordered": sum(
            int(
                all(
                    r["arms"][j][s] > r["arms"][k][s]
                    for j, k in (("direct", "second"), ("second", "third"), ("third", "fourth"))
                )
            )
            for r in rows
        ),
    }


def main():
    from .experiments import current_panel, current_signals
    from .history_sources import read_inputs
    from .long_range import forecast
    from .store import Store

    parser = argparse.ArgumentParser(description="比较原开盘、价格上限、延后一天与量价排名区间")
    parser.add_argument("--market", choices=MARKETS, required=True)
    parser.add_argument("--root", type=Path, default=Path("data/studio"))
    parser.add_argument("--wide", action="store_true")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    db = Store(args.root)
    if args.wide:
        state = db.latest(args.market)
        if not state or state["coverage"].get("provisional"):
            raise ValueError("请先核对收盘数据")
        p = current_panel(db, state)
        signals = current_signals(p)
        scopes = ("wide",)
    else:
        mode = "usplus" if args.market == "us" else "members"
        p, mask, _, _ = read_inputs(db, Store(db.root / "history"), args.market, mode)
        signals = forecast(p, mask, print, alternatives=True)
        scopes = ("full", "recent")
    data = {
        "market": args.market,
        "asOf": iso(p.dates[-1]),
        "cost": p.market.cost_bps,
        "extra": round(STRESS * 10000),
        "scopes": {k: compare(p, signals, k, print) for k in scopes},
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False), encoding="utf8")


if __name__ == "__main__":
    main()
