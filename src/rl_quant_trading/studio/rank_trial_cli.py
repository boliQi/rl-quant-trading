"""Shared local, create-only command for price-based ranking experiments."""

from __future__ import annotations

import argparse
import json
from hashlib import sha256
from pathlib import Path

from . import session_trial as trial
from .markets import MARKETS
from .store import Store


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
