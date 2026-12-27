"""Repair small *interior* daily gaps using actual, independently observed prints.

Only stocks in the local directory are considered. Nothing is forward-filled. Require a
common price, adjusted-price and share basis on three printed days on each side and do
not bridge a corporate action or a security identifier change. Keep those anchors so a
future provider download can revalidate every repair against its new adjustment scale.
"""

from __future__ import annotations

import argparse
from collections import Counter
from datetime import date
import gzip
import io
from pathlib import Path
import re
import zlib

import numpy as np

from . import cn_archive
from .markets import MARKETS, iso, stamp
from .net import Client, FeedError
from .prices import LIMIT, TENCENT_KLINE, clean_bars
from .store import Store

KEY = "checked_gaps_v1"
BOOK = "gap_days_v1"
WIDTH = 3
# Periods with clusters of short sessions or absent domestic data. The raw
# source must show a real trade, including volume, for every added observation.
SEGMENTS = (
    ("post", "2024-01-03", "2026-03-25"),
    ("turn", "2022-03-22", "2024-01-02"),
    ("mid", "2020-11-18", "2022-03-21"),
    ("summer", "2018-07-02", "2020-11-17"),
    ("winter", "2016-01-04", "2018-06-29"),
    ("pause", "2013-07-04", "2015-12-31"),
    ("spring", "2011-01-03", "2013-06-28"),
    ("crisis", "2008-07-01", "2010-12-31"),
    ("pre", "2006-01-03", "2008-06-30"),
    ("prior", "2003-07-01", "2005-12-30"),
    ("early", "2001-01-02", "2002-12-31"),
    ("start", "2000-02-01", "2000-12-31"),
)
DEFAULT_SEGMENTS = {"post", "mid", "early", "start"}
RAW_ENDPOINT = TENCENT_KLINE + "kline/kline"
FIELDS = "date,open,high,low,close,volume"


def _calendar(d):
    return date.fromisoformat(iso(d))


def reconcile(primary, witness, wanted):
    """Return a new array plus a compact certificate. Existing rows always win."""
    if len(primary) < 2 * WIDTH or len(witness) <= 2 * WIDTH or not len(wanted):
        return primary, None
    p = primary[:, 0].astype(np.int64)
    w = witness[:, 0].astype(np.int64)
    if (np.diff(p) <= 0).any() or (np.diff(w) <= 0).any():
        raise ValueError("日期重复或乱序")
    candidates = w[(w > p[0]) & (w < p[-1]) & ~np.isin(w, p) & np.isin(w, wanted)]
    target = np.unique(np.searchsorted(p, candidates))
    accepted = []
    backing = set()
    for i in target:
        if i < WIDTH or i + WIDTH > len(p) or (_calendar(p[i]) - _calendar(p[i - 1])).days > 16:
            continue
        span = slice(i - WIDTH, i + WIDTH)
        anchors = primary[span]
        loc = w.searchsorted(p[span])
        if loc[-1] >= len(w) or not np.array_equal(w[loc], p[span]):
            continue
        before, after = loc[WIDTH - 1], loc[WIDTH]
        if not 1 <= after - before - 1 <= 3 or not np.isin(w[before + 1 : after], candidates).all():
            continue
        ref = witness[loc]
        if np.any(anchors[:, 1:] <= 0) or np.any(ref[:, 1:] <= 0):
            continue
        # The vendor may have rebased both historical price and shares for a split.
        # Require the inverse quantity adjustment and all OHLC fields to corroborate.
        scale = np.median(anchors[:, 4] / ref[:, 4])
        adjusted = np.median(anchors[:, 6] / ref[:, 6])
        if not (
            np.allclose(anchors[:, 1:5], ref[:, 1:5] * scale, rtol=0.00025, atol=0.00005)
            and np.allclose(anchors[:, 5] * scale, ref[:, 5], rtol=0.001, atol=2)
            and np.allclose(anchors[:, 6], ref[:, 6] * adjusted, rtol=0.00008, atol=1e-9)
        ):
            continue
        extra = witness[before + 1 : after].copy()
        if not np.isfinite(extra).all() or not (extra[:, 1:] > 0).all():
            continue
        extra[:, 1:5] *= scale
        extra[:, 5] = np.rint(extra[:, 5] / scale)
        extra[:, 6] *= adjusted
        if (
            np.any(extra[:, 5] <= 0)
            or np.any(extra[:, 2] < np.maximum(extra[:, 1], extra[:, 4]) * 0.99999)
            or np.any(extra[:, 3] > np.minimum(extra[:, 1], extra[:, 4]) * 1.00001)
        ):
            continue
        check = np.r_[primary[i - 1, 6], extra[:, 6], primary[i, 6]]
        if np.any(np.abs(check[1:] / check[:-1] - 1) > 0.5):
            continue
        backing.update(loc.tolist())
        backing.update(range(before + 1, after))
        accepted.append(extra)
    if not accepted:
        return primary, None
    more = np.vstack(accepted)
    result = np.vstack([primary, more])
    result = result[np.argsort(result[:, 0])]
    return result, {
        "dates": more[:, 0].astype(int).tolist(),
        "reference": witness[sorted(backing)].tolist(),
    }


def recheck(bars, proof, *, full=False):
    if (
        not proof
        or not len(bars)
        or max(proof["dates"]) <= bars[0, 0]
        or min(proof["dates"]) >= bars[-1, 0]
    ):
        return bars
    restored, _ = reconcile(bars, np.asarray(proof["reference"], dtype=float), proof["dates"])
    return restored if full or len(restored) <= LIMIT else restored[-LIMIT:]


def read_hk(text, lo, hi):
    fh = io.StringIO(text)
    if fh.readline().strip() != FIELDS:
        raise ValueError("核对文件列不符")
    rows = []
    for line in fh:
        day, *values = line.strip().split(",")
        if not lo <= day <= hi or len(values) != 5 or str(date.fromisoformat(day)) != day:
            raise ValueError("日期或列数异常")
        rows.append([int(day.replace("-", "")), *values, values[3]])
    if not rows or len(rows) >= 640:
        raise ValueError("分段日线长度异常")
    return clean_bars(rows, date.fromisoformat(hi), full=True)


def raw_hk(client, s, lo, hi):
    if not re.fullmatch(r"\d{5}\.HK", s):
        raise ValueError("请使用香港五位代码")
    key = "hk" + s[:5]
    blob = client.json(
        RAW_ENDPOINT, params={"param": f"{key},day,{lo},{hi},640,"}, timeout=15, gap=1.8
    )
    rows = blob["data"][key]["day"]
    lines = [FIELDS]
    for t, op, cl, high, low, vol, *_ in rows:
        if lo <= t <= hi:
            lines.append(",".join((t, *map(str, (op, high, low, cl, vol)))))
    raw = "\n".join(lines) + "\n"
    read_hk(raw, lo, hi)
    return raw


def read_segments(folder, s):
    if not re.fullmatch(r"\d{5}\.HK", s):
        raise ValueError("请使用香港五位代码")
    parts = []
    for name, lo, hi in SEGMENTS:
        file = folder / name / (s + ".csv.gz")
        if file.is_file():
            try:
                with gzip.open(file, "rt", encoding="ascii") as stream:
                    contents = stream.read(250001)
                    if len(contents) > 250000:
                        raise ValueError("核对档案异常")
                    parts.append(read_hk(contents, lo, hi))
            except (FeedError, OSError, ValueError, UnicodeError, EOFError, zlib.error):
                continue
    return np.vstack(parts[::-1]) if parts else None


def fetch_hk(client, folder, tape, codes, *, segments=None):
    """Resume approved local history work without refetching a completed segment."""
    saved = Counter()
    for tag, lo, hi in SEGMENTS:
        if tag not in (segments if segments is not None else DEFAULT_SEGMENTS):
            continue
        target = folder / tag
        target.mkdir(parents=True, exist_ok=True)
        for s in sorted(codes):
            client.check()
            if not re.fullmatch(r"\d{5}\.HK", s):
                raise ValueError("请使用香港五位代码")
            if "web.ifzq.gtimg.cn" in client.blocked:
                raise FeedError("来源暂不可用，已保留下载进度")
            dest = target / (s + ".csv.gz")
            if dest.is_file():
                continue
            series = tape.series("hk", s)
            if series is None or iso(series[0, 0]) >= hi or iso(series[-1, 0]) <= lo:
                continue
            try:
                content = raw_hk(client, s, lo, hi)
            except (FeedError, ValueError, KeyError, TypeError, IndexError, OverflowError):
                saved["skipped"] += 1
                continue
            temp = dest.with_suffix(".part")
            temp.write_bytes(gzip.compress(content.encode("ascii")))
            temp.replace(dest)
            saved[tag] += 1
            if saved[tag] % 100 == 0:
                print("核对档案", tag, saved[tag], flush=True)
    return saved


def combine(a, b):
    if not a:
        return b
    rows = {int(r[0]): r for r in a["reference"]}
    rows.update((int(r[0]), r) for r in b["reference"])
    return {
        "dates": sorted(set(a["dates"]) | set(b["dates"])),
        "reference": [rows[k] for k in sorted(rows)],
    }


def candidates(tape, state, limit=None):
    if not state:
        raise FeedError("请先更新本机工作区")
    m = state["market"]
    info = tape.bar_info(m)
    return sorted(
        s for s in state["bars"] if info.get(s, {}).get("source", "").split("+")[0] == "yahoo"
    )[:limit]


def repair(workspace, tape, m, *, folder=None, write=False, limit=None, report=print):
    if m not in ("cn", "hk") or (m == "hk" and not folder):
        raise ValueError("请指定有效市场和核对文件目录")
    data = workspace.latest(m)
    if not data:
        raise FeedError("请先更新本机工作区")
    bench = tape.series("bench_" + m, "000001.SH" if m == "cn" else MARKETS[m].benchmark)
    if bench is None:
        raise FeedError("请先补齐长期行情档案")
    dates = bench[bench[:, 0] <= int(data["asOf"].replace("-", "")), 0].astype(np.int64)
    codes = candidates(tape, data, limit)
    counts = Counter()
    added = Counter()
    book = tape.get(BOOK, m) or {"items": {}}
    book.update(source="Qlib" if m == "cn" else "腾讯证券", through=data["asOf"], built=stamp())
    for i in range(0, len(codes), 128):
        batch = set(codes[i : i + 128])
        current = tape.read_market(m, batch)
        sources = tape.read_market(cn_archive.QUOTED, batch) if m == "cn" else {}
        updates = []
        reference = {}
        for s, bars in current.items():
            if iso(bars[-1, 0]) != data["asOf"]:
                continue
            if m == "hk":
                try:
                    other = read_segments(folder, s)
                except (OSError, ValueError, UnicodeError, FeedError, EOFError):
                    counts["invalid"] += 1
                    continue
            else:
                other = sources.get(s)
            if other is None:
                counts["absent"] += 1
                continue
            listed = data["rows"][s].get("listed")
            floor = int(listed.replace("-", "")) if listed else 0
            available = dates[dates >= floor]
            old = tape.get(KEY, m, s) if s in book["items"] else None
            # A previously supplemented day must not become a primary confirmation
            # for a second repair. Rebuild proof from the same independent observations.
            primary = bars[~np.isin(bars[:, 0], old["dates"])] if old else bars
            filled, proof = reconcile(primary, other, available)
            if not proof:
                continue
            if old:
                if not set(old["dates"]).issubset(proof["dates"]):
                    counts["incomplete"] += 1
                    continue
                inserted = sorted(set(proof["dates"]) - set(old["dates"]))
                if not inserted:
                    continue
                filled = np.vstack([bars, filled[np.isin(filled[:, 0], inserted)]])
                filled = filled[np.argsort(filled[:, 0])]
            else:
                inserted = proof["dates"]
            added.update(inserted)
            counts["expanded"] += 1
            counts["observations"] += len(inserted)
            if write:
                reference[s] = combine(old, proof)
                book["items"][s] = reference[s]["dates"]
                updates.append((s, "yahoo", filled))
        if updates:
            persist(tape, m, list(reference.items()), updates, book=book)
        if i % 1280 == 0:
            report(m, i, len(codes), dict(counts), flush=True)
    if write:
        tape.put(BOOK, m, book)
    return {"market": m, **counts, "dates": len(added), "largest": added.most_common(30)}


def persist(db, m, proofs, bars, *, book=None):
    from .store import pack

    when = stamp()
    rows = [db._bar_row(m, s, source, values) for s, source, values in bars]
    with db.db() as con:
        con.executemany(
            "INSERT OR REPLACE INTO records VALUES(?,?,?,?,?)",
            [(KEY, m, s, when, pack(proof)) for s, proof in proofs],
        )
        if book is not None:
            con.execute(
                "INSERT OR REPLACE INTO records VALUES(?,?,?,?,?)", (BOOK, m, "", when, pack(book))
            )
        for row, (_, _, updated) in zip(rows, bars):
            check = con.execute(
                "SELECT last_day,count,source,payload FROM bars WHERE market=? AND symbol=?",
                row[:2],
            ).fetchone()
            if (
                not check
                or check["last_day"] != row[2]
                or check["count"] >= row[5]
                or check["source"].split("+")[0] != "yahoo"
            ):
                raise FeedError("行情已更新，请重新核对")
            previous = np.frombuffer(zlib.decompress(check["payload"]), dtype="<f8").reshape(-1, 7)
            if not np.array_equal(previous, updated[np.isin(updated[:, 0], previous[:, 0])]):
                raise FeedError("原始行情已变更，请重新核对")
            con.execute(
                "UPDATE bars SET count=?,payload=? WHERE market=? AND symbol=?",
                (row[5], row[6], m, row[1]),
            )


def install(workspace, tape, m):
    """Copy only small neighboring observations and re-validate in the daily window."""
    from .store import unpack

    info = workspace.bar_info(m)
    book = tape.get(BOOK, m)
    if not book:
        return {}
    keys = sorted(book["items"])
    counters = Counter()
    for i in range(0, len(keys), 128):
        subset = keys[i : i + 128]
        names = ",".join("?" for _ in subset)
        with tape.db() as con:
            entries = [
                (k, unpack(v))
                for k, v in con.execute(
                    f"SELECT item,payload FROM records WHERE kind=? AND market=? AND item IN ({names})",
                    (KEY, m, *subset),
                )
            ]
        if len(entries) != len(subset):
            raise FeedError("档案核对信息不完整")
        codes = {
            s for s, _ in entries if info.get(s, {}).get("source", "").split("+")[0] == "yahoo"
        }
        bars = workspace.read_market(m, codes)
        updates = []
        for s, proof in entries:
            if s not in bars:
                continue
            patched = recheck(bars[s], proof, full=True)
            if len(patched) > len(bars[s]):
                updates.append((s, "yahoo", patched))
                counters["daily"] += len(patched) - len(bars[s])
        persist(workspace, m, entries, updates)
        counters["stocks"] += len(updates)
    workspace.put(BOOK, m, book)
    return dict(counters)


def on_refresh(db, m, code, source, bars, *, full=False):
    if m not in ("hk", "cn") or source != "yahoo":
        return bars
    return recheck(bars, db.get(KEY, m, code), full=full)


def summary(db, m):
    book = db.get(BOOK, m)
    if not book or not book["items"]:
        return None
    return {
        "source": book["source"],
        "through": book["through"],
        "symbols": len(book["items"]),
        "bars": sum(map(len, book["items"].values())),
    }


def main():
    cli = argparse.ArgumentParser(description="独立核验缺失交易日。默认只检查，不写入行情")
    cli.add_argument("--root", type=Path, default=Path("data/studio"))
    cli.add_argument("--market", choices=("cn", "hk"), required=True)
    cli.add_argument("--folder", type=Path)
    cli.add_argument("--limit", type=int)
    cli.add_argument("--fetch", action="store_true")
    cli.add_argument(
        "--segments",
        nargs="+",
        choices=[name for name, _, _ in SEGMENTS],
        help="港股核对区间，可选取一段或多段",
    )
    cli.add_argument("--write", action="store_true")
    args = cli.parse_args()
    workspace = Store(args.root)
    tape = Store(args.root / "history")
    m = args.market
    folder = args.folder or args.root / "archives" / "hk-days"
    if args.limit is not None and args.limit < 0:
        cli.error("请输入非负的数量")
    if args.fetch:
        if m != "hk":
            cli.error("A 股核对使用本机的 Qlib 历史档案")
        print(
            fetch_hk(
                Client(),
                folder,
                tape,
                candidates(tape, workspace.latest(m), args.limit),
                segments=args.segments,
            )
        )
    print(repair(workspace, tape, m, folder=folder, write=args.write, limit=args.limit))
    if args.write:
        print(install(workspace, tape, m))


if __name__ == "__main__":
    main()
