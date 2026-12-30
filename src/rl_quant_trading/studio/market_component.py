"""Compute a pre-specified market adjustment on information through one close."""

from __future__ import annotations

import numpy as np

WINDOW = 126
MINIMUM = 105
WEIGHT_DENOMINATOR = 5
BANDS = {5: (121, 126, 5, -1), 63: (0, 106, 88, 1)}
BASE = ("movement", "scaled", "residual", "neutral")
BLENDS = (*BASE, "mirror", "alone")
COLUMNS = (
    *BASE,
    "beta",
    "stockVol",
    "residualVol",
    "stockLog",
    "benchmarkLog",
    "residualLog",
    "history",
    "pairs",
)


def _fit(returns, market, paired, n):
    """Least squares on jointly observed adjacent days, with a fitted intercept."""
    denom = np.maximum(n, 1)
    x = market - paired * (market.sum(axis=0) / denom)
    y = returns - paired * (returns.sum(axis=0) / denom)
    xx = np.sum(x * x, axis=0)
    xy = np.sum(x * y, axis=0)
    beta = xy / np.where(xx > 1e-18, xx, np.nan)
    err = y - x * beta
    vol = np.sqrt(np.sum(y * y, axis=0) / np.maximum(n - 1, 1))
    sigma = np.sqrt(np.sum(err * err, axis=0) / np.maximum(n - 1, 1))
    return beta, vol, sigma


def describe(stock, benchmark):
    """Attribute only observed daily pairs. Withheld quotes stay out of the fit."""
    if len(stock) != len(benchmark) or len(stock) > WINDOW:
        raise ValueError("股票与基准交易日不一致")
    aligned = [
        (a["total"], b["total"])
        for a, b in zip(stock, benchmark, strict=True)
        if not a.get("reason") and not b.get("reason")
    ]
    n = len(aligned)
    if len(stock) != WINDOW or n < MINIMUM:
        return {"pairs": n, "reason": "coverage"}
    values = np.array(aligned, dtype=np.float64)
    if not np.isfinite(values).all() or (values <= -1).any():
        raise ValueError("收益数据有误")
    y, x = np.log1p(values).T
    b, v, e = _fit(y, x, np.ones(n, dtype=bool), np.asarray(n))
    if not np.isfinite(b) or v <= 1e-12:
        return {"pairs": n, "reason": "flat"}
    return {
        "pairs": n,
        "beta": float(b),
        "stockVol": float(v),
        "residualVol": float(e),
        "explained": float(np.clip(1 - (e / v) ** 2, 0, 1)),
    }


# The signal uses the most recent 5 sessions (reversal), or the preceding
# 106 sessions with a 20-session skip (continuation). Both use 126 pairs for beta.
def changes(p, t, ids, h):
    """One row per supplied column, preserving its order and every missing observation."""
    if isinstance(h, bool) or not isinstance(h, (int, np.integer)) or h not in BANDS:
        raise ValueError("持有期无效")
    ids = np.asarray(ids)
    if (
        ids.ndim != 1
        or ids.dtype.kind not in "iu"
        or np.any(ids < 0)
        or np.any(ids >= len(p.symbols))
        or len(np.unique(ids)) != len(ids)
    ):
        raise ValueError("候选列不完整或越界")
    if isinstance(t, bool) or not isinstance(t, (int, np.integer)) or not 0 <= t < len(p.dates):
        raise ValueError("信号日期越界")
    result = np.full((len(ids), len(COLUMNS)), np.nan)
    if t < WINDOW or not len(ids):
        return result
    start, stop, minimum, direction = BANDS[h]
    block = slice(int(t) - WINDOW, int(t) + 1)
    stocks = p.closes[block][:, ids].astype(np.float64)
    activity = p.volume[block][:, ids]
    benchmark = p.index[block, 4].astype(np.float64)
    valid = np.isfinite(stocks) & (stocks > 0) & np.isfinite(activity) & (activity > 0)
    valid &= (np.isfinite(benchmark) & (benchmark > 0))[:, None]
    paired = valid[1:] & valid[:-1]
    # Invalid closes are never chained across missing or non-trading dates.
    with np.errstate(divide="ignore", invalid="ignore"):
        returns = np.where(paired, np.diff(np.log(stocks), axis=0), 0.0)
        market = np.where(paired, np.diff(np.log(benchmark))[:, None], 0.0)
    n = paired.sum(axis=0)
    k = paired[start:stop].sum(axis=0)
    result[:, -2:] = np.column_stack((n, k))
    beta, vol, sigma = _fit(returns, market, paired, n)
    good = (n >= MINIMUM) & (k >= minimum) & (vol > 1e-12) & (sigma > 1e-12) & np.isfinite(beta)
    if not good.any():
        return result
    a = returns[start:stop, good].sum(axis=0)
    b = market[start:stop, good].sum(axis=0)
    residual = a - beta[good] * b
    v = vol[good]
    e = sigma[good]
    scale = np.sqrt(k[good])
    result[good, :-2] = np.column_stack(
        (
            direction * a,
            direction * a / (v * scale),
            direction * residual,
            direction * residual / (e * scale),
            beta[good],
            v,
            e,
            a,
            b,
            residual,
        )
    )
    if not np.isfinite(result[good]).all():
        raise ValueError("可用信号含无效值")
    return result


def arrange(reference, values):
    """Reorder common members only. Stable ties preserve the original model order."""
    reference = np.asarray(reference)
    values = np.asarray(values)
    if (
        reference.ndim != 1
        or reference.dtype.kind not in "iu"
        or np.any(reference < 0)
        or len(reference) != len(np.unique(reference))
        or values.shape != (len(reference), len(COLUMNS))
    ):
        raise ValueError("股票和分解结果不一致")
    loc = np.flatnonzero(np.isfinite(values[:, :4]).all(axis=1))
    n = len(loc)
    out = {rule: reference.copy() for rule in BLENDS}
    if n < 20 or n * 2 < len(reference):
        return out, n, False
    base = np.arange(n)
    for label in BLENDS:
        field = label if label in BASE else "neutral"
        score = values[loc, COLUMNS.index(field)]
        by_indicator = np.argsort(score if label == "mirror" else -score, kind="stable")
        position = np.empty(n, dtype=int)
        position[by_indicator] = base
        order = (
            by_indicator
            if label == "alone"
            else np.argsort((WEIGHT_DENOMINATOR - 1) * base + position, kind="stable")
        )
        out[label][loc] = reference[loc[order]]
    return out, n, True
