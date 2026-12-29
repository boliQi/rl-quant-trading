"""Diagnostic only. Compare a price screen with its own universe and simple random lists."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np

from .experiments import SCENARIOS, SCOPES, current_panel, current_signals
from .factors import rolling, shift
from .history_sources import read_inputs
from .long_range import Signals, TradingBands, _leaders, forecast, run_phase
from .markets import HORIZONS, iso
from .store import Store
from .validation import PICKS

SEED = 20261229
DRAWS = 31
ARMS = ("blend", "screened")


def _mask(h, atr, vol, trend, r5, r1=None, r63=None, relative60=None):
    """The price-only subset of the live blockers, without rounded display fields."""
    if h not in HORIZONS:
        raise ValueError("周期无效")
    good = (
        np.isfinite(atr)
        & np.isfinite(vol)
        & np.isfinite(trend)
        & np.isfinite(r5)
        & (atr <= (0.065 if h == 5 else 0.075))
        & (vol <= 0.9)
        & (r5 < 0.25)
        & (trend <= 0.25)
    )
    if h == 5:
        return good & np.isfinite(r1) & (r1 < 0.095) & (r5 >= -0.09) & (trend >= -0.06)
    return good & np.isfinite(r63) & np.isfinite(relative60) & (r63 >= -0.10) & (relative60 >= 0.9)


def _labels(arm, count):
    return [arm + str(i) for i in range(count)]


def _sample(cohort, rng, count):
    """Draw five names per path from the signal date. Unoccupied places remain cash."""
    out = np.full((count, 5), -1, dtype=np.int32)
    size = min(5, len(cohort))
    if size:
        for row in out:
            row[:size] = rng.choice(cohort, size, replace=False)
    return out


class PriceScreen:
    def __init__(self, p, *, draws=DRAWS):
        if not 1 <= draws <= DRAWS:
            raise ValueError("抽样路径数量超出范围")
        self.draws = draws
        self.p = p
        self.market_id = {"cn": 1, "hk": 2, "us": 3}[p.market.code]
        self.groups = {k: _labels(k, draws) for k in ARMS}
        self.signals = {}
        n = len(p.dates)
        for h in HORIZONS:
            signals = Signals.empty(n)
            signals.atr = {"screened": np.full((n, PICKS), np.nan, np.float32)}
            signals.top = {"screened": np.full((n, PICKS), -1, np.int32)}
            for paths in self.groups.values():
                for path in paths:
                    signals.top[path] = np.full((n, 5), -1, np.int32)
            self.signals[h] = signals
        self.ma20 = rolling(p.closes, 20, minimum=17)
        self.ma60 = rolling(p.closes, 60, minimum=57)
        with np.errstate(invalid="ignore", divide="ignore"):
            ret = p.closes / shift(p.closes, 1) - 1
        self.vol = rolling(ret, 20, "std", 16) * np.sqrt(252)

    def gate(self, h, positions, cols, atr):
        t = positions[:, None]
        c = self.p.closes[t, cols]
        with np.errstate(invalid="ignore", divide="ignore"):
            return _mask(
                h,
                atr,
                self.vol[t, cols],
                c / self.ma20[t, cols] - 1,
                c / self.p.closes[t - 5, cols] - 1,
                r1=c / self.p.closes[t - 1, cols] - 1 if h == 5 else None,
                r63=c / self.p.closes[t - 63, cols] - 1 if h == 63 else None,
                relative60=c / self.ma60[t, cols] if h == 63 else None,
            )

    def observe(self, h, positions, cols, valid, blend, atr):
        if not len(positions):
            return
        if np.min(positions) < 126 or valid.shape != blend.shape or valid.shape != atr.shape:
            raise ValueError("缺少价格筛选所需的当时样本")
        signals = self.signals[h]
        good = valid & self.gate(h, positions, cols, atr)
        chosen = _leaders(blend, good)
        ok = np.take_along_axis(good, chosen, axis=1)
        signals.top["screened"][positions] = np.where(ok, cols[chosen], -1)
        signals.atr["screened"][positions] = np.where(
            ok, np.take_along_axis(atr, chosen, axis=1), np.nan
        )
        signals.count[positions] = good.sum(axis=1)
        signals.ready[positions] = True
        for i, t in enumerate(positions):
            for stream, (arm, mask) in enumerate((("blend", valid), ("screened", good))):
                pool = cols[mask[i]]
                rng = np.random.default_rng([SEED, self.market_id, h, int(self.p.dates[t]), stream])
                for name, row in zip(self.groups[arm], _sample(pool, rng, self.draws)):
                    signals.top[name][t] = row

    def attach(self, source):
        for h, baseline in source.items():
            trial = self.signals[h]
            if not np.array_equal(trial.ready, baseline.ready) or baseline.atr is None:
                raise ValueError("价格筛选与原始排序日期不一致")
            trial.top["blend"] = baseline.top["blend"]
            trial.atr["blend"] = baseline.atr["blend"]

    def evaluate(self, scope, progress=None):
        p = self.p
        bands = TradingBands(p)
        tests = {}
        for h, trial in self.signals.items():
            starts = np.flatnonzero(trial.ready & (p.dates >= SCOPES[scope]))
            if not len(starts) or starts[0] + 2 * h > len(p.dates) or "blend" not in trial.top:
                raise ValueError("缺少完整对照周期")
            cases = tests[str(h)] = {}
            for key, (picks, conditional) in SCENARIOS.items():
                if progress:
                    progress(scope, h, key)
                arms = list(ARMS)
                if key == "five":
                    for names in self.groups.values():
                        arms.extend(names)
                rows = []
                for offset in range(h):
                    begin = int(starts[0]) + offset
                    row = run_phase(
                        p,
                        trial,
                        h,
                        begin,
                        None,
                        bands,
                        arms=arms,
                        conditional=conditional,
                        picks=picks,
                    )
                    if key == "five":
                        for method, names in self.groups.items():
                            controls = [row["stats"].pop(n) for n in names]
                            row["stats"][method]["randomStress"] = [
                                v["stressAnnual"] for v in controls
                            ]
                            row["stats"][method]["randomHard"] = [v["hardAnnual"] for v in controls]
                    seq = np.arange(begin, len(p.dates) - h, h)
                    row["vacant"] = int(
                        np.maximum(0, picks - trial.count[seq[trial.ready[seq]]]).sum()
                    )
                    rows.append(row)
                cases[key] = rows
        return tests


def run(db, market, *, wide=False, progress=None, draws=DRAWS):
    if wide:
        state = db.latest(market)
        if not state or state["coverage"].get("provisional"):
            raise ValueError("请先完成最新收盘研究")
        p = current_panel(db, state)
        member = None
    else:
        mode = "usplus" if market == "us" else "members"
        p, member, _, _ = read_inputs(db, Store(db.root / "history"), market, mode)
    check = PriceScreen(p, draws=draws)
    base = (
        current_signals(p, observe_scores=check.observe)
        if wide
        else forecast(p, member, progress, observe_scores=check.observe)
    )
    check.attach(base)
    scopes = ("wide",) if wide else ("full", "recent")
    return {
        "market": market,
        "cost": p.market.cost_bps,
        "asOf": iso(p.dates[-1]),
        "symbols": len(p.symbols),
        "seed": SEED,
        "draws": draws,
        "scopes": {s: check.evaluate(s, progress) for s in scopes},
    }


def main():
    parser = argparse.ArgumentParser(
        description="按当时可见价格和波动筛选，复核前五相对同池抽样的差异"
    )
    parser.add_argument("--root", type=Path, default=Path("data/studio"))
    parser.add_argument("--market", required=True, choices=["cn", "hk", "us"])
    parser.add_argument("--wide", action="store_true", help="当前池的 2025 年以来对照")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    result = run(Store(args.root), args.market, wide=args.wide, progress=print)
    args.output.parent.mkdir(exist_ok=True, parents=True)
    args.output.write_text(
        json.dumps(result, ensure_ascii=False, allow_nan=False), encoding="utf-8"
    )


if __name__ == "__main__":
    main()
