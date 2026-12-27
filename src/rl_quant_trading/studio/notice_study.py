"""Compare same-session filing groups with local closes. No historic tradability is implied.

One observation per security and close window, even when hundreds of documents
share a timestamp. Both axes of aggregation are medians. Nothing here produces
a trading signal or contributes to a rank, an allocation or a backtest.
"""

from __future__ import annotations

import argparse
from bisect import bisect_right
from collections import Counter
from datetime import date, datetime, timedelta
from itertools import groupby
from pathlib import Path

import numpy as np

from . import event_study, notice_history, notice_path
from .markets import MARKETS, SHANGHAI, UTC, date_id, iso, stamp
from .net import FeedError
from .store import Store
from .universe import non_equity

KEY = "filing_study_v1"
LIMIT = 365
STEPS = notice_path.STEPS
LABELS = ("全部分类", "有提示的标题", *notice_history.SECTIONS)
TOPICS = {s: 1 << i for i, s in enumerate(LABELS)}
STATES = ("ok", "pending", "base", "missing", "jump")
SKIPS = ("partial", "identity", "unlisted", "time", "outside", "unsupported")


def inventory(db, m, now):
    """Only the latest year of indexed notice days. Keep incomplete days visible."""
    through = str(now.astimezone(SHANGHAI).date())
    with db.db() as con:
        records = con.execute(
            """SELECT notice_day,fetched,partial,loaded,total FROM filing_sheet
               WHERE market=? AND notice_day<=? ORDER BY notice_day DESC LIMIT ?""",
            (m, through, LIMIT),
        ).fetchall()
    if not records:
        return None
    hi = date.fromisoformat(records[0][0])
    lo = max(date.fromisoformat(records[-1][0]), hi - timedelta(days=LIMIT - 1))
    return [list(r) for r in records if r[0] >= str(lo)]


def _clock(t):
    return t.astimezone(SHANGHAI).isoformat(timespec="seconds")


def observations(db, state, index, sheets, now, check=None):
    """Use the same previous-close boundary as notice_path, batched on normalized times."""
    m = state["market"]
    mk = MARKETS[m]
    bad = {
        day
        for day, fetched, partial, loaded, total in sheets
        if partial or loaded != total or datetime.fromisoformat(fetched) > now
    }
    last = date.fromisoformat(state["asOf"])
    closes = [_clock(mk.close(date.fromisoformat(iso(t)))) for t in index[:, 0]]
    until = _clock(mk.close(mk.shift(last, 1)))
    hi, lo = sheets[0][0], sheets[-1][0]
    size = (date.fromisoformat(hi) - date.fromisoformat(lo)).days + 1
    stats = Counter(
        {
            k: 0
            for k in (
                *SKIPS,
                "headers",
                "late",
                "available",
                "kept",
                "multiple",
                "windows",
                "noListing",
            )
        }
    )
    stats.update(days=len(sheets), missing=size - len(sheets), incomplete=len(bad))
    rows = state["rows"]
    groups = {}
    with db.db() as con:
        # SQLite can walk the existing symbol/time index instead of retaining
        # an entire market's headlines and timestamps as Python objects.
        stream = con.execute(
            """SELECT symbol,notice_day,displayed,observed,subject,level,remote_id
               FROM filing_header WHERE market=? AND notice_day BETWEEN ? AND ?
               ORDER BY symbol,displayed DESC""",
            (m, lo, hi),
        )
        for i, (symbol, bucket) in enumerate(groupby(stream, key=lambda r: r[0])):
            if i % 64 == 0 and check:
                check()
            docs = list(bucket)
            stats["headers"] += len(docs)
            stock = rows.get(symbol)
            if not stock or non_equity(m, stock):
                stats["unsupported"] += len(docs)
                continue
            # A ticker alone cannot disambiguate reused codes or merged securities.
            ids = {r[6] for r in docs if r[6]}
            if len(ids) > 1:
                stats["identity"] += len(docs)
                continue
            listed = stock.get("listed") or ""
            by_close = {}
            for _, day, displayed, observed, subject, level, remote in docs:
                if day in bad:
                    stats["partial"] += 1
                    continue
                if not remote:
                    stats["identity"] += 1
                    continue
                seen = datetime.fromisoformat(observed)
                published = datetime.fromisoformat(displayed)
                if seen > now or published > seen or displayed != _clock(published):
                    stats["time"] += 1
                    continue
                if listed and min(day, str(published.astimezone(mk.tz).date())) < listed:
                    stats["unlisted"] += 1
                    continue
                pos = bisect_right(closes, displayed) - 1
                if pos < 0 or displayed >= until:
                    stats["outside"] += 1
                    continue
                stats["kept"] += 1
                if not listed:
                    stats["noListing"] += 1
                if pos + 1 < len(closes):
                    stats["available"] += 1
                    if _clock(seen) > closes[pos + 1]:
                        stats["late"] += 1
                topics = 1 | TOPICS[subject]
                if level in {"review", "hold"}:
                    topics |= TOPICS["有提示的标题"]
                mask, n = by_close.get(pos, (0, 0))
                by_close[pos] = (mask | topics, n + 1)
            if by_close:
                groups[symbol] = by_close
                stats["multiple"] += sum(n > 1 for _, n in by_close.values())
                stats["windows"] += len(by_close)
    if sum(stats[k] for k in SKIPS) + stats["kept"] != stats["headers"]:
        raise ValueError("公告筛选数量不一致")
    return groups, dict(stats)


def outcomes(index, bars, bases):
    """Pair ends on the actual index calendar. A suspension never shifts an endpoint."""
    prices, _ = notice_path.close_series(index[:, 0], bars)
    trades = np.flatnonzero(np.isfinite(prices))
    changes = np.zeros(len(prices), np.int32)
    changes[trades[1:]] = (prices[trades[1:]] > 4 * prices[trades[:-1]]) | (
        prices[trades[1:]] < 0.15 * prices[trades[:-1]]
    )
    jumps = np.cumsum(changes)
    for h in STEPS:
        end = bases + h
        stop = np.minimum(end, len(prices) - 1)
        code = np.select(
            [
                end >= len(index),
                ~np.isfinite(prices[bases]),
                jumps[stop] != jumps[bases],
                ~np.isfinite(prices[stop]),
            ],
            [1, 2, 4, 3],
            default=0,
        )
        values = np.full(len(bases), np.nan)
        ok = code == 0
        values[ok] = prices[end[ok]] / prices[bases[ok]] - 1
        yield h, code, values


def summarize(days, benchmark, horizon, amounts, codes, returns, selected):
    status = codes[selected]
    counts = dict(zip(STATES, np.bincount(status, minlength=len(STATES)).tolist()))
    good = selected & (codes == 0)
    bases = days[good]
    entries = returns[good]
    points = []
    if len(bases):
        # Inputs are sorted by base close. Every day has one vote regardless
        # of the number of firms reporting together or their document counts.
        starts = np.r_[0, np.flatnonzero(np.diff(bases)) + 1, len(bases)]
        for i, j in zip(starts[:-1], starts[1:]):
            left = bases[i]
            right = left + horizon
            r = float(np.median(entries[i:j]))
            delta = r - float(benchmark[right, 4] / benchmark[left, 4] - 1)
            points.append((int(benchmark[left, 0]), int(j - i), r, delta))
    summary = event_study.summarize(points)
    if counts["ok"] != summary["count"]:
        raise ValueError("可比较公告窗口数量不一致")
    return {
        "counts": counts,
        "multiple": int(np.sum(amounts[selected] > 1)),
        "summary": summary,
        "daily": [[iso(t), n, round(v, 8), round(r, 8)] for t, n, v, r in points],
    }


def compute(db, tape, m, *, now=None, check=None, notify=None):
    now = now or datetime.now(UTC)
    state = db.latest(m)
    sheets = inventory(db, m, now)
    if not state or not sheets:
        raise FeedError("请先更新本地行情和历史公告")
    mk = MARKETS[m]
    index = db.series(m, mk.benchmark)
    through = date_id(date.fromisoformat(state["asOf"]))
    if index is None or not len(index):
        raise FeedError("本机没有可核对的基准行情")
    index = index[index[:, 0] <= through]
    if (
        not len(index)
        or index[-1, 0] != through
        or np.any(np.diff(index[:, 0]) <= 0)
        or not np.all(np.isfinite(index[:, 4]) & (index[:, 4] > 0))
    ):
        raise FeedError("基准成交日或收盘价不完整")
    groups, stats = observations(db, state, index, sheets, now, check)
    symbols = sorted(groups)
    if not symbols:
        raise FeedError("这批公告没有可核对的股票和时间")
    size = stats["windows"]
    dates = np.empty(size, np.int32)
    topics = np.empty(size, np.int32)
    amounts = np.empty(size, np.int32)
    values = {h: np.empty(size) for h in STEPS}
    reasons = {h: np.empty(size, np.int8) for h in STEPS}
    offset = 0

    def add(bucket, bars):
        nonlocal offset
        batch = slice(offset, offset + len(bucket))
        dates[batch] = list(bucket)
        topics[batch], amounts[batch] = np.asarray(list(bucket.values())).T
        for h, code, move in outcomes(index, bars, dates[batch]):
            values[h][batch] = move
            reasons[h][batch] = code
        offset = batch.stop

    linked = 0
    for i in range(0, len(symbols), 512):
        if check:
            check()
        segment = symbols[i : i + 512]
        for s, prices in event_study.series(db, tape, state, segment, {}):
            if linked % 64 == 0:
                if check:
                    check()
                if notify:
                    notify(linked, len(symbols))
            add(groups.pop(s), prices)
            linked += 1
    if not linked:
        raise FeedError("公告与行情没有匹配结果，未替换报告")
    for bucket in groups.values():
        add(bucket, None)
    del groups
    if offset != size:
        raise ValueError("公告窗口数量不一致")
    order = np.argsort(dates, kind="stable")
    dates = dates[order]
    topics = topics[order]
    amounts = amounts[order]
    results = {}
    for h in STEPS:
        if check:
            check()
        codes = reasons[h][order]
        moves = values[h][order]
        result = {}
        for name, bit in TOPICS.items():
            selected = (topics & bit) != 0
            result[name] = {
                key: summarize(dates, index, h, amounts, codes, moves, subset)
                for key, subset in (("all", selected), ("single", selected & (amounts == 1)))
            }
        results[str(h)] = result
    report = {
        "market": m,
        "benchmark": mk.index_name,
        "asOf": state["asOf"],
        "snapshot": state["id"],
        "created": stamp(),
        "from": sheets[-1][0],
        "to": sheets[0][0],
        "stats": {**stats, "symbols": len(symbols), "matched": linked},
        "minimum": event_study.MIN_DAYS,
        "results": results,
    }
    if check:
        check()
    if db.latest(m, version_only=True) != state["id"] or sheets != inventory(db, m, now):
        raise FeedError("本机公告或行情已更新，请重新统计")
    db.put(KEY, m, {"report": report, "sheets": sheets})
    return report


def read(db, state, *, now=None):
    m = state["market"]
    data = db.get(KEY, m) or {}
    result = data.get("report")
    if result and result["asOf"] > state["asOf"]:
        result = None
    stale = bool(
        result
        and (
            result["snapshot"] != state["id"]
            or data["sheets"] != inventory(db, m, now or datetime.now(UTC))
        )
    )
    return {"id": state["id"], "report": result, "stale": stale}


def main():
    cli = argparse.ArgumentParser(description="用本地公告和价格核对分类窗口")
    cli.add_argument("--root", type=Path, default=Path("data/studio"))
    cli.add_argument("--market", choices=["all", *MARKETS], default="all")
    args = cli.parse_args()
    if not (args.root / "history" / "workspace.db").is_file():
        cli.error("找不到长历史库，请先更新长历史")
    db = Store(args.root)
    tape = Store(args.root / "history")
    for m in MARKETS if args.market == "all" else [args.market]:
        data = compute(db, tape, m, notify=lambda n, total: print(m, n, "/", total, flush=True))
        print(m, data["asOf"], data["stats"], flush=True)


if __name__ == "__main__":
    main()
