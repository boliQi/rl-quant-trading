"""Replay fixed candidate slots, exit restrictions, costs, and unfilled quantities."""

from __future__ import annotations

from collections import Counter

import numpy as np

from . import allocation_study as ledger, long_range as lr, rank_timing, plans
from .markets import HORIZONS, iso
from .basket_risk import (
    METHODS,
    SCALES,
    SLOTS,
    LOOKBACK,
    MIN_PAIRS,
    MIN_DOWN,
    FLOOR,
    LIMIT,
    basket,
)

GROUPS = tuple((scale, key) for scale in SCALES for key in METHODS)


def daily(nav):
    """Include the first day's move from cash in both the tail and drawdown."""
    values = np.asarray(nav, dtype=float)
    if values.ndim != 1 or not len(values) or not (np.isfinite(values) & (values > 0)).all():
        raise ValueError("净值序列无效")
    changes = values / np.r_[1.0, values[:-1]] - 1
    count = (len(changes) + 19) // 20
    return {
        "tail": float(np.partition(changes, count - 1)[:count].mean()),
        "drawdown": lr.drawdown(values),
        "worst": float(changes.min()),
        "dailyRisk": float(np.sqrt(np.mean(np.minimum(changes, 0) ** 2))),
    }


def phase(p, s, bands, h, start, *, receipts=None, funds=None, cache=None, check=None):
    seq = range(start, len(p.dates) - h, h)
    if not seq:
        raise ValueError("没有完整周期")
    last = seq[-1] + h
    days = lr.calendar_days(p.dates[start], p.dates[last])
    index, fund = ledger._passive(p, start + 1, last, funds)
    cost = p.market.cost_bps / 10000
    books = {k: lr.Account(cost) for k in GROUPS}
    records = {k: np.zeros((len(seq), 4)) for k in GROUPS}
    paths = {k: np.empty(len(seq) * h, float) for k in GROUPS}
    paid = {k: set() for k in GROUPS}
    skipped = {k: np.zeros(3, dtype=np.int64) for k in GROUPS}
    risk_limit = plans.defaults()["riskCapPct"] / 100
    quiet = np.zeros(SLOTS)
    reasons = Counter()
    n_pairs = 0
    for i, t in enumerate(seq):
        if check and i % 32 == 0:
            check()
        if s.ready[t]:
            cols = s.top["blend"][t, :SLOTS]
            item = cache.get(t) if cache is not None else None
            if item is None:
                atr = s.atr["blend"][t, :SLOTS]
                item = basket(p, t, cols, h, atr)
                if cache is not None:
                    cache[t] = item
            ceiling, loss, targets, info = item
            reasons[info.get("reason", "enabled")] += 1
            n_pairs += info["pairs"]
            fills = ledger.purchases(p, bands, cols, ceiling, t, h)
        else:
            targets, loss, fills = {}, quiet, {}
        for k, book in books.items():
            scale, method = k
            allocation = targets[scale][method] if targets else quiet
            # Shares eligible under the price rule are common to all methods.
            # Locked positions can exhaust a subsequent period's target amount.
            available = len(fills)
            repeated = (
                sum(fill.symbol in book.locked for fill in fills.values()) if book.locked else 0
            )
            viable = available - repeated
            if viable:
                investable = (
                    book.nav[1] * float(allocation.sum()) - (book.nav[1] - book.cash[1])
                ) > 0 and book.cash[1] > 0
                limited = 0 if investable else viable
            else:
                limited = 0
            path, spent, count = ledger.cycle(
                book, p, bands, t, h, allocation, fills, receipts, paid[k]
            )
            if count + repeated + limited != available:
                raise ValueError("可买、滞留和额度受限名额不一致")
            skipped[k][0] += available
            skipped[k][1] += repeated
            skipped[k][2] += limited
            paths[k][i * h : (i + 1) * h] = path
            records[k][i] = [allocation.sum(), spent, count, allocation @ loss]
    ready = sum(reasons.values())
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
        "observations": n_pairs / ready,
        "use": {k: reasons[k] for k in ("enabled", "coverage", "declines", "flat")},
        "index": change(index),
        "fund": change(fund),
        "scales": {k: {} for k in SCALES},
    }
    for k, book in books.items():
        scale, method = k
        metrics = records[k]
        used = float(metrics[:, 1].mean())
        if not np.allclose(metrics[:, 0], records[scale, "equal"][:, 0], atol=1e-12, rtol=0):
            raise ValueError("相同交易的总额度不一致")
        if scale == "common" and metrics[:, 3].max() > risk_limit + 1e-9:
            raise ValueError("估计损失上限不一致")
        result["scales"][scale][method] = {
            "regular": change(book.nav[0]),
            "stress": change(book.nav[1]),
            "zero": change(book.cash[1]),
            **daily(paths[k]),
            "held": len(book.locked),
            "credits": len(paid[k]),
            "target": float(metrics[:, 0].mean()),
            "used": used,
            "entries": int(metrics[:, 2].sum()),
            "maxEstimated": float(metrics[:, 3].max()),
            "opportunities": int(skipped[k][0]),
            "repeated": int(skipped[k][1]),
            "limited": int(skipped[k][2]),
            "index": change(1 + used * (index - 1)),
            "fund": change(1 + used * (fund - 1)) if fund is not None else None,
        }
    return result


def replay(p, s, h, wide, *, receipts=None, funds=None, progress=None, check=None):
    if h not in HORIZONS or s.atr is None:
        raise ValueError("缺少可用的持有期或历史波幅")
    result, seen, cache = {}, {}, {}
    bands = lr.TradingBands(p)
    for key, cut in rank_timing.cuts(wide).items():
        valid = np.flatnonzero(s.ready & (p.dates >= cut))
        if not len(valid) or valid[0] + 2 * h > len(p.dates):
            raise ValueError("缺少足够的完整周期")
        start = int(valid[0])
        rows = result[key] = []
        for t in range(start, start + h):
            if progress:
                progress(h, key, t - start)
            if t not in seen:
                seen[t] = phase(
                    p, s, bands, h, t, receipts=receipts, funds=funds, cache=cache, check=check
                )
            rows.append(seen[t])
    return result


def evaluate(p, member, *, funds=None, receipts=None, progress=None, check=None):
    """Use original blend signals and compare every offset at the same total budget."""
    from .external_trial import _identity

    wide = member is None
    if check:
        check()
    signals = (
        ledger.experiments.current_signals(p)
        if wide
        else lr.forecast(p, member, progress or (lambda *_: None))
    )

    def step(h, key, offset):
        if progress and not offset:
            progress(f"{h} 日 · {key}")

    data = {}
    for arm, schedule in (receipts or {"base": None}).items():
        if progress:
            progress(f"结算 · {arm}")
        data[arm] = {
            str(h): replay(
                p, s, h, wide, receipts=schedule, funds=funds, progress=step, check=check
            )
            for h, s in signals.items()
        }

    return {
        "market": p.market.code,
        "schema": 1,
        "wide": wide,
        "through": iso(p.dates[-1]),
        "configuration": {
            "slots": SLOTS,
            "lookback": LOOKBACK,
            "pairs": MIN_PAIRS,
            "declines": MIN_DOWN,
            "minimum": FLOOR,
            "maximum": LIMIT,
            "methods": list(METHODS),
            "scales": list(SCALES),
            "regularBps": p.market.cost_bps,
        },
        "panel": _identity(p, member),
        "data": data,
    }


def main(argv=None):
    from . import rank_trial_cli

    rank_trial_cli.run(argv, "比较五只候选的等分与波动分配，不改变持仓或计划", evaluate)


if __name__ == "__main__":
    main()
