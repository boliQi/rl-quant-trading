"""Historical holding windows for a single quoted security.

A description of observed paths, never an estimate of future odds or a backtest
of historical recommendations. The grid is set from the calendar before inspecting
a security's future data. Entry filters must be observable by the opening print.
"""

from __future__ import annotations

from collections import Counter
from datetime import date
from math import isfinite

import numpy as np

from .factors import panel, rolling, shift
from .long_range import TradingBands
from .markets import MARKETS, HORIZONS, date_id, iso
from .net import FeedError
from .timing import STRESS, in_opening_window

YEARS = (0, 1, 3, 5, 10)
MIN_BLOCKS = 12


def _float(n):
    return round(float(n), 7) if isfinite(n) else None


def _floor(day, years):
    if not years:
        return 0
    d = date.fromisoformat(iso(day))
    try:
        return date_id(d.replace(year=d.year - years))
    except ValueError:  # February 29
        return date_id(d.replace(year=d.year - years, day=28))


def _trend(p, close):
    index = p.index[:, 4].astype(float)
    ma = rolling(close[:, None], 20, minimum=18)[:, 0]
    ref = rolling(index[:, None], 60)[:, 0]
    usable = np.isfinite(close) & np.isfinite(ma) & np.isfinite(ref) & (index > 0)
    return usable, close >= ma, index >= ref


def measure(p, h, years, band, similar):
    """Day t is the observation, t+1 the entry and t+h the scheduled exit."""
    if len(p.symbols) != 1 or h not in HORIZONS or years not in YEARS or len(p.dates) < max(h, 60):
        raise ValueError("需要单个证券、有效周期与时间范围")
    n = len(p.dates)
    c = p.closes[:, 0].astype(float)
    opens = p.opens[:, 0].astype(float)
    lows = p.lows[:, 0].astype(float)
    highs = p.highs[:, 0].astype(float)
    traded = p.volume[:, 0] > 0
    for vector in (c, opens, lows, highs):
        vector[~traded | (vector <= 0) | ~np.isfinite(vector)] = np.nan
    observed = np.flatnonzero(np.isfinite(c) & (c > 0))
    if len(observed) < 15:
        raise FeedError("不足 15 个可核对的成交日，无法计算观察区间")
    start = int(max(observed[0] + 14, np.searchsorted(p.dates, _floor(p.dates[-1], years))))
    trend_ok, up, market_up = _trend(p, c)
    same = trend_ok & (up == up[-1]) & (market_up == market_up[-1])
    trend = {"stock": bool(up[-1]), "market": bool(market_up[-1])} if trend_ok[-1] else None
    if similar and not trend:
        raise FeedError("未取得当前个股或基准均线，无法限定相同趋势")
    # Evaluate every possible signal once to audit how much changing the first
    # day would change the median. Only ONE preassigned grid is in the table.
    t = np.arange(start, n - h, dtype=int)
    entry, end = t + 1, t + h
    before = shift(c, 1)
    limit = TradingBands(p)
    cap = np.where(p.dates < 20200824, limit.prior[0], limit.current[0])
    with np.errstate(invalid="ignore", divide="ignore"):
        tr = (np.maximum(highs, before) - np.minimum(lows, before)) / before
        atr = rolling(tr[:, None], 14, minimum=12)[:, 0]
        gap = opens[entry] / c[t] - 1
        eligible = np.isfinite(c[t]) & (c[t] > 0) & np.isfinite(atr[t]) & (atr[t] >= 0)
        if similar:
            eligible &= trend_ok[t]
        ready = eligible & same[t] if similar else eligible
        executable = np.isfinite(opens[entry]) & (opens[entry] > 0) & (gap < cap[entry])
        accepted = in_opening_window(gap, atr[t], h)
        entered = ready & executable
        if band:
            entered &= accepted
        priced = np.isfinite(c[end]) & (c[end] > 0)
        blocked = (
            (c[end] / c[end - 1] - 1 <= -cap[end]) | ~np.isfinite(c[end - 1])
            if limit.china
            else np.zeros(len(t), dtype=bool)
        )
        sold = entered & priced & ~blocked
        multiplier = c[end] / opens[entry]
        cost = p.market.cost_bps / 10000
        net = multiplier * (1 - cost) - 1
        stress = multiplier * (1 - cost - STRESS) - 1
        benchmark = p.index[end, 4] / p.index[entry, 1] - 1
    if not np.all(np.isfinite(benchmark) & (benchmark > -1)):
        raise FeedError("基准开收盘价不完整，无法按相同日期对照")
    # Missing intraperiod lows do not become zeroes. The low of an unfinished
    # path is neither excluded from the exit audit nor reported as complete.
    paths = np.lib.stride_tricks.sliding_window_view(lows, h)
    low = np.min(paths[entry], axis=1)
    adverse = np.minimum(0, low / np.where(opens[entry] > 0, opens[entry], np.nan) - 1)
    state = np.select(
        [~eligible, ~ready, ~np.isfinite(opens[entry]), ~executable, ~entered, ~priced, blocked],
        ["history", "trend", "unquoted", "entry", "band", "missing", "locked"],
        default="ok",
    )
    offsets = (n - 1 - end) % h
    grid = np.flatnonzero(offsets == 0)[::-1]
    valid = grid[sold[grid]]
    counters = Counter(str(k) for k in state[grid])
    medians = [
        float(np.median(v))
        for off in range(h)
        if len(v := net[(offsets == off) & sold]) >= MIN_BLOCKS
    ]
    items = []
    for i in grid:
        row = {
            "day": iso(p.dates[t[i]]),
            "open": iso(p.dates[entry[i]]),
            "end": iso(p.dates[end[i]]),
            "state": str(state[i]),
            "gap": _float(gap[i]) if eligible[i] else None,
            "adverse": _float(adverse[i]) if entered[i] else None,
        }
        if sold[i]:
            row.update(net=_float(net[i]), stress=_float(stress[i]), benchmark=_float(benchmark[i]))
        items.append(row)
    result = {
        "h": h,
        "years": years,
        "band": band,
        "similar": similar,
        "trend": trend,
        "first": iso(p.dates[observed[0]]),
        "last": iso(p.dates[observed[-1]]),
        "cutoff": iso(p.dates[-1]),
        "cost": p.market.cost_bps,
        "extra": round(10000 * STRESS),
        "status": dict(counters),
        "count": len(valid),
        "items": items,
        "stats": None,
        "sensitivity": {
            "phases": len(medians),
            "minimum": MIN_BLOCKS,
            "min": _float(min(medians)) if medians else None,
            "max": _float(max(medians)) if medians else None,
        },
    }
    path = grid[entered[grid] & np.isfinite(adverse[grid])]
    worst_path = path[np.argmin(adverse[path])] if len(path) else None
    result["paths"] = len(path)
    result["adverse"] = _float(adverse[worst_path]) if len(path) else None
    result["adverseStart"] = iso(p.dates[t[worst_path]]) if len(path) else None
    if len(valid):
        v = net[valid]
        result["stats"] = {
            "quantiles": [_float(x) for x in np.quantile(v, [0.1, 0.25, 0.5, 0.75, 0.9])],
            "positive": int((v > 0).sum()),
            "above": int((v > benchmark[valid]).sum()),
            "medianSpread": _float(np.median(v - benchmark[valid])),
            "medianStress": _float(np.median(stress[valid])),
            "worst": iso(p.dates[t[valid[np.argmin(v)]]]),
            "minimum": _float(np.min(v)),
        }
    return result


def read(db, state, symbol, h, years, band, similar):
    from .views import _price_window, _earlier_benchmark

    if symbol not in state["rows"] or h not in HORIZONS or years not in YEARS:
        raise ValueError("请核对证券和比较周期")
    m = state["market"]
    mk = MARKETS[m]
    bars, source = _price_window(db, state, symbol, full=True)
    index = db.series(m, mk.benchmark)
    through = int(state["asOf"].replace("-", ""))
    if bars is None or not len(bars) or index is None or not len(index):
        raise FeedError("本机没有足够的历史收盘记录")
    if bars[0, 0] < index[0, 0]:
        index = _earlier_benchmark(db, m, index, through)
    index = index[index[:, 0] <= through]
    if not len(index) or index[-1, 0] != through:
        raise FeedError("行情与基准日期不一致，请核对行情")
    # Include a sub-year warmup for ATR and the trend test. Never read beyond
    # the snapshot or rely on adjusted values outside the selected chart.
    cutoff = max(int(bars[0, 0]), _floor(through, years))
    first = max(0, int(np.searchsorted(index[:, 0], cutoff)) - 140)
    p = panel(mk, index[first:], {symbol: bars})
    return {
        "id": state["id"],
        "market": m,
        "symbol": symbol,
        "source": source,
        "benchmark": state["index"]["name"],
        **measure(p, h, years, band, similar),
    }
