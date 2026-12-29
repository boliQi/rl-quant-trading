"""Compare three rates/FX clocks with two unchanged price-only methods."""

import numpy as np

from . import economic_weight as eco
from . import session_trial as trial


def observations(p, h, boards, check=None):
    by_day = np.full((len(p.dates), len(eco.METHODS), 4), np.nan)
    coverage = np.zeros((len(p.dates), 2), np.int32)
    positions = np.empty(len(p.symbols), np.int32)
    for count, (t, cols) in enumerate(boards["blend"].items()):
        if check and count % 50 == 0:
            check()
        changes = trial.decompose(p, h, t, cols)[3]
        coverage[t] = len(cols), np.isfinite(changes).sum()
        previous = boards["rolling"][t]
        positions[cols] = np.arange(len(cols))
        for j, key in enumerate(eco.METHODS):
            ranked = boards[key][t]
            order = positions[ranked]
            if not np.array_equal(np.sort(order), np.arange(len(cols))) or not np.array_equal(
                cols[order], ranked
            ):
                raise ValueError("宏观对照的证券范围不同")
            *_, ic, spread = trial.rt.measure(order, changes[order])
            top = len(set(previous[:10]).intersection(ranked[:10]))
            match = len(set(previous[:5]).intersection(ranked[:5]))
            by_day[t, j] = (ic, spread, match, top)
    return by_day, coverage


def segment(p, h, b, first, by_day, coverage):
    times = np.flatnonzero((coverage[:, 0] > 0) & (np.arange(len(coverage)) >= first))
    if not len(times):
        raise ValueError("没有可比较的完整信号")
    period = slice(first, times[-1] + 1)
    values = by_day[period]
    eligible, seen = coverage[period].sum(axis=0)
    out = {"sessions": len(times), "eligible": int(eligible), "seen": int(seen), "methods": {}}
    for i, name in enumerate(eco.METHODS):
        result = out["methods"][name] = {}
        for k, field in enumerate(("ic", "spread")):
            x = values[:, i, k]
            result[field] = trial.summary(x, h)
            for j, control in enumerate(eco.METHODS):
                if j == i or control not in ("rolling", "blend", "priorYear"):
                    continue
                result[field + "Vs" + control.capitalize()] = trial.summary(x - values[:, j, k], h)
        result["overlap"] = by_day[times, i, 2:].mean(axis=0).tolist()
        if i:
            data = b.diagnostics[h][name][times]
            if not np.isfinite(data).all() or np.any(data[:, 2] >= p.dates[times]):
                raise ValueError("训练日期越界")
            result["used"] = float(data[:, 0].mean())
            result["effective"] = float(data[:, 1].mean())
        if name in eco.LAGS:
            complete = b.states[name][times] >= 0
            result["known"] = complete.mean(axis=0).tolist()
            result["allKnown"] = float(np.all(complete, axis=1).mean())
    return out


def run(p, b, wide, *, funds=None, receipts=None, step=None, observe=None, check=None):
    out = {}
    for h, boards in b.boards.items():
        if step:
            step(h, None, 0)
        by_day, coverage = observations(p, h, boards, check=check)
        if observe:
            observe(h, by_day, coverage)
        limits = trial.opening_limits(p, h, boards)
        bands = trial.lr.TradingBands(p)
        saved = {}
        periods = out[str(h)] = {}
        for key, cut in trial.rt.cuts(wide).items():
            eligible = np.flatnonzero((p.dates >= cut) & (coverage[:, 0] > 0))
            if not len(eligible) or eligible[0] + 2 * h > len(p.dates):
                raise ValueError("可比较的完整起点不足")
            first = int(eligible[0])
            pool = segment(p, h, b, first, by_day, coverage)
            rows = []
            for t in range(first, first + h):
                if step:
                    step(h, key, t - first)
                if t not in saved:
                    saved[t] = trial.phase(
                        p,
                        h,
                        boards,
                        limits,
                        bands,
                        t,
                        funds,
                        receipts or {"base": None},
                        check=check,
                    )
                rows.append(saved[t])
            periods[key] = {"pool": pool, "offsets": rows}
    return {
        "market": p.market.code,
        "wide": wide,
        "through": trial.iso(p.dates[-1]),
        "columns": list(trial.rank_controls.STATISTICS),
        "windows": out,
        "references": b.latest,
    }
