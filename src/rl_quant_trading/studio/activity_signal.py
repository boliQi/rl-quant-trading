"""Delayed, market-specific activity indicators for offline rank comparisons.

Missing disclosures have no numeric interpretation. Only the ranks that were
occupied by stocks with comparable observations can be reassigned.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from datetime import date
import json

import bottleneck as bn
import numpy as np

from . import activity, activity_archive as archive
from .markets import iso

MIN_LAG = {"cn": 2, "hk": 6, "us": 1}
WINDOW = {"cn": 5, "hk": 5, "us": 25}
CLOCKS = {"activity": 0, "delayed": 5, "older": 63}
METHODS = ("blend", "rolling", "activity", "delayed", "opposite", "older")


def _date(v):
    return date.fromisoformat(iso(v))


def _stamp(day):
    return int(day.replace("-", ""))


def _period(m, amounts):
    """Columns after day and security are the two market-specific amounts."""
    if len(amounts) != WINDOW[m]:
        raise ValueError("资金资料期数不符")
    x = np.array(amounts, dtype=float)
    if x.ndim != 3 or x.shape[2] != 2:
        raise ValueError("需要按日期、股票、指标组织记录")
    valid = np.isfinite(x).all(axis=(0, 2))
    if m == "cn":
        denom = x[:, :, 0].mean(axis=0)
        num = x[:, :, 1].sum(axis=0)
    elif m == "hk":
        denom = x[0, :, 0] + x[-1, :, 0]
        num = x[0, :, 0] - x[-1, :, 0]
    else:
        past = x[:20].sum(axis=0)
        recent = x[20:].sum(axis=0)
        denom = past[:, 1] * recent[:, 1]
        num = past[:, 0] * recent[:, 1] - recent[:, 0] * past[:, 1]
    out = np.full(len(denom), np.nan)
    return np.divide(num, denom, out=out, where=valid & (denom > 0))


def _amounts(m, items, columns):
    first, second = {"cn": (0, 3), "hk": (0, 1), "us": (0, 2)}[m]
    block = np.full((len(columns), 2), np.nan)
    row = []
    data = []
    for code, x in items.items():
        i = columns.get(code)
        if i is not None:
            row.append(i)
            data.append([x[first], x[second]])
    if row:
        a = np.array(data, float)
        if (
            not np.isfinite(a).all()
            or (a[:, 0] < 0).any()
            or (m == "us" and ((a[:, 1] <= 0) | (a[:, 1] < a[:, 0])).any())
            or (m == "hk" and (a[:, 1] < 0).any())
        ):
            raise ValueError("资金资料金额不合法")
        block[row] = a
    return block


def read_table(db, m, headers, columns, *, progress=None, check=None):
    """Stream complete sheets and verify their checksum before reducing to two fields."""
    fields = {s: i for i, s in enumerate(columns)}
    if len(columns) != len(fields):
        raise ValueError("证券代码重复")
    with db.db() as con:
        for j, q in enumerate(headers):
            if check:
                check()
            if q["id"] > 0:
                record = con.execute(
                    "SELECT checksum,day,market FROM activity_sheet WHERE id=?", (q["id"],)
                ).fetchone()
                if not record or record["day"] != q["day"] or record["market"] != m:
                    raise ValueError("日档来源变化")
                items = {
                    code: json.loads(v)
                    for code, v in con.execute(
                        "SELECT symbol,numbers FROM activity_line WHERE sheet=?", (q["id"],)
                    )
                }
                signature = archive.checksum(items)
                if signature != record["checksum"]:
                    raise ValueError("资金历史校验失败")
            else:
                items = {code: v for (_, code), v in archive.rows(db, m, [q]).items()}
                signature = archive.checksum(items)
            if len(items) != q["total"] or q.get("checksum", signature) != signature:
                raise ValueError("资料更正或文件不完整")
            if progress and (j % 100 == 0 or j + 1 == len(headers)):
                progress(j + 1, len(headers))
            yield _stamp(q["day"]), signature, _amounts(m, items, fields)


@dataclass
class Tape:
    market: str
    dates: np.ndarray
    first: np.ndarray
    changes: np.ndarray
    signatures: list[str]

    def available(self, sessions, t, method):
        if method == "opposite":
            method = "activity"
        lag = MIN_LAG[self.market] + CLOCKS[method]
        if t < lag or t >= len(sessions):
            return None
        bound = int(sessions[t - lag])
        idx = int(np.searchsorted(self.dates, bound, side="right")) - 1
        if idx < 0 or not self.first[idx]:
            return None
        last = int(self.dates[idx])
        if self.market == "hk":
            if (_date(bound) - _date(last)).days > 10:
                return None
        elif last != bound:
            return None
        return idx

    def values(self, sessions, t, method):
        i = self.available(sessions, t, method)
        if i is None:
            return np.full(self.changes.shape[1], np.nan)
        x = self.changes[i]
        return -x if method == "opposite" else x

    def reference(self, sessions, t, method):
        i = self.available(sessions, t, method)
        if i is None:
            return None
        start = i - WINDOW[self.market] + 1
        return {
            "lag": MIN_LAG[self.market] + CLOCKS["activity" if method == "opposite" else method],
            "day": iso(self.dates[i]),
            "from": iso(self.first[i]),
            "files": dict(
                zip(
                    map(iso, self.dates[start : i + 1]), self.signatures[start : i + 1], strict=True
                )
            ),
        }


def assemble(m, table, prior):
    """Skip missing sheets. Reject discontiguous dates and incomparable SFC weeks."""
    last = None
    block = deque(maxlen=WINDOW[m])
    dates = []
    starts = []
    values = []
    signatures = []
    for d, signature, matrix in table:
        if last is not None:
            if d <= last:
                raise ValueError("资金档案未按日期递增")
            if m == "hk":
                continuous = activity.adjacent(m, iso(d), iso(last))
            else:
                continuous = prior.get(iso(d)) == iso(last)
            if not continuous:
                block.clear()
        dates.append(d)
        signatures.append(signature)
        block.append(matrix)
        ready = len(block) == WINDOW[m]
        starts.append(dates[-WINDOW[m]] if ready else 0)
        values.append(_period(m, block) if ready else np.full(len(matrix), np.nan))
        last = d
    if not dates:
        raise ValueError("当前市场没有资金历史档案")
    return Tape(
        m, np.array(dates, np.int32), np.array(starts, np.int32), np.stack(values), signatures
    )


def relevant(m, headers, sessions, first, last):
    """Keep exactly the necessary warm-up for the slowest information clock.

    A weekly report can predate the first eligible session. Include the
    entire preceding filing window, even if a sheet or a week is missing.
    """
    if not 0 <= first <= last < len(sessions):
        raise ValueError("信号起止日期无效")
    start = sessions[max(0, first - MIN_LAG[m] - max(CLOCKS.values()))]
    end = sessions[max(0, last - MIN_LAG[m])]
    dates = np.array([_stamp(row["day"]) for row in headers], np.int32)
    if np.any(np.diff(dates) <= 0):
        raise ValueError("资金资料未按日期递增")
    left, right = np.searchsorted(dates, [start, end], side="right")
    return headers[max(0, int(left) - WINDOW[m]) : int(right)]


def inputs(db, p, *, window=None, progress=None, check=None):
    m = p.market.code
    latest = iso(p.dates[-1])
    headers = archive.combined(db, m, latest)[::-1]
    if window is not None:
        headers = relevant(m, headers, p.dates, *window)
    prior = archive.calendar(db, m, latest)
    for a, b in zip(p.dates[:-1], p.dates[1:], strict=True):
        prior.setdefault(iso(b), iso(a))
    table = read_table(db, m, headers, p.symbols, progress=progress, check=check)
    return assemble(m, table, prior)


def sufficient(seen, n):
    return (seen >= 20) & (seen * 10 >= 3 * n)


def reorder(order, indicator):
    """Preserve missing names in their original slots. Ties favor the old order."""
    values = indicator[order]
    present = np.flatnonzero(np.isfinite(values))
    size = len(present)
    if not sufficient(size, len(order)):
        return order.copy(), size
    # The constant and divisor are shared by every percentile. Integer weights
    # avoid rounding ties in a blend of 80% original and 20% activity ranks.
    points = 4 * np.arange(size) + bn.rankdata(-values[present])
    output = order.copy()
    output[present] = order[present[np.argsort(points, kind="stable")]]
    return output, size
