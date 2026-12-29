"""Read a bounded history for one plan from its exact frozen activity sheets."""

from __future__ import annotations

from datetime import date, timedelta
import json
import math

from . import activity
from .markets import HORIZONS


def _window(m, series, k):
    if len(series) < k or any(v is None for v in series[:k]):
        return None
    if m == "cn":
        return math.fsum(v[1] for v in series[:k])
    if m == "hk":
        if series[k - 1][0] <= 0:
            return None
        return 100 * (series[0][0] / series[k - 1][0] - 1)
    return 100 * math.fsum(v[1] for v in series[:k]) / math.fsum(v[2] for v in series[:k])


def summarize(m, series, pairs):
    """Use comparable reports only. The US ratio is volume weighted."""
    left, right = {"cn": (5, 20), "hk": (5, 14), "us": (5, 25)}[m]
    short = _window(m, series, left) if all(pairs[: left - 1]) else None
    long = None
    if m == "us":
        if len(series) >= right and all(pairs[: right - 1]):
            long = _window(m, series[left:], right - left)
    elif all(pairs[: right - 1]):
        long = _window(m, series, right)
    latest = series[0][0] if series and series[0] is not None else None
    seen = [row[0] for row in series if row is not None]
    pct = None
    if latest is not None and len(seen) >= (13 if m == "hk" else 60):
        lower = sum(v < latest for v in seen)
        equal = seen.count(latest)
        pct = (lower + (equal - 1) / 2) / (len(seen) - 1)
    return {"latest": latest, "short": short, "long": long, "percentile": pct, "n": len(seen)}


def _series(m, v):
    if m == "cn":
        row = [v[0], v[3], v[1]]
    elif m == "hk":
        row = [v[0], v[1]]
    else:
        row = [v[3], v[0], v[2]]
    if not all(type(k) in (int, float) and math.isfinite(k) for k in row):
        raise ValueError("资金资料缺少有效记录")
    if m == "us" and not (
        0 <= row[1] <= row[2] and row[2] > 0 and abs(row[0] - 100 * row[1] / row[2]) < 1e-6
    ):
        raise ValueError("成交量与占比不一致")
    return row


def _read(db, m, sheets, symbols):
    if not sheets:
        return {}
    ids = [q["id"] for q in sheets]
    if len(ids) != len(set(ids)):
        raise ValueError("资金资料期次重复")
    with db.db() as con:
        mask = ",".join("?" for _ in ids)
        original = con.execute(
            f"SELECT id,day FROM activity_sheet WHERE id IN ({mask}) AND market=?", [*ids, m]
        )
        if dict(original) != {v["id"]: v["day"] for v in sheets}:
            raise ValueError("资金快照的日期已变更")
        places = ",".join("?" for _ in symbols)
        rows = con.execute(
            f"SELECT sheet,symbol,numbers FROM activity_line WHERE sheet IN ({mask}) AND symbol IN ({places})",
            [*ids, *symbols],
        )
        return {(s, code): _series(m, json.loads(v)) for s, code, v in rows}


def read(db, state, symbols, h, version):
    if type(version) is not int or version != state["id"]:
        raise ValueError("行情已更新，请重新查看资金资料")
    if (
        type(h) is not int
        or h not in HORIZONS
        or not isinstance(symbols, list)
        or not 1 <= len(symbols) <= 5
        or any(
            not isinstance(s, str)
            or not s
            or s not in state["rows"]
            or s not in state["ratings"][str(h)]
            for s in symbols
        )
        or len(set(symbols)) != len(symbols)
    ):
        raise ValueError("仅可比较当期一至五只候选")
    m = state["market"]
    as_of = state["asOf"]
    frozen = state.get("activity", [])
    selected = activity.default_day(m, frozen)
    sheets = [s for s in frozen if s["day"] <= selected][: (52 if m == "hk" else 250)]
    if frozen and (
        frozen[0]["day"] > as_of or any(a["day"] <= b["day"] for a, b in zip(frozen, frozen[1:]))
    ):
        raise ValueError("快照统计日不符合先后顺序")
    pairs = [activity.adjacent(m, u["day"], v["day"]) for u, v in zip(sheets, sheets[1:])]
    values = _read(db, m, sheets, symbols)
    result = []
    days = [s["day"] for s in sheets]
    for code in symbols:
        listed = state["rows"][code].get("listed") or ""
        series = [values.get((s["id"], code)) if listed <= s["day"] else None for s in sheets]
        stats = summarize(m, series, pairs)
        result.append(dict(symbol=code, **stats, series=series))
    if db.latest(m, version_only=True) != version:
        raise ValueError("行情已更新，请重新查看资金资料")
    head = sheets[0] if sheets else None
    return dict(
        id=version,
        market=m,
        h=h,
        asOf=as_of,
        day=selected,
        days=days,
        items=result,
        source=activity.NAMES[m],
        url=head["url"] if head else activity.LINKS[m],
        fetched=head["fetched"] if head else "",
        partial=frozen[0]["day"] if frozen and not activity.complete(m, frozen[0]) else "",
        breaks=sum(not v for v in pairs),
        adjacent=pairs,
        old=bool(
            selected
            and date.fromisoformat(selected)
            < date.fromisoformat(as_of) - timedelta(days=18 if m == "hk" else 6)
        ),
    )
