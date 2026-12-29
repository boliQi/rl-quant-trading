"""Independent comparison of scheduled closes and sales after an invalidating close."""

from __future__ import annotations

import argparse
from dataclasses import dataclass, replace
import json
from pathlib import Path

import numpy as np

from .experiments import REFERENCE, SCOPES
from .long_range import TradingBands, run_phase
from .timing import INVALID_DISTANCE, OPEN_WINDOWS

ARM = "review"


@dataclass
class Review:
    """Measure exit gaps and subsequent recoveries without using them to decide the sale."""

    entries: int = 0
    broken: int = 0
    blocked: int = 0
    sold: int = 0
    below: int = 0
    paired: int = 0
    recovered: int = 0
    avoided: int = 0
    saved: float = 0.0
    missed: float = 0.0

    def __call__(self, p, bands, t, h, chosen, atr):
        """Return zero-based positions of execution opens in the h-session path."""
        self.entries += len(chosen)
        distance = INVALID_DISTANCE[h] - OPEN_WINDOWS[h][0]
        start = p.closes[t, chosen].astype(float)
        floor = start * (1 - distance * np.maximum(atr.astype(float), 0.003))
        if not np.all(np.isfinite(floor)):
            raise ValueError("缺少期初失效线")
        visible = p.closes[t + 1 : t + h, chosen]
        triggers = np.isfinite(visible) & (visible < floor)
        exits = {}
        for j in np.flatnonzero(triggers.any(axis=0)):
            self.broken += 1
            s = chosen[j]
            first = t + 2 + int(np.argmax(triggers[:, j]))
            for d in range(first, t + h + 1):
                if not bands.sell_open(p, d, s):
                    if d == first:
                        self.blocked += 1
                    continue
                px = float(p.opens[d, s])
                exits[int(j)] = d - (t + 1)
                self.sold += 1
                self.below += int(px < floor[j])
                break
        # Evaluate only after every exit decision is fixed. A blocked terminal
        # close is not a tradeable alternative for the event-level comparison.
        for j, offset in exits.items():
            s = chosen[j]
            if bands.exit(p, t + h, s):
                self.paired += 1
                px = float(p.opens[t + 1 + offset, s])
                diff = (px - float(p.closes[t + h, s])) / float(p.opens[t + 1, s])
                if diff > 0:
                    self.avoided += 1
                    self.saved += diff
                elif diff < 0:
                    self.recovered += 1
                    self.missed -= diff
        return exits


def compare(p, signals, scopes, progress=None, *, check=None):
    """Reset both accounts to cash. Only the exit instruction differs."""
    bands = TradingBands(p)
    out = {}
    for scope in scopes:
        out[scope] = {}
        for h, src in signals.items():
            if progress:
                progress(scope, h, "review")
            if src.atr is None:
                raise ValueError("没有入场区间")
            start = np.flatnonzero(src.ready & (p.dates >= SCOPES[scope]))
            if not len(start) or start[0] + 2 * h > len(p.dates):
                raise ValueError("没有足够的完整持有期")
            trial = replace(
                src,
                top={k: src.top[REFERENCE] for k in (REFERENCE, ARM)},
                atr={k: src.atr[REFERENCE] for k in (REFERENCE, ARM)},
            )
            out[scope][str(h)] = rows = []
            for offset in range(h):
                if check:
                    check()
                monitor = Review()
                result = run_phase(
                    p,
                    trial,
                    h,
                    int(start[0]) + offset,
                    None,
                    bands,
                    arms=(REFERENCE, ARM),
                    conditional=True,
                    picks=5,
                    exit_rules={ARM: monitor},
                )
                if monitor.entries != result["stats"][ARM]["entries"]:
                    raise ValueError("复核的交易笔数不匹配")
                rows.append({**result, "events": vars(monitor)})
    return out


def summarize(rows):
    def values(key, field):
        return np.array([r["stats"][key][field] for r in rows], float)

    def med(key, field):
        return float(np.median(values(key, field)))

    events = {k: sum(r["events"][k] for r in rows) for k in vars(Review())}
    if not events["sold"] <= events["broken"] <= events["entries"]:
        raise ValueError("失效线复核记录不完整")
    delta = values(ARM, "stressAnnual") - values(REFERENCE, "stressAnnual")
    return dict(
        n=len(rows),
        minCycles=min(r["cycles"] for r in rows),
        events=events,
        before=med(REFERENCE, "stressAnnual"),
        after=med(ARM, "stressAnnual"),
        baseDrawdown=float(values(REFERENCE, "drawdown").min()),
        drawdown=float(values(ARM, "drawdown").min()),
        baseHard=med(REFERENCE, "hardAnnual"),
        hard=med(ARM, "hardAnnual"),
        edge=float(np.median(delta)),
        better=int(np.sum(delta > 0)),
        beats=int(np.sum(values(ARM, "stressAnnual") > values("hold", "annual"))),
        hold=med("hold", "annual"),
    )


def main():
    from .experiments import current_panel, current_signals
    from .history_sources import read_inputs
    from .long_range import forecast
    from .markets import iso
    from .store import Store

    parser = argparse.ArgumentParser(description="复核收盘跌破失效线后提前退出与到期退出")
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
