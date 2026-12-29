"""Independent Shanghai / Shenzhen delisting sample and optional paired daily exports.

The study adds whole historical listings to the current active set. It does not
imply all delistings, recoveries, suspensions or earlier name changes are known.
Only local CSV exports are read. No online SDK or user account is required.
"""

from __future__ import annotations

import argparse
from collections import Counter
from datetime import date
from pathlib import Path
import re

import numpy as np
import pandas as pd

from .cn_archive import RESTRICTED
from .markets import date_id, stamp
from .net import FeedError
from .prices import _agrees, clean_bars
from .store import Store

BARS = "retired_cn"
BOOK = "retired_catalog_v1"
FLAGS = "retired_turnover_v1"
SOURCE = "https://baostock.com/mainContent?file=pythonAPI.md"
COLUMNS = "date code open high low close volume amount adjustflag tradestatus isST".split()


def symbol(value):
    if not re.fullmatch(r"sh\.(?:60|68)\d{4}|sz\.(?:00|30)\d{4}", value):
        raise ValueError("仅支持沪深 A 股证券代码")
    return value[3:] + "." + value[:2].upper()


def parse(frame, code, listed, removed):
    """Post-adjusted OHLC must use the separately reported nominal turnover."""
    symbol(code)
    if not set(COLUMNS).issubset(frame) or not 0 < len(frame) < 14000:
        raise ValueError("列名或历史长度不符")
    if not frame.code.eq(code).all() or not frame.adjustflag.astype(str).eq("1").all():
        raise ValueError("证券代码或复权标志不同")
    days = pd.to_datetime(frame.date, format="%Y-%m-%d", errors="raise")
    if not days.is_monotonic_increasing or days.duplicated().any() or days.isna().any():
        raise ValueError("日期缺失、乱序或重复")
    if not (listed <= days.iloc[0].date() <= days.iloc[-1].date() <= removed):
        raise ValueError("日期超出上市范围")
    if (days.iloc[0].date() - listed).days > 20 or (removed - days.iloc[-1].date()).days > 20:
        raise ValueError("收录首尾与登记日期偏差过大")
    if (days.diff().dt.days > 35).any():
        raise ValueError("存在大段缺页")
    if not frame.tradestatus.astype(str).isin(["1", "0"]).all():
        raise ValueError("交易状态不明")
    values = frame[["open", "high", "low", "close", "volume", "amount"]].apply(
        pd.to_numeric, errors="coerce"
    )
    active = frame.tradestatus.astype(str).eq("1") & (values.volume > 0) & (values.amount > 0)
    if not active.any():
        raise ValueError("缺少成交")
    op, hi, lo, cl, volume, amount = values[active].to_numpy(dtype=np.float64).T
    if (
        not np.isfinite(op + hi + lo + cl + volume + amount).all()
        or np.any(lo <= 0)
        or np.any(hi < np.maximum(op, cl) - 1e-5)
        or np.any(lo > np.minimum(op, cl) + 1e-5)
    ):
        raise ValueError("开高低收口径不符")
    if np.any(cl[1:] > 4 * cl[:-1]):
        raise ValueError("存在待核实的大幅向上跳变")
    stamps = days[active].dt.strftime("%Y%m%d").to_numpy(dtype=np.int32)
    # A missing ST flag cannot grant entry to a security.
    blocked = ~frame.loc[active, "isST"].astype(str).eq("0").to_numpy()
    info = {
        "st": stamps[blocked].tolist(),
        "turnover": amount.tolist(),
        "listed": str(listed),
        "out": str(removed),
    }
    return np.column_stack((stamps, op, hi, lo, cl, volume, cl)), info


def load_directory(path):
    listing = pd.read_csv(path / "retired.csv", dtype=str, keep_default_na=False)
    if (
        not 0 < len(listing) <= 4000
        or listing.code.duplicated().any()
        or not listing.status.eq("0").all()
        or not listing.type.eq("1").all()
    ):
        raise ValueError("请提供单一的已退市股票名录")
    output = {}
    for row in listing.itertuples():
        key = symbol(row.code)
        start = date.fromisoformat(row.ipoDate)
        end = date.fromisoformat(row.outDate)
        if not date(1989, 1, 1) <= start < end:
            raise ValueError("上市或退市日期不符")
        output[key] = (row.code, start, end)
    return output


def ingest(tape, path, through, report=print):
    directory = load_directory(path)
    entries = {}
    skipped = Counter()
    count = 0
    earliest = None
    for s, (code, start, end) in directory.items():
        file = path / (code + ".csv.gz")
        if end > through or not file.exists():
            skipped["尚未取得或晚于基准日"] += 1
            continue
        try:
            frame = pd.read_csv(
                file, dtype=str, keep_default_na=False, usecols=COLUMNS, nrows=14000
            )
            bars, meta = parse(frame, code, start, end)
        except (ValueError, OSError, EOFError, KeyError, OverflowError) as exc:
            skipped[str(exc)[:60]] += 1
            report("未通过核对", code, str(exc)[:88])
            continue
        tape.write_bars(BARS, s, "baostock", bars)
        tape.put(FLAGS, "cn", meta, s)
        entries[s] = {
            "start": str(start),
            "end": str(end),
            "last": int(bars[-1, 0]),
            "rows": len(bars),
        }
        count += len(bars)
        earliest = min(earliest or start, start)
    if not entries:
        raise FeedError("未取得通过核对的退市行情")
    summary = {
        "directory": len(directory),
        "symbols": len(entries),
        "source": SOURCE,
        "skipped": dict(skipped),
        "through": str(through),
        "start": str(earliest),
        "bars": count,
        "created": stamp(),
    }
    tape.put(BOOK, "cn", {**summary, "entries": entries})
    return summary


def extend(tape, data, through, active):
    catalog = tape.get(BOOK, "cn")
    if not catalog:
        raise FeedError("尚未导入退市股票日线")
    entries = catalog["entries"]
    desired = {
        s for s, row in entries.items() if date_id(date.fromisoformat(row["end"])) <= through
    }
    overlap = desired.intersection(set(data) | set(active))
    codes = desired - overlap
    extra = tape.read_market(BARS, codes)
    if not extra or len(extra) != len(codes):
        raise FeedError("缺少退市证券日线")
    for s, bars in extra.items():
        item = entries[s]
        if len(bars) != item["rows"] or bars[-1, 0] != item["last"] or int(bars[-1, 0]) > through:
            raise ValueError("退市证券索引不符")
    data.update(extra)
    return {
        "codes": set(extra),
        "directory": catalog["directory"],
        "added": len(extra),
        "overlap": len(overlap),
        "rejected": catalog["directory"] - len(extra) - len(overlap),
        "bars": sum(map(len, extra.values())),
        "through": catalog["through"],
        "source": catalog["source"],
    }


def apply(tape, p, archived):
    from .evidence_archive import collection

    if p.constraints is None:
        p.constraints = np.zeros_like(p.raw, dtype=np.uint8)
    p.turnover = p.raw * p.volume
    slots = {s: i for i, s in enumerate(p.symbols) if s in archived}
    n = restricted = 0
    for s, meta in collection(tape, "cn", slots, kind=FLAGS):
        j = slots[s]
        bars = tape.series(BARS, s)
        days = bars[:, 0].astype(np.int32)
        turnover = np.asarray(meta["turnover"])
        if turnover.shape != days.shape:
            raise ValueError("退市证券成交额列不完整")
        ix = np.searchsorted(p.dates, days)
        ok = (ix < len(p.dates)) & (p.dates[np.minimum(ix, len(p.dates) - 1)] == days)
        if not np.array_equal(p.closes[ix[ok], j], bars[ok, 6].astype(np.float32)):
            raise ValueError("日期或复权价格不一致")
        p.turnover[ix[ok], j] = turnover[ok]
        st = np.isin(p.dates, meta["st"])
        p.constraints[st, j] |= RESTRICTED
        restricted += int(st.sum())
        n += 1
    if n != len(slots):
        raise FeedError("退市证券状态不完整")
    return {"st": restricted}


def reference_bars(raw, code, through, quote, calendar):
    """Validate a local unadjusted BaoStock export, including ex-rights days.

    Chain the vendor's daily close/reference ratios, checked against the reported
    percentage change. Never use a carried suspension as a trade or fill a gap
    by interpolation. Candle prices, volume and turnover stay in nominal units.
    """
    from .prices import _point

    symbol(code)
    needed = set(COLUMNS) | {"preclose", "pctChg"}
    if not needed.issubset(raw) or not 0 < len(raw) < 14000:
        raise ValueError("日线字段或长度有误")
    if not (
        raw.code.eq(code).all()
        and raw.adjustflag.astype(str).eq("3").all()
        and raw.tradestatus.astype(str).isin(["0", "1"]).all()
    ):
        raise ValueError("证券代码、交易状态或复权标志不一致")
    dates = pd.to_datetime(raw.date, format="%Y-%m-%d", errors="raise")
    ids = dates.dt.strftime("%Y%m%d").to_numpy(np.int32)
    grid = np.asarray(calendar, dtype=np.int32)
    expected = grid[(grid >= ids[0]) & (grid <= date_id(through))]
    if (
        dates.isna().any()
        or ids[-1] != date_id(through)
        or np.any(np.diff(ids) <= 0)
        or not len(expected)
        or expected[-1] != ids[-1]
        or not np.array_equal(ids[ids >= expected[0]], expected)
    ):
        raise ValueError("证券日线与交易日历不对应")
    cols = "open high low close volume amount preclose pctChg".split()
    values = raw[cols].apply(pd.to_numeric, errors="coerce").to_numpy(float)
    trade = raw.tradestatus.astype(str).eq("1").to_numpy(bool)
    x = values[trade]
    if (
        not len(x)
        or not trade[-1]
        or not np.isfinite(x[:, :6]).all()
        or (x[:, :6] <= 0).any()
        or (np.nan_to_num(values[~trade, 4:6]) != 0).any()
    ):
        raise ValueError("交易状态与价格、成交量或金额矛盾")
    if not np.isfinite(x[1:, 6:]).all() or (x[1:, 6] <= 0).any():
        raise ValueError("缺少前收参考价或日涨跌幅")
    ratios = x[1:, 3] / x[1:, 6]
    if not np.allclose(ratios - 1, x[1:, 7] / 100, atol=2e-6, rtol=0):
        raise ValueError("前收参考价与日涨跌幅不对应")
    if quote.get("date") != str(through):
        raise ValueError("没有同日交叉报价")
    point = _point(quote)
    if (
        point is None
        or not np.allclose(x[-1, :4], point[1:5], rtol=0.00025, atol=0.00005)
        or not np.isclose(x[-1, 4], point[5], rtol=0.001, atol=100)
        or not _agrees(x[-1, 6], quote.get("prev"), 0.0001)
        or not quote.get("amount")
        or quote["amount"] <= 0
        or not np.isclose(x[-1, 5], quote["amount"], rtol=0.0025, atol=1e4)
    ):
        raise ValueError("最新日量价未通过交叉核对")
    adjusted = np.r_[1.0, np.cumprod(ratios)]
    adjusted *= x[-1, 3] / adjusted[-1]
    bars = clean_bars(np.column_stack([ids[trade], x[:, :5], adjusted]), through, full=True)
    if len(bars) != len(x):
        raise ValueError("开高低收未通过校验")
    return bars


def paired_bars(adjusted, raw, code, listed, through, close, overlap):
    """Join by date within the same vendor only. Never infer nominal prices from volume."""
    bars, info = parse(adjusted, code, listed, through)
    if (
        not raw.code.eq(code).all()
        or not raw.adjustflag.astype(str).eq("3").all()
        or not np.array_equal(raw.date, adjusted.date)
        or not np.array_equal(raw.tradestatus, adjusted.tradestatus)
    ):
        raise ValueError("复权与不复权记录不对应")
    cols = ["open", "high", "low", "close", "volume", "amount", "pctChg"]
    table = raw[cols].apply(pd.to_numeric, errors="coerce")
    valid = raw.tradestatus.astype(str).eq("1") & (table.volume > 0) & (table.amount > 0)
    values = table[valid].to_numpy(dtype=float)
    days = raw[valid].date.str.replace("-", "", regex=False).to_numpy(dtype=np.int32)
    if (
        not np.array_equal(days, bars[:, 0])
        or days[-1] != date_id(through)
        or not _agrees(values[-1, 3], close)
        or not np.array_equal(values[:, 4], bars[:, 5])
        or not np.allclose(values[:, 5], info["turnover"], rtol=1e-6)
        or not np.allclose(bars[1:, 6] / bars[:-1, 6] - 1, values[1:, 6] / 100, rtol=0, atol=0.0002)
    ):
        raise ValueError("两套成交记录或逐日收益核对失败")
    combined = clean_bars(np.column_stack((days, values[:, :5], bars[:, 6])), through, full=True)
    if (
        len(combined) != len(bars)
        or len(overlap) < 60
        or len(combined) < 60
        or not np.array_equal(combined[-60:, 0], overlap[-60:, 0])
        or not np.allclose(
            combined[-60:, 6] / combined[-1, 6], overlap[-60:, 6] / overlap[-1, 6], rtol=0.003
        )
    ):
        raise ValueError("近期 60 个重叠交易日未通过核对")
    return combined


def deepen_listed(tape, path, snapshot, report=print):
    """Fill early gaps with a longer complete series, keeping live research unchanged."""
    through = date.fromisoformat(snapshot["asOf"])
    kept = added = 0
    for file in sorted((path / "early1").glob("*.csv.gz")):
        if not re.fullmatch(r"(?:sh\.(?:60|68)|sz\.(?:00|30))\d{4}\.csv\.gz", file.name):
            continue
        code = file.name.removesuffix(".csv.gz")
        key = symbol(code)
        row = snapshot["rows"].get(key) or {}
        quote = row.get("quote", {})
        if not row.get("listed") or quote.get("date") != str(through) or not quote.get("amount"):
            continue
        old = tape.series("cn", key)
        if old is None or old[-1, 0] != date_id(through):
            continue
        try:
            adj, raw = [
                pd.read_csv(
                    src, dtype=str, keep_default_na=False, nrows=14000, usecols=[*COLUMNS, "pctChg"]
                )
                for src in (file, path / "early3" / file.name)
            ]
            full = paired_bars(
                adj, raw, code, date.fromisoformat(row["listed"]), through, quote.get("price"), old
            )
        except (ValueError, OSError, EOFError, KeyError, OverflowError, FeedError) as exc:
            report("未通过核对", code, str(exc)[:88])
            continue
        if len(full) > len(old) and full[0, 0] < old[0, 0]:
            tape.write_bars("cn", key, "baostock", full)
            kept += 1
            added += len(full) - len(old)
    return {"expanded": kept, "added": added}


def main():
    parser = argparse.ArgumentParser(description="补充已退市沪深股票的历史对照")
    parser.add_argument("--folder", type=Path, required=True)
    parser.add_argument(
        "--listed", action="store_true", help="按配对的本地日线文件延长在市沪深股票档案"
    )
    parser.add_argument("--root", type=Path, default=Path("data/studio"))
    args = parser.parse_args()
    latest = Store(args.root).latest("cn")
    if not latest:
        parser.error("请先更新 A 股名录")
    tape = Store(args.root / "history")
    if args.listed:
        print(deepen_listed(tape, args.folder, latest))
    else:
        print(ingest(tape, args.folder, date.fromisoformat(latest["asOf"])))


if __name__ == "__main__":
    main()
