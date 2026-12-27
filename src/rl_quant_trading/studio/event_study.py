"""Descriptive event study. No scores, positions, forecasts, or publication timestamps are inferred.

Use the locally pinned disclosure and price vintages. Every market is kept separate.
Observations share time windows. Daily cross-sectional medians prevent large disclosure
batches from dominating the time series; neither observations nor dates are independent.
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import date
import json
from pathlib import Path

import numpy as np

from . import depth, disclosures, retired
from .markets import HORIZONS, MARKETS, date_id, iso, stamp
from .net import FeedError
from .prices import IDLE_REF
from .store import Store, unpack
from .universe import non_equity

KEY = "disclosure_study_v1"
DELAY = 2
MIN_DAYS = 10
CATEGORIES = ("plus", "minus", "mixed")


def category(m, items):
    """Do not sum overlapping trading notices, routes or different reporting owners."""
    if not items:
        return None
    if m == "us":
        sides = {v["side"] for v in items}
        if sides == {"P"}:
            return "plus"
        if sides == {"S"}:
            return "minus"
        return "mixed"
    values = [x.get("delta" if m == "hk" else "net") for x in items]
    if any(v is None for v in values):
        return None
    if all(x > 0 for x in values):
        return "plus"
    if all(x < 0 for x in values):
        return "minus"
    return "mixed"


def observations(db, data, former):
    m, info, stats = data["market"], data.get("disclosures"), Counter()
    if not info:
        raise FeedError("请先导入披露档案，更新本机研究后重试")
    groups = defaultdict(list)
    excluded = {s for s, r in data["rows"].items() if non_equity(m, r)}
    with db.db() as con:
        rows = con.execute(
            """SELECT h.day,l.symbol,l.numbers FROM activity_sheet h
               JOIN activity_line l ON h.id=l.sheet
               WHERE h.id IN (SELECT MAX(id) FROM activity_sheet
               WHERE market=? AND day<=? AND id<=? GROUP BY day)""",
            (disclosures.namespace(m), data["asOf"], info["ceiling"]),
        )
        for when, s, raw in rows:
            stats["records"] += 1
            row = data["rows"].get(s)
            old = former.get(s)
            if (
                (not row and not old)
                or s in excluded
                or (old and not old["start"] <= when <= old["end"])
                or (row and row.get("listed") and when < row["listed"])
            ):
                stats["unmatched"] += 1
                continue
            items = json.loads(raw)
            if m == "us":
                verified = disclosures.display(m, s, when, items, row)
                if len(verified) != len(items):
                    stats["unmatched"] += 1
                    continue
                items = verified
            direction = category(m, items)
            if not direction:
                stats["unclassified"] += 1
                continue
            groups[s].append((int(when.replace("-", "")), direction))
    if info["observations"] != stats["records"]:
        raise FeedError("披露索引与当前快照不一致")
    return groups, stats


def series(db, tape, data, codes, former):
    """Use exactly the chart selection and listing cutoffs. Never join a reused ticker."""
    m = data["market"]
    through = int(data["asOf"].replace("-", ""))
    current = data["bars"]
    meta = tape.bar_info(m)
    paused = tape.bar_info("idle_" + m)
    refs = {}
    if m == "hk":
        with tape.db() as con:
            refs = {
                s: unpack(v)
                for s, v in con.execute(
                    "SELECT item,payload FROM records WHERE kind=? AND market=?", (IDLE_REF, m)
                )
            }
    for i in range(0, len(codes), 128):
        batch = set(codes[i : i + 128])
        gone = tape.read_market(retired.BARS, batch.intersection(former))
        for s, prices in gone.items():
            if (
                len(prices) == former[s]["rows"]
                and int(prices[-1, 0]) == former[s]["last"] <= through
            ):
                yield s, prices
        symbols = batch.difference(former)
        recent = db.read_market(m, symbols.intersection(current))
        old = tape.read_market(m, symbols.intersection(current))
        idle = tape.read_market("idle_" + m, symbols.difference(current))
        for s in sorted(symbols):
            row = data["rows"][s]
            verified = data.get("windows", {}).get(s)
            if not verified or (s in current and s not in recent):
                continue
            origin = (meta if s in current else paused).get(s, {}).get("source")
            record = old.get(s) if s in current else idle.get(s)
            values, _ = depth.select(
                recent.get(s),
                current.get(s, {}).get("source"),
                origin,
                record,
                row["quote"],
                through,
                row.get("listed"),
                reference=refs.get(s),
            )
            if (
                values is not None
                and len(values) == verified["historyDays"]
                and values[0, 0] == verified["historyStart"]
                and values[-1, 0] == verified["historyEnd"]
            ):
                yield s, values


def reactions(index, bars, events):
    """Both endpoints must print. Never roll forward through a halt or truncate at the last bar."""
    stamps = np.asarray([e[0] for e in events], dtype=np.int64)
    dates = index[:, 0]
    start = np.searchsorted(dates, stamps, side="right") + DELAY - 1
    if bars is not None and len(bars):
        traded = bars[:, 0]
        prices = bars[:, 6]
        # Quarantine large unexplained jumps, counting them in missing outcomes.
        jumps = np.r_[
            0, np.cumsum((prices[1:] > 4 * prices[:-1]) | (prices[1:] < 0.15 * prices[:-1]))
        ]
    else:
        traded = prices = jumps = np.empty(0)
    for h in HORIZONS:
        reason = np.full(len(events), "missing", dtype=object)
        values = np.full(len(events), np.nan)
        excess = np.full(len(events), np.nan)
        ends = start + h
        reason[stamps < dates[0]] = "before"
        reason[ends >= len(dates)] = "pending"
        sample = np.flatnonzero(reason == "missing")
        if len(traded) and len(sample):
            left, right = start[sample], ends[sample]
            a = traded.searchsorted(dates[left]).clip(max=len(traded) - 1)
            b = traded.searchsorted(dates[right]).clip(max=len(traded) - 1)
            entry = traded[a] == dates[left]
            exit_ok = traded[b] == dates[right]
            both = entry & exit_ok
            good = both & (jumps[a] == jumps[b])
            reason[sample[entry & ~exit_ok]] = "missingEnd"
            reason[sample[both & ~good]] = "jump"
            reason[sample[good]] = "ok"
            returns = prices[b[good]] / prices[a[good]] - 1
            values[sample[good]] = returns
            excess[sample[good]] = returns - (index[right[good], 4] / index[left[good], 4] - 1)
        yield h, reason, values, excess


def summarize(points):
    """Each day has equal weight regardless of its number of issuers."""
    records = sorted(points)
    result = {"days": len(records), "count": sum(p[1] for p in records)}
    if not records:
        return result
    result.update(first=iso(records[0][0]), last=iso(records[-1][0]))
    if len(records) < MIN_DAYS:
        return result
    _, _, moves, gaps = np.asarray(records, dtype=float).T
    result.update(
        median=float(np.median(moves)),
        excess=float(np.median(gaps)),
        positive=float(np.mean(moves > 0)),
        beat=float(np.mean(gaps > 0)),
        low=float(np.quantile(moves, 0.1)),
        high=float(np.quantile(moves, 0.9)),
    )
    return result


def contrast(plus, minus):
    """Compare both sides on precisely the same observation dates."""
    points = []
    for when in sorted(plus.keys() & minus.keys()):
        a = float(np.median([v[0] for v in plus[when]]))
        b = float(np.median([v[0] for v in minus[when]]))
        points.append((when, a - b))

    def aggregate(entries):
        output = {"days": len(entries)}
        if len(entries) >= MIN_DAYS:
            changes = np.array([v for _, v in entries])
            output.update(gap=float(np.median(changes)), win=float(np.mean(changes > 0)))
        return output

    years = defaultdict(list)
    for day, v in points:
        years[day // 10000].append((day, v))
    return {
        "summary": aggregate(points),
        "years": {str(y): aggregate(events) for y, events in years.items()},
    }


def table(raw, tally):
    daily = defaultdict(list)
    for when, items in raw.items():
        r, e = np.median(np.asarray(items), axis=0)
        daily[when // 10000].append((when, len(items), r, e))
    summary = summarize([r for rows in daily.values() for r in rows])
    counts = {k: tally[k] for k in ("pending", "before", "missing", "missingEnd", "jump", "ok")}
    if counts["ok"] != summary["count"]:
        raise ValueError("样本数核对失败")
    return {
        "summary": summary,
        "counts": counts,
        "years": [{"year": y, **summarize(daily[y])} for y in sorted(daily, reverse=True)],
    }


def compute(db, tape, m, report=print, *, check=None, notify=None):
    snapshot = db.latest(m)
    if not snapshot:
        raise FeedError("请先更新本机工作区")
    through = date.fromisoformat(snapshot["asOf"])
    mk = MARKETS[m]
    index = tape.series("bench_" + m, mk.benchmark)
    if index is None:
        raise FeedError("请先补齐长期基准")
    index = index[index[:, 0] <= date_id(through)]
    if not len(index) or index[-1, 0] != date_id(through) or not (index[:, 4] > 0).all():
        raise FeedError("长期基准和收盘快照日期不一致")
    former = {}
    if m == "cn":
        book = tape.get(retired.BOOK, m) or {}
        former = {
            s: entry
            for s, entry in book.get("entries", {}).items()
            if s not in snapshot["rows"] and entry["end"] <= str(through)
        }
    groups, totals = observations(db, snapshot, former)
    if not groups:
        raise FeedError("尚无可以核对的披露资料")
    report(m, "披露记录", dict(totals), len(groups))
    samples = {(h, k): defaultdict(list) for h in HORIZONS for k in CATEGORIES}
    counts = {key: Counter() for key in samples}

    def measure(events, bars):
        for h, reasons, values, excess in reactions(index, bars, events):
            for (when, key), status, r, e in zip(events, reasons, values, excess):
                counts[h, key][status] += 1
                if status == "ok":
                    samples[h, key][when].append((r, e))

    codes = sorted(groups)
    linked = 0
    retired_count = 0
    for s, prices in series(db, tape, snapshot, codes, former):
        if linked % 64 == 0:
            if check:
                check()
            if notify:
                notify(linked, len(codes))
        measure(groups.pop(s), prices)
        linked += 1
        retired_count += int(s in former)
    for events in groups.values():
        measure(events, None)
    outputs = {
        str(h): {k: table(samples[h, k], counts[h, k]) for k in CATEGORIES} for h in HORIZONS
    }
    for h in HORIZONS:
        resolved = sum(sum(counts[h, k].values()) for k in CATEGORIES)
        if resolved + totals["unmatched"] + totals["unclassified"] != totals["records"]:
            raise ValueError("股票披露日的分组总数与原始记录不同")
    info = snapshot["disclosures"]
    value = {
        "market": m,
        "benchmark": mk.index_name,
        "asOf": str(through),
        "source": disclosures.NAMES[m],
        "url": disclosures.LINKS[m],
        "from": info["from"],
        "to": info["to"],
        "days": info["days"],
        "records": totals["records"],
        "unmatched": totals["unmatched"],
        "unclassified": totals["unclassified"],
        "symbols": len(codes),
        "matched": linked,
        "retired": retired_count,
        "delay": DELAY,
        "minimum": MIN_DAYS,
        "windows": outputs,
        "paired": {str(h): contrast(samples[h, "plus"], samples[h, "minus"]) for h in HORIZONS},
        "created": stamp(),
    }
    if db.latest(m, version_only=True) != snapshot["id"]:
        raise FeedError("行情已变更，请按更新后的日期核对")
    if check:
        check()
    db.put(KEY, m, value)
    return value


def main():
    cli = argparse.ArgumentParser(description="按市场复核交易披露后的历史变化，离线读取本地档案")
    cli.add_argument("--root", type=Path, default=Path("data/studio"))
    cli.add_argument("--market", choices=["all", *MARKETS], default="all")
    args = cli.parse_args()
    db = Store(args.root)
    tape = Store(db.root / "history")
    for m in MARKETS if args.market == "all" else [args.market]:
        value = compute(db, tape, m)
        print(m, value["asOf"], value["matched"], "只匹配到历史日线")


if __name__ == "__main__":
    main()
