"""Price-only rank diagnostics. Standalone research, never modifies plans or scales."""

from __future__ import annotations

import argparse
import json
from dataclasses import replace
from pathlib import Path

import bottleneck as bn
import numpy as np

from . import experiments, long_range as lr
from .markets import HORIZONS, MARKETS, iso
from .rank_groups import GROUPS, MIN_COVER
from .validation import PICKS, TEST_START

PERIODS = ("gap", "session", "holding")
LOOKBACK = 252
REQUIRED = 200
BLOCKS = {5: 20, 63: 126}


def inputs(root, code, wide):
    """Use the same panels and train/test boundaries as the desktop experiment."""
    from .history_sources import read_inputs
    from .store import Store

    db = Store(root)
    if wide:
        state = db.latest(code)
        if not state or state["coverage"].get("provisional"):
            raise ValueError("请先核对收盘数据")
        return experiments.current_panel(db, state), None
    mode = "usplus" if code == "us" else "members"
    p, mask, _, _ = read_inputs(db, Store(db.root / "history"), code, mode)
    return p, mask


def capture(p, member):
    """Keep complete rankings using the original model's symbol-order tie break."""
    ranks = {h: {} for h in HORIZONS}

    def observe(h, days, columns, valid, scores, atr):
        if not np.all(np.isfinite(scores[valid])):
            raise ValueError("存在无效融合评分")
        order = lr._leaders(scores, valid, len(columns))
        for t, size, ids in zip(days, valid.sum(axis=1), order, strict=True):
            if t in ranks[h] or size < lr.POOL:
                raise ValueError("同日排名重复或样本不足")
            ranks[h][int(t)] = columns[ids[:size]].astype(np.int32)

    forecasts = (
        experiments.current_signals(p, observe_scores=observe)
        if member is None
        else lr.forecast(p, member, print, alternatives=True, observe_scores=observe)
    )
    for h, s in forecasts.items():
        if ranks[h].keys() != set(np.flatnonzero(s.ready)):
            raise ValueError("可用信号与排名日期不一致")
        for t, columns in ranks[h].items():
            if (
                len(columns) != s.count[t]
                or not np.array_equal(columns[:PICKS], s.top["blend"][t])
                or not np.array_equal(columns[PICKS : 2 * PICKS], s.reserve[t])
            ):
                raise ValueError("全池排名与原前二十名不一致")
    return forecasts, ranks


def _positive(a):
    return np.isfinite(a) & (a > 0)


def measure(order, moves):
    """Vector version of rank_groups.measure. Missing quotes never change deciles."""
    size = len(order)
    if size < GROUPS or len(moves) != size:
        raise ValueError("缺少对应的日内排名或变动")
    ok = np.isfinite(moves)
    group = np.arange(size) * GROUPS // size
    slots = np.bincount(group, minlength=GROUPS)
    counts = np.bincount(group[ok], minlength=GROUPS)
    totals = np.bincount(group[ok], weights=moves[ok], minlength=GROUPS)
    covered = counts >= MIN_COVER * slots
    means = np.divide(totals, counts, out=np.full(GROUPS, np.nan), where=covered)
    spread = means[0] - means[-1]
    ic = np.nan
    if ok.sum() >= MIN_COVER * size:
        y = bn.rankdata(np.round(moves[ok], 12))
        if np.ptp(y) > 0:
            # Valid positions are already in decreasing preference order.
            y -= (len(y) + 1) / 2
            x = (len(y) - 1) / 2 - np.arange(len(y))
            ic = (x @ y) / np.sqrt((x @ x) * (y @ y))
    return slots, counts, means, ic, spread


def history(p, h, ranks):
    """Signal-date arrays keep gaps in calendar order for both lookback and resampling."""
    n = len(p.dates)
    result = {
        period: {
            "ic": np.full(n, np.nan),
            "spread": np.full(n, np.nan),
            "means": np.full((n, GROUPS), np.nan),
            "slots": np.zeros((n, GROUPS), np.int32),
            "counts": np.zeros((n, GROUPS), np.int32),
        }
        for period in PERIODS
    }
    for t, cols in ranks.items():
        if t < 0 or t + h >= n:
            raise ValueError("要求一个完整的观察周期")
        if len(np.unique(cols)) != len(cols) or np.any((cols < 0) | (cols >= p.closes.shape[1])):
            raise ValueError("排名证券缺失或重复")
        opened = p.opens[t + 1, cols].astype(float)
        for period, start, end, at in (
            ("gap", p.closes[t, cols], opened, t),
            ("session", opened, p.closes[t + 1, cols], t + 1),
            ("holding", opened, p.closes[t + h, cols], t + h),
        ):
            ok = (
                _positive(start)
                & _positive(end)
                & _positive(p.volume[t + 1, cols])
                & _positive(p.volume[at, cols])
            )
            moves = np.full(len(cols), np.nan)
            moves[ok] = end[ok] / start[ok] - 1.0
            row = result[period]
            row["slots"][t], row["counts"][t], row["means"][t], row["ic"][t], row["spread"][t] = (
                measure(cols, moves)
            )
    return result


def decisions(ic, h, start):
    """At close t, the latest usable label is from signal t-h, never t-h+1."""
    if h not in HORIZONS or start < 0 or ic.ndim != 1:
        raise ValueError("无效的排名观察周期")
    right = np.arange(len(ic)) + 1 - h
    left = right - LOOKBACK
    lo, hi = np.maximum(left, 0), np.maximum(right, 0)
    valid = np.isfinite(ic)
    counts = np.r_[0, np.cumsum(valid)]
    sums = np.r_[0.0, np.cumsum(np.where(valid, ic, 0.0))]
    available = counts[hi] - counts[lo]
    fit = (left >= start) & (available >= REQUIRED)
    average = np.divide(sums[hi] - sums[lo], available, out=np.full(len(ic), np.nan), where=fit)
    return average, (average > 0).astype(float)


def interval(values, h):
    """Moving blocks include unobserved sessions and retain the original series length."""
    block = BLOCKS[h]
    valid = np.isfinite(values)
    if valid.sum() < 4 * block:
        return None
    n = len(values)
    k = (n + block - 1) // block
    rng = np.random.default_rng(569 + h)
    starts = rng.integers(n - block + 1, size=(2000, k))
    ends = starts + np.minimum(block, n - block * np.arange(k))
    total = np.r_[0.0, np.cumsum(np.where(valid, values, 0.0))]
    count = np.r_[0, np.cumsum(valid)]
    nums = (total[ends] - total[starts]).sum(axis=1)
    dens = (count[ends] - count[starts]).sum(axis=1)
    if np.any(dens == 0):
        return None
    return np.quantile(nums / dens, [0.025, 0.975]).tolist()


def _summary(x):
    valid = x[np.isfinite(x)]
    return {
        "n": len(valid),
        "mean": float(valid.mean()) if len(valid) else None,
        "median": float(np.median(valid)) if len(valid) else None,
        "positive": float(np.mean(valid > 0)) if len(valid) else None,
    }


def summarize(dates, sample, h, cut):
    rows = np.flatnonzero((dates >= cut) & (sample["slots"].sum(axis=1) > 0))
    if not len(rows):
        return None
    span = slice(rows[0], rows[-1] + 1)
    years = dates[span] // 10000
    output = {
        "first": iso(dates[rows[0]]),
        "last": iso(dates[rows[-1]]),
        "days": len(rows),
        "ranked": int(sample["slots"][span].sum()),
        "observed": int(sample["counts"][span].sum()),
        "groups": [_summary(v) for v in sample["means"][span].T],
    }
    for key in ("ic", "spread"):
        values = sample[key][span]
        output[key] = {
            **_summary(values),
            "interval": interval(values, h),
            "years": {str(y): _summary(values[years == y]) for y in np.unique(years)},
        }
    return output


def phases(p, s, h, ic, cut, bands):
    """Three paired arms. The matched constant weight is an ex-post diagnostic only."""
    ready = np.flatnonzero(s.ready)
    if not len(ready):
        return []
    mean, use = decisions(ic, h, int(ready[0]))
    starts = np.flatnonzero(s.ready & np.isfinite(mean) & (p.dates >= cut))
    if not len(starts):
        return []
    # run_phase's guard normally uses the rule ranking. Both arms require the same ten.
    same = replace(s, top={**s.top, "rule": s.top["blend"]})
    result = []
    for offset in range(h):
        t = int(starts[0]) + offset
        dates = np.arange(t, len(p.dates) - h, h)
        live = dates[s.ready[dates]]
        if not len(live):
            continue
        share = float(use[live].mean())
        pair = lr.run_phase(p, same, h, t, use, bands, arms=("blend", "guard"))
        fixed = lr.run_phase(p, same, h, t, np.full(len(p.dates), share), bands, arms=("guard",))
        result.append(
            {
                **{k: pair[k] for k in ("start", "end", "days", "cycles", "cashOnly")},
                "offset": offset,
                "share": share,
                "live": len(live),
                "yes": int(use[live].sum()),
                "notEnough": int(np.sum(~np.isfinite(mean[live]))),
                "stats": {
                    "all": pair["stats"]["blend"],
                    "timed": pair["stats"]["guard"],
                    "equal": fixed["stats"]["guard"],
                    "hold": pair["stats"]["hold"],
                },
            }
        )
    return result


def cuts(wide):
    return {"wide": TEST_START} if wide else {"full": 0, "2016": 20160101, "recent": 20230101}


def study(p, forecasts, ranks, wide, *, on_phases=None):
    bands = lr.TradingBands(p)
    output = {"market": p.market.code, "wide": wide, "through": iso(p.dates[-1]), "results": {}}
    for h, forecast in forecasts.items():
        series = history(p, h, ranks[h])
        ic = series["holding"]["ic"]
        trials = output["results"][str(h)] = {}
        for scope, cut in cuts(wide).items():
            rows = phases(p, forecast, h, ic, cut, bands)
            trial = {key: summarize(p.dates, data, h, cut) for key, data in series.items()}
            trial["phases"] = rows
            if on_phases and rows:
                on_phases(forecast, h, ic, bands, rows)
            trials[scope] = trial
    return output


def main():
    parser = argparse.ArgumentParser(description="复核全池排名、已到期排名择时与等额风险对照")
    parser.add_argument("--market", choices=MARKETS, required=True)
    parser.add_argument("--wide", action="store_true")
    parser.add_argument("--root", type=Path, default=Path("data/studio"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--settlements", action="store_true", help="附加美股并购到账敏感性")
    args = parser.parse_args()
    if args.output.exists():
        parser.error("请提供新的结果文件名")
    if args.settlements and (args.market != "us" or args.wide):
        parser.error("并购到账仅适用于美股历史成分")
    p, membership = inputs(args.root, args.market, args.wide)
    callback = None
    if args.settlements:
        from .exchange_exits import TimingStudy
        from .store import Store

        callback = TimingStudy(p, membership, Store(args.root / "history"))
    forecasts, ranks = capture(p, membership)
    output = study(p, forecasts, ranks, args.wide, on_phases=callback)
    if callback:
        output["deals"] = callback.deals
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf8") as handle:
        json.dump(output, handle, ensure_ascii=False, allow_nan=False)


if __name__ == "__main__":
    main()
