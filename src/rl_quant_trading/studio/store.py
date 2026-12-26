"""Small local store. Publish complete research snapshots in one transaction per market."""

from __future__ import annotations

from contextlib import contextmanager
from collections.abc import Iterable
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
from typing import Any
from uuid import uuid4
import zlib

import numpy as np

from .markets import stamp

try:
    # Only the large, locally produced market snapshots use this optional fast reader.
    from orjson import loads as _read_snapshot
except ImportError:
    _read_snapshot = json.loads

# Each file is local, the reader never unpickles model objects or cached user input.
_DDL = """
CREATE TABLE IF NOT EXISTS bars(
    market TEXT, symbol TEXT, last_day INTEGER, source TEXT, fetched TEXT,
    count INTEGER, payload BLOB, PRIMARY KEY (market, symbol));
CREATE TABLE IF NOT EXISTS records(
    kind TEXT, market TEXT, item TEXT, updated TEXT, payload BLOB,
    PRIMARY KEY(kind, market, item));
CREATE TABLE IF NOT EXISTS snapshots(
    id INTEGER PRIMARY KEY, market TEXT NOT NULL, day TEXT NOT NULL,
    created TEXT NOT NULL, payload BLOB NOT NULL);
CREATE INDEX IF NOT EXISTS snap_market_id ON snapshots(market,id);
CREATE TABLE IF NOT EXISTS signals(
    market TEXT, day TEXT, horizon INTEGER, symbol TEXT, created TEXT,
    payload BLOB, PRIMARY KEY (market, day, horizon, symbol));
CREATE TABLE IF NOT EXISTS editions(
    market TEXT, day TEXT, horizon INTEGER, created TEXT, snapshot INTEGER,
    payload BLOB NOT NULL, PRIMARY KEY (market,day,horizon));
CREATE TABLE IF NOT EXISTS watching(
    market TEXT, symbol TEXT, created TEXT, updated TEXT, note TEXT,
    PRIMARY KEY (market, symbol));
CREATE TABLE IF NOT EXISTS saved(
    id INTEGER PRIMARY KEY, market TEXT, day TEXT, horizon INTEGER,
    symbol TEXT, created TEXT, updated TEXT, status TEXT, note TEXT, payload BLOB,
    UNIQUE(market,day,horizon,symbol));
"""


def dump(data: Any) -> bytes:
    return json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()


def pack(data: Any) -> bytes:
    return zlib.compress(dump(data), 2)


def unpack(data: bytes) -> Any:
    return json.loads(zlib.decompress(data))


class Store:
    def __init__(self, root: str | Path = "data/studio") -> None:
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.path = self.root / "workspace.db"
        with self.db() as con:
            con.execute("PRAGMA journal_mode = WAL")
            con.executescript(_DDL)

    @contextmanager
    def db(self):
        con = sqlite3.connect(self.path, timeout=20)
        try:
            con.row_factory = sqlite3.Row
            con.execute("PRAGMA synchronous=NORMAL")
            with con:
                yield con
        finally:
            con.close()

    def put(self, kind: str, market: str, value: Any, item: str = "") -> None:
        with self.db() as con:
            con.execute(
                "INSERT OR REPLACE INTO records VALUES(?,?,?,?,?)",
                (kind, market, item, stamp(), pack(value)),
            )

    def get(self, kind: str, market: str, item: str = "", default=None):
        with self.db() as con:
            row = con.execute(
                "SELECT payload FROM records WHERE kind=? AND market=? AND item=?",
                (kind, market, item),
            ).fetchone()
        return unpack(row[0]) if row else default

    def recent_news(self, market: str, since: datetime):
        """Bulk-load bounded public news caches without one connection per ticker."""
        with self.db() as con:
            records = con.execute(
                """SELECT kind,item,payload FROM records
                   WHERE market=? AND kind IN ('market_news','stock_news','search_news')
                     AND updated>=? ORDER BY item,kind""",
                (market, since.astimezone(timezone.utc).isoformat(timespec="seconds")),
            ).fetchall()
        for kind, item, payload in records:
            yield kind, item, unpack(payload)

    def updated(self, kind: str, market: str, item: str = "") -> str:
        with self.db() as con:
            row = con.execute(
                "SELECT updated FROM records WHERE kind=? AND market=? AND item=?",
                (kind, market, item),
            ).fetchone()
        return row[0] if row else ""

    def holdings(self, market: str):
        with self.db() as con:
            return [
                unpack(row[0])
                for row in con.execute(
                    "SELECT payload FROM records WHERE kind='holding' AND market=? ORDER BY item",
                    (market,),
                )
            ]

    def set_holding(self, market: str, symbol: str, record: dict | None, revision: str):
        """One manual position per symbol. Reject stale edits from another open window."""
        with self.db() as con:
            con.execute("BEGIN IMMEDIATE")
            key = ("holding", market, symbol)
            row = con.execute(
                "SELECT payload FROM records WHERE kind=? AND market=? AND item=?", key
            ).fetchone()
            if revision != (unpack(row[0])["version"] if row else ""):
                raise ValueError("仓位已变更，请刷新后再编辑")
            if record is None:
                if not row:
                    raise ValueError("这条仓位已不存在")
                con.execute("DELETE FROM records WHERE kind=? AND market=? AND item=?", key)
            else:
                value = {
                    **record,
                    "market": market,
                    "symbol": symbol,
                    "version": uuid4().hex,
                    "updated": stamp(),
                }
                con.execute(
                    "INSERT OR REPLACE INTO records VALUES(?,?,?,?,?)",
                    (*key, value["updated"], pack(value)),
                )

    def write_bars(self, market: str, symbol: str, source: str, bars: np.ndarray) -> None:
        self.write_bars_many(market, [(symbol, source, bars)])

    @staticmethod
    def _bar_row(market: str, symbol: str, source: str, bars: np.ndarray):
        """Store YYYYMMDD, open, high, low, close, shares, adjusted close."""
        if bars.ndim != 2 or bars.shape[1] != 7 or not len(bars) or not np.isfinite(bars).all():
            raise ValueError("Invalid price array")
        if not (np.diff(bars[:, 0]) > 0).all():
            raise ValueError("Price days must be unique and ascending")
        payload = zlib.compress(np.asarray(bars, dtype="<f8", order="C").tobytes(), 1)
        return market, symbol, int(bars[-1, 0]), source, stamp(), len(bars), payload

    def write_bars_many(self, market: str, items: Iterable[tuple[str, str, np.ndarray]]) -> None:
        # Validate and compress each bounded chunk before taking SQLite's writer lock.
        values = [self._bar_row(market, *item) for item in items]
        if not values:
            return
        with self.db() as con:
            con.executemany(
                """INSERT INTO bars VALUES (?,?,?,?,?,?,?)
                   ON CONFLICT(market,symbol) DO UPDATE SET last_day=excluded.last_day,
                   source=excluded.source, fetched=excluded.fetched, count=excluded.count,
                   payload=excluded.payload WHERE excluded.last_day>=bars.last_day""",
                values,
            )

    def bar_info(self, market: str) -> dict[str, dict]:
        with self.db() as con:
            rows = con.execute(
                "SELECT symbol,last_day,count,source,fetched FROM bars WHERE market=?", (market,)
            ).fetchall()
        return {row["symbol"]: dict(row) for row in rows}

    def series(self, market: str, symbol: str) -> np.ndarray | None:
        with self.db() as con:
            row = con.execute(
                "SELECT payload FROM bars WHERE market=? AND symbol=?", (market, symbol)
            ).fetchone()
        return np.frombuffer(zlib.decompress(row[0]), dtype="<f8").reshape(-1, 7) if row else None

    def read_market(self, market: str, symbols: set[str]) -> dict[str, np.ndarray]:
        result = {}
        with self.db() as con:
            keys = sorted(symbols)
            for start in range(0, len(keys), 400):
                batch = keys[start : start + 400]
                marks = ",".join("?" for _ in batch)
                for row in con.execute(
                    f"SELECT symbol,payload FROM bars WHERE market=? AND symbol IN ({marks})",
                    (market, *batch),
                ):
                    result[row[0]] = np.frombuffer(zlib.decompress(row[1]), dtype="<f8").reshape(
                        -1, 7
                    )
        return result

    def publish(self, snapshot: dict, signals: list[dict], *, editions=()) -> int:
        key, day = snapshot["market"], snapshot["asOf"]
        blob = pack(snapshot)
        with self.db() as con:
            con.execute("BEGIN IMMEDIATE")
            when = stamp()
            latest = con.execute(
                "SELECT day FROM snapshots WHERE market=? ORDER BY id DESC LIMIT 1", (key,)
            ).fetchone()
            if latest and latest[0] > day:
                raise ValueError("禁止用较旧的行情替换当前研究快照")
            cursor = con.execute(
                "INSERT INTO snapshots(market,day,created,payload) VALUES (?,?,?,?)",
                (key, day, when, blob),
            )
            # The earliest published plan for a session is immutable.
            con.executemany(
                "INSERT OR IGNORE INTO signals VALUES (?,?,?,?,?,?)",
                [(key, day, s["horizon"], s["symbol"], when, pack(s)) for s in signals],
            )
            # Freeze a whole allocation, including the cash and skipped slots, exactly once.
            for entry in editions:
                if entry["market"] != key or entry["day"] != day:
                    raise ValueError("组合归属不一致")
                if datetime.fromisoformat(when) >= datetime.fromisoformat(entry["opening"]):
                    continue
                con.execute(
                    "INSERT OR IGNORE INTO editions VALUES (?,?,?,?,?,?)",
                    (key, day, entry["horizon"], when, cursor.lastrowid, pack(entry)),
                )
            con.execute(
                """DELETE FROM snapshots WHERE market=? AND id NOT IN
                           (SELECT id FROM snapshots WHERE market=? ORDER BY id DESC LIMIT 3)""",
                (key, key),
            )
            return int(cursor.lastrowid)

    def latest(self, market: str, *, version_only=False):
        with self.db() as con:
            fields = "id" if version_only else "id,payload"
            row = con.execute(
                f"SELECT {fields} FROM snapshots WHERE market=? ORDER BY id DESC LIMIT 1", (market,)
            ).fetchone()
        if version_only:
            return row[0] if row else 0
        return {**_read_snapshot(zlib.decompress(row[1])), "id": row[0]} if row else None

    def signals(self, market: str, limit: int = 300) -> list[dict]:
        with self.db() as con:
            rows = con.execute(
                "SELECT created,payload FROM signals WHERE market=? ORDER BY day DESC,horizon,symbol LIMIT ?",
                (market, limit),
            )
            return [{**unpack(row[1]), "created": row[0]} for row in rows]

    def editions(self, market: str, horizon: int, limit=260) -> list[dict]:
        with self.db() as con:
            rows = con.execute(
                """SELECT created,snapshot,payload FROM editions
                         WHERE market=? AND horizon=? ORDER BY day DESC LIMIT ?""",
                (market, horizon, limit),
            ).fetchall()
            return [{**unpack(row[2]), "created": row[0], "id": row[1]} for row in reversed(rows)]

    def watches(self, market: str | None = None) -> list[dict]:
        with self.db() as con:
            return [
                dict(r)
                for r in con.execute(
                    "SELECT * FROM watching WHERE (? IS NULL OR market=?) ORDER BY created DESC",
                    (market, market),
                )
            ]

    def watch(self, market: str, symbol: str, enabled: bool, note: str | None = None) -> None:
        with self.db() as con:
            if not enabled:
                con.execute("DELETE FROM watching WHERE market=? AND symbol=?", (market, symbol))
            else:
                when = stamp()
                con.execute(
                    """INSERT INTO watching VALUES (?,?,?,?,?)
                    ON CONFLICT(market,symbol) DO UPDATE SET note=coalesce(?,watching.note),
                    updated=excluded.updated""",
                    (market, symbol, when, when, note or "", note),
                )

    def save_plan(self, market: str, plan: dict) -> int:
        with self.db() as con:
            key = (market, plan["asOf"], plan["horizon"], plan["symbol"])
            when = stamp()
            con.execute(
                """INSERT OR IGNORE INTO saved(market,day,horizon,symbol,created,updated,status,note,payload)
                        VALUES(?,?,?,?,?,?,?,?,?)""",
                (*key, when, when, "tracking", "", pack(plan)),
            )
            return con.execute(
                "SELECT id FROM saved WHERE market=? AND day=? AND horizon=? AND symbol=?", key
            ).fetchone()[0]

    def saved(self) -> list[dict]:
        with self.db() as con:
            return [
                {**dict(r), "payload": unpack(r["payload"])}
                for r in con.execute("SELECT * FROM saved ORDER BY id DESC")
            ]

    def change_plan(self, key: int, status: str, note: str) -> bool:
        with self.db() as con:
            if status == "delete":
                return con.execute("DELETE FROM saved WHERE id=?", (key,)).rowcount == 1
            if status not in {"tracking", "reviewed", "archived"}:
                raise ValueError("未知计划状态")
            return (
                con.execute(
                    "UPDATE saved SET status=?, note=?, updated=? WHERE id=?",
                    (status, note, stamp(), key),
                ).rowcount
                == 1
            )
