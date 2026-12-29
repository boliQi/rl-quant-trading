"""Paired holding-interval sensitivity on the same as-of signals and price windows."""

from __future__ import annotations

import argparse
import json
from dataclasses import replace
from pathlib import Path

import numpy as np

from .experiments import SCOPES, current_panel, current_signals
from .history_sources import read_inputs
from .long_range import TradingBands, forecast, run_phase
from .markets import iso
from .store import Store

INTERVALS = {5: (5, 10, 20), 63: (63, 126)}


class InsufficientInterval(ValueError):
    """The base ranking experiment can still be reported for shorter samples."""


def paired(p, signal, scope, h, picks, bands, *, check=None):
    """Vary only the holding interval. Never annualize a subyear sample."""
    periods = INTERVALS[h]
    stride = periods[-1]
    available = np.flatnonzero(signal.ready & (p.dates >= SCOPES[scope]))
    if not len(available) or int(available[0]) + 2 * stride > len(p.dates):
        raise InsufficientInterval("没有覆盖全部起点的完整持有期")
    rows = []
    for start in range(int(available[0]), int(available[0]) + stride):
        if check:
            check()
        steps = (len(p.dates) - 1 - start) // stride
        end = start + stride * steps
        panel = p.at(slice(0, end + 1))
        # Keep trading bands, suspensions, delayed sales and cash constraints intact.
        # Removing the fee in a second account also recomputes the investable NAV.
        no_fees = replace(panel, market=replace(panel.market, cost_bps=0))
        cases = {}
        for period in periods:
            result = run_phase(
                panel, signal, period, start, None, bands, arms=("blend",), picks=picks
            )
            if not result or result["days"] < 365:
                raise InsufficientInterval("短于一年，不计算换股间隔年化对照")
            if result["end"] != iso(p.dates[end]) or result["cycles"] * period != end - start:
                raise ValueError("配对区间不一致")
            if period == h:
                row = {
                    "start": result["start"],
                    "entry": iso(p.dates[start + 1]),
                    "end": result["end"],
                    "days": result["days"],
                    "hold": result["stats"]["hold"]["annual"],
                    "methods": cases,
                }
            elif result["stats"]["hold"]["annual"] != row["hold"]:
                raise ValueError("不同间隔应使用同一持有指数区间")
            gross = run_phase(
                no_fees, signal, period, start, None, bands, arms=("blend",), picks=picks
            )
            cases[str(period)] = dict(
                result["stats"]["blend"],
                active=result["cycles"] - result["cashOnly"],
                grossAnnual=gross["stats"]["blend"]["annual"],
                syncedAnnual=result["stats"]["index"]["annual"],
            )
        rows.append(row)
    return rows


def compare(p, signals, scope, progress=None, *, check=None):
    bands = TradingBands(p)
    result = {}
    for h in INTERVALS:
        result[str(h)] = {}
        for case, count in [("five", 5), ("ten", 10)]:
            if progress:
                progress(scope, h, case)
            result[str(h)][case] = paired(p, signals[h], scope, h, count, bands, check=check)
    return result


def summarize(tests):
    """Keep paired differences and actual sample sizes. Overlapping starts are not votes."""
    out = {}
    for h, cases in tests.items():
        periods = INTERVALS[int(h)]
        labels = {str(k) for k in periods}
        out[h] = {}
        for key, rows in cases.items():
            if len(rows) != periods[-1] or any(
                set(r["methods"]) != labels or r["days"] < 365 for r in rows
            ):
                raise ValueError("换股间隔对照缺起点、周期或完整年份")
            hold = np.array([r["hold"] for r in rows])

            def values(period, metric):
                return np.array([r["methods"][period][metric] for r in rows])

            baseline = values(h, "stressAnnual")
            free = values(h, "grossAnnual")
            sync = values(h, "syncedAnnual")
            methods = {}
            for period in map(str, periods):
                stress = values(period, "stressAnnual")
                hard = values(period, "hardAnnual")
                active = values(period, "active")
                # Arithmetic means add exactly across the paired counterfactuals.
                # The residual includes stock-specific gaps and changed fills.
                delta = stress - baseline
                gross = values(period, "grossAnnual") - free
                gaps = values(period, "syncedAnnual") - sync
                methods[period] = {
                    "annual": float(np.median(values(period, "annual"))),
                    "stress": float(np.median(stress)),
                    "hard": float(np.median(hard)),
                    "worst": float(values(period, "drawdown").min()),
                    "difference": float(np.median(stress - baseline)),
                    "wins": int((stress > baseline).sum()),
                    "indexWins": int((stress > hold).sum()),
                    "hardWins": int((hard > hold).sum()),
                    "least": int(active.min()),
                    "most": int(active.max()),
                    "effects": {
                        "total": float(delta.mean()),
                        "fees": float((delta - gross).mean()),
                        "marketGaps": float(gaps.mean()),
                        "other": float((gross - gaps).mean()),
                        "grossWins": int((gross > 0).sum()),
                    },
                }
            out[h][key] = {
                "count": len(rows),
                "first": rows[0]["entry"],
                "end": max(r["end"] for r in rows),
                "hold": float(np.median(hold)),
                "methods": methods,
            }
    return out


def main():
    parser = argparse.ArgumentParser(description="在相同起止日期调节融合排序的持有期")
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
        "scopes": {k: compare(p, signals, k, print) for k in keys},
    }
    args.output.parent.mkdir(exist_ok=True, parents=True)
    args.output.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False), encoding="utf8")


if __name__ == "__main__":
    main()
