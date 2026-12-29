"""Side-by-side historical ranges for a dated shortlist, outside the scoring path."""

from __future__ import annotations

from math import isfinite

import numpy as np

from . import holding_windows
from .markets import HORIZONS, MARKETS
from .net import FeedError


def _valid(value):
    return type(value) in (int, float) and isfinite(value) and value >= 0


def _eligible(state, h):
    blocked = {
        s
        for s, issues in state.get("dailyDifferences", {}).items()
        if any(issue["field"] in ("open", "price", "high", "low", "prev") for issue in issues)
    }
    data = {
        symbol: row["vol20"]
        for symbol, row in state["stats"].items()
        if symbol in state["ratings"][str(h)] and symbol not in blocked and _valid(row.get("vol20"))
    }
    return data, blocked


def _sample(rows):
    """Use the exact grid and fee convention shown in the individual windows view."""
    values = {}
    for r in rows:
        if r["state"] != "ok":
            continue
        key = (r["day"], r["open"], r["end"])
        if key in values or not key[0] < key[1] <= key[2]:
            raise ValueError("观察期日期重复或不符合先后顺序")
        if not all(isfinite(r[name]) for name in ("net", "stress", "benchmark")):
            raise ValueError("观察期收益缺少有效报价")
        values[key] = [r["net"], r["stress"], r["benchmark"]]
    keys = sorted(values)
    if any(a[2] > b[0] for a, b in zip(keys, keys[1:])):
        raise ValueError("前后持有期不能重叠")
    return values


def pair(records):
    """Pair by three calendar dates, never by each stock's row number."""
    if not records:
        return [], []
    valid = set.intersection(*(set(r) for r in records))
    days = sorted(set.union(*(set(r) for r in records)))
    for key in days:
        if len({r[key][2] for r in records if key in r}) != 1:
            raise ValueError("同一起止日期的基准结果不一致")
    return days, [i for i, d in enumerate(days) if d in valid]


def read(db, state, symbols, h, years, version):
    if type(version) is not int or version != state["id"]:
        raise ValueError("行情已更新，请重新查看风险")
    if (
        type(h) is not int
        or h not in HORIZONS
        or type(years) is not int
        or years not in (1, 3, 5)
        or not isinstance(symbols, list)
        or not 1 <= len(symbols) <= 5
        or any(
            not isinstance(s, str)
            or not s
            or s not in state["ratings"][str(h)]
            or s not in state["rows"]
            for s in symbols
        )
        or len(set(symbols)) != len(symbols)
    ):
        raise ValueError("请选择同一期的一至五只已评分股票")
    if state.get("coverage", {}).get("provisional"):
        raise FeedError("当前收盘数据尚待确认，请在行情更新后重试")
    m = state["market"]
    vols, blocked = _eligible(state, h)
    pool = np.sort(np.array(list(vols.values()), dtype=float))
    items = []
    records = []
    for s in symbols:
        vol = vols.get(s)
        percentile = None
        if vol is not None and len(pool) > 1:
            lo = int(pool.searchsorted(vol, "left"))
            hi = int(pool.searchsorted(vol, "right"))
            percentile = (lo + hi - 1) / (2 * (len(pool) - 1))
        item = {
            "symbol": s,
            "vol": vol,
            "percentile": percentile,
            "reason": "",
            "first": None,
            "planned": 0,
        }
        items.append(item)
        rows = {}
        if s in blocked:
            item["reason"] = "最近的价格记录有分歧"
        else:
            try:
                windows = holding_windows.read(db, state, s, h, years, False, False)
            except FeedError:
                item["reason"] = "可核对的个股或指数行情不足"
            else:
                if windows["cutoff"] != state["asOf"] or windows["last"] != state["asOf"]:
                    item["reason"] = "个股或指数尚未更新到本期"
                else:
                    rows = _sample(windows["items"])
                    item["planned"] = len(windows["items"])
                    item["first"] = windows["first"]
                    if not rows:
                        item["reason"] = "暂无可完整核对的区间"
        records.append(rows)
    if db.latest(m, version_only=True) != version:
        raise ValueError("行情已更新，请重新查看风险")
    days, common = pair(records)
    for item, record in zip(items, records, strict=True):
        item["series"] = [record.get(day) for day in days]
    return {
        "id": version,
        "market": m,
        "asOf": state["asOf"],
        "h": h,
        "years": years,
        "benchmark": state["index"]["name"],
        "cost": MARKETS[m].cost_bps,
        "extra": round(holding_windows.STRESS * 10000),
        "dates": days,
        "common": common,
        "rated": len(pool),
        "medianVol": float(np.median(pool)) if len(pool) else None,
        "items": items,
    }
