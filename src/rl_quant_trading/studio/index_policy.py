"""All-offset, close-only index exposure comparisons.

The experimental rules are fixed before evaluation. They do not select stocks
and they never change a daily recommendation. Cash earns zero. The index
itself is a price-only reference, not an investable instrument.
"""

from __future__ import annotations

import numpy as np

from .long_range import VOL_DAYS, VOL_TARGET, _yearly, annual, calendar_days, drawdown, trend_scale
from .markets import HORIZONS, iso
from .timing import STRESS

WARMUP = 120


def targets(index):
    """Weights for a decision taken after the close at t, executed at t+1."""
    closes = index[:, 4].astype(np.float64)
    if not np.all(np.isfinite(closes) & (closes > 0)) or np.any(np.diff(index[:, 0]) <= 0):
        raise ValueError("指数行情无效或日期重复")
    if len(closes) < WARMUP:
        raise ValueError("指数历史不足")
    returns = closes[1:] / closes[:-1] - 1
    trailing = np.lib.stride_tricks.sliding_window_view(returns, VOL_DAYS)
    risk = np.std(trailing, ddof=1, axis=-1) * np.sqrt(252)
    goal = np.zeros_like(closes)
    goal[VOL_DAYS:] = np.divide(VOL_TARGET, risk, out=np.zeros_like(risk), where=risk > 0).clip(
        0, 1
    )
    trend = trend_scale(index)
    result = {"trend": trend, "risk": goal, "both": np.minimum(goal, trend)}
    for line in result.values():
        line[: WARMUP - 1] = np.nan
    return result


def path(close, weights, h, fee):
    """Daily NAV on an exact number of complete intervals.

    At a rebalance, the previous allocation has drifted with prices. Choose the
    new holding as a fraction of *post-trade* capital. For a purchase the fee
    is f*(new-old)/(1+f*new) per dollar of pre-trade capital, and analogously
    for a sale. The ending index position is liquidated only once.
    """
    if (
        h <= 0
        or fee < 0
        or fee >= 1
        or len(weights) == 0
        or len(close) != h * len(weights) + 1
        or not np.all(np.isfinite(weights) & (weights >= 0) & (weights <= 1))
        or not np.all(np.isfinite(close) & (close > 0))
    ):
        raise ValueError("仓位、成本或持仓周期无效")
    anchors = close[::h]
    growth = anchors[1:] / anchors[:-1]
    gross = 1 - weights + weights * growth
    drift = weights * growth / gross
    delta = weights - np.r_[0.0, drift[:-1]]
    trades = np.abs(delta) / (1 + np.sign(delta) * fee * weights)
    after_fee = 1 - trades * fee
    ending = np.cumprod(after_fee * gross)
    start = after_fee * np.r_[1.0, ending[:-1]]
    relative = close[:-1].reshape(-1, h) / anchors[:-1, None]
    daily = start[:, None] * (1 - weights[:, None] + weights[:, None] * relative)
    final = ending[-1] * (1 - drift[-1] * fee)
    return np.r_[daily.ravel(), final], float(trades.sum() + drift[-1])


def phase(index, signals, h, offset, cost):
    first = WARMUP + offset
    count = (len(index) - 1 - first) // h
    end = first + count * h
    if count < 1 or not 0 <= offset < h:
        raise ValueError("缺少完整区间或起点无效")
    dates = index[first : end + 1, 0].astype(np.int32)
    close = index[first : end + 1, 4].astype(np.float64)
    span = calendar_days(dates[0], dates[-1])
    bench = close / close[0]
    stats = {
        "hold": {
            "net": float(bench[-1] - 1),
            "annual": annual(bench[-1], span),
            "drawdown": drawdown(bench),
        }
    }
    lines = {"hold": bench}
    for name, line in signals.items():
        weights = line[first - 1 : end - 1 : h]
        nav, trades = path(close, weights, h, cost / 2)
        stress, _ = path(close, weights, h, (cost + STRESS) / 2)
        stats[name] = {
            "net": float(nav[-1] - 1),
            "annual": annual(nav[-1], span),
            "stressAnnual": annual(stress[-1], span),
            "drawdown": drawdown(nav),
            "target": float(np.mean(weights)),
            "turnover": float(trades * 365.2425 / span),
        }
        lines[name] = nav
    item = {
        "offset": offset,
        "signal": iso(index[first - 1, 0]),
        "first": iso(dates[0]),
        "end": iso(dates[-1]),
        "cycles": count,
        "stats": stats,
    }
    if offset == 0:
        item["years"] = _yearly(dates, lines)
    return item


def compare(index, market):
    """Annualize only when all calendar spans cover at least one year."""
    if len(index) < WARMUP + 2 * max(HORIZONS):
        return None
    signals = targets(index)
    result = {}
    for h in HORIZONS:
        runs = [phase(index, signals, h, offset, market.cost_bps / 10000) for offset in range(h)]
        if any(run["stats"]["hold"]["annual"] is None for run in runs):
            continue
        scores = {}
        for name in ("hold", *signals):
            metrics = [run["stats"][name] for run in runs]
            scores[name] = {
                k: float(np.median([v[k] for v in metrics])) for k in metrics[0] if k != "net"
            }
            scores[name]["worst"] = min(v["drawdown"] for v in metrics)
            if name != "hold":
                scores[name]["beat"] = sum(
                    v["stats"][name]["net"] > v["stats"]["hold"]["net"] for v in runs
                )
                scores[name]["reduced"] = sum(
                    v["stats"][name]["drawdown"] > v["stats"]["hold"]["drawdown"] for v in runs
                )
        result[str(h)] = {
            "scores": scores,
            "years": runs[0].pop("years"),
            "phases": runs,
            "cost": market.cost_bps,
            "extra": round(STRESS * 10000),
            "target": VOL_TARGET,
            "lookback": VOL_DAYS,
            "warmup": WARMUP,
        }
    return result or None
