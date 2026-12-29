"""Offline paired test of dated financial information added to the blended price rank.

Every portfolio uses the exact same dates, membership mask and trading bands. The
signal hook sees only the eligible cross-section, never a future return. This
module has no write path to a plan, a portfolio budget or the daily price cache.
"""

from __future__ import annotations

import argparse
import json
from datetime import date, timedelta
from pathlib import Path

import numpy as np

from . import evidence_archive
from .experiments import REFERENCE, SCENARIOS, SCOPES, current_panel, current_signals
from .history_sources import read_inputs
from .long_range import PICKS, Signals, TradingBands, _leaders, forecast, run_phase
from .long_reports import eligible_records
from .markets import HORIZONS, iso
from .ranking import WEIGHTS
from .report_check import MAX_AGE, REQUIRED, cross_section, dated_panel
from .store import Store

ADDITIONS = ("quality", "growth", "both")


class FilingTest:
    """Archive and selected top tens. No full history of per-name scores is needed."""

    def __init__(self, panel, records):
        self.dates = panel.dates
        self.symbols = panel.symbols
        self.records = sorted(records, key=lambda r: r[1]["period"])
        self.periods = np.array([r[1]["period"] for r in self.records], dtype="U10")
        self.coverage = {h: np.zeros(len(self.dates)) for h in HORIZONS}
        self.top = {
            h: {name: np.full((len(self.dates), PICKS), -1, np.int32) for name in ADDITIONS}
            for h in HORIZONS
        }

        self.growth_volatility = np.full((len(self.dates), PICKS), np.nan, np.float32)

    def observe(self, h, positions, cols, valid, blend, atr):
        if not self.records or not len(positions):
            return
        dates = self.dates[positions]
        start = date.fromisoformat(iso(dates[0])) - timedelta(days=MAX_AGE)
        lo, hi = np.searchsorted(self.periods, [str(start), iso(dates[-1])])
        if lo >= hi:
            return
        names = [self.symbols[i] for i in cols]
        usable, quality, growth = cross_section(
            dated_panel(dates, names, self.records[lo:hi]), valid
        )
        ratio = usable.sum(axis=1) / np.maximum(1, valid.sum(axis=1))
        self.coverage[h][positions] = ratio
        ok = ratio >= REQUIRED
        if not ok.any():
            return
        q = WEIGHTS[h]["quality"] / 100
        g = WEIGHTS[h]["growth"] / 100
        for key, a, b in (("quality", q, 0), ("growth", 0, g), ("both", q, g)):
            score = (1 - a - b) * blend[ok] + a * quality[ok] + b * growth[ok]
            allowed = valid[ok]
            if not np.all(np.isfinite(score[allowed])) or (allowed.sum(axis=1) < PICKS).any():
                raise ValueError("财报比较缺少有效排序")
            picks = _leaders(score, allowed)
            self.top[h][key][positions[ok]] = cols[picks]
            if h == 63 and key == "growth":
                self.growth_volatility[positions[ok]] = np.take_along_axis(atr[ok], picks, axis=1)

    def evaluate(self, panel, forecasts, scope, *, check=None):
        bands = TradingBands(panel)
        out = {}
        for h, f in forecasts.items():
            eligible = f.ready & (self.dates >= SCOPES[scope])
            selected = eligible & (self.coverage[h] >= REQUIRED)
            positions = np.flatnonzero(selected)
            minimum = max(4, 252 // h)
            result = out[str(h)] = {
                "seen": int(eligible.sum()),
                "included": int(selected.sum()),
                "coverage": float(self.coverage[h][eligible].mean()) if eligible.any() else None,
                "includedCoverage": float(self.coverage[h][selected].mean())
                if len(positions)
                else None,
                "minimum": minimum,
                "sufficient": False,
                "phases": [],
            }
            if not len(positions):
                continue
            result.update(first=iso(self.dates[positions[0]]), last=iso(self.dates[positions[-1]]))
            top = {REFERENCE: f.top[REFERENCE], **self.top[h]}
            if any((t[selected] < 0).any() for t in top.values()):
                raise ValueError("财报比较缺少共同日期的名单")
            signals = Signals(f.count, selected, top, [])
            for offset in range(h):
                if check:
                    check()
                phase = run_phase(
                    panel, signals, h, int(positions[0]) + offset, None, bands, arms=tuple(top)
                )
                if phase is not None:
                    result["phases"].append(phase)
            result["sufficient"] = len(result["phases"]) == h and all(
                t["cycles"] - t["cashOnly"] >= minimum and t["days"] >= 365
                for t in result["phases"]
            )
        return out

    def growth_eras(self, panel, forecast, wide, *, check=None):
        """Reset at each boundary, and drop every position that would exit in a later era."""
        h = 63
        eras = (
            [("wide", SCOPES["wide"], 99991231)]
            if wide
            else [
                ("early", 20110101, 20161231),
                ("middle", 20170101, 20221231),
                ("recent", SCOPES["recent"], 99991231),
            ]
        )
        result = {}
        for name, start, stop in eras:
            end = int(self.dates.searchsorted(stop, side="right"))
            ready = forecast.ready & (self.coverage[h] >= REQUIRED) & (self.dates >= start)
            ready[max(0, end - h) :] = False
            active = np.flatnonzero(ready)
            if not len(active):
                result[name] = {}
                continue
            p = panel.at(slice(0, end))
            bands = TradingBands(p)
            signals = Signals(
                forecast.count[:end],
                ready[:end],
                {REFERENCE: forecast.top[REFERENCE][:end], "growth": self.top[h]["growth"][:end]},
                [],
                {REFERENCE: forecast.atr[REFERENCE][:end], "growth": self.growth_volatility[:end]},
            )
            trials = result[name] = {}
            for key, (picks, conditional) in SCENARIOS.items():
                phases = trials[key] = []
                for offset in range(h):
                    if check:
                        check()
                    phase = run_phase(
                        p,
                        signals,
                        h,
                        int(active[0]) + offset,
                        None,
                        bands,
                        arms=tuple(signals.top),
                        conditional=conditional,
                        picks=picks,
                    )
                    if phase is not None:
                        phases.append(phase)
        return result


def run(db, market, *, wide=False, vendor=False, progress=None, eras=False, check=None, state=None):
    if eras and (market != "us" or vendor):
        raise ValueError("分年代复核适用于美股 SEC 档案")
    if market not in {"cn", "hk", "us"} or (market == "hk" and vendor):
        raise ValueError("缺少可逐期核对的财报档案")
    if state is None:
        state = db.latest(market)
    if not state or state["market"] != market:
        raise ValueError("请先更新该市场")
    tape = Store(db.root / "history")
    if wide:
        panel = current_panel(db, state)
        mask = None
    else:
        panel, mask, _, _ = read_inputs(db, tape, market, "members")
    if vendor:
        records = eligible_records(db, market, panel.symbols)
        source = "东方财富 · 含披露日期的财务指标"
    else:
        info = tape.get(evidence_archive.BOOK, market)
        if not info:
            raise ValueError("请先导入带披露日期的历史财报档案")
        source = info["source"]
        records = evidence_archive.records(
            tape, market, state["rows"], panel.symbols, date.fromisoformat(iso(panel.dates[-1]))
        )
    test = FilingTest(panel, records)
    out = {
        "market": market,
        "asOf": iso(panel.dates[-1]),
        "symbols": len(panel.symbols),
        "source": source,
        "records": len(test.records),
        "required": REQUIRED,
        "costBps": panel.market.cost_bps,
        "weights": {str(h): {k: WEIGHTS[h][k] for k in ("quality", "growth")} for h in HORIZONS},
    }
    if not test.records:
        raise ValueError("该范围缺少有日期的财报，无法比较")
    if wide:
        forecasts = current_signals(panel, observe_scores=test.observe, check=check)
        scopes = ("wide",)
    else:
        forecasts = forecast(panel, mask, progress, observe_scores=test.observe)
        scopes = ("full", "recent")
    out["scopes"] = {key: test.evaluate(panel, forecasts, key, check=check) for key in scopes}
    if eras:
        out["eras"] = test.growth_eras(panel, forecasts[63], wide, check=check)
    return out


KEY = "filing_experiment_v1"


def summarize(result):
    """Summarize paired differences at matching offsets. Short samples stay cumulative."""
    scopes = {}
    for key, periods in result["scopes"].items():
        scope = scopes[key] = {
            "asOf": result["asOf"],
            "symbols": result["symbols"],
            "records": result["records"],
            "periods": {},
        }
        for h, data in periods.items():
            phases = data["phases"]
            stats = scope["periods"][h] = {k: v for k, v in data.items() if k != "phases"}
            stats["methods"] = {}
            if not phases:
                continue
            size = len(phases)
            annual = data["sufficient"]
            fee = "stressAnnual" if annual else "stress"
            net = "annual" if annual else "net"
            reference = np.array([r["stats"][REFERENCE][fee] for r in phases])
            index = np.array([r["stats"]["hold"][net] for r in phases])
            stats.update(
                end=max(r["end"] for r in phases),
                count=size,
                hold=float(np.median(index)),
                least=min(r["cycles"] - r["cashOnly"] for r in phases),
                most=max(r["cycles"] - r["cashOnly"] for r in phases),
            )
            for k in (REFERENCE, *ADDITIONS):
                rows = [p["stats"][k] for p in phases]
                stress = np.array([r[fee] for r in rows])
                stats["methods"][k] = {
                    "net": float(np.median([r[net] for r in rows])),
                    "stress": float(np.median(stress)),
                    "difference": float(np.median(stress - reference)),
                    "wins": int((stress > reference).sum()),
                    "indexWins": int((stress > index).sum()),
                    "worst": min(r["drawdown"] for r in rows),
                }
    for name, scenarios in result.get("eras", {}).items():
        scope = scopes["wide" if name == "wide" else "full"]
        periods = scope.setdefault("eras", {})
        for key, phases in scenarios.items():
            if len(phases) != 63 or any(
                r["days"] < 365 or r["cycles"] - r["cashOnly"] < 4 for r in phases
            ):
                continue

            def values(arm, metric="stressAnnual"):
                return np.array([p["stats"][arm][metric] for p in phases])

            reference = values(REFERENCE)
            growth = values("growth")
            periods.setdefault(name, {})[key] = {
                "start": phases[0]["start"],
                "end": max(x["end"] for x in phases),
                "blend": float(np.median(reference)),
                "growth": float(np.median(growth)),
                "difference": float(np.median(growth - reference)),
                "wins": int((growth > reference).sum()),
                "indexWins": int((growth > values("hold", "annual")).sum()),
                "hold": float(np.median(values("hold", "annual"))),
                "drawdown": float(min(values("growth", "drawdown"))),
                "referenceDrawdown": float(min(values(REFERENCE, "drawdown"))),
            }
    return scopes


def report(state, scopes, archive, note=""):
    from .markets import MARKETS, stamp
    from .timing import STRESS

    m = state["market"]
    return {
        "created": stamp(),
        "version": state["id"],
        "asOf": state["asOf"],
        "priceKey": state.get("priceKey"),
        "source": archive["source"],
        "built": archive.get("built"),
        "through": archive["to"],
        "note": note,
        "cost": MARKETS[m].cost_bps,
        "extra": round(STRESS * 10000),
        "required": REQUIRED,
        "weights": {str(h): {k: WEIGHTS[h][k] for k in ("quality", "growth")} for h in HORIZONS},
        "scopes": scopes,
    }


def read(db, state):
    m = state["market"]
    saved = db.get(KEY, m)
    if not saved:
        return None
    same = (
        (saved["priceKey"] == state["priceKey"])
        if state.get("priceKey")
        else saved["version"] == state["id"]
    )
    archive = db.root / "history"
    latest = (
        Store(archive).get(evidence_archive.BOOK, m)
        if (archive / "workspace.db").is_file()
        else None
    )
    return {
        **{k: v for k, v in saved.items() if k not in {"priceKey", "built"}},
        "stale": not same
        or saved["asOf"] != state["asOf"]
        or not latest
        or saved.get("built") != latest.get("built"),
    }


def build(db, state, client, tick):
    """Keep the last dated constituent evaluation when only the live universe advances."""
    from .net import FeedError

    m = state["market"]
    root = db.root / "history"
    info = Store(root).get(evidence_archive.BOOK, m) if (root / "workspace.db").is_file() else None
    if not info:
        raise FeedError("当前市场尚未导入带披露日期的财报档案")

    def training(year, *_):
        client.check()
        tick(
            f"历史财报 · 训练至 {year} 年",
            0,
            1,
            min(94, 42 + 52 * max(0, year - 1994) / max(1, int(state["asOf"][:4]) - 1994)),
        )

    client.check()
    tick("按可见日期核对当前股票池财报", 0, 1, 5)
    note = ""
    try:
        scopes = summarize(run(db, m, wide=True, eras=m == "us", check=client.check, state=state))
        client.check()
        tick("核对历史成分和当期报告", 0, 1, 41)
        try:
            old = run(db, m, progress=training, eras=m == "us", check=client.check, state=state)
        except FeedError as exc:
            client.check()
            previous = db.get(KEY, m, default={})
            if previous.get("built") == info.get("built"):
                for k in ("full", "recent"):
                    saved = previous.get("scopes", {}).get(k)
                    if saved and saved["asOf"] <= state["asOf"]:
                        scopes[k] = saved
            note = str(exc) + (
                "，历史成分沿用原检验。" if "full" in scopes else "，仅检验当前股票池。"
            )
        else:
            scopes.update(summarize(old))
    except ValueError as exc:
        raise FeedError(str(exc)) from exc
    client.check()
    if state["id"] != db.latest(m, version_only=True):
        raise FeedError("行情版本已变化，保留原财报对照")
    item = report(state, scopes, info, note)
    tick("保存财报增量结果", 1, 1, 99)
    client.check()
    db.put(KEY, m, item)
    return item


def main():
    parser = argparse.ArgumentParser(description="历史可见财报与融合量价的配对试验")
    parser.add_argument("--root", type=Path, default=Path("data/studio"))
    parser.add_argument("--market", required=True, choices=["cn", "hk", "us"])
    parser.add_argument("--vendor", action="store_true", help="单独测试供应商分区（仅 A 股和美股）")
    parser.add_argument("--eras", action="store_true", help="按年代和开盘条件复核美股长期增长因子")
    parser.add_argument("--wide", action="store_true", help="仅测试当前股票池")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = run(
        Store(args.root),
        args.market,
        wide=args.wide,
        vendor=args.vendor,
        progress=print,
        eras=args.eras,
    )
    args.output.parent.mkdir(exist_ok=True, parents=True)
    args.output.write_text(json.dumps(result, ensure_ascii=False, allow_nan=False), encoding="utf8")


if __name__ == "__main__":
    main()
