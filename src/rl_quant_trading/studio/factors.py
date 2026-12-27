"""Causal cross-sectional price features. Ranking dates never consult future availability."""

from __future__ import annotations

from dataclasses import dataclass

import bottleneck as bn
import numpy as np
import pandas as pd

from .markets import Market
from .net import FeedError


@dataclass(slots=True)
class Panel:
    market: Market
    symbols: list[str]
    dates: np.ndarray
    index: np.ndarray
    opens: np.ndarray
    closes: np.ndarray
    highs: np.ndarray
    lows: np.ndarray
    volume: np.ndarray
    raw: np.ndarray
    constraints: np.ndarray | None = None
    turnover: np.ndarray | None = None

    def at(self, mask: np.ndarray | slice) -> Panel:
        return Panel(
            self.market,
            self.symbols,
            self.dates[mask],
            self.index[mask],
            self.opens[mask],
            self.closes[mask],
            self.highs[mask],
            self.lows[mask],
            self.volume[mask],
            self.raw[mask],
            self.constraints[mask] if self.constraints is not None else None,
            self.turnover[mask] if self.turnover is not None else None,
        )


def panel(market: Market, index: np.ndarray, histories: dict[str, np.ndarray]) -> Panel:
    symbols = sorted(key for key in histories if key != market.benchmark)
    if not symbols or len(index) < 128 or np.any(np.diff(index[:, 0]) <= 0):
        raise FeedError("没有可用的基准或证券历史序列")
    dates = index[:, 0].astype(np.int32)
    shape = (len(dates), len(symbols))
    op, cl, hi, lo, volume, raw = [np.full(shape, np.nan, np.float32) for _ in range(6)]
    for j, code in enumerate(symbols):
        bars = histories[code]
        i = np.searchsorted(dates, bars[:, 0])
        match = (i < len(dates)) & (dates[np.minimum(i, len(dates) - 1)] == bars[:, 0])
        i, x = i[match], bars[match]
        scale = x[:, 6] / x[:, 4]
        op[i, j], cl[i, j] = x[:, 1] * scale, x[:, 6]
        hi[i, j], lo[i, j] = x[:, 2] * scale, x[:, 3] * scale
        volume[i, j], raw[i, j] = x[:, 5], x[:, 4]
    return Panel(market, symbols, dates, index, op, cl, hi, lo, volume, raw)


def shift(x, n):
    out = np.full_like(x, np.nan)
    if n == 0:
        return x
    if n > 0:
        out[n:] = x[:-n]
    else:
        out[:n] = x[-n:]
    return out


def rolling(x, n, kind="mean", minimum=None):
    # Bottleneck traverses the last axis serially. Keep a ticker's history
    # contiguous and accumulate in float64, including for inputs stored in float32.
    # Keep the compensated reference for longer moving averages where differences
    # in summation can change the last bit of a rounded 120-day trend.
    if (
        (kind in ("sum", "min", "max", "median") or (kind == "mean" and n <= 63))
        and n <= len(x)
        and not np.isinf(x).any()
    ):
        a = np.ascontiguousarray(x.T, dtype=np.float64)
        result = getattr(bn, "move_" + kind)(a, n, min_count=minimum or n)
        return result.T.astype(np.float32, order="C")
    data = pd.DataFrame(x).rolling(n, min_periods=minimum or n)
    return getattr(data, kind)().to_numpy(dtype=np.float32)


def ranks(x, eligible=None):
    """Percentile rank within each tradable cross-section, with missing values neutral."""
    v = np.atleast_2d(x)
    good = np.isfinite(v)
    if eligible is not None:
        good &= eligible
    out = np.full(v.shape, 50, np.float32)
    for row, mask, result in zip(v, good, out):
        col = np.flatnonzero(mask)
        n = len(col)
        if n < 2:
            continue
        ordered = col[np.argsort(row[col])]
        vals = row[ordered]
        same = vals[1:] == vals[:-1]
        if same.any():
            # Average the first and last position of each tie group (zero-based).
            bounds = np.empty(n + 1, dtype=bool)
            bounds[1:-1] = ~same
            bounds[0] = bounds[-1] = True
            starts = np.flatnonzero(bounds)
            pos = (starts[1:] + starts[:-1] - 1) * 0.5
            result[ordered] = np.repeat(100 * pos / (n - 1), np.diff(starts))
        else:
            result[ordered] = np.arange(n, dtype=np.float64) * 100 / (n - 1)
    return out[0] if x.ndim == 1 else out


@dataclass(slots=True)
class Factors:
    days: np.ndarray
    valid: np.ndarray
    features: np.ndarray
    names: list[str]
    raw: dict[str, np.ndarray]
    rule: dict[int, np.ndarray]
    momentum: np.ndarray


@dataclass(slots=True)
class LatestFactors:
    """Just the last cross-section needed by current screening, safe to store as JSON."""

    valid: np.ndarray
    raw: dict[str, np.ndarray]

    @classmethod
    def from_cache(cls, record: dict):
        return cls(
            np.array([record["valid"]], dtype=bool),
            {k: np.array([v], dtype=float) for k, v in record["raw"].items()},
        )

    @staticmethod
    def encode(f: Factors) -> dict:
        return {
            "valid": f.valid[-1].tolist(),
            "raw": {
                k: np.where(np.isfinite(v[-1]), v[-1], None).tolist() for k, v in f.raw.items()
            },
        }


def training_dates(p: Panel, days, step=5, *, anchor=None):
    # Fix the sample grid at the first validation day, independent of a rolling history's left edge.
    if anchor is None:
        anchor = np.searchsorted(p.dates, 20240101)
    return (days - anchor) % step == 0


def feature_days(p: Panel) -> np.ndarray:
    days = np.arange(126, len(p.dates), dtype=np.int32)
    return days[training_dates(p, days) | (p.dates[days] >= 20240101) | (days == len(p.dates) - 1)]


def factors(
    p: Panel, days: np.ndarray | None = None, *, membership: np.ndarray | None = None
) -> Factors:
    """All price ratios and trailing ranges use the close available on the signal date."""
    t = days if days is not None else feature_days(p)
    if t.min() < 126 or t.max() >= len(p.dates):
        raise ValueError("信号至少需要 127 个交易日")
    c = p.closes
    prev = shift(c, 1)
    ret = c / prev - 1
    raw = {f"r{n}": c[t] / c[t - n] - 1 for n in (1, 3, 5, 10, 20, 63, 126)}
    for n in (5, 20, 60, 120):
        raw[f"ma{n}"] = rolling(c, n, minimum=max(n - 3, int(n * 0.88)))[t]
    raw["vol20"] = rolling(ret, 20, "std", 16)[t] * np.sqrt(252)
    raw["vol63"] = rolling(ret, 63, "std", 52)[t] * np.sqrt(252)
    raw["downside"] = np.sqrt(rolling(np.minimum(ret, 0) ** 2, 20, minimum=16)[t] * 252)
    raw["dd63"] = c[t] / rolling(c, 63, "max", 55)[t] - 1
    high20 = rolling(p.highs, 20, "max", 17)[t]
    low20 = rolling(p.lows, 20, "min", 17)[t]
    raw["high20"], raw["low20"] = high20, low20
    raw["range"] = (c[t] - low20) / np.maximum(high20 - low20, 0.0001)
    raw["position"] = (c[t] - p.lows[t]) / np.maximum(0.0001, p.highs[t] - p.lows[t])
    turnover = p.raw * p.volume if p.turnover is None else p.turnover
    raw["amount20"] = rolling(turnover, 20, "median", 16)[t]
    del turnover
    raw["volumePulse"] = rolling(p.volume, 3, minimum=2)[t] / np.maximum(
        1, rolling(p.volume, 20, minimum=16)[t]
    )
    raw["trend"] = c[t] / raw["ma20"] - 1
    raw["slope"] = raw["ma20"] / raw["ma60"] - 1
    raw["trend120"] = raw["ma60"] / raw["ma120"] - 1
    true_range = (np.maximum(p.highs, prev) - np.minimum(p.lows, prev)) / prev
    raw["atr"] = rolling(true_range, 14, minimum=12)[t]
    raw["jump"] = rolling(np.abs(ret), 20, "max", 15)[t]
    raw["gap"] = p.opens[t] / prev[t] - 1
    raw["upDays"] = rolling(
        np.where(np.isnan(ret), np.nan, (ret > 0).astype("float32")), 20, minimum=16
    )[t]
    raw["r126Skip20"] = c[t - 20] / c[t - 126] - 1
    raw["r20Skip3"] = c[t - 3] / c[t - 20] - 1
    raw["accel"] = raw["r5"] - 0.25 * raw["r20"]
    raw["distance"] = -np.abs(raw["trend"] / np.maximum(0.002, raw["atr"]) - 0.4)
    raw["riskAdjusted"] = raw["r63"] / np.maximum(0.08, raw["vol63"])
    raw["steady"] = rolling(ret, 20, minimum=16)[t] / np.maximum(
        0.00001, rolling(np.abs(ret), 20, minimum=16)[t]
    )
    raw["flow"] = rolling(np.sign(ret) * p.volume, 10, minimum=8)[t] / np.maximum(
        1, rolling(p.volume, 10, minimum=8)[t]
    )
    raw["sessions20"] = rolling(np.isfinite(c).astype("float32"), 20, "sum")[t]
    raw["sessions126"] = rolling(np.isfinite(c).astype("float32"), 126, "sum")[t]
    del true_range, ret, prev
    valid = (
        np.isfinite(c[t])
        & np.isfinite(raw["r1"])
        & np.isfinite(raw["r20"])
        & np.isfinite(raw["r63"])
        & (raw["sessions20"] >= 18)
        & (raw["sessions126"] >= 112)
        & (raw["amount20"] >= p.market.min_turnover)
        & (raw["jump"] < 0.48)
        & (raw["atr"] < 0.14)
        & (raw["atr"] > 0.0005)
    )
    if membership is not None:
        if membership.shape != p.closes.shape or membership.dtype != np.bool_:
            raise ValueError("成分掩码与行情不匹配")
        # Eligibility has to be applied before any cross-sectional transformation.
        valid &= membership[t]
    names = [
        "r1",
        "r3",
        "r5",
        "r10",
        "r20",
        "r63",
        "r126",
        "r126Skip20",
        "r20Skip3",
        "atr",
        "vol20",
        "vol63",
        "downside",
        "dd63",
        "range",
        "position",
        "amount20",
        "volumePulse",
        "trend",
        "slope",
        "trend120",
        "jump",
        "gap",
        "upDays",
        "accel",
        "distance",
        "riskAdjusted",
        "steady",
        "flow",
    ]
    # Preserve contiguous per-factor slices for the weighted scores without
    # creating a second copy of the full feature tensor at the end.
    cube = np.empty((len(names), *valid.shape), dtype=np.float32)
    for i, name in enumerate(names):
        cube[i] = ranks(raw[name], valid)
    by_name = dict(zip(names, cube))
    # A 5-session setup favors participation and a moderate entry distance.
    # The 63-session model uses longer momentum and drawdown control.
    short = {
        "r20Skip3": 0.14,
        "r5": 0.08,
        "distance": 0.14,
        "flow": 0.09,
        "volumePulse": 0.08,
        "position": 0.06,
        "downside": -0.09,
        "riskAdjusted": 0.1,
        "jump": -0.06,
        "steady": 0.06,
        "amount20": 0.05,
        "slope": 0.05,
    }
    long = {
        "r126Skip20": 0.16,
        "riskAdjusted": 0.18,
        "trend120": 0.13,
        "vol63": -0.13,
        "dd63": 0.08,
        "downside": -0.09,
        "slope": 0.08,
        "upDays": 0.06,
        "jump": -0.05,
        "amount20": 0.04,
    }

    def combine(weights):
        score = sum(
            abs(w) * (by_name[k] if w > 0 else 100 - by_name[k]) for k, w in weights.items()
        )
        return score / sum(abs(w) for w in weights.values())

    return Factors(
        t,
        valid,
        np.moveaxis(cube, 0, -1),
        names,
        raw,
        {5: combine(short), 63: combine(long)},
        by_name["r20"],
    )
