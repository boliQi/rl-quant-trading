"""Read-only chart replay. The ordinary response never contains a later price.

A reveal is descriptive, uses the benchmark's actual calendar, and never repairs
a suspended endpoint with the next convenient price. No plans or live calls.
"""

from __future__ import annotations

from datetime import date

import numpy as np

from . import indices, replay_archive
from .markets import HORIZONS, MARKETS, date_id, iso
from .net import FeedError

MAX_GAP = 14
# Exact pairs of last and first sessions across unusually long mainland breaks.
# Cross-checked against both Shanghai and Shenzhen calendars and retired quotes.
# Never relax the gap check for a neighbouring date or another market.
MAINLAND_BREAKS = frozenset(
    {
        (19960216, 19960304),
        (19970131, 19970217),
        (19980123, 19980209),
        (19990209, 19990301),
        (20000128, 20000214),
        (20010119, 20010205),
        (20020208, 20020225),
    }
)
STEPS = (-63, -5, -1, 1, 5, 63)
MAX_CHART = 760


def _benchmark(db, state, at=None):
    m = state["market"]
    mk = MARKETS[m]
    as_of = int(state["asOf"].replace("-", ""))
    # A single broad mainland calendar even before the CSI 300 existed.
    choices = [(mk.benchmark, mk.index_name)]
    if m == "cn":
        choices.insert(0, ("000001.SH", "上证综指"))
    for symbol, name in choices:
        _, history = db.archive_series("bench_" + m, symbol)
        options = [history, db.series(indices.key(m), symbol)]
        if symbol == mk.benchmark:
            options.append(db.series(m, symbol))
        candidates = []
        for arr in options:
            if arr is None:
                continue
            clipped = arr[arr[:, 0] <= as_of]
            if (
                len(clipped) > 0
                and np.isfinite(clipped[:, [0, 4]]).all()
                and np.all(clipped[:, 4] > 0)
                and np.all(np.diff(clipped[:, 0]) > 0)
            ):
                candidates.append(clipped)
        if candidates:

            def rank(arr):
                p = int(np.searchsorted(arr[:, 0], at)) if at is not None else -1
                covers = p >= 0 and p < len(arr) and arr[p, 0] == at
                return covers, arr[-1, 0], len(arr)

            return name, max(candidates, key=rank)
    return mk.index_name, None


def _number(x):
    return round(float(x), 10)


def _future(bars, at, index, h, market):
    """T-close to T+h-close prices; no fictitious order and no replacement dates."""
    result = {
        "h": h,
        "status": "index",
        "end": None,
        "missing": None,
        "change": None,
        "benchmark": None,
        "relative": None,
        "low": None,
        "path": [],
    }
    if index is None or not len(index):
        return result
    t = int(bars[at, 0])
    p = int(np.searchsorted(index[:, 0], t))
    if p == len(index) or int(index[p, 0]) != t:
        return result
    if p + h >= len(index):
        return {**result, "status": "pending"}
    wanted = index[p : p + h + 1]
    days = wanted[:, 0].astype(int)
    result["end"] = iso(days[-1])
    ordinals = [date.fromisoformat(iso(d)).toordinal() for d in days]
    for i in np.flatnonzero(np.diff(ordinals) > MAX_GAP):
        if market != "cn" or (days[i], days[i + 1]) not in MAINLAND_BREAKS:
            return {**result, "status": "gap", "end": None}
    pos = np.searchsorted(bars[:, 0], days)
    ok = (pos < len(bars)) & (bars[np.minimum(pos, len(bars) - 1), 0] == days)
    # An observed stock session absent from the benchmark invalidates the count,
    # even if the benchmark series has no conspicuous multi-week break.
    if int(pos[-1] - at) != int(np.count_nonzero(ok[:-1])):
        return {**result, "status": "calendar", "end": None}
    result["missing"] = int(np.count_nonzero(~ok))
    if not ok[-1]:
        return {**result, "status": "exit" if days[-1] <= bars[-1, 0] else "ended"}
    stock = np.full(len(days), np.nan)
    stock[ok] = bars[pos[ok], 6] / bars[at, 6] - 1
    # An inconsistent single-day jump is not a usable comparison even when
    # the endpoints have plausible numbers.
    observed = bars[at : pos[-1] + 1, 6]
    changes = observed[1:] / observed[:-1]
    if (changes > 4).any() or (changes < 0.15).any():
        return {**result, "status": "jump"}
    base = wanted[:, 4] / wanted[0, 4] - 1
    result.update(
        status="ok",
        change=_number(stock[-1]),
        benchmark=_number(base[-1]),
        relative=_number(stock[-1] - base[-1]),
        low=_number(stock.min()) if np.all(ok) else None,
        path=[
            [iso(d), _number(value) if present else None, _number(other)]
            for d, value, other, present in zip(days, stock, base, ok)
        ],
    )
    return result


def _position(bars, as_of, day):
    if (
        not isinstance(bars, np.ndarray)
        or bars.ndim != 2
        or bars.shape[1] != 7
        or not len(bars)
        or not np.isfinite(bars).all()
        or np.any(bars[:, 1:] <= 0)
        or np.any(np.diff(bars[:, 0]) <= 0)
        or bars[-1, 0] > int(as_of.replace("-", ""))
    ):
        raise ValueError("行情日期或数值无效，请重新检查档案")
    n = len(bars)
    if day:
        try:
            target = date.fromisoformat(day)
        except (TypeError, ValueError):
            raise ValueError("请选择有效观察日期") from None
        if target.isoformat() != day or day > as_of:
            raise ValueError("观察日期不能晚于本地行情")
        i = int(np.searchsorted(bars[:, 0], date_id(target), side="right")) - 1
        if i < 0:
            raise ValueError("该档案在所选日期之前没有成交记录")
    else:
        i = max(0, n - 1 - (63 if n > 126 else 5 if n > 10 else 0))
    return i


def view(bars, index, as_of, day="", *, full=False, reveal=False, market=""):
    i = _position(bars, as_of, day)
    return _report(bars, index, i, day, full, reveal, market)


def _report(bars, index, i, day, full, reveal, market):
    n = len(bars)
    date_at = iso(bars[i, 0])
    data = bars[: i + 1] if full else bars[max(0, i + 1 - MAX_CHART) : i + 1]
    comp = {}
    if index is not None:
        left, right = np.searchsorted(index[:, 0], [data[0, 0], bars[i, 0] + 1])
        comp = {int(d): _number(c) for d, c in index[left:right, [0, 4]]}
    scale = data[:, 6] / data[:, 4] * (bars[i, 4] / bars[i, 6])
    values = np.round(data[:, 1:5] * scale[:, None], 10)
    if np.any(values <= 0):
        raise ValueError("档案价格精度不足")
    chart = [
        [iso(d), *row, int(v), comp.get(int(d))]
        for d, row, v in zip(data[:, 0], values.tolist(), data[:, 5])
    ]
    step = {str(k): iso(bars[i + k, 0]) for k in STEPS if 0 <= i + k < n}
    return {
        "day": date_at,
        "requested": day or date_at,
        "first": iso(bars[0, 0]),
        "last": iso(bars[-1, 0]),
        "step": step,
        "available": i + 1,
        "total": n,
        "chart": chart,
        "change": {
            str(h): _number(bars[i, 6] / bars[i - h, 6] - 1) if i >= h else None
            for h in (1, 5, 20, 63)
        },
        "outcomes": [_future(bars, i, index, h, market) for h in HORIZONS] if reveal else [],
    }


def read(db, state, options):
    book = options.get("book", "live")
    symbol = options.get("symbol", "")
    reveal = options.get("reveal", "0")
    full = options.get("full", "0")
    if reveal not in ("1", "0") or full not in ("1", "0") or not isinstance(book, str):
        raise ValueError("请核对回放参数")
    if reveal == "1" and not options.get("day"):
        raise ValueError("请先选择观察日")
    try:
        data = replay_archive.price_file(db, state, book, symbol)
    except FeedError as exc:
        raise ValueError(str(exc)) from exc
    bars = data["bars"]
    day = options.get("day", "")
    at = _position(bars, state["asOf"], day)
    if reveal == "1" and iso(bars[at, 0]) != day:
        raise ValueError("观察日不匹配，请重新读取回放")
    benchmark, index = _benchmark(db, state, int(bars[at, 0]))
    report = _report(bars, index, at, day, full == "1", reveal == "1", state["market"])
    return {
        "id": state["id"],
        "market": state["market"],
        "book": book,
        "symbol": symbol,
        "name": data["name"],
        "source": data["source"],
        "basis": data["basis"],
        "note": data["note"],
        "benchmark": benchmark,
        "asOf": state["asOf"],
        **report,
    }
