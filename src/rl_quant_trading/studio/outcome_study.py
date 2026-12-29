"""Research on winning more often versus earning more, isolated from live plans."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from . import exchange_exits, rank_controls, rank_timing, risk_match
from . import session_trial as trial, sorting_jobs as jobs
from . import target_capture, target_measure, target_model as model
from .markets import HORIZONS, MARKETS, iso
from .store import Store

KEY = "outcome_study_v1"
TARGETS = {"joint": ("blend", "rolling"), "matched": ("blend", "joint")}


def run(p, ranks, wide, *, funds=None, receipts=None, step=None, check=None):
    """Both hypotheses use the exact same predictions and position ledger."""
    exposure = risk_match.exposures(p)
    windows = {}
    for h in HORIZONS:
        if step:
            step(h, None, 0)
        ref = {"blend": ranks.blend[h], "rolling": ranks.rolling[h]}
        windows[str(h)] = target_measure.run(
            p,
            h,
            wide,
            ranks.forecasts[h],
            ref,
            exposure,
            funds=funds,
            receipts=receipts,
            check=check,
            step=step,
        )
    return {
        "market": p.market.code,
        "wide": wide,
        "through": iso(p.dates[-1]),
        "columns": list(rank_controls.STATISTICS),
        "windows": windows,
        "fits": {str(h): list(rows.values()) for h, rows in ranks.fits.items()},
    }


def _positive(values):
    return all(v["mean"] is not None and v["mean"] > 0 for v in values)


def _positive_bounds(values):
    return all(v.get("interval") and v["interval"][0] > 0 for v in values)


def checks(raw, name, scope, books):
    pair = raw["leaders"][name]["common"]
    full = scope == "full"
    extra = {}
    if name == "joint":
        estimates = raw["pool"]["estimates"][name]
        scores = list(estimates["improvement"].values())
        extra["loss"] = _positive(scores)
        extra["lossBounds"] = _positive_bounds(scores) if full else None
    else:
        extra["payoff"] = bool(pair and _positive([pair["net"]]))
        extra["tail"] = bool(pair and pair["tested"]["tail"] + jobs.TOL >= pair["control"]["tail"])
    observations = [pair["hit"]] if pair else []
    if pair and name == "matched":
        observations.append(pair["net"])
    return {
        **extra,
        "rate": bool(pair and _positive([pair["hit"]])),
        "bounds": bool(pair and _positive_bounds(observations)) if full else None,
        **{
            k: all(all(v["targets"][name]["checks"].values()) for v in cases.values())
            for k, cases in books.items()
        },
    }


def compare(rows, key, case):
    result = {}
    targets = result["targets"] = {}
    for name, controls in TARGETS.items():
        measures = jobs.compare(rows, key, case, model.ORDERS, name, controls)
        result["methods"] = measures.pop("methods")
        targets[name] = measures
    return result


def summarize(raw, h, scope, keys):
    rows = jobs.offsets(raw, h, keys)
    if set(raw["leaders"]) != set(model.ORDERS) or not raw["pool"]["days"]:
        raise ValueError("前五检验或概率检验不完整")
    if any(v["total"] != raw["pool"]["eligible"] * 5 for v in raw["leaders"].values()):
        raise ValueError("前五与全池使用的日期不一致")
    books = {k: {c: compare(rows, k, c) for c in trial.ACCOUNTS} for k in keys}
    return {
        "start": min(v["start"] for v in rows),
        "end": max(v["end"] for v in rows),
        "first": raw["first"],
        "last": raw["last"],
        "pool": raw["pool"],
        "leaders": raw["leaders"],
        "arms": books,
        "checks": {name: checks(raw, name, scope, books) for name in TARGETS},
        "offsets": rows,
    }


def scope_data(raw, state):
    out = jobs.scope_data(raw, state, summarize)
    for k in out:
        for h, case in out[k]["tests"].items():
            fits = {v["split"]: v for v in raw["fits"][h]}
            valid = sorted(key for key in fits if case["first"][:4] <= key[:4] <= case["last"][:4])
            if raw["wide"]:
                valid = sorted(fits)
            if (
                not valid
                or len(fits) != len(raw["fits"][h])
                or any(fits[s]["lastLabel"] >= s for s in valid)
            ):
                raise ValueError("未能核实训练样本在检验前到期")
            case["fits"] = [fits[s] for s in valid]
    return out


def report(state, scopes, note=""):
    passed = {
        str(h): {
            name: all(
                key in scopes
                and not scopes[key]["retained"]
                and scopes[key]["asOf"] == state["asOf"]
                and all(
                    v is not False for v in scopes[key]["tests"][str(h)]["checks"][name].values()
                )
                for key in jobs.WINDOWS
            )
            for name in TARGETS
        }
        for h in HORIZONS
    }
    return jobs.report(state, scopes, passed, note)


def read(db, state):
    return jobs.read(db, state, KEY)


def _replay(*args):
    return jobs.replay(
        *args, collect=target_capture.collect, run=run, title="训练双条件模型与原量价对照"
    )


def build(db, state, client, tick):
    return jobs.build(
        db,
        state,
        client,
        tick,
        study_key=KEY,
        compute=_replay,
        unpack=scope_data,
        make_report=report,
    )


def main():
    parser = argparse.ArgumentParser(description="检验扣费为正且跑赢指数的概率与组合收益")
    parser.add_argument("--market", choices=MARKETS, required=True)
    parser.add_argument("--root", type=Path, default=Path("data/studio"))
    parser.add_argument("--wide", action="store_true")
    parser.add_argument("--chart", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("请指定新的结果文件")
    p, member = rank_timing.inputs(args.root, args.market, args.wide)
    funds = rank_controls.fund_bars(p, args.chart)
    books = {"base": None}
    if args.market == "us" and not args.wide:
        books["lag5"] = exchange_exits.schedule(p, member, 5, Store(args.root / "history"))[0]
    ranks = target_capture.collect(p, member, progress=print)
    result = run(p, ranks, args.wide, funds=funds, receipts=books)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf8") as stream:
        json.dump(result, stream, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


if __name__ == "__main__":
    main()
