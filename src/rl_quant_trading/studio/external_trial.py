"""Reproduce offline external-data comparisons without changing published rankings.

The input archives may have been revised. Report exact inputs and assumed delays,
and keep every comparison including null and adverse results. No network requests.
"""

from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path

import numpy as np

from . import (
    activity_signal as signal,
    activity_trial,
    economic_replay,
    economic_weight as economic,
    rate_archive,
    session_trial as trial,
)
from .engine import price_key
from .markets import MARKETS, iso
from .store import Store

CHOICES = ("macro", "activity", "both")


def _dump(x):
    return json.dumps(x, sort_keys=True, allow_nan=False, separators=(",", ":")).encode()


def _identity(p, member):
    digest = sha256(price_key(p).encode())
    for table in (member, p.constraints, p.turnover):
        if table is None:
            digest.update(b"none")
        else:
            a = np.ascontiguousarray(table)
            if a.dtype.hasobject:
                raise ValueError("行情限制或股票范围格式有误")
            digest.update(_dump((a.shape, str(a.dtype))))
            digest.update(a)
    return digest.hexdigest()


def _check_baselines(result):
    if len(result) != 2:
        return
    for h, windows in result["activity"]["windows"].items():
        for key, scope in windows.items():
            control = result["macro"]["windows"][h].get(key)
            if control is None:
                continue
            for field in ("sessions", "eligible", "seen"):
                if scope["pool"][field] != control["pool"][field]:
                    raise ValueError("两个试验的合格范围不同")
            for name in ("blend", "rolling"):
                for field in ("ic", "spread"):
                    if (
                        scope["pool"]["methods"][name][field]
                        != control["pool"]["methods"][name][field]
                    ):
                        raise ValueError("两个试验的原排序不一致")
            for current, other in zip(scope["offsets"], control["offsets"], strict=True):
                if any(current[k] != v for k, v in other.items() if k != "arms"):
                    raise ValueError("两个试验的资金起点不同")
                for account, rules in current["arms"].items():
                    for rule, sides in rules.items():
                        for name in ("blend", "rolling"):
                            if sides[name] != other["arms"][account][rule][name]:
                                raise ValueError("两个试验的量价结算不一致")


def evaluate(db, p, member, kind, *, funds=None, receipts=None, progress=None, check=None):
    if kind not in CHOICES:
        raise ValueError("未知外部资料")

    def step(h, key, offset):
        if progress and key and not offset:
            progress(f"{h} 日 · {key}")

    common = dict(funds=funds, receipts=receipts, step=step, check=check)
    m = p.market.code
    wide = member is None
    sources = {}
    report = {}
    ranks = None
    if kind in ("both", "macro"):
        archive = db.get(rate_archive.KEY, "global")
        if not archive or not archive.get("points"):
            raise ValueError("请先下载长期利率汇率档案")
        sources["macro"] = dict(
            through=archive["through"],
            sha256=sha256(_dump(archive)).hexdigest(),
            calendarLag=economic.LAGS,
        )
        if progress:
            progress("核对利率和汇率")
        builder = economic.collect(p, archive, member, progress=progress, check=check)
        report["macro"] = economic_replay.run(p, builder, wide, **common)
        ranks = {
            h: {key: rows[key] for key in ("blend", "rolling")}
            for h, rows in builder.boards.items()
        }
        del builder
    if kind in ("both", "activity"):
        if not ranks:
            ranks = trial.collect(p, member, progress=progress, check=check, price_only=True)
        cut = min(activity_trial.cuts(m, wide).values())
        eligible = [t for group in ranks.values() for t in group["blend"] if p.dates[t] >= cut]
        if not eligible:
            raise ValueError("没有可核对的量价信号")
        window = (min(eligible), max(eligible))
        if progress:
            progress("核对各期资金资料")
        tape = signal.inputs(db, p, window=window, progress=progress, check=check)
        files = {iso(t): v for t, v in zip(tape.dates, tape.signatures, strict=True)}
        sources["activity"] = dict(
            first=iso(tape.dates[0]),
            last=iso(tape.dates[-1]),
            reports=len(files),
            sha256=sha256(_dump(files)).hexdigest(),
            windowStartSha256=sha256(_dump(tape.first.tolist())).hexdigest(),
            observationPeriods=signal.WINDOW[m],
            tradingLag={k: signal.MIN_LAG[m] + v for k, v in signal.CLOCKS.items()},
        )
        report["activity"] = activity_trial.run(p, ranks, tape, wide, **common)
    _check_baselines(report)
    return dict(
        schema=1,
        market=m,
        through=iso(p.dates[-1]),
        wide=wide,
        priceAndMembership=_identity(p, member),
        sources=sources,
        studies=report,
    )


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="用本机行情和外部档案重算可比排名与组合，不写回推荐"
    )
    parser.add_argument("--root", type=Path, default=Path("data/studio"))
    parser.add_argument("--market", choices=MARKETS, required=True)
    parser.add_argument("--kind", choices=CHOICES, required=True)
    parser.add_argument("--wide", action="store_true", help="使用当前股票池，默认使用各期历史成分")
    parser.add_argument("--chart", type=Path, help="本机基准基金的历史原始 JSON")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.output.exists():
        parser.error("请指定新的结果文件")
    p, member = trial.rt.inputs(args.root, args.market, args.wide)
    db = Store(args.root)
    funds = trial.rank_controls.fund_bars(p, args.chart)
    books = {"base": None}
    if args.market == "us" and not args.wide:
        books["lag5"] = trial.exchange_exits.schedule(p, member, 5, Store(db.root / "history"))[0]
    result = evaluate(db, p, member, args.kind, funds=funds, receipts=books, progress=print)
    if args.chart:
        result["sources"]["fund"] = dict(sha256=sha256(args.chart.read_bytes()).hexdigest())
    buf = json.dumps(result, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf8") as stream:
        stream.write(buf)


if __name__ == "__main__":
    main()
