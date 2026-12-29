"""Independent daily and long archive views. No stitching or research updates."""

from __future__ import annotations

from datetime import date
import sqlite3
import zlib

import numpy as np

from .markets import date_id, iso
from .prices import SOURCES, _agrees


def _label(source):
    names = []
    for key in source.split("+"):
        name = SOURCES.get("tencent" if key == "qt" else key, "其他历史来源")
        if name not in names:
            names.append(name)
    return " + ".join(names)


def _empty(reason="absent"):
    return {"reason": reason, "bars": [], "source": None}


def _encode(series, source, through, listed):
    """Rebase only inside this file, to its last visible close."""
    if series is None or not source or not len(series):
        return _empty()
    if series.ndim != 2 or series.shape[1] != 7:
        return _empty("invalid")
    days = series[:, 0]
    if (
        not np.isfinite(days).all()
        or (days != np.floor(days)).any()
        or (np.diff(days) <= 0).any()
        or (days < 19000101).any()
        or (days > 99991231).any()
    ):
        return _empty("invalid")
    body = series[(days <= through) & (days >= listed)]
    if not len(body):
        return _empty("outside")
    if (
        not np.isfinite(body).all()
        or np.any(body[:, 1:] <= 0)
        or np.any(body[:, 2] < np.maximum(body[:, 1], body[:, 4]) * 0.9999)
        or np.any(body[:, 3] > np.minimum(body[:, 1], body[:, 4]) * 1.0001)
        or np.any(body[:, 3] > body[:, 2])
    ):
        return _empty("invalid")
    with np.errstate(over="ignore", invalid="ignore", under="ignore"):
        adj = (body[:, 6] / body[:, 4]) * (body[-1, 4] / body[-1, 6])
        prices = body[:, 1:5] * adj[:, None]
    if not np.isfinite(prices).all() or np.any(prices <= 0):
        return _empty("invalid")
    try:
        dates = [date.fromisoformat(iso(x)).isoformat() for x in body[:, 0]]
    except ValueError:
        return _empty("invalid")
    return {
        "bars": [
            [day, *values, vol, None]
            for day, values, vol in zip(dates, prices.tolist(), body[:, 5].tolist(), strict=True)
        ],
        "source": _label(source),
        "reason": None,
    }


def _archive(db, m, symbol, through, listed):
    # The inactive archive is a separate observation set, never an extension.
    try:
        origin, old = db.archive_series(m, symbol)
        if old is None:
            origin, old = db.archive_series("idle_" + m, symbol)
        return _encode(old, origin, through, listed)
    except (ValueError, sqlite3.Error, zlib.error):
        return _empty("invalid")


def _daily(db, state, symbol, through, listed):
    meta = state["bars"].get(symbol)
    if not meta:
        return _empty()
    try:
        current = db.series(state["market"], symbol, expected=meta)
    except (ValueError, sqlite3.Error, zlib.error):
        return _empty("invalid")
    quote = state["rows"][symbol].get("quote") or {}
    if (
        current is None
        or not len(current)
        or current[-1, 0] != through
        or quote.get("date") != state["asOf"]
        or not _agrees(current[-1, 4], quote.get("price"))
    ):
        return _empty("pending")
    return _encode(current, meta["source"], through, listed)


def read(db, state, symbol, version):
    """Only the selected published ticker is addressable, even during refresh."""
    market = state["market"]
    if not symbol or symbol not in state["rows"]:
        raise ValueError("找不到这只证券")
    if type(version) is not int or version != state["id"]:
        raise ValueError("行情版本已变化，请重新打开日线档案")
    day = state["asOf"]
    through = date_id(date.fromisoformat(day))
    listed = state["rows"][symbol].get("listed") or None
    floor = date_id(date.fromisoformat(listed)) if listed else 19000101
    daily = _daily(db, state, symbol, through, floor)
    archive = _archive(db, market, symbol, through, floor)
    if db.latest(market, version_only=True) != version:
        raise ValueError("行情版本已变化，请重新打开日线档案")
    return {
        "market": market,
        "symbol": symbol,
        "id": version,
        "asOf": day,
        "listed": listed,
        "daily": daily,
        "archive": archive,
    }
