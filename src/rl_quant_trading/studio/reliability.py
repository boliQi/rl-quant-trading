"""Paired stress test for a frozen conditional strategy on one non-overlapping grid."""

from __future__ import annotations

import math

import numpy as np

from .markets import iso

DRAWS = 4_000
MIN_PERIODS = 24


def block_range(values):
    """Circular moving blocks preserve short runs, unlike shuffling individual securities."""
    n = len(values)
    if n < MIN_PERIODS:
        return None
    size = math.ceil(n ** (1 / 3))
    samples = np.random.default_rng(51673).integers(0, n, size=(DRAWS, math.ceil(n / size)))
    idx = ((samples[:, :, None] + np.arange(size)) % n).reshape(DRAWS, -1)[:, :n]
    means = values[idx].mean(axis=1)
    lo, hi = np.quantile(means, (0.05, 0.95))
    return {"lo": round(float(lo), 7), "hi": round(float(hi), 7), "block": size, "draws": DRAWS}


def paired(dates, market_return, price_ratios, entered, blocked_exit, cost):
    """Each row is one independent time slot, never an individual stock or a phase."""
    if not len(entered):
        return None
    fraction = entered.mean(axis=1)
    weight = np.where(entered, price_ratios, 0.0).mean(axis=1)
    matched = fraction * market_return
    earned = weight * (1 - cost) - fraction
    spread = earned - matched
    best = int(np.argmax(spread))

    def read(value):
        return round(float(value), 7)

    def cumulative(rows):
        return read(np.prod(1 + rows) - 1)

    table = []
    for more in (0, 20, 50, 100):
        net = earned - weight * more / 10_000
        relative = net - matched
        table.append(
            {
                "add": more,
                "net": cumulative(net),
                "average": read(relative.mean()),
                "positive": int(np.sum(relative > 1e-12)),
            }
        )
    active = fraction > 0
    return {
        "count": len(fraction),
        "active": int(active.sum()),
        "fill": read(fraction.mean()),
        "positions": int(entered.sum()),
        "blocked": int((blocked_exit & entered).sum()),
        "index": cumulative(matched),
        "extra": read(spread.mean()),
        "worst": read(earned.min()),
        "bestSignal": iso(dates[best]),
        "withoutBest": read(np.delete(spread, best).mean()) if len(spread) > 1 else None,
        "table": table,
        "interval": block_range(spread) if int(active.sum()) >= MIN_PERIODS else None,
        "minimum": MIN_PERIODS,
    }
