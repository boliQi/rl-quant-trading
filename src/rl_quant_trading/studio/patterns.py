"""End-of-session screens on consecutive, actually traded benchmark dates.

These diagnostics describe the current snapshot. They never enter model training,
plan ranking, position limits, the text model, or historical validation.
"""

from __future__ import annotations

from datetime import date

import numpy as np

from .markets import iso

RULES = frozenset(
    (
        "maUp",
        "maDown",
        "bull",
        "bear",
        "hi20",
        "lo20",
        "hi63",
        "lo63",
        "rise3",
        "fall3",
        "vUp",
        "vDown",
        "vHigh",
        "vLow",
        "beat5",
        "beat63",
    )
)


def valid_selection(value):
    if not isinstance(value, str):
        return False
    if not value:
        return True
    ids = value.split(",")
    return len(set(ids)) == len(ids) and set(ids) <= RULES


def snapshot(p):
    """A missing session breaks the window. No skipping over a suspension."""
    if len(p.dates) < 64 or not p.symbols:
        return {}
    close = p.closes[-64:].astype(float)
    volume = p.volume[-64:].astype(float)
    valid = np.isfinite(close) & (close > 0) & np.isfinite(volume) & (volume > 0)
    x = np.where(valid, close, np.nan)
    current = x[-1]

    # A small tolerance protects equality at the float32 storage boundary.
    def above(a, b):
        return a > b * (1 + 1e-6)

    def below(a, b):
        return a < b * (1 - 1e-6)

    averages = {n: x[-n:].mean(axis=0) for n in (5, 20, 60)}
    a, b, c = averages.values()
    previous5 = x[-6:-1].mean(axis=0)
    previous20 = x[-21:-1].mean(axis=0)
    regular = np.array([not p.market.shortened(date.fromisoformat(iso(d))) for d in p.dates[-64:]])
    prior_days = np.flatnonzero(regular[:-1])[-20:]
    ratio = np.full(len(current), np.nan)
    if regular[-1] and len(prior_days) == 20:
        previous_volume = np.where(valid[prior_days], volume[prior_days], np.nan).mean(axis=0)
        ratio = np.where(valid[-1], volume[-1], np.nan) / previous_volume
    diff = np.where(above(x[1:], x[:-1]), 1, np.where(below(x[1:], x[:-1]), -1, 0))
    run = (np.cumprod(diff[::-1] == diff[-1], axis=0).sum(axis=0) * diff[-1]).astype(int)
    amplitude = (p.highs[-1].astype(float) - p.lows[-1].astype(float)) / x[-2]
    flags = {
        "maUp": above(a, b) & ~above(previous5, previous20) & valid[-21],
        "maDown": below(a, b) & ~below(previous5, previous20) & valid[-21],
        "bull": above(current, a) & above(a, b) & above(b, c),
        "bear": below(current, a) & below(a, b) & below(b, c),
        "rise3": run >= 3,
        "fall3": run <= -3,
        "vUp": (ratio >= 1.5) & (diff[-1] > 0),
        "vDown": (ratio >= 1.5) & (diff[-1] < 0),
        "vHigh": ratio >= 1.5,
        "vLow": ratio <= 0.5,
    }
    for n in (20, 63):
        prior = x[-1 - n : -1]
        flags[f"hi{n}"] = above(current, prior.max(axis=0))
        flags[f"lo{n}"] = below(current, prior.min(axis=0))
    for n in (5, 63):
        index = p.index[-1 - n :, 4]
        if not np.all(np.isfinite(index) & (index > 0)):
            continue
        flags[f"beat{n}"] = valid[-1 - n :].all(axis=0) & above(
            current / x[-1 - n], index[-1] / index[0]
        )
    values = {
        **{f"gap{n}": current / ma - 1 for n, ma in averages.items()},
        "volRatio": ratio,
        "amplitude": amplitude,
        "streak": np.where(valid[-2], run, np.nan),
    }
    return {
        p.symbols[i]: {
            **{k: round(float(v[i]), 6) for k, v in values.items() if np.isfinite(v[i])},
            "patterns": [k for k, flag in flags.items() if flag[i]],
        }
        for i in np.flatnonzero(valid[-1])
    }
