"""Exact subperiod diagnostics from the first timing group's daily equity.

The requested start/end are inclusive *return dates*. Rebase to the last
available observation strictly before the start. A subperiod carries positions
already held. It does not fit a model, enter a new portfolio or shift rebalances.
"""

from __future__ import annotations

from datetime import date
import re

import numpy as np

from .long_range import ARMS, annual, calendar_days
from .markets import MARKETS, date_id, iso

KEY = "daily_paths_v1"
PAIRS = {"cn": ("broad", "exits"), "hk": ("hkprior", "hkearly"), "us": ("members", "usplus")}
VALID = r"index|(?:members|broad|exits|vintage|usplus|csi500|csi1000|hkprior|hkearly)_(?:5|63)"


def boundary(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value):
        raise ValueError("请填写完整的起止日期")
    try:
        return date_id(date.fromisoformat(value))
    except ValueError as exc:
        raise ValueError("请选择有效的日历日期") from exc


def describe(dates, levels, days):
    """Include starting capital and report the last peak before the worst trough."""
    nav = levels / levels[0]
    peaks = np.maximum.accumulate(nav)
    dd = nav / peaks - 1
    trough = int(np.argmin(dd))
    peak = int(np.flatnonzero(nav[: trough + 1] == peaks[trough])[-1])
    rebound = np.flatnonzero(nav[trough + 1 :] >= peaks[trough]) if trough else []
    recovery = int(trough + 1 + rebound[0]) if len(rebound) else None
    daily = nav[1:] / nav[:-1] - 1
    worst = int(np.argmin(daily))
    return {
        "net": float(nav[-1] - 1),
        "annual": annual(nav[-1], days),
        "drawdown": float(dd[trough]),
        "peak": iso(dates[peak]) if trough else None,
        "trough": iso(dates[trough]) if trough else None,
        "recovery": iso(dates[recovery]) if recovery else None,
        "underwater": int((recovery or len(dates) - 1) - peak) if trough else 0,
        "worst": float(daily[worst]),
        "worstDay": iso(dates[worst + 1]),
        "positive": int(np.count_nonzero(daily > 0)),
        "nav": nav.tolist(),
    }


def interval(path, start, end):
    first, last = boundary(start), boundary(end)
    if first > last:
        raise ValueError("结束日不能早于开始日")
    calendar = np.asarray(path["dates"], dtype=np.int32)
    if len(calendar) < 2 or not (np.diff(calendar) > 0).all():
        raise ValueError("历史日期不完整，请重新检验")
    if first < calendar[0] or last > calendar[-1]:
        raise ValueError(f"可选区间为 {iso(calendar[0])} 至 {iso(calendar[-1])}")
    lo = max(0, int(np.searchsorted(calendar, first)) - 1)
    hi = int(np.searchsorted(calendar, last, side="right"))
    dates = calendar[lo:hi]
    if len(dates) < 2:
        raise ValueError("所选区间没有可以计算收益的交易日")
    days = calendar_days(dates[0], dates[-1])
    stats = {}
    for key, line in path["series"].items():
        selected = np.asarray(line[lo:hi], dtype=float)
        if len(line) != len(calendar) or not (np.isfinite(selected) & (selected > 0)).all():
            raise ValueError("逐日历史估值不完整")
        stats[key] = describe(dates, selected, days)
    return {
        "start": start,
        "end": end,
        "dates": [iso(t) for t in dates],
        "days": days,
        "stats": stats,
    }


def read(db, m, data):
    label = data.get("path", "")
    if m not in MARKETS or not isinstance(label, str) or not re.fullmatch(VALID, label):
        raise ValueError("请选择有效的市场与历史样本")
    path = db.get(KEY, m, label)
    if not path or path.get("created") != data.get("created", ""):
        raise ValueError("历史报告已更新或缺少逐日估值，请重新读取")
    return interval(path, data.get("start"), data.get("end"))


def compare(db, m, data):
    """Normalize two existing first-offset books at the first shared *close*.

    The first point in each path is cash immediately before its initial
    opening auction. It is not a close. Never treat the earlier book's
    overnight exposure as shared, or fill gaps in either calendar.
    """
    method = data.get("method")
    h = data.get("h")
    if m not in PAIRS or method not in ARMS or h not in ("5", "63"):
        raise ValueError("请选择可对照的市场、周期和方法")
    created = data.get("created")
    paths = [db.get(KEY, m, f"{name}_{h}") for name in PAIRS[m]]
    if not created or any(not p or p.get("created") != created for p in paths):
        raise ValueError("历史档案版本不同或缺少逐日估值，请重新读取")
    grids = [np.asarray(p["dates"][1:], dtype=np.int32) for p in paths]
    if any(len(g) < 2 or not (np.diff(g) > 0).all() for g in grids):
        raise ValueError("历史日期不完整，请重新检验")
    first, last = max(g[0] for g in grids), min(g[-1] for g in grids)
    if first >= last:
        raise ValueError("两个档案没有可对照的时期")
    if data.get("start"):
        first = max(first, boundary(data["start"]))
    if data.get("end"):
        last = min(last, boundary(data["end"]))
    points = []
    for p, grid in zip(paths, grids, strict=True):
        left, right = grid.searchsorted(first), grid.searchsorted(last, side="right")
        dates = grid[left:right]
        if len(dates) < 2 or (points and not np.array_equal(dates, points[0][0])):
            raise ValueError("没有足够的同日估值或交易日历不一致")
        selected = []
        for k in (method, "hold"):
            line = p["series"].get(k, ())
            v = np.asarray(line[left + 1 : right + 1], dtype=float)
            if len(line) != len(grid) + 1 or not (np.isfinite(v) & (v > 0)).all():
                raise ValueError("逐日估值不完整")
            selected.append(v)
        points.append((dates, *selected))
    base, alt = points
    if not np.allclose(base[2] / base[2][0], alt[2] / alt[2][0], rtol=1e-7, atol=1e-10):
        raise ValueError("两份档案使用的持有指数存在差异，暂不对照")
    dates = base[0]
    days = calendar_days(dates[0], dates[-1])
    return {
        "names": PAIRS[m],
        "dates": [iso(t) for t in dates],
        "stats": [describe(dates, x, days) for x in (base[1], alt[1], base[2])],
    }
