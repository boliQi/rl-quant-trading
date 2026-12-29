"""Cross-check two horizon rankings at a shared signal close."""

from __future__ import annotations

import argparse
import json
from hashlib import sha256
from pathlib import Path

import numpy as np

from . import rank_agreement as match, session_trial as trial
from .external_trial import _identity
from .markets import HORIZONS, MARKETS, iso
from .store import Store


def histories(p, ranks, *, check=None):
    """Rank today's intersection before observing either period's return."""
    short, long = [ranks[h]["blend"] for h in HORIZONS]
    days = sorted(set(short) & set(long))
    if not days:
        raise ValueError("没有双方均可比的排名日期")
    n = len(p.dates)
    counts = np.zeros((n, 3), np.int32)
    rho = np.full(n, np.nan)
    coverage = np.zeros((n, len(HORIZONS)), np.int32)
    curves = np.full((n, len(HORIZONS), len(match.METHODS), 4), np.nan)
    boards = {h: {k: {} for k in match.METHODS} for h in HORIZONS}
    for t in sorted(set(short) | set(long)):
        if not isinstance(t, (int, np.integer)) or t < 0 or t >= n:
            raise ValueError("排名日期无效")
        for i, board in enumerate((short, long)):
            if t in board:
                if t + HORIZONS[i] >= n or np.any(board[t] >= len(p.symbols)):
                    raise ValueError("持有区间尚未结束或证券越界")
                counts[t, i] = len(board[t])
    first = days[0]
    for j, t in enumerate(days):
        if check and j % 40 == 0:
            check()
        x, y = match.match(short[t], long[t])
        counts[t, 2] = len(x)
        if len(x) < 20:
            continue
        for i, (h, a, b) in enumerate(((5, x, y), (63, y, x))):
            options, cor = match.combine(a, b)
            if i and not np.isclose(cor, rho[t], atol=1e-12, rtol=0):
                raise ValueError("两个方向的相关系数不等")
            rho[t] = cor
            prices = trial.decompose(p, h, t, a)[3]
            coverage[t, i] = int(np.isfinite(prices).sum())
            idx = np.argsort(a)
            columns = a[idx]
            for slot, key in enumerate(match.METHODS):
                v = options[key]
                order = idx[np.searchsorted(columns, v)]
                _, _, _, ic, spread = trial.rt.measure(order, prices[order])
                curves[t, i, slot] = (ic, spread, np.sum(order[:5] < 5), np.sum(order[:10] < 10))
                boards[h][key][t] = v[:10].copy()
    return boards, curves, counts, coverage, rho, first, days[-1]


def segment(h, fields, start, stop):
    _, curves, counts, coverage, rho, _, _ = fields
    where = slice(start, stop + 1)
    counts = counts[where]
    rho = rho[where]
    ok = np.isfinite(rho)
    if not np.any(ok):
        raise ValueError("没有合格日")
    i = HORIZONS.index(h)
    out = dict(
        sessions=int(ok.sum()),
        eligible=int(counts[ok, 2].sum()),
        seen=int(coverage[where, i][ok].sum()),
        intersection=counts[ok].mean(axis=0).tolist(),
        dailyCorrelation=float(np.mean(rho[ok])),
        omitted=int((~ok).sum()),
        methods={},
    )
    raw = curves[where, i]
    for j, method in enumerate(match.METHODS):
        record = out["methods"][method] = {"overlap": raw[ok, j, 2:].mean(axis=0).tolist()}
        for k, label in enumerate(("ic", "spread")):
            x = raw[:, j, k]
            record[label] = trial.summary(x, h)
            if method == "agreement":
                for ctrl in ["blend", "other", "opposite"]:
                    record[label + "Vs" + ctrl.capitalize()] = trial.summary(
                        x - raw[:, match.METHODS.index(ctrl), k], h
                    )
    return out


def run(p, ranks, wide, *, funds=None, receipts=None, step=None, observe=None, check=None):
    fields = histories(p, ranks, check=check)
    boards, curves, counts, coverage, rho, begin, final = fields
    if observe:
        observe(curves, counts, coverage, rho)
    bounds = {}
    for i, h in enumerate(HORIZONS):
        slate = np.flatnonzero(counts[:, i] > 0)
        bounds[str(h)] = dict(
            first=iso(p.dates[slate[0]]),
            last=iso(p.dates[slate[-1]]),
            original=len(slate),
            leftOut=int(np.sum(~np.isfinite(rho[slate]))),
        )
    result = dict(
        market=p.market.code,
        wide=wide,
        through=iso(p.dates[-1]),
        columns=list(trial.rank_controls.STATISTICS),
        ranked=bounds,
        beginning=iso(p.dates[begin]),
        finish=iso(p.dates[final]),
        windows={},
    )
    for h, models in boards.items():
        # End on the same *signal* day. The shorter leg must not get extra signals.
        view = p.at(slice(0, final + h + 1))
        limits = trial.opening_limits(view, h, models)
        bands = trial.lr.TradingBands(view)
        saved = {}
        intervals = result["windows"][str(h)] = {}
        for key, cut in trial.rt.cuts(wide).items():
            if check:
                check()
            if step:
                step(h, key, 0)
            eligible = np.flatnonzero((p.dates >= cut) & (counts[:, 0] > 0) & (counts[:, 1] > 0))
            if not len(eligible) or eligible[0] + h - 1 > final:
                raise ValueError("缺少双方可比的完整起点")
            first = int(eligible[0])
            pool = segment(h, fields, first, final)
            rows = []
            for t in range(first, first + h):
                if step and t != first:
                    step(h, key, t - first)
                if t not in saved:
                    saved[t] = trial.phase(
                        view,
                        h,
                        models,
                        limits,
                        bands,
                        t,
                        funds,
                        receipts or {"base": None},
                        check=check,
                    )
                rows.append(saved[t])
            intervals[key] = dict(pool=pool, offsets=rows)
    return result


def evaluate(p, member, *, funds=None, receipts=None, progress=None, check=None):
    """All simulation outputs are local. Production scores are untouched."""

    def step(h, key, offset):
        if progress and not offset:
            progress(f"{h} 日 · {key}")

    ranks = trial.collect(p, member, price_only=True, progress=progress, check=check)
    result = run(p, ranks, member is None, funds=funds, receipts=receipts, step=step, check=check)
    result.update(panel=_identity(p, member), schema=1)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description="比较两个持有期的同日排名，不改写推荐")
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


if __name__ == "__main__":
    main()
