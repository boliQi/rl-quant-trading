"""Close-to-close comparison on historical S&P constituents, independent of the OHLC study.

Rows are overlapping fixed-horizon outcomes, never capital compounded at each signal.
This reader only imports a manually supplied, digest-verified public snapshot.
"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
import re

import numpy as np

from .evidence_archive import check_file
from .markets import MARKETS, HORIZONS, iso, stamp
from .store import Store
from .net import Client, _research_session
from .timing import STRESS
from .validation import PICKS

SOURCE = "https://github.com/Johnbrick123/sp500-data"
KEY = "us_close_study_v1"
FILES = {
    "prices.parquet": "600dd2f649c1906c422ae1d5170abe123df2dff183e4112e6c6e5582bb38e164",
    "membership_intervals.parquet": "a68fc79922980db6545d2d23e2e2ad8ac90c0a03072efeeb3dcbe1f73349998b",
    "no_trade_days.csv": "b02752ed51a1fa7b19b0f90771e28cc87a9e546da1e87d8fd559d669da383821",
}
WINDOW = 63
MINIMUM = 0.7
METHODS = ("equal", "momentum", "quiet", "reversal")


def membership(dates, symbols, spans):
    lookup = {s: i for i, s in enumerate(symbols)}
    member = np.zeros((len(dates), len(symbols)), bool)
    for symbol, start, end in spans:
        col = lookup[symbol]
        if not start < end:
            raise ValueError("无效历史成分日期")
        begin, stop = np.searchsorted(dates, [start, end])
        if member[begin:stop, col].any():
            raise ValueError("重复历史成分区间")
        member[begin:stop, col] = True
    return member


def local_manifest(path):
    """Both the close study and the OHLCV study must use the same release."""
    manifest = path / "sha256.json"
    if not manifest.is_file():
        return FILES
    digests = json.loads(manifest.read_text("utf-8"))
    if (
        not isinstance(digests, dict)
        or set(digests) != set(FILES)
        or any(
            not isinstance(v, str) or not re.fullmatch(r"[0-9a-f]{64}", v) for v in digests.values()
        )
    ):
        raise ValueError("历史价格校验清单异常")
    return digests


def _check_paths(path, digests):
    if set(digests) != set(FILES):
        raise ValueError("缺少历史价格、成分或停牌清单")
    for name, digest in digests.items():
        check_file(path / name, digest)


def read(path, benchmark, *, digests=None):
    import pandas as pd
    import pyarrow.parquet as pq

    _check_paths(path, digests or FILES)
    changes = pq.read_table(
        path / "membership_intervals.parquet", columns=["ticker", "start", "end"]
    ).to_pandas()
    symbols = pd.Index(sorted(set(changes.ticker)))
    if not 1000 <= len(symbols) <= 4000 or any(
        not re.fullmatch(r"[A-Z0-9.\-]{1,22}", s) for s in symbols
    ):
        raise ValueError("历史成分数量或证券标识异常")
    spans = [
        (
            x.ticker,
            int(x.start.strftime("%Y%m%d")),
            99991231 if pd.isna(x.end) else int(x.end.strftime("%Y%m%d")),
        )
        for x in changes.itertuples()
    ]
    dates = benchmark[benchmark[:, 0] >= 19680101, 0].astype(np.int32)
    if not len(dates) or np.any(np.diff(dates) <= 0):
        raise ValueError("缺少可用的交易日历")
    sessions = pd.to_datetime(dates, format="%Y%m%d")
    quotes = np.full((len(dates), len(symbols)), np.nan, dtype=np.float64)
    table = pq.ParquetFile(path / "prices.parquet")
    for batch in table.iter_batches(
        batch_size=300_000, columns=["date", "ticker", "adj_close", "source"]
    ):
        data = batch.to_pandas()
        i = sessions.get_indexer(data.date)
        j = symbols.get_indexer(data.ticker)
        valid = (i >= 0) & (j >= 0) & (data.source.to_numpy() != "carried-patch")
        close = data.adj_close.to_numpy()[valid]
        i, j = i[valid], j[valid]
        if not (np.isfinite(close) & (close > 0)).all():
            raise ValueError("收到无效收盘价")
        if np.isfinite(quotes[i, j]).any() or len(
            np.unique(i.astype(np.int64) * len(symbols) + j)
        ) != len(close):
            raise ValueError("同一证券存在重复交易日")
        quotes[i, j] = close
    with (path / "no_trade_days.csv").open("r", encoding="utf-8-sig", newline="") as stream:
        exceptions = list(csv.DictReader(stream))
    i = sessions.get_indexer(pd.to_datetime([x["date"] for x in exceptions]))
    j = symbols.get_indexer([x["ticker"] for x in exceptions])
    valid = (i >= 0) & (j >= 0)
    quotes[i[valid], j[valid]] = np.nan
    member = membership(dates, symbols, spans)
    expected = member.sum(axis=1)
    have = (member & np.isfinite(quotes)).sum(axis=1)
    ok = np.flatnonzero((dates >= 19700102) & (have >= 450))
    if not len(ok):
        raise ValueError("历史成分覆盖过少")
    start, stop = ok[0], ok[-1] + 1
    if (expected[start:stop] < 480).any() or (expected[start:stop] > 525).any():
        raise ValueError("历史成分人数异常")
    if (have[start:stop] < 0.9 * expected[start:stop]).any():
        raise ValueError("部分交易日收盘价覆盖不足")
    return dates[:stop], quotes[:stop], member[:stop], list(symbols)


def select(closes, member, *, minimum=300):
    """Select on the signal date. No reference to future membership or future quotes."""
    import bottleneck as bn

    if closes.shape != member.shape or len(closes) <= WINDOW:
        raise ValueError("历史长度不足")
    if minimum < PICKS:
        raise ValueError("候选数量不足")
    daily = np.full_like(closes, np.nan)
    daily[1:] = closes[1:] / closes[:-1] - 1
    vol = bn.move_std(daily.T.copy(), window=WINDOW, min_count=WINDOW, axis=1, ddof=1).T
    del daily
    eligible = member & np.isfinite(vol) & (vol > 0)
    # A large day-to-day missing block cannot be silently dropped from the benchmark.
    valid = eligible.sum(axis=1) >= np.maximum(minimum, member.sum(axis=1) * MINIMUM)
    ix = np.flatnonzero(valid)
    if not len(ix):
        raise ValueError("没有可比较的历史信号")
    picks = {}
    for name in METHODS[1:]:
        if name == "quiet":
            scores = -vol[ix]
        else:
            lag = WINDOW if name == "momentum" else 5
            scores = closes[ix] / closes[ix - lag] - 1
            if name == "reversal":
                scores = -scores
        scores[~eligible[ix]] = -np.inf
        picks[name] = np.argsort(-scores, axis=1, kind="stable")[:, :PICKS].astype(np.int32)
    return ix, eligible, picks


def outcomes(start, exit_price, last, cost):
    """Unfilled buys stay in cash. Unpriced exits remain marked and are separately stressed."""
    bought = np.isfinite(start)
    sold = bought & np.isfinite(exit_price)
    if np.any(bought & ~np.isfinite(last)):
        raise ValueError("持有期估值缺失")
    gross = np.divide(last, start, out=np.ones_like(start, dtype=float), where=bought)
    base = np.where(bought, gross / (1 + cost / 2), 1.0) * np.where(sold, 1 - cost / 2, 1.0) - 1
    half = (cost + STRESS) / 2
    hard = np.where(sold, gross * (1 - half) / (1 + half), np.where(bought, 0.0, 1.0)) - 1
    return base, hard, ~bought, bought & ~sold


def _stats(values, ix, dates, h, reference):
    net, hard, missed, unresolved, size = values.T
    j = int(np.argmin(net))
    return {
        "n": len(net),
        "mean": float(net.mean()),
        "median": float(np.median(net)),
        "win": float(np.mean(net > 0)),
        "beat": float(np.mean((net - reference) > 1e-12)) if reference is not None else None,
        "high": float(net.max()),
        "low": float(net[j]),
        "worst": iso(dates[ix[j]]),
        "entry": iso(dates[ix[j] + 1]),
        "end": iso(dates[ix[j] + h + 1]),
        "stress": float(hard.mean()),
        "missing": int(missed.sum()),
        "locked": int(unresolved.sum()),
        "attempts": int(size.sum()),
    }


def compare(dates, prices, ix, eligible, picks, h, cost):
    import bottleneck as bn

    signals = ix[ix + h + 1 < len(dates)]
    if not len(signals):
        raise ValueError("没有已到期的信号")
    arrays = {k: [] for k in METHODS}
    carry = bn.push(prices, axis=0)
    # Bound the size of the dense all-stock reference.
    for start in range(0, len(signals), 160):
        part = slice(start, min(start + 160, len(signals)))
        t = signals[part]
        b, e = t + 1, t + 1 + h
        outcome = outcomes(prices[b], prices[e], carry[e], cost)
        for key in METHODS:
            if key == "equal":
                valid = eligible[t]
                size = valid.sum(axis=1)
                net, stressed, missed, locked = [np.where(valid, x, 0).sum(axis=1) for x in outcome]
            else:
                choice = picks[key][part]
                size = np.full(len(t), choice.shape[1])
                net, stressed, missed, locked = [
                    np.take_along_axis(x, choice, axis=1).sum(axis=1) for x in outcome
                ]
            arrays[key].append(np.column_stack([net / size, stressed / size, missed, locked, size]))
    values = {k: np.concatenate(v) for k, v in arrays.items()}

    def summary(sel):
        return {
            k: _stats(
                v[sel], signals[sel], dates, h, values["equal"][sel, 0] if k != "equal" else None
            )
            for k, v in values.items()
        }

    years = dates[signals] // 10000
    return {
        "first": iso(dates[signals[0]]),
        "lastSignal": iso(dates[signals[-1]]),
        "last": iso(dates[signals[-1] + 1 + h]),
        "n": len(signals),
        "methods": summary(slice(None)),
        "years": [{"year": int(y), "methods": summary(years == y)} for y in np.unique(years)],
    }


def evaluate(dates, prices, member, symbols):
    dates = dates.astype(np.int32)
    ix, eligible, picks = select(prices, member)
    span = member.sum(axis=1) > 0
    n = int(member.sum())
    have = int((member & np.isfinite(prices)).sum())
    cost = MARKETS["us"].cost_bps
    return {
        "source": SOURCE,
        "created": stamp(),
        "from": iso(dates[span][0]),
        "through": iso(dates[-1]),
        "sessions": int(span.sum()),
        "symbols": len(symbols),
        "expected": n,
        "available": have,
        "cost": cost,
        "extraCost": round(STRESS * 10000),
        "positions": PICKS,
        "window": WINDOW,
        "minimum": MINIMUM,
        "minCount": 300,
        "typical": int(np.median(eligible[ix].sum(axis=1))),
        "study": {
            str(h): compare(dates, prices, ix, eligible, picks, h, cost / 10000) for h in HORIZONS
        },
    }


def import_data(tape, path, *, digests=None):
    ref = tape.series("bench_us", "^GSPC")
    if ref is None:
        raise ValueError("请先扩充美股长期基准")
    report = evaluate(*read(path, ref, digests=digests))
    report["files"] = digests or FILES
    old = tape.get(KEY, "us")
    if old and old["through"] > report["through"]:
        raise ValueError("档案早于上次记录")
    tape.put(KEY, "us", report)
    return report


def release_files(client):
    """Use only matching assets from a single public release with published digests."""
    url = "https://api.github.com/repos/Johnbrick123/sp500-data/releases/tags/data"
    metadata = client.json(url, max_bytes=2_000_000, timeout=20)
    files = {}
    for item in metadata["assets"]:
        name = item.get("name")
        if name not in FILES:
            continue
        digest = re.fullmatch(r"sha256:([0-9a-f]{64})", item.get("digest") or "")
        target = f"{SOURCE}/releases/download/data/{name}"
        size = item.get("size")
        if (
            name in files
            or item.get("browser_download_url") != target
            or not digest
            or not isinstance(size, int)
            or not 0 < size <= 600_000_000
        ):
            raise ValueError("无法核对历史价格发布清单")
        files[name] = (target, size, digest[1])
    if set(files) != set(FILES):
        raise ValueError("历史价格发布清单不完整")
    return files


def fetch_release(base, client):
    from .archive_import import stream_file

    files = release_files(client)
    digests = {k: v[2] for k, v in files.items()}
    path = base / digests["prices.parquet"][:16]
    with _research_session() as session:
        for name, (target, size, digest) in sorted(files.items()):
            print(name, size, flush=True)
            stream_file(session, path / name, target, size, digest)
    # The provider revises the active release. Never mix two versions.
    if files != release_files(client):
        raise ValueError("下载期间档案变更，请重新核对")
    manifest = path / "sha256.json"
    if not manifest.exists():
        with manifest.open("x", encoding="utf-8") as f:
            json.dump(digests, f)
    return path, digests


def main():
    parser = argparse.ArgumentParser(description="验证历史成分收盘价资料并离线计算")
    parser.add_argument("--root", type=Path, default=Path("data/studio"))
    parser.add_argument("--folder", type=Path, required=True)
    parser.add_argument(
        "--fetch", action="store_true", help="下载公开发布的成分、停牌、历史价三份档案"
    )
    args = parser.parse_args()
    if args.fetch:
        path, hashes = fetch_release(args.folder, Client())
        print("本地档案", path, flush=True)
    else:
        path = args.folder
        hashes = local_manifest(path)
    result = import_data(Store(args.root / "history"), path, digests=hashes)
    print(json.dumps({k: v for k, v in result.items() if k != "study"}, ensure_ascii=False))


if __name__ == "__main__":
    main()
