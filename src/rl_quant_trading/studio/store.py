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
CREATE INDEX IF NOT EXISTS bar_catalog ON bars(
    market,symbol,last_day,source,fetched,count,length(payload));
CREATE TABLE IF NOT EXISTS records(
    kind TEXT, market TEXT, item TEXT, updated TEXT, payload BLOB,
    PRIMARY KEY(kind, market, item));
CREATE TABLE IF NOT EXISTS activity_sheet(
    id INTEGER PRIMARY KEY, market TEXT NOT NULL, day TEXT NOT NULL, fetched TEXT NOT NULL,
    url TEXT NOT NULL, venues TEXT NOT NULL, total INTEGER NOT NULL, checksum TEXT NOT NULL,
    UNIQUE(market,day,checksum));
CREATE TABLE IF NOT EXISTS activity_line(
    sheet INTEGER NOT NULL, symbol TEXT NOT NULL, numbers BLOB NOT NULL,
    PRIMARY KEY(sheet, symbol)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS filing_sheet(
    market TEXT, notice_day TEXT, fetched TEXT NOT NULL,
    total INTEGER NOT NULL, loaded INTEGER NOT NULL, partial INTEGER NOT NULL,
    PRIMARY KEY(market,notice_day)) WITHOUT ROWID;
CREATE TABLE IF NOT EXISTS filing_header(
    market TEXT NOT NULL, symbol TEXT NOT NULL, number TEXT NOT NULL,
    notice_day TEXT NOT NULL, displayed TEXT NOT NULL, observed TEXT NOT NULL,
    title TEXT NOT NULL, category TEXT NOT NULL, issuer TEXT NOT NULL, remote_id TEXT NOT NULL,
    subject TEXT NOT NULL, level TEXT NOT NULL, link TEXT NOT NULL,
    PRIMARY KEY(market,symbol,number));
CREATE INDEX IF NOT EXISTS filing_symbol_day ON filing_header(market,symbol,displayed DESC);
CREATE INDEX IF NOT EXISTS filing_filter ON filing_header(
    market,displayed DESC,number DESC,symbol,observed,level,subject);
CREATE INDEX IF NOT EXISTS filing_day ON filing_header(market,notice_day);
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
CREATE TABLE IF NOT EXISTS watch_group(
    id TEXT PRIMARY KEY, name TEXT NOT NULL, version TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS watch_member(
    folder TEXT NOT NULL, market TEXT NOT NULL, symbol TEXT NOT NULL,
    PRIMARY KEY(folder, market, symbol)) WITHOUT ROWID;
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

    def news_attempts(self, market: str) -> dict[str, str]:
        """Order the rotation without loading article bodies or treating failures as coverage."""
        with self.db() as con:
            return dict(
                con.execute(
                    """SELECT item,MAX(updated) FROM records
                   WHERE market=? AND kind IN ('market_news','stock_news','search_news','news_miss')
                   GROUP BY item""",
                    (market,),
                ).fetchall()
            )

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

    def series(self, market: str, symbol: str, *, expected=None) -> np.ndarray | None:
        query = "SELECT payload FROM bars WHERE market=? AND symbol=?"
        params = [market, symbol]
        if expected is not None:
            # A refresh may have committed new bars before publishing the new screen.
            query += " AND last_day=? AND count=? AND source=? AND fetched=?"
            params += [expected[k] for k in ("last_day", "count", "source", "fetched")]
        with self.db() as con:
            row = con.execute(query, params).fetchone()
        return np.frombuffer(zlib.decompress(row[0]), dtype="<f8").reshape(-1, 7) if row else None

    def archive_series(self, market: str, symbol: str):
        """Read one symbol without creating an archive or running migrations."""
        path = self.root / "history" / "workspace.db"
        if not path.is_file():
            return None, None
        con = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=3)
        try:
            row = con.execute(
                "SELECT source,payload FROM bars WHERE market=? AND symbol=?", (market, symbol)
            ).fetchone()
        finally:
            con.close()
        if not row:
            return None, None
        return row[0], np.frombuffer(zlib.decompress(row[1]), dtype="<f8").reshape(-1, 7)

    def archive_items(self, market, symbol, kinds):
        """Read one stock and the actual date span of each optional data source."""
        path = self.root / "history" / "workspace.db"
        if not path.is_file() or not kinds or not symbol:
            return {}
        con = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=3)
        try:
            names = ",".join("?" for _ in kinds)
            return {
                (kind, k): unpack(payload)
                for kind, k, payload in con.execute(
                    f"SELECT kind,item,payload FROM records WHERE market=? AND item IN (?, '') AND kind IN ({names})",
                    (market, symbol, *kinds),
                )
            }
        finally:
            con.close()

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

    def publish(
        self, snapshot: dict, signals: list[dict], *, editions=(), rankings=(), comparisons=()
    ) -> int:
        key, day = snapshot["market"], snapshot["asOf"]
        rankings = tuple(rankings)
        if rankings:
            from . import rank_groups

            full_pool = rank_groups.prepare(snapshot, rankings)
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
                # Keep one separate, quantity-free version for the opening review.
                # A last-minute rerun must never rewrite the first edition.
                if snapshot.get("mode") != "inspect" and not snapshot.get("coverage", {}).get(
                    "provisional"
                ):
                    from . import opening_review

                    latest = opening_review.brief(entry, when, cursor.lastrowid)
                    con.execute(
                        "INSERT OR REPLACE INTO records VALUES (?,?,?,?,?)",
                        (opening_review.LATEST, key, opening_review.key(entry), when, pack(latest)),
                    )
            if (
                (rankings or comparisons)
                and not snapshot.get("coverage", {}).get("provisional")
                and snapshot.get("mode") != "inspect"
            ):
                from .prospective import KEY, STAGES

                if rankings:
                    rank_groups.save(con, key, day, when, full_pool)

                batches = [(KEY, rank) for rank in rankings] + [
                    (STAGES, group) for group in comparisons
                ]
                for kind, ranking in batches:
                    if ranking["market"] != key or ranking["day"] != day:
                        raise ValueError("量价对照名单归属不一致")
                    if datetime.fromisoformat(when) >= datetime.fromisoformat(ranking["opening"]):
                        continue
                    item = str(ranking["horizon"]) + "|" + day
                    con.execute(
                        "INSERT OR IGNORE INTO records VALUES (?,?,?,?,?)",
                        (
                            kind,
                            key,
                            item,
                            when,
                            pack({**ranking, "revision": snapshot["revision"]}),
                        ),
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
                con.execute(
                    """UPDATE watch_group SET version=? WHERE id IN
                    (SELECT folder FROM watch_member WHERE market=? AND symbol=?)""",
                    (uuid4().hex, market, symbol),
                )
                con.execute(
                    "DELETE FROM watch_member WHERE market=? AND symbol=?", (market, symbol)
                )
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
