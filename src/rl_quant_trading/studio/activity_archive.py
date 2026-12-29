"""A read-only extension of the market activity archive, outside published snapshots.

A daily row serves point-in-time cross-sections. A compressed block of one stock
serves its time series. Both views are built and verified before publication.
"""

from __future__ import annotations

from collections import defaultdict
from contextlib import closing
from datetime import date, datetime
import hashlib
import json
import math
from pathlib import Path
import re
import sqlite3
from uuid import uuid4

from . import activity
from .markets import MARKETS, iso
from .store import Store, dump, pack, unpack

FIRST = date(2018, 8, 1)
REGIONS = ("cn", "us")
_BARS = 64
_SCHEMA = """
CREATE TABLE archive(
    day TEXT PRIMARY KEY, url TEXT NOT NULL, total INTEGER NOT NULL,
    venues TEXT NOT NULL, checksum TEXT NOT NULL, fetched TEXT NOT NULL,
    lines BLOB NOT NULL) WITHOUT ROWID;
CREATE TABLE series(
    symbol TEXT NOT NULL, start TEXT NOT NULL, entries BLOB NOT NULL,
    PRIMARY KEY(start,symbol)) WITHOUT ROWID;
CREATE INDEX security_idx ON series(symbol,start);
CREATE TABLE summary(market TEXT PRIMARY KEY, first TEXT NOT NULL,
    last TEXT NOT NULL, days INTEGER NOT NULL, records INTEGER NOT NULL) WITHOUT ROWID;
"""


def path(db, m):
    if m not in REGIONS:
        raise ValueError("仅沪深北两融和美股场外卖空成交有独立日档")
    return db.root / "history" / f"activity-{m}.db"


def checksum(data):
    return hashlib.sha256(dump(sorted(data.items()))).hexdigest()


def validate(data, m, day, *, stocks=None):
    """Recheck the actual fields even when a saved checksum matches."""
    if m not in REGIONS or day < FIRST:
        raise ValueError("日档市场或日期不支持")
    src = activity.CN if m == "cn" else activity.FILES + day.strftime("%Y%m%d") + ".txt"
    if data.get("market") != m or data.get("day") != str(day) or data.get("source") != src:
        raise ValueError("日档市场、来源或日期不对应")
    fetched = datetime.fromisoformat(data["fetched"])
    if fetched.tzinfo is None or fetched.astimezone(MARKETS[m].tz).date() < day:
        raise ValueError("日档抓取时间无效")
    rows = data["items"]
    if not rows or checksum(rows) != data.get("digest"):
        raise ValueError("日档内容校验失败")
    if stocks is not None:
        floor = 300 if m == "cn" else 1200
        if len(rows) < min(floor, len(stocks) * 0.08):
            raise ValueError("日档覆盖不足")
    venues = set()
    for code, v in rows.items():
        if stocks is not None and not activity._known(stocks, code, day):
            raise ValueError("日档包含当时不在候选范围的代码")
        if len(v) != len(activity.FIELDS[m]) or not all(
            (m == "cn" and j == 4 and a is None) or (type(a) in (int, float) and math.isfinite(a))
            for j, a in enumerate(v)
        ):
            raise ValueError("日档字段不完整")
        if m == "cn":
            balance, buy, repay, net, ratio, loan, value = v
            if (
                not re.fullmatch(r"\d{6}\.(SH|SZ|BJ)", code)
                or min(balance, buy, repay, loan, value) < 0
                or max(balance, buy, repay, loan, value, abs(net)) > 1e15
                or abs(buy - repay - net) > 0.01
                or (ratio is not None and not 0 <= ratio <= 100)
            ):
                raise ValueError("融资融券日档金额不一致")
            venues.add(code[-2:])
        else:
            short, exempt, total, ratio = v
            if (
                not code
                or not 0 <= exempt <= short <= total < 1e13
                or total == 0
                or abs(ratio - round(100 * short / total, 6)) > 1e-7
            ):
                raise ValueError("场外成交日档数量不一致")
    if m == "cn" and not {"SH", "SZ"} <= venues:
        raise ValueError("日档缺少沪深市场")
    return ",".join(sorted(venues)) if m == "cn" else "US"


def _number(day):
    # Real activity_sheet row IDs are positive. Archive references cannot collide.
    return -int(day.replace("-", ""))


def _reader(file):
    return sqlite3.connect(file.as_uri() + "?mode=ro", uri=True)


def summary(db, m):
    if m not in REGIONS or not path(db, m).is_file():
        return None
    with closing(_reader(path(db, m))) as con:
        con.row_factory = sqlite3.Row
        row = con.execute("SELECT * FROM summary WHERE market=?", (m,)).fetchone()
        if row is None:
            raise ValueError("市场日档摘要不对应")
        return dict(row)


def catalog(db, m, latest):
    if not summary(db, m):
        return []
    with closing(_reader(path(db, m))) as con:
        con.row_factory = sqlite3.Row
        return [
            dict(row, id=_number(row["day"]))
            for row in con.execute(
                "SELECT day,url,total,venues,fetched FROM archive WHERE day<=? ORDER BY day DESC",
                (str(latest),),
            )
        ]


def combined(db, m, latest):
    sheets = {s["day"]: s for s in catalog(db, m, latest)}
    # A later verified correction always wins. Snapshot queries never call this function.
    sheets.update((s["day"], s) for s in activity.catalog(db, m, latest, limit=15000))
    return [sheets[k] for k in sorted(sheets, reverse=True)]


def rows(db, m, selected, *, symbol=""):
    columns = {x["id"]: x["day"] for x in selected}
    result = {}
    current = [k for k in columns if k > 0]
    if current:
        with db.db() as con:
            for start in range(0, len(current), 600):
                args = current[start : start + 600]
                sql = (
                    "SELECT sheet,symbol,numbers FROM activity_line WHERE sheet IN ("
                    + ",".join("?" for _ in args)
                    + ")"
                )
                if symbol:
                    sql += " AND symbol=?"
                    args = [*args, symbol]
                for k, code, value in con.execute(sql, args):
                    result[k, code] = json.loads(value)
    older = {d: k for k, d in columns.items() if k < 0}
    if older:
        with closing(_reader(path(db, m))) as con:
            if symbol:
                for (payload,) in con.execute(
                    "SELECT entries FROM series WHERE symbol=? AND start<=?", (symbol, max(older))
                ):
                    for d, val in unpack(payload):
                        if d in older:
                            result[older[d], symbol] = val
            else:
                for d, k in older.items():
                    row = con.execute(
                        "SELECT checksum,lines FROM archive WHERE day=?", (d,)
                    ).fetchone()
                    if not row:
                        raise ValueError("找不到当日档案")
                    values = unpack(row[1])
                    if checksum(values) != row[0]:
                        raise ValueError("当日档案摘要不一致")
                    for code, value in values.items():
                        result[k, code] = value
    return result


def calendar(db, m, latest):
    """Use archived benchmark dates for years without a local holiday table."""
    if m not in REGIONS:
        return {}
    _, bars = db.archive_series("bench_" + m, MARKETS[m].benchmark)
    if bars is None:
        return {}
    end = int(str(latest).replace("-", ""))
    days = [iso(v) for v in bars[:, 0] if 20180101 <= v <= end]
    return dict(zip(days[1:], days[:-1], strict=True))


def _write(con, market, block, reader, stocks):
    """Write market files, transpose into security blocks and verify both."""
    values = defaultdict(list)
    for day in block:
        rec = reader(market, day)
        venues = validate(rec, market, day, stocks=stocks)
        items = rec["items"]
        con.execute(
            "INSERT INTO archive VALUES(?,?,?,?,?,?,?)",
            (
                str(day),
                rec["source"],
                len(items),
                venues,
                rec["digest"],
                rec["fetched"],
                pack(items),
            ),
        )
        for code, v in items.items():
            values[code].append((str(day), v))
    start = str(block[0])
    con.executemany(
        "INSERT INTO series VALUES(?,?,?)", ((k, start, pack(lines)) for k, lines in values.items())
    )
    expected = sum(map(len, values.values()))
    del values
    days = {str(d): {} for d in block}
    for name, blob in con.execute("SELECT symbol, entries FROM series WHERE start=?", (start,)):
        for d, v in unpack(blob):
            if name in days[d]:
                raise ValueError("股票历史日档出现重复")
            days[d][name] = v
    for day, content in days.items():
        total, code, compressed = con.execute(
            "SELECT total,checksum,lines FROM archive WHERE day=?", (day,)
        ).fetchone()
        if total != len(content) or checksum(content) != code or unpack(compressed) != content:
            raise ValueError("日档和逐股记录核对失败")
    return expected


def install(db, m, dates, reader, *, stocks=None, progress=None):
    """Build one immutable archive, leaving all published prices and snapshots intact."""
    target = path(db, m)
    if target.exists():
        raise FileExistsError("已有扩展日档，保留原件")
    if not dates or sorted(set(dates)) != list(dates):
        raise ValueError("日档为空、重复或日期未递增")
    target.parent.mkdir(parents=True, exist_ok=True)
    pending = target.with_name(f".{target.stem}-{uuid4().hex}.tmp")
    count = 0
    try:
        with closing(sqlite3.connect(pending)) as con:
            con.execute("PRAGMA page_size=8192")
            con.executescript(_SCHEMA)
            for start in range(0, len(dates), _BARS):
                batch = dates[start : start + _BARS]
                with con:
                    count += _write(con, m, batch, reader, stocks)
                if progress:
                    progress(start + len(batch), len(dates), count)
            with con:
                con.execute(
                    "INSERT INTO summary VALUES(?,?,?,?,?)",
                    (m, str(dates[0]), str(dates[-1]), len(dates), count),
                )
            if con.execute("PRAGMA quick_check").fetchone() != ("ok",):
                raise ValueError("日档完整性复核失败")
        target.hardlink_to(pending)
    finally:
        pending.unlink(missing_ok=True)
    return summary(db, m)


def _input(folder, m, day):
    return folder / (m + str(day) + ".dat")


def backfill(db, client, m, folder, *, start=FIRST, progress=print, write=False):
    """Explicit one-off stock history request. Never runs during daily updates."""
    if m not in REGIONS or start < FIRST:
        raise ValueError("市场或日期不支持")
    state = db.latest(m)
    if not state:
        raise ValueError("请先更新该市场")
    end = state["asOf"]
    sheets = activity.catalog(db, m, end, limit=15000)
    if not sheets:
        raise ValueError("请先准备近期资金资料")
    if path(db, m).exists():
        raise FileExistsError("已有扩展日档，保留原件")
    stocks = {k: {"listed": v.get("listed")} for k, v in state["rows"].items()}
    before = sheets[-1]["day"]
    dates = [
        date.fromisoformat(d) for d in sorted(calendar(db, m, end)) if str(start) <= d < before
    ]
    if (
        not dates
        or (dates[0] - start).days > 14
        or (date.fromisoformat(before) - dates[-1]).days > 14
    ):
        raise ValueError("缺少所需的历史基准交易日")
    folder = Path(folder)
    folder.mkdir(exist_ok=True, parents=True)

    def read(region, day):
        return unpack(_input(folder, region, day).read_bytes())

    for i, day in enumerate(reversed(dates), 1):
        file = _input(folder, m, day)
        if not file.exists():
            items, url = activity.load_day(client, m, stocks, day)
            rec = dict(
                market=m,
                day=str(day),
                source=url,
                fetched=activity.stamp(),
                items=items,
                digest=checksum(items),
            )
            validate(rec, m, day, stocks=stocks)
            with file.open("xb") as out:
                out.write(pack(rec))
        validate(read(m, day), m, day, stocks=stocks)
        if i % 30 == 0 or i == len(dates) or i == 1:
            progress(i, len(dates), str(day))
    if write:
        return install(db, m, dates, read, stocks=stocks, progress=progress)
    return {"market": m, "checked": len(dates)}


def main():
    import argparse

    parser = argparse.ArgumentParser(description="按本机历史基准交易日补查两融或场外卖空成交")
    parser.add_argument("--root", type=Path, default=Path("data/studio"))
    parser.add_argument("--market", choices=REGIONS, required=True)
    parser.add_argument("--folder", type=Path)
    parser.add_argument("--start", type=date.fromisoformat, default=FIRST)
    parser.add_argument("--install", action="store_true")
    args = parser.parse_args()
    db = Store(args.root)
    folder = args.folder or db.root / "archives" / "activity"

    class PacedClient(activity.Client):
        def get(self, url, *a, **kw):
            kw["gap"] = max(kw.get("gap", 0), 1.25 if args.market == "cn" else 2.2)
            return super().get(url, *a, **kw)

    print(backfill(db, PacedClient(), args.market, folder, start=args.start, write=args.install))


if __name__ == "__main__":
    main()
