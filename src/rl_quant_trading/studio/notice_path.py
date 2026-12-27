"""Post-publication prices for a verified filing, for inspection only.

The index calendar sets the endpoints even when a stock is halted. There is no
assumption a user could trade at the base close, or had the archival copy then.
"""

from __future__ import annotations
from datetime import datetime, time
from math import isfinite
import re

import numpy as np

from .markets import MARKETS, UTC, SHANGHAI, date_id, iso
from .universe import non_equity

STEPS = (1, 5, 20, 63)


def boundary(market, dates, displayed):
    """Index of the most recent close at or before the vendor's timestamp."""
    if displayed.tzinfo is None:
        raise ValueError("公告时间缺少时区")
    local = displayed.astimezone(market.tz)
    side = "right" if local >= market.close(local.date()) else "left"
    return int(np.searchsorted(dates, date_id(local.date()), side=side)) - 1


def close_series(dates, bars):
    """Align verified adjusted prices on index dates. Zero volume isn't a print."""
    prices = np.full(len(dates), np.nan)
    raw = np.full(len(dates), np.nan)
    if bars is None or not len(bars):
        return prices, raw
    if np.any(np.diff(bars[:, 0]) <= 0):
        raise ValueError("个股行情日期异常")
    retain = (
        (bars[:, 5] > 0)
        & np.isfinite(bars[:, 6])
        & (bars[:, 6] > 0)
        & np.isfinite(bars[:, 4])
        & (bars[:, 4] > 0)
    )
    rows = bars[retain]
    idx = np.searchsorted(dates, rows[:, 0])
    match = (idx < len(dates)) & (dates[idx.clip(max=len(dates) - 1)] == rows[:, 0])
    prices[idx[match]] = rows[match, 6]
    raw[idx[match]] = rows[match, 4]
    return prices, raw


def _value(v):
    return round(float(v), 7) if isfinite(v) else None


def trace(market, index, bars, displayed, observed):
    if not len(index) or np.any(np.diff(index[:, 0]) <= 0):
        raise ValueError("无法核对基准交易日")
    dates = index[:, 0].astype(np.int32)
    base = boundary(market, dates, displayed)
    if base < 0:
        raise ValueError("公告早于本机可核对的基准收盘")
    if date_id(market.completed(displayed)) > dates[-1]:
        raise ValueError("公告晚于行情覆盖范围，请先更新收盘数据")
    stop = min(base + STEPS[-1] + 1, len(dates))
    calendar = dates[base:stop]
    bench = index[base:stop, 4]
    if not np.all(np.isfinite(bench) & (bench > 0)):
        raise ValueError("基准收盘价不完整")
    prices, raw = close_series(calendar, bars)
    previous = None
    jump = False
    path = []
    for n, when in enumerate(calendar):
        price = prices[n]
        if np.isfinite(price):
            if previous is not None and (price > 4 * previous or price < 0.15 * previous):
                jump = True
            previous = price
        status = "ok"
        if not np.isfinite(prices[0]):
            status = "base"
        elif jump:
            status = "jump"
        elif not np.isfinite(price):
            status = "missing"
        change = price / prices[0] - 1 if status == "ok" else None
        reference = bench[n] / bench[0] - 1
        path.append(
            {
                "day": iso(when),
                "n": n,
                "state": status,
                "close": _value(raw[n]),
                "change": _value(change) if change is not None else None,
                "benchmark": _value(reference),
                "excess": _value(change - reference) if change is not None else None,
            }
        )
    local = displayed.astimezone(market.tz)
    if not market.session(local.date()):
        phase = "休市日"
    elif local >= market.close(local.date()):
        phase = "收盘时或之后"
    elif local.time() < time(9, 30):
        phase = "开盘前"
    else:
        phase = "交易日收盘前"
    return {
        "base": path[0]["day"],
        "path": path,
        "periods": [path[n] if n < len(path) else {"n": n, "state": "pending"} for n in STEPS],
        "archivedLate": len(path) > 1
        and observed > market.close(datetime.fromisoformat(path[1]["day"]).date()),
        "phase": phase,
    }


def read(db, state, symbol, number, *, now=None):
    from .views import _earlier_benchmark, _price_window

    now = now or datetime.now(UTC)
    m = state["market"]
    mk = MARKETS[m]
    stock = state["rows"].get(symbol)
    if not stock or not re.fullmatch(r"AN\d{1,36}", number) or non_equity(m, stock):
        raise ValueError("请核对证券与公告编号")
    args = (
        m,
        symbol,
        now.astimezone(SHANGHAI).isoformat(timespec="seconds"),
        now.astimezone(UTC).isoformat(timespec="seconds"),
        stock.get("listed") or "",
    )
    where = "market=? AND symbol=? AND displayed<=? AND observed<=? AND notice_day>=?"
    with db.db() as con:
        row = con.execute(
            "SELECT number,displayed,observed,title,remote_id,subject FROM filing_header WHERE "
            + where
            + " AND number=?",
            (*args, number),
        ).fetchone()
    if not row:
        raise ValueError("未找到可核对的公告，请重新检索")
    displayed = datetime.fromisoformat(row["displayed"])
    observed = datetime.fromisoformat(row["observed"])
    local = displayed.astimezone(mk.tz)
    if observed < displayed or (stock.get("listed") and str(local.date()) < stock["listed"]):
        raise ValueError("公告早于上市日期或时间有冲突")
    bars, source = _price_window(db, state, symbol, full=True)
    index = db.series(m, mk.benchmark)
    through = int(state["asOf"].replace("-", ""))
    if bars is None or not len(bars) or index is None or not len(index):
        raise ValueError("没有可用的个股或基准行情")
    if date_id(local.date()) <= index[0, 0]:
        index = _earlier_benchmark(db, m, index, through)
    index = index[index[:, 0] <= through]
    if not len(index) or index[-1, 0] != through:
        raise ValueError("基准收盘与当前行情日期不一致")
    result = trace(mk, index, bars, displayed, observed)
    start = mk.close(datetime.fromisoformat(result["base"]).date())
    path = result["path"]
    finish = mk.close(datetime.fromisoformat(path[1]["day"]).date()) if len(path) > 1 else None

    def fmt(t):
        return t.astimezone(SHANGHAI).isoformat(timespec="seconds")

    link = " AND remote_id IN ('',?)" if row["remote_id"] else ""
    sql = (
        "SELECT number,title,displayed FROM filing_header WHERE "
        + where
        + " AND number!=? AND displayed>=?"
    )
    values = [*args, number, fmt(start)]
    if finish:
        sql += " AND displayed<?"
        values.append(fmt(finish))
    if link:
        values.append(row["remote_id"])
    with db.db() as con:
        overlaps = con.execute(sql + link + " ORDER BY displayed,number", values).fetchall()
    return {
        "market": m,
        "symbol": symbol,
        "id": state["id"],
        "number": row["number"],
        "displayed": row["displayed"],
        "local": local.isoformat(timespec="minutes"),
        "observed": row["observed"],
        "zone": mk.timezone,
        "asOf": state["asOf"],
        "benchmark": state["index"]["name"],
        "source": source,
        "overlapCount": len(overlaps),
        "other": [dict(x) for x in overlaps[:4]],
        **result,
    }
