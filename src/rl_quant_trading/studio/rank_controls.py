"""Test whether a five-stock ranking survives same-day turnover and volatility controls.

Nothing here writes a desktop record. The simulations use archived price features
and the same next-open account as the other standalone research commands.
"""

from __future__ import annotations

import argparse
from datetime import date
import json
from pathlib import Path

import bottleneck as bn
import numpy as np

from . import exchange_exits, fund_comparison, long_range as lr, rank_timing
from .markets import MARKETS, iso

SEED = 20261229
DRAWS = 199
SLOTS = 5
NEIGHBORS = 5
MARKET_NUMBER = {"cn": 1, "hk": 2, "us": 3}
MEASURES = ("volatility", "turnover")
STATISTICS = ("net", "stress", "zero", "drawdown", "unresolved", "entered", "credited")


def features(p, t, cols):
    """Cross-sectional percentiles of trailing 20-session volatility and traded value."""
    if not 20 <= t < len(p.dates):
        raise ValueError("需要信号日及此前二十天的行情")
    span = slice(t - 19, t + 1)
    closes = p.closes[t - 20 : t + 1, cols].astype(float)
    valid = np.isfinite(closes) & (closes > 0)
    daily = (
        np.divide(
            closes[1:],
            closes[:-1],
            out=np.full_like(closes[1:], np.nan),
            where=valid[1:] & valid[:-1],
        )
        - 1
    )
    turnover = (
        p.turnover[span, cols]
        if p.turnover is not None
        else p.raw[span, cols].astype(float) * p.volume[span, cols]
    )
    if (np.isfinite(daily).sum(axis=0) < 16).any() or (
        np.isfinite(turnover).sum(axis=0) < 16
    ).any():
        raise ValueError("合格股票的历史波动或成交额样本不足")
    vol = bn.nanstd(daily, axis=0, ddof=1)
    amount = bn.nanmedian(turnover, axis=0)
    if not np.isfinite(vol).all() or not np.isfinite(amount).all():
        raise ValueError("波动或成交额异常")
    return (np.stack((bn.rankdata(vol), bn.rankdata(amount)), axis=1) - 1) / (len(cols) - 1)


def _controls(cols, values, seed, draws):
    # In a trial, each peer may occupy at most one slot. A target needs no
    # more than its nine nearest peers, as only four can have been taken.
    size = len(cols) - SLOTS
    matched = np.empty((draws, SLOTS), dtype=np.int32)
    uniform = np.empty_like(matched)
    selected = np.arange(draws)
    sampler = np.random.default_rng([*seed, 1])
    random = np.random.default_rng([*seed, 2])
    for i in range(SLOTS):
        distance = np.sum((values[SLOTS:] - values[i]) ** 2, axis=1)
        near = np.lexsort((cols[SLOTS:], distance))[: NEIGHBORS + i]
        used = (near[None, None, :] == matched[:, :i, None]).any(axis=1)
        position = sampler.integers(NEIGHBORS, size=draws)
        matched[:, i] = near[np.argmax((~used).cumsum(axis=1) > position[:, None], axis=1)]
        # Map a draw from the shrinking range onto the remaining positions.
        pick = random.integers(size - i, size=draws)
        for prev in np.sort(uniform[:, :i], axis=1).T:
            pick += pick >= prev
        uniform[selected, i] = pick
    return matched + SLOTS, uniform + SLOTS


def baskets(p, h, t, cols, draws=DRAWS):
    if (
        draws < 1
        or len(cols) < lr.POOL
        or len(np.unique(cols)) != len(cols)
        or np.any((cols < 0) | (cols >= len(p.symbols)))
    ):
        raise ValueError("对照需要足够且不重复的合格股票")
    values = features(p, t, cols)
    seed = [SEED, MARKET_NUMBER[p.market.code], int(h), int(p.dates[t])]
    matched, uniform = _controls(cols, values, seed, draws)
    count = max(SLOTS, (len(cols) + 9) // 10)
    spaced = (np.arange(SLOTS) * 2 + 1) * count // (2 * SLOTS)
    choices = np.vstack((np.arange(SLOTS), spaced, matched, uniform))
    distance = np.abs(values[choices[2:]] - values[:SLOTS]).reshape(2, draws * SLOTS, 2)
    # Per matching method and measure: mean absolute percentile gap and share >20pp.
    quality = np.stack((distance.mean(axis=1), (distance > 0.2).mean(axis=1)), axis=-1)
    return cols[choices], quality


def draws_by_day(p, h, ranks, draws=DRAWS):
    picks, diagnostics = {}, {}
    for t, cols in ranks.items():
        picks[t], diagnostics[t] = baskets(p, h, t, cols, draws)
    return picks, diagnostics


def path(p, h, bands, dates, picks, k, receipts):
    """All trial arms use identical account, fee, suspension and delisting logic."""
    book = lr.Account(p.market.cost_bps / 10000)
    paid = set()
    curve = np.empty(len(dates) * h, float)
    for i, t in enumerate(dates):
        symbols = picks[t][k] if t in picks else None
        nav, _ = book.step(p, bands, t, h, symbols, 1.0, picks=SLOTS)
        if receipts and book.locked:
            exchange_exits.credit(book, nav, t, receipts, paid)
        curve[i * h : (i + 1) * h] = nav
    return (
        book.nav[0],
        book.nav[1],
        book.cash[1],
        lr.drawdown(curve),
        len(book.locked),
        book.entered,
        len(paid),
    )


def phase(p, h, bands, start, picks, diagnostics, *, receipts=None, funds=None):
    dates = range(start, len(p.dates) - h, h)
    live = [t for t in dates if t in picks]
    if not live:
        raise ValueError("该起点没有有效信号")
    last = dates[-1] + h
    days = lr.calendar_days(p.dates[start], p.dates[last])
    first = p.index[start + 1, 1]
    if not np.isfinite(first) or first <= 0:
        raise ValueError("没有有效的指数开盘价")
    end = p.index[last, 4]
    if not np.isfinite(end) or end <= 0:
        raise ValueError("没有有效的指数收盘价")
    n = len(picks[live[0]])
    trial = np.asarray([path(p, h, bands, dates, picks, k, receipts) for k in range(n)], float)
    if days >= 365:
        trial[:, :3] **= 365.2425 / days
    trial[:, :3] -= 1
    entry, exit_day = iso(p.dates[start + 1]), iso(p.dates[last])
    fund = None
    if funds and days >= 365 and entry in funds and exit_day in funds:
        fund = fund_comparison.annualized_fund(
            funds[entry], funds[exit_day], days, p.market.cost_bps / 10000
        )["stress"]
    return {
        "start": iso(p.dates[start]),
        "entry": entry,
        "end": exit_day,
        "days": days,
        "cycles": len(dates),
        "signals": len(live),
        "priceIndex": lr.annual(end / first, days) if days >= 365 else float(end / first - 1),
        "fund": fund,
        "annual": days >= 365,
        "quality": np.mean([diagnostics[t] for t in live], axis=0).tolist(),
        "values": trial.tolist(),
    }


def study(p, h, ranks, wide, *, receipts=None, funds=None, draws=DRAWS, progress=None):
    bands = lr.TradingBands(p)
    picks, diagnostics = draws_by_day(p, h, ranks, draws)
    result, seen = {}, {}
    for key, cut in rank_timing.cuts(wide).items():
        eligible = [t for t in picks if p.dates[t] >= cut]
        if not eligible or min(eligible) + 2 * h > len(p.dates):
            raise ValueError("没有足够的完整持有期")
        start = min(eligible)
        rows = result[key] = []
        for t in range(start, start + h):
            if t not in seen:
                seen[t] = phase(p, h, bands, t, picks, diagnostics, receipts=receipts, funds=funds)
                if progress:
                    progress(h, key, t - start + 1)
            rows.append(seen[t])
    return result


def report(p, ranks, wide, *, source=None, member=None, funds=None, progress=None, draws=DRAWS):
    runs = {"base": None}
    deals = []
    if not wide and p.market.code == "us":
        runs["lag5"], deals = exchange_exits.schedule(p, member, 5, source)
    return {
        "market": p.market.code,
        "through": iso(p.dates[-1]),
        "wide": wide,
        "seed": SEED,
        "draws": draws,
        "columns": STATISTICS,
        "order": ["top", "spaced", "matched", "random"],
        "deals": deals,
        "results": {
            name: {
                str(h): study(
                    p, h, r, wide, receipts=receipts, funds=funds, draws=draws, progress=progress
                )
                for h, r in ranks.items()
            }
            for name, receipts in runs.items()
        },
    }


def fund_bars(p, chart):
    if not chart:
        return None
    raw = json.loads(chart.read_text(encoding="utf8"))
    bars, _ = fund_comparison.checked_fund(raw, p.market, date.fromisoformat(iso(p.dates[-1])))
    return {iso(row[0]): row for row in bars}


def main():
    from .store import Store

    parser = argparse.ArgumentParser(description="用同日股票对照量价前五与首组等距五股")
    parser.add_argument("--market", choices=MARKETS, required=True)
    parser.add_argument("--wide", action="store_true")
    parser.add_argument("--root", type=Path, default=Path("data/studio"))
    parser.add_argument("--chart", type=Path, help="可选，已保存的基金日线与分红 JSON")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("请提供新的结果文件名")
    p, membership = rank_timing.inputs(args.root, args.market, args.wide)
    funds = fund_bars(p, args.chart)
    _, ranks = rank_timing.capture(p, membership)
    source = Store(args.root / "history") if args.market == "us" and not args.wide else None
    data = report(
        p, ranks, args.wide, source=source, member=membership, funds=funds, progress=print
    )
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with args.output.open("x", encoding="utf8") as output:
        json.dump(data, output, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


if __name__ == "__main__":
    main()
