"""Does selecting one price rank each January survive changes in dates and universe?

This is an offline experiment. Compare decisions based on *completed* preceding
calendar years. The dashboard's frozen validation window is never refit here.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

from .experiments import SCENARIOS, SCOPES, current_panel, current_signals
from .history_sources import read_inputs
from .long_range import METHODS, Signals, TradingBands, forecast, run_phase
from .markets import MARKETS, iso
from .store import Store

LOOKBACK_YEARS = 3
ARMS = ("blend", "annual", "paused")


def decisions(panel, signals, horizon, *, check=None):
    """Train only through the last session of the preceding year; never include a pending label."""
    starts = np.flatnonzero(signals.ready)
    if not len(starts):
        return {}
    first = int(panel.dates[starts[0]] // 10000) + 1 + LOOKBACK_YEARS
    final = int(panel.dates[-1] // 10000)
    minimum = max(4, 252 // horizon)
    schedule = {}
    for year in range(first, final + 1):
        lo, hi = map(
            int,
            panel.dates.searchsorted([(year - LOOKBACK_YEARS) * 10000 + 101, year * 10000 + 101]),
        )
        if hi - lo < 2 * horizon:
            continue
        history = panel.at(slice(0, hi))
        bands = TradingBands(history)
        phases = []
        for offset in range(horizon):
            if check:
                check()
            row = run_phase(history, signals, horizon, lo + offset, None, bands, arms=METHODS)
            if row is None or row["days"] < 365 or row["cycles"] - row["cashOnly"] < minimum:
                break
            phases.append(row)
        if len(phases) != horizon:
            continue
        latest = max(row["end"] for row in phases)
        if latest >= f"{year}-01-01":
            raise ValueError("年度选择使用了未到期的结果")
        stats = {}
        for method in METHODS:
            excess = [
                row["stats"][method]["stressAnnual"] - row["stats"]["hold"]["annual"]
                for row in phases
            ]
            if not np.all(np.isfinite(excess)):
                raise ValueError("年度选择出现无效年化数据")
            stats[method] = {
                "q25": float(np.quantile(excess, 0.25)),
                "median": float(np.median(excess)),
                "locked": max(p["stats"][method]["lockedWeight"] for p in phases),
            }
        winner = max(METHODS, key=lambda k: (stats[k]["q25"], stats[k]["median"], k == "blend"))
        schedule[year] = {
            "method": winner,
            "active": stats[winner]["q25"] > 0,
            "from": iso(panel.dates[lo]),
            "through": latest,
            "minimumCycles": min(p["cycles"] - p["cashOnly"] for p in phases),
            "stats": stats,
        }
    return schedule


def apply_decisions(panel, signals, schedule):
    """The *signal* year controls the entire position, even if its exit is in January."""
    chosen = np.full_like(signals.top["blend"], -1)
    ranges = np.full_like(signals.atr["blend"], np.nan)
    annual = np.zeros_like(signals.ready)
    paused = np.zeros_like(annual)
    years = panel.dates // 10000
    for year, decision in schedule.items():
        if decision["through"] >= f"{year}-01-01":
            raise ValueError("年度选择时间无效")
        mask = (years == year) & signals.ready
        method = decision["method"]
        if method not in METHODS:
            raise ValueError("年度方法不明")
        chosen[mask] = signals.top[method][mask]
        ranges[mask] = signals.atr[method][mask]
        annual[mask] = True
        paused[mask] = decision["active"]
    if np.any(chosen[annual] < 0):
        raise ValueError("缺少年度排名")
    return {
        "blend": signals,
        "annual": Signals(signals.count, annual, {"annual": chosen}, [], {"annual": ranges}),
        "paused": Signals(signals.count, paused, {"paused": chosen}, [], {"paused": ranges}),
    }


def replay(panel, signals, schedule, horizon, scope, *, check=None):
    if not schedule:
        return {}
    policies = apply_decisions(panel, signals, schedule)
    since = max(SCOPES[scope], min(schedule) * 10000 + 101)
    starts = np.flatnonzero(signals.ready & (panel.dates >= since))
    if not len(starts) or starts[0] + 2 * horizon > len(panel.dates):
        return {}
    start = int(starts[0])
    bands = TradingBands(panel)
    output = {}
    for key, (picks, conditional) in SCENARIOS.items():
        results = output[key] = []
        for offset in range(horizon):
            if check:
                check()
            legs = {
                name: run_phase(
                    panel,
                    path,
                    horizon,
                    start + offset,
                    None,
                    bands,
                    arms=(name,),
                    conditional=conditional,
                    picks=picks,
                )
                for name, path in policies.items()
            }
            reference = legs["blend"]
            for leg in legs.values():
                if (
                    any(leg[k] != reference[k] for k in ("start", "end", "cycles", "days"))
                    or leg["stats"]["hold"] != reference["stats"]["hold"]
                ):
                    raise ValueError("年度对照的交易日期不一致")
            results.append(
                {
                    "start": reference["start"],
                    "end": reference["end"],
                    "cycles": reference["cycles"],
                    "days": reference["days"],
                    "hold": reference["stats"]["hold"],
                    "methods": {
                        k: {**v["stats"][k], "active": v["cycles"] - v["cashOnly"]}
                        for k, v in legs.items()
                    },
                }
            )
    return output


def run(db, market, *, progress=None):
    mode = "usplus" if market == "us" else "members"
    panel, mask, _, _ = read_inputs(db, Store(db.root / "history"), market, mode)
    forecasts = forecast(panel, mask, progress)
    schedules = {h: decisions(panel, s, h) for h, s in forecasts.items()}
    results = {
        scope: {h: replay(panel, s, schedules[h], h, scope) for h, s in forecasts.items()}
        for scope in ("full", "recent")
    }
    del panel, mask, forecasts
    live = current_panel(db, db.latest(market))
    results["wide"] = {
        h: replay(live, s, schedules[h], h, "wide") for h, s in current_signals(live).items()
    }
    return {"market": market, "schedule": schedules, "scopes": results}


def omit_peak(returns, benchmark, years):
    """Delete one *relative* peak from both sides. Do not re-optimize any signal."""
    r, b = np.asarray(returns, float), np.asarray(benchmark, float)
    if (
        r.shape != b.shape
        or r.shape != (len(years),)
        or len(years) < 3
        or not np.isfinite(r).all()
        or not np.isfinite(b).all()
        or min(r.min(), b.min()) <= -1
    ):
        raise ValueError("至少需要三个完整的同期年度记录")
    strategy, index = np.log1p(r), np.log1p(b)
    peak = int(np.argmax(strategy - index))

    def annual(series):
        return float(np.expm1(series.mean()))

    return {
        "peak": int(years[peak]),
        "all": annual(strategy),
        "hold": annual(index),
        "rest": annual(np.delete(strategy, peak)),
        "restHold": annual(np.delete(index, peak)),
    }


def complete_years(panel, signals, *, check=None):
    """Use the intersection of full calendar years for every 63-day offset."""
    from dataclasses import replace
    from .timing import STRESS

    horizon = 63
    starts = np.flatnonzero(signals.ready)
    if not len(starts) or starts[0] + 2 * horizon > len(panel.dates):
        raise ValueError("没有足够的完整持有期")
    first = int(starts[0])
    stress_cost = panel.market.cost_bps + round(10000 * STRESS)
    stress = replace(panel, market=replace(panel.market, cost_bps=stress_cost))
    bands = TradingBands(panel)
    methods = tuple(signals.top)
    scales = np.ones(len(panel.dates))
    detail = []
    complete = None
    for start in range(first, first + horizon):
        if check:
            check()
        line = run_phase(
            stress, signals, horizon, start, scales, bands, arms=methods, picks=10, detail=True
        )
        years = line["years"]
        eligible = {
            t["year"]
            for t in years[1:-1]
            if t["days"] >= 180 and t["from"][5:7] == "01" and t["through"][5:7] == "12"
        }
        complete = eligible if complete is None else complete.intersection(eligible)
        detail.append(
            {
                "start": line["start"],
                "end": line["end"],
                "stress": {k: line["stats"][k]["annual"] for k in methods},
                "calendar": {
                    t["year"]: {k: t[k]["net"] for k in (*methods, "hold")} for t in years
                },
            }
        )
    calendar = sorted(complete or [])
    if len(calendar) < 3 or np.any(np.diff(calendar) != 1):
        raise ValueError("三个完整年度不足或年份不连续")
    for row in detail:
        row["calendar"] = {yr: row["calendar"][yr] for yr in calendar}
        series = {k: [v[k] for v in row["calendar"].values()] for k in (*methods, "hold")}
        row["methods"] = {k: omit_peak(series[k], series["hold"], calendar) for k in methods}
    return dict(years=calendar, cost=stress_cost, phases=detail)


def main():
    parser = argparse.ArgumentParser(description="按年复核历史成分量价排序")
    parser.add_argument("--root", type=Path, default=Path("data/studio"))
    parser.add_argument("--market", choices=tuple(MARKETS), required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--complete-years", action="store_true", help="对各方法分别去掉相对指数最强的一年"
    )
    args = parser.parse_args()
    db = Store(args.root)
    if args.complete_years:
        mode = "usplus" if args.market == "us" else "members"
        p, mask, _, _ = read_inputs(db, Store(db.root / "history"), args.market, mode)
        report = complete_years(p, forecast(p, mask, print, alternatives=True)[63])
        report["market"] = args.market
    else:
        report = run(db, args.market, progress=print)
    args.output.parent.mkdir(exist_ok=True, parents=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, allow_nan=False), encoding="utf8")


if __name__ == "__main__":
    main()
