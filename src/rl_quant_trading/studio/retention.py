"""Do less frequent replacements survive realistic crossing costs? See studio_experiments.md."""

from __future__ import annotations

import numpy as np

from .long_range import TradingBands, annual, calendar_days, drawdown
from .markets import iso
from .netting import Auction
from .validation import PICKS

INTERVAL = 5


def retain(ranked, previous):
    """Keep last period's targets that still rank in the first twenty, then fill vacancies."""
    if len(ranked) != 2 * PICKS or len(set(ranked)) != len(ranked) or np.any(ranked < 0):
        raise ValueError("换手对照需要完整的前二十名")
    prior = set(previous) if previous is not None else set()
    keep = np.array([col in prior for col in ranked])
    return np.r_[ranked[keep], ranked[~keep]][:PICKS]


def _trial(p, bands, signal, times, last, buffered, check):
    book = Auction(p.market.cost_bps / 10000)
    total, marks = 0.0, []
    previous = None
    for cycle, t in enumerate(times):
        if check and cycle % 64 == 0:
            check()
        selected = None
        if signal.ready[t]:
            selected = signal.top["blend"][t]
            if buffered:
                selected = retain(np.r_[selected, signal.reserve[t]], previous)
        previous = selected
        path, flow = book.cycle(p, bands, t + 1, t + 1 + INTERVAL, selected, 1.0)
        # Columns 2 and 3 are net orders in the same opening auction, at base and stressed costs.
        marks.append(path[:, 2])
        total += float(flow[:, 2].sum())
    line, flow = book.cycle(p, bands, last, last + 1, None, 0.0)
    total += float(flow[0, 2])
    marks.append(line[:, 2])
    span = calendar_days(p.dates[times[0] + 1], p.dates[last])
    return {
        "annual": annual(book.nav[2], span),
        "stressAnnual": annual(book.nav[3], span),
        "hardAnnual": annual(book.cash[3], span),
        "drawdown": drawdown(np.concatenate(marks)),
        "lockedWeight": max(0.0, 1 - float(book.cash[2] / book.nav[2])),
        "turnover": total * 365.2425 / span,
        "blocked": int(book.blocked[2]),
        "delayed": int(book.halts[2]),
    }


def turnover(p, signal, since, *, check=None):
    """Use only complete open-to-open cycles and close the last target at the next auction."""
    available = np.flatnonzero(signal.ready & (p.dates >= since))
    if not len(available) or signal.reserve is None:
        raise ValueError("缺少换手对照的候选名单")
    bands = TradingBands(p)
    out = []
    for offset in range(INTERVAL):
        start = int(available[0]) + offset
        times = np.arange(start, len(p.dates) - 1 - INTERVAL, INTERVAL)
        if not len(times) or not signal.ready[times].any():
            raise ValueError("缺少完整换手区间")
        first, last = start + 1, int(times[-1]) + 1 + INTERVAL
        days = calendar_days(p.dates[first], p.dates[last])
        levels = p.index[[first, last], 1]
        if days < 365 or not np.all(np.isfinite(levels) & (levels > 0)):
            raise ValueError("换手对照需要至少一年的有效日期与指数开盘价")
        out.append(
            {
                "start": iso(p.dates[first]),
                "end": iso(p.dates[last]),
                "cycles": len(times),
                "hold": annual(levels[1] / levels[0], days),
                "direct": _trial(p, bands, signal, times, last, False, check),
                "keep": _trial(p, bands, signal, times, last, True, check),
            }
        )
    return out
