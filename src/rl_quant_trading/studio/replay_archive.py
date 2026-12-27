"""Instrument archive catalog for historical chart replay. No aliases between price series.

The key is (market, book, instrument); matching a current ticker never grants a
historical identity. Optional names and first dates are bound to individual files.
A missing catalog does not prevent opening the unmodified local bars.
"""

from __future__ import annotations

import argparse
from collections import defaultdict
from contextlib import closing
import csv
from dataclasses import dataclass
from datetime import date
from pathlib import Path
import re
import sqlite3
import zlib

import numpy as np

from .markets import MARKETS, iso, stamp
from .net import FeedError
from .store import Store, unpack

KEY = "replay_names_v1"
SYMBOL = re.compile(r"[A-Z0-9][A-Z0-9._-]{0,31}")
FORMER = "原始成分档案，只展示源文件内有开高低收与成交量的日期。中途可能缺段。"
CURRENT = "以当前名录回看，包括仍有旧行情的无成交证券。只用于图表，存在幸存者偏差。"


@dataclass(frozen=True)
class Book:
    key: str
    market: str
    table: str
    name: str
    sources: tuple[str, ...]
    basis: str
    note: str


BOOKS = (
    Book(
        "retired",
        "cn",
        "retired_cn",
        "A 股退市档案",
        ("baostock",),
        "后复权",
        "取退市前的真实成交日。最后一根日线不一定是退市日，不能按末价推断清算回款。",
    ),
    Book(
        "local",
        "cn",
        "local_cn",
        "Qlib 独立日线",
        ("qlib",),
        "复权",
        "按独立日历与复权因子还原。与当前名录同代码不能证明是同一段上市经历。",
    ),
    Book("former", "cn", "former_cn", "沪深 300 旧档案", ("historical-index",), "复权", FORMER),
    Book(
        "early",
        "hk",
        "hk_retired_v1",
        "早期恒指个股",
        ("hsi-early",),
        "拆股调整",
        "独立旧股档案截至 2014 年底，处理已核对的拆股。未计完整分红和后续对价。",
    ),
    Book("former", "hk", "former_hk", "恒指历史成分", ("historical-index",), "复权", FORMER),
    Book(
        "sp",
        "us",
        "sp_ohlcv_v1",
        "标普增强档案",
        ("sp500-data", "WIKI", "FINSABER"),
        "复权",
        "保留历史证券标识及日期后缀。显示该档案有行情的区间，并不表示全程在指数中。",
    ),
    Book(
        "wiki",
        "us",
        "wiki_us",
        "WIKI 独立日线",
        ("wiki",),
        "复权",
        "旧版 WIKI 行情截至 2018 年 3 月。按文件原始标识查找，不能直接套用今天的公司名。",
    ),
    Book("former", "us", "former_us", "标普历史成分", ("historical-index",), "复权", FORMER),
)
SOURCES = {
    "baostock": "BaoStock",
    "qlib": "Qlib",
    "historical-index": "HistoricalIndexPrices",
    "hsi-early": "Option Trading Tips",
    "sp500-data": "sp500-data",
    "wiki": "Quandl WIKI",
    "WIKI": "Quandl WIKI",
    "FINSABER": "FINSABER",
}
TABLES = {(s.market, s.key): s for s in BOOKS}


def _label(value):
    if not isinstance(value, str):
        return ""
    return " ".join(value.split())[:120]


def _names(tape, m, retired_path, point_path):
    names = defaultdict(dict)
    if m == "cn" and retired_path:
        from . import retired

        directory = retired.load_directory(retired_path)
        entries = (tape.get(retired.BOOK, m) or {}).get("entries", {})
        with (retired_path / "retired.csv").open(newline="", encoding="utf-8-sig") as stream:
            for row in csv.DictReader(stream):
                symbol = retired.symbol(row["code"])
                known = entries.get(symbol)
                if not known:
                    continue
                code, start, end = directory[symbol]
                if code != row["code"] or str(start) != known["start"] or str(end) != known["end"]:
                    raise FeedError("退市标识和登记日期不匹配")
                names["retired"][symbol] = _label(row.get("code_name"))
    if m == "hk":
        from .hk_early import RETIRED, symbol as hk_symbol

        names["early"] = {hk_symbol(code): name for code, name in RETIRED.items()}
    if point_path:
        from .history_sources import point_map

        folder = {"cn": "csi300", "hk": "hsi", "us": "sp500"}[m]
        for row in point_map(point_path.read_bytes()):
            if row["index_folder"] != folder or row["mapping_confidence"] != "high":
                continue
            raw = row["folder_symbol"]
            code = {
                "cn": raw[2:] + "." + raw[:2],
                "hk": "0" + raw[2:] + ".HK",
                "us": raw.replace("-", "."),
            }[m]
            names["former"][code] = _label(row["company_name"])
    if m == "us":
        # Confirm the ticker and overlapping, dated membership. Do not derive
        # an issuer label from a reused ticker or from today's listing.
        from .us_tape import KEY as SP, root_symbol

        ranges = (tape.get(SP, m) or {}).get("ranges", {})
        by_code = defaultdict(list)
        for code, first, stop, name in tape.get("intervals", m) or ():
            by_code[code].append((first, stop, _label(name)))
        for ticker, spans in ranges.items():
            pool = {
                name
                for first, stop, name in by_code[root_symbol(ticker)]
                if name and any(left < stop and first <= right for left, right in spans)
            }
            if len(pool) == 1:
                names["sp"][ticker] = next(iter(pool))
    return names


def _ticket(row):
    return [row["last_day"], row["count"], row["source"], row["fetched"]]


def prepare(tape, m, *, retired_path=None, point_path=None, progress=None):
    """Optional offline index. Source-specific names and dates only, no change to bars."""
    if m not in MARKETS:
        raise ValueError("未知市场")
    names = _names(tape, m, retired_path, point_path)
    previous = (tape.get(KEY, m) or {}).get("books", {})
    outputs = {}
    for book in BOOKS:
        if book.market != m:
            continue
        info = tape.bar_info(book.table)
        ready = outputs[book.key] = {}
        ordered = sorted(info)
        for i in range(0, len(info), 96):
            series = tape.read_market(book.table, set(ordered[i : i + 96]))
            for symbol, bars in series.items():
                row = info[symbol]
                if row["source"] not in book.sources or not SYMBOL.fullmatch(symbol):
                    continue
                if (
                    not len(bars)
                    or len(bars) != row["count"]
                    or bars[-1, 0] != row["last_day"]
                    or np.any(np.diff(bars[:, 0]) <= 0)
                    or not np.isfinite(bars).all()
                    or np.any(bars[:, 1:] <= 0)
                ):
                    raise FeedError("旧股档案的成交记录无效")
                start = int(bars[0, 0])
                date.fromisoformat(iso(start))
                token = _ticket(row)
                saved = previous.get(book.key, {}).get(symbol)
                label = names[book.key].get(symbol)
                if not label and saved and saved[0] == token:
                    label = saved[2]
                ready[symbol] = [token, start, label or ""]
        if info != tape.bar_info(book.table):
            raise FeedError("建索引期间旧行情发生变化，请重试")
        if progress:
            progress(
                book.name,
                len(ready),
                sum(bool(row[2]) for row in ready.values()),
                min((row[1] for row in ready.values()), default=None),
            )
    data = {"created": stamp(), "books": outputs}
    tape.put(KEY, m, data)
    return data


def _archive(path, book, through, symbol=""):
    # A GET must not create a database or scan quote payloads to build a directory.
    if not path.is_file():
        return []
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=4)) as con:
        con.row_factory = sqlite3.Row
        con.execute("BEGIN")
        raw = con.execute(
            "SELECT payload FROM records WHERE kind=? AND market=? AND item=''", (KEY, book.market)
        ).fetchone()
        notes = unpack(raw[0]).get("books", {}).get(book.key, {}) if raw else {}
        fields = "symbol,last_day,count,source,fetched" + (",payload" if symbol else "")
        query = "SELECT " + fields + " FROM bars WHERE market=? AND last_day<=?"
        params = [book.table, through]
        if symbol:
            query += " AND symbol=?"
            params.append(symbol)
        out = []
        for row in con.execute(query + " ORDER BY symbol", params):
            code = row["symbol"]
            if not SYMBOL.fullmatch(code) or row["source"] not in book.sources or row["count"] <= 0:
                continue
            note = notes.get(code)
            current = note and note[0] == _ticket(row)
            item = {
                "symbol": code,
                "name": _label(note[2]) if current else "",
                "start": note[1] if current else None,
                "end": row["last_day"],
                "count": row["count"],
            }
            if symbol:
                arr = np.frombuffer(zlib.decompress(row["payload"]), dtype="<f8").reshape(-1, 7)
                if len(arr) != item["count"] or arr[-1, 0] != item["end"]:
                    raise FeedError("档案末日或长度不相符")
                item.update(bars=arr, source=SOURCES[row["source"]])
            out.append(item)
        return out


def price_file(db, state, key, symbol):
    m = state["market"]
    if not isinstance(symbol, str) or not SYMBOL.fullmatch(symbol):
        raise ValueError("请选择有效行情代码")
    if key == "live":
        from .views import _price_window

        window = state.get("windows", {}).get(symbol)
        if not window or symbol not in state["rows"]:
            raise ValueError("该名录代码没有可用日线")
        bars, source = _price_window(db, state, symbol, full=True)
        if (
            bars is None
            or not len(bars)
            or bars[-1, 0] != window["historyEnd"]
            or len(bars) != window["historyDays"]
        ):
            raise FeedError("名录日线已经变化，请重新核对行情")
        return {
            "name": state["rows"][symbol]["name"],
            "source": source,
            "bars": bars,
            "basis": "复权",
            "note": CURRENT,
        }
    book = TABLES.get((m, key))
    if not book:
        raise ValueError("请选择该市场的独立档案")
    found = _archive(
        db.root / "history" / "workspace.db", book, int(state["asOf"].replace("-", "")), symbol
    )
    if not found:
        raise ValueError("所选档案内未找到该证券")
    return {**found[0], "basis": book.basis, "note": book.note}


def catalog(db, state):
    m = state["market"]
    live = [
        dict(
            symbol=s,
            name=state["rows"][s]["name"],
            start=row["historyStart"],
            end=row["historyEnd"],
            count=row["historyDays"],
        )
        for s, row in state.get("windows", {}).items()
        if s in state["rows"] and SYMBOL.fullmatch(s)
    ]
    groups = [{"key": "live", "name": "当前名录", "note": CURRENT, "items": live}]
    path = db.root / "history" / "workspace.db"
    through = int(state["asOf"].replace("-", ""))
    for book in BOOKS:
        if book.market != m:
            continue
        items = _archive(path, book, through)
        if items:
            groups.append({"key": book.key, "name": book.name, "note": book.note, "items": items})
    return {"id": state["id"], "market": m, "asOf": state["asOf"], "groups": groups}


def main():
    parser = argparse.ArgumentParser(description="建立本机独立行情回放索引，不下载资料")
    parser.add_argument("--root", type=Path, default=Path("data/studio"))
    parser.add_argument("--retired", type=Path, help="含 retired.csv 的已导入退市档案目录")
    parser.add_argument("--companies", type=Path, help="已校验的 stock_company_map.csv 文件")
    args = parser.parse_args()
    if not (args.root / "history" / "workspace.db").is_file():
        parser.error("请先安装历史库")
    tape = Store(args.root / "history")
    for m in MARKETS:
        prepare(tape, m, retired_path=args.retired, point_path=args.companies, progress=print)


if __name__ == "__main__":
    main()
