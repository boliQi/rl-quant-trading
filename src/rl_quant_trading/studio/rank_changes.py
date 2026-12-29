"""Compare the latest scores with a dated, pre-open snapshot of the same market."""

from __future__ import annotations

from datetime import date, datetime, timedelta

from . import rank_groups
from .markets import HORIZONS, MARKETS, UTC
from .views import paired_ranks


def _dense(raw):
    """Ordinal positions after restricting the pool. Keep each ordering's tie break."""
    if any(type(v) is not int or v < 1 for v in raw.values()) or len(set(raw.values())) != len(raw):
        raise ValueError("名次不完整或存在重复")
    return {s: i for i, s in enumerate(sorted(raw, key=raw.get), 1)}


def _pair(old, new, common):
    before, after = _dense(old), _dense(new)
    left = _dense({k: old[k] for k in common})
    right = _dense({k: new[k] for k in common})
    return {
        s: [before.get(s), after.get(s), left.get(s), right.get(s)]
        for s in sorted(old.keys() | new.keys())
    }


def compare(state, batch, h):
    """Compare complete snapshots first. UI filters must never change a past rank."""
    previous = batch["stocks"]
    if not isinstance(previous, dict) or any(not isinstance(s, str) or not s for s in previous):
        raise ValueError("前期证券格式无效")
    by_symbol = state["ratings"][str(h)]
    current = paired_ranks(state)
    if not current or not previous:
        raise ValueError("两期评分不完整，请核对数据")
    for row in previous.values():
        if not isinstance(row, (list, tuple)) or len(row) != 4:
            raise ValueError("前期排名格式无效")
    old = {s: row[2] for s, row in previous.items()}
    if old != _dense(old):
        raise ValueError("前期综合名次不连续")
    new = {s: r[HORIZONS.index(h)] for s, r in current.items()}
    common = old.keys() & new.keys()
    # Listing dates are the only historical identity information available here.
    changed = {s for s in common if (state["rows"][s].get("listed") or "") > batch["day"]}
    common -= changed
    method = batch.get("method")
    methods = [r.get("comparison") or {} for r in by_symbol.values()]
    price = None
    if method and all(r.get("method") == method for r in methods):
        paired = {
            s: ((r.get("comparison") or {}).get("places") or {}).get(method)
            for s, r in by_symbol.items()
        }
        past = {s: r[3] for s, r in previous.items()}
        if all(type(x) is int and x > 0 for x in [*paired.values(), *past.values()]):
            if len(set(paired.values())) == len(paired) and len(set(past.values())) == len(past):
                price = _pair(past, paired, common)
    return {
        "before": len(old),
        "after": len(new),
        "shared": len(common),
        "relisted": sorted(changed),
        "composite": _pair(old, new, common),
        "price": price,
        "method": method if price else None,
    }


def read(db, state, h, selected="", now=None):
    if type(h) is not int or h not in HORIZONS:
        raise ValueError("请选择有效的研究周期")
    m = state["market"]
    market = MARKETS[m]
    result = {"id": state["id"], "market": m, "asOf": state["asOf"], "h": h, "report": None}
    if state["coverage"].get("provisional") or not paired_ranks(state):
        return {**result, "reason": "partial"}
    day = date.fromisoformat(state["asOf"])
    now = now or datetime.now(UTC)
    if day > market.completed(now - rank_groups.DELAY) or not market.session(day):
        return {**result, "reason": "partial"}
    # Exclude all same-day rewrites. Date comparison always follows the exchange calendar.
    before = (day - timedelta(days=1)).isoformat()
    prev, days = rank_groups._select(db, market, h, now, before, selected, latest=True)
    if not prev:
        return {**result, "reason": "first"}
    delta = market.sessions_behind(prev["day"], state["asOf"])
    if not delta or prev["day"] >= state["asOf"]:
        raise ValueError("前期日期不可核对")
    details = {
        "day": prev["day"],
        "created": prev["created"],
        "days": days,
        "distance": delta,
        "oldVersion": prev.get("revision") != state.get("revision"),
        **compare(state, prev, h),
    }
    if db.latest(m, version_only=True) != state["id"]:
        raise ValueError("行情版本已变化，请重新加载排名")
    return {**result, "report": details}
