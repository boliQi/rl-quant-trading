"""Shared local, create-only command for price-based ranking experiments."""

from __future__ import annotations

import argparse
import json
from hashlib import sha256
from pathlib import Path

import numpy as np

from . import session_trial as trial
from .markets import MARKETS, iso
from .store import Store


def replay(
    p,
    ranks,
    wide,
    *,
    histories,
    section,
    configuration,
    funds=None,
    receipts=None,
    step=None,
    observe=None,
    check=None,
):
    """Use exactly the same eligibility, trading limits and complete offsets across trials."""
    out = {}
    for h, reference in ranks.items():
        if step:
            step(h, None, 0)
        boards, by_day, extra, counts = histories(p, h, reference, wide, check=check)
        if observe:
            observe(h, by_day, extra, counts)
        limits = trial.opening_limits(p, h, boards)
        bands = trial.lr.TradingBands(p)
        saved = {}
        periods = out[str(h)] = {}
        for key, cut in trial.rt.cuts(wide).items():
            eligible = np.flatnonzero((p.dates >= cut) & (counts[:, 0] > 0))
            if not len(eligible) or eligible[0] + 2 * h > len(p.dates):
                raise ValueError("可比较的完整起点不足")
            first = int(eligible[0])
            pool = section(h, by_day, extra, counts, first)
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
        "configuration": configuration,
        "wide": wide,
        "through": iso(p.dates[-1]),
        "columns": list(trial.rank_controls.STATISTICS),
        "windows": out,
    }


def run(argv, description, evaluate):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--root", type=Path, default=Path("data/studio"))
    parser.add_argument("--market", choices=MARKETS, required=True)
    parser.add_argument("--wide", action="store_true", help="使用当前股票池，默认按各期历史成分")
    parser.add_argument("--chart", type=Path, help="基准基金的原始 JSON 文件")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.output.exists():
        parser.error("请指定新的结果文件")
    p, member = trial.rt.inputs(args.root, args.market, args.wide)
    funds = trial.rank_controls.fund_bars(p, args.chart)
    books = {"base": None}
    if args.market == "us" and not args.wide:
        books["lag5"] = trial.exchange_exits.schedule(p, member, 5, Store(args.root / "history"))[0]
    result = evaluate(p, member, funds=funds, receipts=books, progress=print)
    if args.chart:
        result["fundSha256"] = sha256(args.chart.read_bytes()).hexdigest()
    buf = json.dumps(result, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf8") as stream:
        stream.write(buf)
