"""Screen the same verified daily bars as the full chart without touching research inputs."""

from __future__ import annotations

from contextlib import closing, nullcontext
from datetime import date
import hashlib
import logging
import sqlite3
import zlib

import numpy as np

from .markets import date_id, iso
from .prices import IDLE_REF, SOURCES, _agrees, archive_matches
from .store import dump, unpack

CACHE = "chart_windows_v1"
log = logging.getLogger(__name__)


def covers(old, new):
    """A replacement may extend history or revise prices but never drop a dated observation."""
    if old is None or not len(old):
        return True
    if len(new) < len(old) or old[0, 0] < new[0, 0] or old[-1, 0] > new[-1, 0]:
        return False
    return np.array_equal(old[:, 0], new[np.searchsorted(new[:, 0], old[:, 0]), 0])


def join_earlier(bars, source, origin, old):
    """Extend only across a matching source and overlapping adjusted prices.

    Only the older segment is rescaled. The live research window never
    changes just because the user requests a longer chart.
    """
    if old is None or not len(old) or origin.split("+")[0] != source.split("+")[0]:
        return bars
    cut = int(np.searchsorted(old[:, 0], bars[0, 0]))
    overlap = min(len(old) - cut, len(bars), 60)
    if not cut or overlap < 20:
        return bars
    window = old[cut : cut + overlap]
    recent = bars[:overlap]
    if not np.array_equal(window[:, 0], recent[:, 0]):
        return bars
    ratio = recent[:, 6] / window[:, 6]
    if not np.allclose(ratio, ratio[0], rtol=0.002, atol=0):
        return bars
    earlier = old[:cut].copy()
    earlier[:, 6] *= ratio[0]
    return np.vstack((earlier, bars))


def select(bars, source, origin, old, quote, through, listed, *, reference=None):
    """No splicing across feeds. An inactive series must match a dated reference."""
    if bars is None:
        if old is None:
            return None, None
        bars = old[old[:, 0] <= through]
        if not archive_matches(bars, quote, reference):
            return None, None
        source = origin
    else:
        bars = bars[: np.searchsorted(bars[:, 0], through, side="right")]
        if not len(bars):
            return None, None
        if old is not None and len(old):
            combined = join_earlier(bars, source, origin, old)
            if (
                combined is bars
                and len(old) > len(bars)
                and len(bars) >= 20
                and origin.split("+")[0] != source.split("+")[0]
                and old[-1, 0] == through == bars[-1, 0]
                and np.array_equal(old[-20:, 0], bars[-20:, 0])
                and _agrees(old[-1, 4], quote.get("price"))
                and np.allclose(old[-20:, 6] / old[-1, 6], bars[-20:, 6] / bars[-1, 6], rtol=0.003)
            ):
                combined, source = old, origin
            bars = combined
    if listed:
        bars = bars[np.searchsorted(bars[:, 0], int(listed.replace("-", ""))) :]
    if not len(bars):
        return None, None
    return bars, source


def profile(bars, source):
    """Calendar anniversaries with bounded lag and an explicit minimum trade count."""
    days = bars[:, 0]
    start, last = int(days[0]), int(days[-1])
    result = {
        "historyStart": start,
        "historyEnd": last,
        "historyDays": len(bars),
        "historyFeed": SOURCES.get(source.split("+")[0], "日线"),
    }
    end = date.fromisoformat(iso(last))
    adjusted = bars[:, 6]
    for years in (1, 3, 5):
        try:
            ann = end.replace(year=end.year - years)
        except ValueError:  # Leap day
            ann = end.replace(year=end.year - years, day=28)
        i = int(days.searchsorted(date_id(ann), side="right")) - 1
        if i < 0 or len(days) - i - 1 < 190 * years:
            continue
        origin = date.fromisoformat(iso(days[i]))
        if (ann - origin).days > 10:
            continue
        path = adjusted[i:]
        if (
            np.any(path <= 0)
            or np.any(path[1:] > 4 * path[:-1])
            or np.any(path[1:] < 0.15 * path[:-1])
        ):
            continue
        total = float(path[-1] / path[0])
        result[f"r{years}y"] = round(
            total - 1 if years == 1 else total ** (365.2425 / (end - origin).days) - 1, 6
        )
        if years == 1:
            result["dd1y"] = round(float(np.min(path / np.maximum.accumulate(path))) - 1, 6)
    return result


def _scan(db, m, day, rows, prices, meta, con, check):
    # One bounded read transaction. Never open an additional connection per stock.
    through = date_id(day)
    codes = sorted(rows)
    versions = []
    refs = {}
    if con is not None:
        con.execute("BEGIN")
        versions = con.execute(
            "SELECT market,symbol,last_day,source,fetched,count,length(payload) FROM bars "
            "WHERE market IN (?,?) ORDER BY market,symbol",
            (m, "idle_" + m),
        ).fetchall()
        if m == "hk":
            refs = {
                code: unpack(data)
                for code, data in con.execute(
                    "SELECT item,payload FROM records WHERE kind=? AND market=? ORDER BY item",
                    (IDLE_REF, m),
                )
            }
    signature = hashlib.blake2b(
        dump(
            (
                through,
                versions,
                refs,
                [(s, meta.get(s), rows[s].get("listed"), rows[s].get("quote")) for s in codes],
            )
        ),
        digest_size=16,
    ).hexdigest()
    previous = db.get(CACHE, m)
    if previous and previous.get("key") == signature:
        return previous["items"]
    result = {}
    for start in range(0, len(codes), 128):
        check()
        batch = codes[start : start + 128]
        old = {}
        if con is not None and versions:
            marks = ",".join("?" for _ in batch)
            query = f"SELECT market,symbol,source,payload FROM bars WHERE market IN (?,?) AND symbol IN ({marks})"
            for key, s, origin, payload in con.execute(query, (m, "idle_" + m, *batch)):
                if (key == m) == (s in meta):
                    old[s] = (
                        origin,
                        np.frombuffer(zlib.decompress(payload), dtype="<f8").reshape(-1, 7),
                    )
        for s in batch:
            row = rows[s]
            q = row.get("quote") or {}
            if s not in meta and (
                not q.get("price") or (q.get("amount") and q.get("date") == str(day))
            ):
                continue
            bars = prices.get(s) if s in meta else None
            if s in meta and bars is None:
                continue
            path, feed = select(
                bars,
                meta.get(s, {}).get("source"),
                *old.get(s, (None, None)),
                q,
                through,
                row.get("listed"),
                reference=refs.get(s),
            )
            if path is not None:
                result[s] = profile(path, feed)
    return result, signature


def screen(db, m, day, rows, prices, meta, check):
    path = db.root / "history" / "workspace.db"
    try:
        ctx = (
            closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True, timeout=3))
            if path.is_file()
            else nullcontext()
        )
        with ctx as con:
            result = _scan(db, m, day, rows, prices, meta, con, check)
    except (sqlite3.Error, zlib.error, ValueError) as exc:
        if not path.is_file():
            raise
        log.warning("历史档案无法读取，本轮仅统计近期行情 (%s)", type(exc).__name__)
        result = _scan(db, m, day, rows, prices, meta, None, check)
    if isinstance(result, dict):
        return result
    items, key = result
    db.put(CACHE, m, {"key": key, "items": items})
    return items
