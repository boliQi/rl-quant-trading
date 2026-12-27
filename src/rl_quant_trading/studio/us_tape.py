"""Independent OHLCV study on the dated S&P price archive.

Use the archive's security IDs, including delisted ticker suffixes. Keep its
full expected membership, even if a stock has no usable bars. Native OHLCV
must be actual prices. Accept a separate whole series only when overlapping
adjusted daily changes corroborate the ticker within that membership interval.
No close-only observation is converted to an opening trade.
"""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
import re

import numpy as np

from . import close_archive
from .evidence_archive import check_file
from .markets import MARKETS, iso, stamp
from .net import FeedError
from .prices import clean_bars
from .store import Store

COHORT = "usplus"
KEY = "sp_ohlcv_v1"
SABER = (
    "finsaber-team/FINSABER-reproduce",
    "ba3a6907a29027b1f40da3381f3bc834e08e99a6",
    "data/price/all_sp500_prices_2000_2024_delisted_include.csv",
    265180873,
    "f67e3972dceefbbdf6c17b84b30957a7b83518401955fff8ae0bc4ae206fa83f",
)
COLUMNS = ["date", "open", "high", "low", "close", "volume", "adj_close"]


def root_symbol(symbol):
    return re.sub(r"-\d{6}$", "", symbol).replace("-", ".")


def aligned(dates, bars):
    idx = np.searchsorted(dates, bars[:, 0])
    mask = (idx < len(dates)) & (dates[np.minimum(idx, len(dates) - 1)] == bars[:, 0])
    return idx[mask], bars[mask]


def verified(dates, quotes, mask, bars):
    """Compare consecutive, matched member sessions, independent of adjustment scale."""
    idx, source = aligned(dates, bars)
    if len(idx) < 61:
        return None
    matched = np.isfinite(quotes[idx]) & mask[idx]
    valid = matched[1:] & matched[:-1] & (np.diff(idx) == 1)
    if valid.sum() < 60:
        return None
    x = np.diff(np.log(source[:, 6]))[valid]
    y = np.diff(np.log(quotes[idx]))[valid]
    differences = np.abs(x - y)
    if (
        np.median(differences) > 0.00012
        or (differences < 0.005).mean() < 0.985
        or np.max(differences) > 0.12
        or min(x.std(), y.std()) < 0.001
        or np.corrcoef(x, y)[0, 1] < 0.98
    ):
        return None
    # Do not extend an old symbol across a long unverified period. A limited
    # warm-up before first membership and exit window after removal are allowed.
    where = idx[matched]
    keep = (idx >= where[0] - 252) & (idx <= where[-1] + 126)
    return source[keep], int(valid.sum())


def spans(dates, member):
    start = np.flatnonzero(member & ~np.r_[False, member[:-1]])
    end = np.flatnonzero(member & ~np.r_[member[1:], False])
    return [(int(dates[i]), int(dates[j])) for i, j in zip(start, end, strict=True)]


def read_frames(path, supplement, through):
    import pyarrow.parquet as pq
    import pandas as pd

    def split(table):
        d = table.date.dt
        table["date"] = d.year.astype(np.int32) * 10000 + d.month.astype(np.int32) * 100 + d.day
        frames = {}
        for ticker, frame in table.groupby("ticker", sort=False):
            rows = frame[COLUMNS].to_numpy(dtype=np.float64)
            if not np.isfinite(rows).any(axis=0).all():
                continue
            try:
                frames[ticker] = clean_bars(rows[np.argsort(rows[:, 0])], through, full=True)
            except FeedError:
                continue
        return frames

    base = pq.read_table(
        path / "prices.parquet",
        columns=[*COLUMNS, "ticker", "source"],
        filters=[("source", "in", ["tiingo", "yahoo", "wiki", "kaggle"])],
    ).to_pandas()
    native = split(base)
    del base
    extra = {}
    if supplement:
        f = check_file(supplement, SABER[-1])
        data = pd.read_csv(f, keep_default_na=False, parse_dates=["date"]).rename(
            columns={"adjusted_close": "adj_close", "symbol": "ticker"}
        )
        if (
            len(data) != 4736109
            or set(data) != set(COLUMNS + ["ticker"])
            or data.duplicated(["date", "ticker"]).any()
        ):
            raise ValueError("FINSABER 清单或版本异常")
        extra = split(data)
    return native, extra


def improve(dates, quotes, member, names, native, witnesses):
    meta = Counter()
    selected = {}
    alternatives = defaultdict(list)
    for tag, readings in witnesses:
        for code, x in readings.items():
            alternatives[root_symbol(code)].append((tag, code, x))
    mapping = {}
    for i, s in enumerate(names):
        allowed = member[:, i]
        if not np.any(allowed):
            continue
        ref = quotes[:, i]
        if s in native:
            ids, values = aligned(dates, native[s])
            # Archive exclusions, such as trading halts, override any patch.
            chosen = values[np.isfinite(ref[ids])]
        else:
            chosen = np.empty((0, 7))
        count = int(allowed[aligned(dates, chosen)[0]].sum())
        best = (count, len(chosen))
        owner = ("sp500-data", s, 0)
        if count and count >= int(allowed.sum()):
            meta["complete"] += 1
        else:
            for tag, code, bars in alternatives[root_symbol(s)]:
                match = verified(dates, ref, allowed, bars)
                if match is None:
                    continue
                series, pairs = match
                positions, _ = aligned(dates, series)
                enough = np.isfinite(ref[positions])
                positions = positions[enough]
                series = series[enough]
                quality = (int(allowed[positions].sum()), len(series))
                if quality[0] > best[0]:
                    chosen = series
                    owner = (tag, code, pairs)
                    best = quality
        if best[0] and len(chosen):
            selected[s] = (owner[0], chosen)
            mapping[s] = [*owner, best[0]]
            meta[owner[0]] += 1
            meta["added"] += best[0] - count
            meta["observations"] += best[0]
            meta["bars"] += len(chosen)
        meta["expected"] += int(allowed.sum())
    return selected, mapping, dict(meta)


def prepare(tape, path, supplement, report=print):
    bench = tape.series("bench_us", "^GSPC")
    if bench is None:
        raise ValueError("请先准备标普 500 历史基准")
    digests = close_archive.local_manifest(path)
    prior = tape.get(close_archive.KEY, "us")
    if prior and prior.get("files") and prior["files"] != digests:
        raise ValueError("档案版本不同，请先用相同目录重算历史收盘对照")
    dates, quotes, member, names = close_archive.read(path, bench, digests=digests)
    begin = np.searchsorted(dates, 19900101)
    dates, quotes, member = dates[begin:], quotes[begin:], member[begin:]
    report("timeline", iso(dates[0]), iso(dates[-1]), len(names))
    native, extra = read_frames(path, supplement, date.fromisoformat(iso(dates[-1])))
    prev = (
        tape.read_market("wiki_us", set(tape.bar_info("wiki_us")))
        if tape.bar_info("wiki_us")
        else {}
    )
    report("files", len(native), len(extra), len(prev))
    selected, mapping, meta = improve(
        dates, quotes, member, names, native, [("FINSABER", extra), ("WIKI", prev)]
    )
    report("verified", meta)
    if len(selected) < 900:
        raise ValueError("有效开高低收覆盖不足 900 只，请核对版本并补充 FINSABER 或 WIKI")
    ranges = {s: spans(dates, member[:, i]) for i, s in enumerate(names) if member[:, i].any()}
    info = {
        "through": iso(dates[-1]),
        "created": stamp(),
        "meta": meta,
        "files": digests,
        "saber": SABER[-1] if supplement else None,
        "ranges": ranges,
        "mapping": mapping,
    }
    old = tape.get(KEY, "us")
    if old and (
        old["through"] > info["through"] or old["meta"]["observations"] > meta["observations"]
    ):
        raise ValueError("新档案覆盖不足，保留原版")
    with tape.db() as con:
        from .store import pack
        import zlib

        # All series and their dated membership manifest must agree after a retry.
        con.execute("BEGIN IMMEDIATE")
        con.executemany(
            "INSERT OR REPLACE INTO bars(market,symbol,last_day,source,fetched,count,payload) VALUES(?,?,?,?,?,?,?)",
            (
                (
                    KEY,
                    s,
                    int(x[-1, 0]),
                    origin,
                    info["created"],
                    len(x),
                    zlib.compress(x.astype("<f8").tobytes(), 3),
                )
                for s, (origin, x) in selected.items()
            ),
        )
        con.execute(
            "INSERT OR REPLACE INTO records VALUES(?,?,?,?,?)",
            (KEY, "us", "", info["created"], pack(info)),
        )
    return info


def read(db, tape):
    from .factors import panel

    info = tape.get(KEY, "us")
    stock = db.latest("us")
    index = tape.series("bench_us", "^GSPC")
    if not info or index is None or not stock:
        raise FeedError("缺少美股增强档案")
    until = int(min(stock["asOf"], info["through"]).replace("-", ""))
    index = index[(index[:, 0] >= 19900101) & (index[:, 0] <= until)]
    data = tape.read_market(KEY, set(info["mapping"]))
    if set(data) != set(info["mapping"]) or not len(index) or index[-1, 0] != until:
        raise FeedError("美股增强档案不完整")
    p = panel(MARKETS["us"], index, data)
    expected = np.zeros(len(p.dates), dtype=np.int32)
    member = np.zeros(p.closes.shape, bool)
    column = {s: i for i, s in enumerate(p.symbols)}
    for s, segments in info["ranges"].items():
        for lo, hi in segments:
            use = (p.dates >= lo) & (p.dates <= hi)
            expected[use] += 1
            if s in column:
                member[use, column[s]] = True
    if (expected < 480).any() or (expected > 525).any():
        raise FeedError("历史成分分母异常")
    return (
        p,
        member,
        expected,
        {
            "mode": COHORT,
            "name": "标普 500",
            "active": 0,
            "desired": len(info["ranges"]),
            "symbols": len(data),
            "former": 0,
            "wiki": 0,
            "ambiguous": 0,
            "independent": info["meta"],
        },
    )


def main():
    p = argparse.ArgumentParser(description="核对并导入标普历史成分增强档案")
    p.add_argument("--root", type=Path, default=Path("data/studio"))
    p.add_argument("--folder", type=Path, required=True, help="已核对版本的 sp500-data 目录")
    p.add_argument("--saber", type=Path, help="补充 FINSABER CSV 路径")
    p.add_argument("--fetch-saber", action="store_true")
    args = p.parse_args()
    if args.fetch_saber:
        from .archive_import import stream_file
        from .net import _research_session

        project, revision, name, size, digest = SABER
        url = f"https://huggingface.co/datasets/{project}/resolve/{revision}/{name}"
        args.saber = args.saber or args.folder / Path(name).name
        with _research_session() as session:
            stream_file(session, args.saber, url, size, digest)
    prepare(Store(args.root / "history"), args.folder, args.saber)


if __name__ == "__main__":
    main()
