"""Compare fixed five-stock baskets without rewriting ranks or personal allocations."""

from __future__ import annotations

import numpy as np

SLOTS = 5
LOOKBACK, MIN_PAIRS, MIN_DOWN = 126, 105, 20
FLOOR, LIMIT = 0.10, 0.30
ROTATIONS = tuple(f"shift{n}" for n in range(1, SLOTS))
METHODS = ("equal", "volatility", "downside", "opposite", *ROTATIONS)
SCALES = ("common", "full")


def inverse(risk):
    """Solve sum(clip(c / risk_i, floor, limit)) = 1 on a piecewise linear curve."""
    risk = np.asarray(risk, dtype=float)
    if (
        risk.shape != (SLOTS,)
        or not np.isfinite(risk).all()
        or not (risk > 1e-12).all()
        or np.any(risk > 1e6)
    ):
        raise ValueError("五只股票均需要有效波动")
    points = np.unique(np.r_[FLOOR * risk, LIMIT * risk])
    values = np.clip(points[:, None] / risk, FLOOR, LIMIT).sum(axis=1)
    j = np.searchsorted(values, 1.0)
    a = (1.0 - values[j - 1]) / (values[j] - values[j - 1])
    scale = (1 - a) * points[j - 1] + a * points[j]
    w = np.clip(scale / risk, FLOOR, LIMIT)
    if abs(w.sum() - 1) > 1e-10:
        raise ValueError("相对比例核对失败")
    return w


def joint(p, t, columns):
    """Five-stock simple returns on adjacent, active sessions through the signal."""
    cols = np.asarray(columns)
    if (
        not isinstance(t, (int, np.integer))
        or isinstance(t, bool)
        or not 0 <= t < len(p.dates)
        or cols.shape != (SLOTS,)
        or cols.dtype.kind not in "iu"
        or np.any(cols < 0)
        or np.any(cols >= len(p.symbols))
        or len(np.unique(cols)) != SLOTS
    ):
        raise ValueError("信号日或五股名单无效")
    window = slice(max(0, int(t) - LOOKBACK), int(t) + 1)
    prices = np.asarray(p.closes[window][:, cols], dtype=float)
    volume = p.volume[window][:, cols]
    ok = np.all(np.isfinite(prices) & (prices > 0) & np.isfinite(volume) & (volume > 0), axis=1)
    pairs = ok[1:] & ok[:-1]
    with np.errstate(invalid="ignore", divide="ignore", over="ignore"):
        returns = prices[1:][pairs] / prices[:-1][pairs] - 1
    return returns, pairs


def weights(returns, length):
    """Require all five securities to share one date mask. Fall back as a group."""
    values = np.asarray(returns, dtype=float)
    if (
        values.ndim != 2
        or values.shape[1] != SLOTS
        or not np.isfinite(values).all()
        or np.any(values <= -1)
        or not isinstance(length, (int, np.integer))
        or isinstance(length, bool)
        or not len(values) <= length <= LOOKBACK
        or np.any(values > 1e6)
    ):
        raise ValueError("共同交易日涨跌数据有误")
    count = len(values)
    info = {"pairs": count, "declines": np.sum(values < 0, axis=0).tolist()}
    uniform = np.full(SLOTS, 1.0 / SLOTS)
    equal = {k: uniform.copy() for k in METHODS}
    if length != LOOKBACK or count < MIN_PAIRS:
        return equal, {**info, "reason": "coverage"}
    std = np.std(values, axis=0, ddof=1)
    lower = np.sqrt(np.mean(np.minimum(values, 0) ** 2, axis=0))
    info.update(volatility=std.tolist(), downside=lower.tolist())
    if min(info["declines"]) < MIN_DOWN:
        return equal, {**info, "reason": "declines"}
    if (std <= 1e-12).any() or (lower <= 1e-12).any():
        return equal, {**info, "reason": "flat"}
    down = inverse(lower)
    return {
        "equal": uniform,
        "volatility": inverse(std),
        "downside": down,
        "opposite": 2 * uniform - down,
        **{k: np.roll(down, i) for i, k in enumerate(ROTATIONS, 1)},
    }, info


def basket(p, t, cols, h, atr):
    from . import allocation_study as base, plans

    changes, mask = joint(p, t, cols)
    ratios, info = weights(changes, len(mask))
    ceiling, loss, control = base.weights(h, atr, p.market.cost_bps / 10000)
    prefs = plans.defaults()
    risk = prefs["riskPct"] / 100
    upper = prefs["maxPct"] / 100
    total = prefs["riskCapPct"] / 100
    all_ratios = np.array(list(ratios.values()))
    size = min(
        float(control["portion"].sum()),
        float(upper / all_ratios.max()),
        float(risk / (all_ratios * loss).max()),
        float(total / (all_ratios @ loss).max()),
    )
    by_method = {k: size * w for k, w in ratios.items()}
    info.update(size=size)
    return ceiling, loss, {"common": by_method, "full": ratios}, info


def describe(items):
    """Prepare three local presets using only the common verified daily changes."""
    if len(items) != SLOTS:
        return None
    rows = [
        [row["total"] for row in day]
        for day in zip(*(item["values"] for item in items), strict=True)
        if not any("reason" in row for row in day)
    ]
    sample = np.asarray(rows, dtype=float).reshape(-1, SLOTS)
    ratios, stats = weights(sample, len(items[0]["values"]))
    return {
        **stats,
        "methods": {k: ratios[k].tolist() for k in ("equal", "volatility", "downside")},
        "criteria": {
            "length": LOOKBACK,
            "minimum": MIN_PAIRS,
            "negative": MIN_DOWN,
            "floor": FLOOR,
            "limit": LIMIT,
        },
    }
