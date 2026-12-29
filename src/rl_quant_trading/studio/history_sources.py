"""Manual source adapters for the optional local history archive.

This archive never supplies a present-day recommendation. Symbols are matched
by market, corporate identity where available and date. Missing former members
remain visible in the coverage denominator.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date
import csv
import hashlib
from io import StringIO
from pathlib import Path
import re
import zipfile

import numpy as np
import pandas as pd

from .markets import MARKETS, date_id, iso
from .depth import covers
from .net import Client, FeedError
from .prices import _agrees, _yahoo, clean_bars
from .store import Store
from . import cn_archive
from .universe import non_equity

WIKI_HASH = "adfd226694c6f3ec2c56b585d973764180a39a3ec516601721e90096dc1de94f"
CN_REV = "c85b24f1f6ed69e8b615ebbe42f7e66b29b4c830"
US_REV = "6dbde3d1160add8a45ce407d226929854229f8c9"
PIT_REV = "bdb5c01084b314a94edfad155547d9373d0d8191"
PIT_BASE = f"https://raw.githubusercontent.com/AndyLongest/HistoricalIndexPrices/{PIT_REV}/data"
MEMBERS = {
    "cn": (
        f"https://raw.githubusercontent.com/dongzhaohe321418-lab/csi300-spmo-index/{CN_REV}/data/processed/csi300_membership_intervals.csv",
        "a256ff024788845b319bd03afe0a23406954af0a0ce0c81de10965cedfb1aa17",
    ),
    "us": (
        f"https://raw.githubusercontent.com/fja05680/sp500/{US_REV}/S%26P%20500%20Ticker%20Intervals.csv",
        "d07aeb03c410cf039c2e08ed640a467bbb39488a0cc916a31b9865d3aa6f6aff",
    ),
}
ARCHIVE_START = {"cn": date(1990, 1, 1), "hk": date(1960, 1, 1), "us": date(1900, 1, 1)}
CN_INDEX = "https://proxy.finance.qq.com/ifzqgtimg/appstock/app/newfqkline/get"


def csv_rows(raw, digest):
    if hashlib.sha256(raw).hexdigest() != digest:
        raise FeedError("历史来源版本与预期不符")
    return list(csv.DictReader(StringIO(raw.decode("utf-8-sig"))))


def import_wiki(store: Store, path: Path, progress=print):
    """Optional 2018 vintage. Never load pre-built Python objects from data archives."""
    with path.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != WIKI_HASH:
            raise FeedError("请选择校验通过的 Quandl WIKI 第 1 版压缩包")
    columns = ["date", "open", "high", "low", "close", "volume", "adj_close"]
    saved = set()

    def write(frame):
        batch = []
        for ticker, table in frame.groupby("ticker", sort=False):
            symbol = str(ticker).replace("-", ".").replace("_", ".")
            if not re.fullmatch("[A-Z]{1,6}(?:[.][A-Z])?", symbol):
                continue
            if symbol in saved:
                raise FeedError("旧报价代码重复，需要人工核对")
            table = table[columns].copy()
            table["date"] = table["date"].str.replace("-", "", regex=False).astype("int32")
            bars = clean_bars(table.to_numpy(), date(2018, 3, 27), full=True)
            if len(bars) < 127:
                continue
            batch.append((symbol, "wiki", bars))
            saved.add(symbol)
        store.write_bars_many("wiki_us", batch)
        progress("WIKI", len(saved))

    with zipfile.ZipFile(path) as package, package.open("WIKI_PRICES.csv") as f:
        current = None
        for rows in pd.read_csv(
            f,
            keep_default_na=False,
            na_values=[""],
            usecols=["ticker", *columns],
            chunksize=250_000,
        ):
            if current is not None:
                rows = pd.concat([current, rows], ignore_index=True)
            last = rows["ticker"] == rows["ticker"].iloc[-1]
            write(rows[~last])
            current = rows[last]
        if current is not None:
            write(current)
    return len(saved)


def parse_members(m, raw):
    rows = csv_rows(raw, MEMBERS[m][1])
    spans = []
    for r in rows:
        if m == "cn":
            s = r["code"]
            if not re.fullmatch(r"\d{6}", s):
                raise FeedError("成分代码格式异常")
            s += ".SH" if s.startswith("6") else ".SZ"
            company = r["name"]
        else:
            s = r["ticker"].replace("-", ".")
            company = r["company"]
        start = date_id(date.fromisoformat(r["start_date"]))
        end = date_id(date.fromisoformat(r["end_date"])) if r["end_date"] else 99991231
        if start >= end:
            raise FeedError("成分区间重叠或方向异常")
        spans.append([s, start, end, company])
    return spans


def read_china_index(rows, through):
    """Use chronological Tencent quotes and reject non-trading seed observations."""
    distinct = {}
    for r in rows:
        dt = date.fromisoformat(r[0])
        if dt > through or dt.weekday() >= 5:
            continue
        op, close, high, low, vol = map(float, r[1:6])
        if dt in distinct and not _agrees(close, distinct[dt][4], 0.0001):
            raise FeedError("指数重叠区间不一致")
        distinct[dt] = [date_id(dt), op, high, low, close, vol, close]
    bars = clean_bars([distinct[t] for t in sorted(distinct)], through, index=True, full=True)
    dates = [date.fromisoformat(iso(v)) for v in bars[:, 0]]
    if dates[-1] != through or any((b - a).days > 23 for a, b in zip(dates, dates[1:])):
        raise FeedError("指数历史存在大段缺失或末日不符")
    return bars


def indexes(tape: Store, client: Client, m: str, through: date, *, incremental=False):
    market = MARKETS[m]
    namespace = "bench_" + m
    old = tape.bar_info(namespace) if incremental else {}

    def current(code):
        return old.get(code, {}).get("last_day") == date_id(through)

    def save(code, source, bars):
        if code in old:
            if not covers(tape.series(namespace, code), bars):
                raise FeedError("新基准缺少旧日期，已保留原档案")
        client.check()
        tape.write_bars(namespace, code, source, bars)

    if m == "cn":
        extra = (("000905", 2006), ("000852", 2013)) if tape.get(cn_archive.MEMBERS, "cn") else ()
        for code, start in (("000001", 1990), ("000300", 2004), *extra):
            if current(code + ".SH"):
                continue
            data = []
            key = "sh" + code
            for y in range(start, through.year + 1, 2):
                param = f"{key},day,{y}-01-01,{y + 1}-12-31,640,qfq"
                result = client.json(CN_INDEX, params={"param": param}, gap=1.8, timeout=20)[
                    "data"
                ][key]
                data += result.get("day") or result["qfqday"]
            bars = read_china_index(data, through)
            save(code + ".SH", "tencent", bars)
    else:
        if current(market.benchmark):
            return
        index = _yahoo(
            client, market, market.benchmark, {}, through, since=ARCHIVE_START[m], index=True
        )
        if index[-1, 0] != date_id(through):
            raise FeedError("指数数据尚不完整")
        save(market.benchmark, "yahoo", index)


def archive_stock(client, market, code, quote, day):
    bars = _yahoo(client, market, code, quote, day, since=ARCHIVE_START[market.code])
    if bars[-1, 0] != date_id(day) or not _agrees(bars[-1, 4], quote.get("price")):
        raise FeedError("日线与独立收盘价不一致")
    return bars


def point_rows(code, m, raw):
    """Only original-listing observations. No fills across membership changes."""
    records = []
    for row in csv.DictReader(StringIO(raw.decode("utf-8-sig"))):
        if row["symbol"] != code or row["currency"] != {"cn": "CNY", "hk": "HKD", "us": "USD"}[m]:
            raise FeedError("证券代码或币种不匹配")
        if row["has_ohlcv"].lower() != "true" or row["quality_flag"]:
            continue
        if row["price_basis"] != "split_and_dividend_adjusted" and not (
            m == "cn" and row["price_basis"] == "raw_reconstructed_from_qlib"
        ):
            # Raw prices without an adjustment factor are not suitable returns.
            continue
        dt = date_id(date.fromisoformat(row["date"]))
        daily = list(map(float, [row[k] for k in ("open", "high", "low", "close", "volume")]))
        if row["adjustment_factor"] and m == "hk":
            scale = float(row["adjustment_factor"])
            if scale <= 0:
                continue
            daily[:4] = [v / scale for v in daily[:4]]
        adjusted = float(row["close"])
        if m == "cn":
            if not row["normalized_adj_close"] or not row["adjustment_factor"]:
                continue
            adjusted = float(row["normalized_adj_close"])
            if not _agrees(daily[3] * float(row["adjustment_factor"]), adjusted):
                raise FeedError("历史价格复权因子不一致")
        records.append([dt, *daily, adjusted])
    return clean_bars(records, date(2025, 8, 22), full=True)


def point_map(raw):
    return csv_rows(raw, "16c7c656393591d45d5e8bf0cb228c4b88f0a76fa1a70ff59a8d55c5d510dde8")


def import_point(store, m, company, raw):
    folder = {"hk": "hsi", "us": "sp500", "cn": "csi300"}[m]
    name = company["folder_symbol"]
    if company["index_folder"] != folder or company["mapping_confidence"] != "high":
        raise FeedError("来源代码不明确")
    symbol = ("0" + name[2:] + ".HK") if m == "hk" else name.replace("-", ".")
    if m == "cn":
        if not re.fullmatch(r"(SH|SZ)\d{6}", name):
            raise FeedError("A 股代码无效")
        symbol = name[2:] + "." + name[:2]
    if len(raw.splitlines()) != int(company["price_rows"]) + 1:
        raise FeedError("历史行数与来源不一致")
    if m == "hk" and not re.fullmatch(r"HK\d{4}", name):
        raise FeedError("港股代码无效")
    bars = point_rows(name, m, raw)
    store.write_bars("former_" + m, symbol, "historical-index", bars)
    return symbol


def member_cutoff(p, member, expected, delayed):
    """Keep earlier prices, but stop at a well-covered date during a partial refresh."""
    if not delayed or expected[-1] <= 0:
        return len(p.dates)
    positions = [j for j, code in enumerate(p.symbols) if code in delayed]
    if not positions or not member[-1, positions].any():
        return len(p.dates)
    start = max(0, len(p.dates) - 11)
    seen = np.sum(member[start:] & np.isfinite(p.closes[start:]), axis=1)
    required = expected[start:]
    good = np.flatnonzero((required > 0) & (seen * 10 >= required * 9))
    if not len(good):
        raise FeedError("近 11 个交易日没有足够的成分报价，沿用上次研究")
    return int(start + good[-1] + 1)


def recent_members(stage, desired, excluded, idx, through):
    """Preserve a lagging member's observations without inventing any missing dates."""
    floor = idx[max(0, len(idx) - 11), 0]
    return {
        s
        for s in desired
        if s not in excluded and s in stage and floor <= stage[s]["last_day"] < through
    }


def read_inputs(db: Store, tape: Store, m: str, mode: str):
    """Construct an independent, reproducible price panel and membership mask."""
    from .factors import panel
    from .monthly import mask as monthly_mask
    from . import hk_early

    if m == "us" and mode == "usplus":
        from .us_tape import read

        return read(db, tape)

    if m == "hk" and mode in hk_early.MODES:
        return hk_early.read(db, tape, mode)

    if m == "cn" and mode in cn_archive.SUBSETS:
        return cn_archive.read_subset(tape, mode, int(db.latest(m)["asOf"].replace("-", "")))
    if (
        mode not in ("broad", "members", "vintage", "exits")
        or (mode == "vintage" and m != "us")
        or (mode == "exits" and m != "cn")
    ):
        raise ValueError("不支持的研究范围")
    market = MARKETS[m]
    broad = mode in ("broad", "exits")
    as_of = db.latest(m)
    through = int(as_of["asOf"].replace("-", ""))
    bench = "000001.SH" if m == "cn" and broad else market.benchmark
    idx = tape.series("bench_" + m, bench)
    if idx is None:
        raise FeedError("缺少长期基准")
    idx = idx[idx[:, 0] <= through]
    if idx[-1, 0] != through:
        raise FeedError("基准尚未更新至本期")
    stage = tape.bar_info(m)
    excluded = {s for s, r in as_of["rows"].items() if non_equity(m, r)}
    current = {
        s
        for s, v in as_of["rows"].items()
        if v["quote"].get("date") == as_of["asOf"]
        and v["quote"].get("amount", 0) > 0
        and v["quote"].get("change") is not None
    }
    listings = {
        s: int(v["listed"].replace("-", "")) for s, v in as_of["rows"].items() if v.get("listed")
    }
    del as_of
    spans = []
    months = {}
    former = {}
    if not broad:
        if m in ("cn", "us"):
            spans = tape.get("intervals", m) or []
            if not spans:
                raise FeedError("缺少历史成分变更")
        if m == "hk":
            former = tape.read_market("former_hk", set(tape.bar_info("former_hk")))
            if len(former) != 97:
                raise FeedError("恒指历史文件不完整")
        if m in ("cn", "us") and mode != "vintage":
            former = tape.read_market("former_" + m, set(tape.bar_info("former_" + m)))
        if m in ("cn", "hk"):
            from .monthly import capture

            # These snapshots are intentionally delayed by a month after their label.
            start = date(2026, 7, 1) if m == "cn" else date(2023, 8, 1)
            months = dict(
                capture(db, Client(), m, start, date.fromisoformat(iso(through)), offline=True)
            )
    desired = (
        current
        if broad
        else {r[0] for r in spans} | set(former) | {s for values in months.values() for s in values}
    )
    active_keys = {s for s in desired if s in stage and stage[s]["last_day"] == through} - excluded
    delayed = recent_members(stage, desired, excluded, idx, through) if mode == "members" else set()
    active_keys.update(delayed)
    data = tape.read_market(m, active_keys) if mode != "vintage" else {}
    for code in listings.keys() & data.keys():
        data[code] = data[code][data[code][:, 0] >= listings[code]]
        if not len(data[code]):
            del data[code]
    former_count = wiki_count = 0
    if not broad:
        if m == "cn":
            # The domestic snapshot includes names that disappeared from the current
            # directory. Use whole dated series only, never splice two adjustments.
            supplements = tape.read_market(cn_archive.QUOTED, desired - set(data))
            for s, bars in supplements.items():
                if s in listings:
                    bars = bars[bars[:, 0] >= listings[s]]
                if len(bars) > len(former.get(s, ())):
                    former[s] = bars
        for s, bars in former.items():
            if s not in data and s in desired:
                data[s] = bars
                former_count += 1
        if m == "us":
            old = tape.read_market("wiki_us", desired - set(data))
            data.update(old)
            wiki_count = len(old)
        if mode == "vintage":
            idx = idx[idx[:, 0] <= 20180327]
    cohort = {}
    if mode == "exits":
        from . import retired

        cohort = retired.extend(tape, data, through, current)
        former_count = cohort["added"]
    if not data:
        raise FeedError("没有足够的历史记录")
    first = max(int(idx[0, 0]), min(int(v[0, 0]) for v in data.values()))
    if not broad:
        # Keep pre-membership observations for moving-average and volatility warm-up.
        first = max(first, {"us": 19940101, "hk": 20130101, "cn": 20050101}[m])
    p = panel(market, idx[idx[:, 0] >= first], data)
    del data
    coverage = {
        "name": "上证综指" if bench == "000001.SH" else market.index_name,
        "mode": mode,
        "active": len(current),
        "desired": len(desired) + cohort.get("directory", 0),
        "symbols": len(p.symbols),
        "former": former_count,
        "wiki": wiki_count,
        "ambiguous": 0,
    }
    if m == "cn":
        coverage["constraints"] = cn_archive.flags(tape, p)
        if cohort:
            codes = cohort.pop("codes")
            coverage["exits"] = {**cohort, **retired.apply(tape, p, codes)}
    if broad:
        return p, None, None, coverage
    mask = np.zeros(p.closes.shape, dtype=bool)
    expected = np.zeros(len(p.dates), dtype=np.int32)
    slots = {s: i for i, s in enumerate(p.symbols)}
    if spans:
        # A ticker can refer to multiple issuers. Suppress every ambiguous code
        # from the eligible set, keeping it in expected breadth for transparency.
        entities = defaultdict(set)
        for s, _, _, company in spans:
            entities[s].add(company)
        coverage["ambiguous"] = sum(len(v) > 1 for v in entities.values())
        for s, lo, hi, _ in spans:
            begin, end = np.searchsorted(p.dates, [lo, hi])
            expected[begin:end] += 1
            if s in slots and len(entities[s]) == 1:
                mask[begin:end, slots[s]] = True
    if m == "hk":
        # Dated quote observations, not a claim to reconstruct unquoted members.
        for s, bars in former.items():
            if s in slots:
                mask[:, slots[s]] = np.isin(p.dates, bars[:, 0])
        # The historical file lists only members with recorded prints. It cannot
        # establish how many should have been quoted. Keep early denominators unknown.
        coverage["verifiedFrom"] = "2023-08-01"
        coverage["missingFormer"] = 4
    if months:
        other, count = monthly_mask(p, months)
        use = p.dates >= (20260701 if m == "cn" else 20230801)
        mask[use] = other[use]
        expected[use] = count[use]
    if delayed:
        stop = member_cutoff(p, mask, expected, delayed)
        coverage["recentlyMissing"] = len(delayed)
        coverage["panelThrough"] = iso(p.dates[stop - 1])
        coverage["skippedTail"] = len(p.dates) - stop
        if stop < len(p.dates):
            p = p.at(slice(0, stop))
            mask = mask[:stop]
            expected = expected[:stop]
    return p, mask, expected, coverage
