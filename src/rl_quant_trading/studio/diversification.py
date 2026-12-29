"""Trailing pair risk and a diagnostic reordering of already ranked securities."""

from __future__ import annotations

import argparse
import json
from dataclasses import replace
from pathlib import Path

import numpy as np

from .portfolio import HIGH_CORRELATION, LOOKBACK, MIN_PAIRS


def correlations(closes):
    """Pairwise complete adjacent returns, including at most the last 126 sessions."""
    window = closes[-LOOKBACK - 1 :].astype(float)
    with np.errstate(divide="ignore", invalid="ignore"):
        moves = window[1:] / window[:-1] - 1
    ok = np.isfinite(moves) & (window[1:] > 0) & (window[:-1] > 0)
    valid = ok.astype(float)
    x = np.where(ok, moves, 0.0)
    count = valid.T @ valid
    # Sum each column only where the other member has observations, too.
    sx = x.T @ valid
    safe = np.maximum(1, count)
    var = np.maximum(0.0, (x * x).T @ valid - sx * sx / safe)
    cov = x.T @ x - sx * sx.T / safe
    usable = (count >= MIN_PAIRS) & (var > 1e-18 * safe) & (var.T > 1e-18 * safe)
    with np.errstate(divide="ignore", invalid="ignore"):
        rho = cov / np.sqrt(var * var.T)
    return np.where(usable, np.clip(rho, -1, 1), np.nan), count.astype(int)


def describe(closes, symbols):
    """Compact read-only diagnostics for a single list, including observation-only names."""
    values, count = correlations(closes)
    return {
        "sessions": LOOKBACK,
        "minimum": MIN_PAIRS,
        "threshold": HIGH_CORRELATION,
        "pairs": [
            {
                "a": symbols[i],
                "b": symbols[j],
                "days": int(count[i, j]),
                "rho": round(float(values[i, j]), 4) if np.isfinite(values[i, j]) else None,
                "high": bool(values[i, j] >= HIGH_CORRELATION),
            }
            for i in range(len(symbols))
            for j in range(i)
        ],
    }


def choose(rho, slots=5):
    selected, deferred = [], []
    for i in range(len(rho)):
        if selected and (rho[i, selected] >= HIGH_CORRELATION).any():
            deferred.append(i)
        else:
            selected.append(i)
        if len(selected) == slots:
            break
    return (selected + deferred)[:slots]


def _counts(rho, positions):
    i, j = np.triu_indices(len(positions), 1)
    v = rho[positions[i], positions[j]]
    return np.array([np.sum(v >= HIGH_CORRELATION), np.isnan(v).sum()])


def _ranked(panel, signal):
    base = signal.top["blend"]
    alternative = base.copy()
    stats = np.zeros((len(base), 6), np.int32)
    for t in np.flatnonzero(signal.ready):
        ids = base[t, :10]
        if len(set(ids)) != 10 or (ids < 0).any():
            raise ValueError("量价前十名不完整")
        rho, _ = correlations(panel.closes[max(t - LOOKBACK, 0) : t + 1, ids])
        pos = np.asarray(choose(rho))
        alternative[t, :5] = ids[pos]
        stats[t, :2] = _counts(rho, np.arange(5))
        stats[t, 2:4] = _counts(rho, pos)
        stats[t, 4] = int((pos >= 5).sum())
        stats[t, 5] = int(stats[t, 4] > 0)
    return replace(signal, top={"blend": base, "spread": alternative}, atr=None), stats


def compare(p, signals, scopes, progress=None):
    from .experiments import SCOPES
    from .long_range import TradingBands, run_phase

    bands = TradingBands(p)
    output = {k: {} for k in scopes}
    for h, source in signals.items():
        if progress:
            progress(h)
        signal, stats = _ranked(p, source)
        for scope in scopes:
            ready = np.flatnonzero(signal.ready & (p.dates >= SCOPES[scope]))
            if not len(ready) or int(ready[0]) + 2 * h > len(p.dates):
                raise ValueError("没有足够的相关性观察期")
            rows = output[scope][str(h)] = []
            for offset in range(h):
                start = int(ready[0]) + offset
                result = run_phase(
                    p, signal, h, start, None, bands, arms=("blend", "spread"), picks=5
                )
                live = signal.ready[start : len(p.dates) - h : h]
                totals = stats[start : len(p.dates) - h : h].sum(axis=0)
                rows.append(dict(result, eligible=int(live.sum()), pairs=totals.tolist()))
    return output


def summarize(rows):
    def values(method, field):
        return np.array([r["stats"][method][field] for r in rows], dtype=float)

    if not rows or any(r["days"] < 365 for r in rows):
        raise ValueError("观察长度不足一年")
    fee = values("blend", "stressAnnual")
    net = values("spread", "stressAnnual")
    hold = values("hold", "annual")
    observations = sum(r["eligible"] for r in rows)
    pairs = np.asarray([r["pairs"] for r in rows]).sum(axis=0).tolist()
    return dict(
        observations=observations,
        before=pairs[0],
        missing=pairs[1],
        after=pairs[2],
        unresolved=pairs[3],
        replaced=pairs[4],
        changed=pairs[5],
        count=len(rows),
        gain=float(np.median(net - fee)),
        wins=int((net > fee).sum()),
        indexWins=int((net > hold).sum()),
        original=float(np.median(fee)),
        spread=float(np.median(net)),
        hold=float(np.median(hold)),
        baseWorst=float(values("blend", "drawdown").min()),
        worst=float(values("spread", "drawdown").min()),
    )


def main():
    from .experiments import current_panel, current_signals
    from .history_sources import read_inputs
    from .long_range import forecast
    from .markets import iso
    from .store import Store

    parser = argparse.ArgumentParser(description="对比融合前五与避开高相关候选的表现")
    parser.add_argument("--root", type=Path, default=Path("data/studio"))
    parser.add_argument("--market", choices=["cn", "hk", "us"], required=True)
    parser.add_argument("--wide", action="store_true")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    db = Store(args.root)
    if args.wide:
        state = db.latest(args.market)
        if not state or state["coverage"].get("provisional"):
            raise ValueError("请先核对收盘数据")
        p = current_panel(db, state)
        signals = current_signals(p)
        keys = ("wide",)
    else:
        mode = "usplus" if args.market == "us" else "members"
        p, member, _, _ = read_inputs(db, Store(db.root / "history"), args.market, mode)
        signals = forecast(p, member, print)
        keys = ("full", "recent")
    data = {
        "market": args.market,
        "asOf": iso(p.dates[-1]),
        "cost": p.market.cost_bps,
        "scopes": compare(p, signals, keys, print),
    }
    args.output.parent.mkdir(exist_ok=True, parents=True)
    args.output.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False), encoding="utf8")


if __name__ == "__main__":
    main()
