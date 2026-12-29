"""Test delayed public activity reports against frozen price-only orderings."""

from __future__ import annotations

import numpy as np
import bottleneck as bn

from . import activity_signal as signal, session_trial as trial
from .markets import iso
from .rank_groups import MIN_COVER

EXTERNAL = signal.METHODS[2:]


def cuts(code, wide):
    if wide:
        return trial.rt.cuts(True)
    result = {"2018": 20181001, "recent": 20230101}
    if code == "hk":
        result["full"] = 0
    return result


def _factor_ic(x, y):
    available = np.isfinite(x)
    valid = available & np.isfinite(y)
    if valid.sum() < max(2, MIN_COVER * available.sum()):
        return np.nan
    a = bn.rankdata(x[valid])
    b = bn.rankdata(np.round(y[valid], 12))
    a -= a.mean()
    b -= b.mean()
    scale = np.sqrt((a @ a) * (b @ b))
    return (a @ b) / scale if scale > 0 else np.nan


def histories(p, h, reference, tape, wide, *, check=None):
    start = min(cuts(p.market.code, wide).values())
    originals = reference["blend"]
    comparisons = {name: {} for name in signal.METHODS}
    values = np.full((len(p.dates), len(signal.METHODS), 5), np.nan)
    counts = np.zeros((len(p.dates), 2 + len(EXTERNAL)), np.int32)
    positions = np.zeros(len(p.symbols), np.int32)
    for j, (t, ref) in enumerate(originals.items()):
        if p.dates[t] < start:
            continue
        if check and j % 100 == 0:
            check()
        moves = trial.decompose(p, h, t, ref)[3]
        positions[ref] = np.arange(len(ref))
        counts[t, :2] = (len(ref), np.isfinite(moves).sum())
        for k, name in enumerate(signal.METHODS):
            raw = np.nan
            if name in EXTERNAL:
                x = tape.values(p.dates, t, name)
                ranked, n = signal.reorder(ref, x)
                counts[t, k] = n
                if signal.sufficient(n, len(ref)):
                    raw = _factor_ic(x[ref], moves)
                if not np.all((ranked == ref) | np.isfinite(x[ref])):
                    raise ValueError("缺少资料的股票名次不能改变")
            else:
                ranked = reference[name][t]
            order = positions[ranked]
            if not np.array_equal(np.sort(order), np.arange(len(ref))) or not np.array_equal(
                ref[order], ranked
            ):
                raise ValueError("原始候选范围与对照不一致")
            _, _, _, ic, spread = trial.rt.measure(order, moves[order])
            values[t, k] = (ic, spread, np.sum(order[:5] < 5), np.sum(order[:10] < 10), raw)
            comparisons[name][t] = ranked[:10]
    return comparisons, values, counts


def segment(h, values, counts, first):
    hits = np.flatnonzero(counts[:, 0] > 0)
    ix = slice(first, hits[-1] + 1)
    stats = values[ix]
    size = counts[ix]
    ok = size[:, 0] > 0
    result = {
        "sessions": int(ok.sum()),
        "eligible": int(size[:, 0].sum()),
        "seen": int(size[:, 1].sum()),
        "methods": {},
    }
    for k, name in enumerate(signal.METHODS):
        s = result["methods"][name] = dict(
            ic=trial.summary(stats[:, k, 0], h), spread=trial.summary(stats[:, k, 1], h)
        )
        s["overlap"] = stats[ok, k, 2:4].mean(axis=0).tolist()
        if name not in EXTERNAL:
            continue
        enabled = ok & signal.sufficient(size[:, k], size[:, 0])
        s["usable"] = int(size[:, k].sum())
        s["enabled"] = int(enabled.sum())
        s["raw"] = trial.summary(stats[:, k, 4], h)
        s["allDays"] = trial.summary(stats[:, k, 0] - stats[:, 0, 0], h)
        s["onEligible"] = trial.summary(np.where(enabled, stats[:, k, 0], np.nan), h)
        for ctrl in ("blend", "opposite", "older"):
            j = signal.METHODS.index(ctrl)
            if ctrl == name:
                continue
            matched = enabled if j == 0 else enabled & signal.sufficient(size[:, j], size[:, 0])
            delta = stats[:, k, 0] - stats[:, j, 0]
            s["vs" + ctrl.capitalize()] = trial.summary(np.where(matched, delta, np.nan), h)
    return result


def run(p, ranks, tape, wide, *, funds=None, receipts=None, step=None, observe=None, check=None):
    if tape.market != p.market.code or tape.changes.shape[1] != len(p.symbols):
        raise ValueError("证券或市场范围不同")
    out = {}
    for h, reference in ranks.items():
        if step:
            step(h, None, 0)
        boards, by_day, counts = histories(p, h, reference, tape, wide, check=check)
        if observe:
            observe(h, by_day, counts)
        limits = trial.opening_limits(p, h, boards)
        bands = trial.lr.TradingBands(p)
        saved = {}
        periods = out[str(h)] = {}
        for key, cut in cuts(p.market.code, wide).items():
            eligible = np.flatnonzero((p.dates >= cut) & (counts[:, 0] > 0))
            if not len(eligible) or eligible[0] + 2 * h > len(p.dates):
                raise ValueError("可比较的完整起点不足")
            first = int(eligible[0])
            pool = segment(h, by_day, counts, first)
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
        "through": iso(p.dates[-1]),
        "columns": list(trial.rank_controls.STATISTICS),
        "windows": out,
    }
