"""Conditional ranking within current risk and liquidity groups."""

from __future__ import annotations

import numpy as np

from .factors import rolling, shift


def exposures(p):
    ret = p.closes / shift(p.closes, 1) - 1
    vol = rolling(ret, 20, "std", 16) * np.sqrt(252)
    turnover = p.raw * p.volume if p.turnover is None else p.turnover
    amount = rolling(turnover, 20, "median", 16)
    return vol, amount


def groups(x, count):
    ok = np.flatnonzero(np.isfinite(x))
    order = ok[np.argsort(x[ok], kind="stable")]
    positions = np.arange(len(order))
    labels = np.full(len(x), count, int)
    percentiles = np.full(len(x), np.nan)
    if len(order):
        labels[order] = positions * count // len(order)
        percentiles[order] = (positions + 0.5) / len(order)
    return labels, percentiles


def constrain(group, target, order, take=10):
    """Reorder candidates, one group slot at a time, without re-use."""
    pools = {}
    for i in reversed(order):
        pools.setdefault(int(group[i]), []).append(int(i))
    out = np.array([pools[int(group[i])].pop() for i in target[:take]], dtype=int)
    if len(np.unique(out)) != take or not np.array_equal(group[out], group[target[:take]]):
        raise ValueError("约束名额有误")
    return out


def compare(cols, ref, prob, vol, amount, *, take=10):
    n = len(cols)
    if (
        n < take
        or take < 1
        or np.any(np.diff(cols) <= 0)
        or not np.array_equal(np.sort(ref), cols)
        or any(v.shape != (n,) for v in (prob, vol, amount))
        or not np.isfinite(prob).all()
        or np.any((prob < 0) | (prob > 1))
    ):
        raise ValueError("分组候选不一致")
    a = np.searchsorted(cols, ref)
    b = np.argsort(-prob, kind="stable")
    v, q = groups(vol, 3)
    u, liq = groups(amount, 2)
    label = v * 3 + u
    # 3x2 observed buckets plus explicit missing-value categories.
    local = {}
    for key in np.unique(label):
        row = np.flatnonzero(label == key)
        local[int(key)] = row
    summed = np.empty(n, dtype=int)
    rank_a = np.argsort(a)
    rank_b = np.argsort(b)
    for row in local.values():
        summed[row] = np.argsort(np.argsort(rank_a[row])) + np.argsort(np.argsort(rank_b[row]))
    joined = np.argsort(summed, kind="stable")
    orders = {
        "blend": a[:take],
        "joint": b[:take],
        "matched": constrain(label, a, b, take),
        "together": constrain(label, a, joined, take),
        "reverse": constrain(label, b, a, take),
    }
    return {key: cols[value] for key, value in orders.items()}, np.stack(
        (vol, q, liq, label), axis=1
    )
