"""Cash-flow diagnostics for the same five eligible names on either side."""

from __future__ import annotations

import numpy as np

from . import session_trial as trial, target_model as model


def summary(top):
    """The worst five percent include a fractional boundary when necessary."""
    net = top[:, :, 3].reshape(-1)
    index = top[:, :, 4].reshape(-1)
    if not len(net) or not np.isfinite(net).all() or not np.isfinite(index).all():
        raise ValueError("必须在两组共同完整的日期计算")
    ok = net > 0
    ahead = net > index
    hit = ok & ahead
    if not np.array_equal(hit, top[:, :, 2].reshape(-1)):
        raise ValueError("收益与达标标记不一致")
    ordered = np.sort(net)
    k, rem = divmod(len(net), 20)
    tail = (ordered[:k].sum() * 20 + rem * ordered[k]) / len(net)
    net_mean = np.mean(net)
    wins = float(np.mean(net[ok])) if ok.any() else None
    losses = float(np.mean(net[~ok])) if not ok.all() else None
    by_day = top[:, :, 3].mean(axis=1)
    return {
        "rate": float(hit.mean()),
        "positive": float(ok.mean()),
        "ahead": float(ahead.mean()),
        "lags": float((ok & ~ahead).mean()),
        "down": float((~ok & ahead).mean()),
        "neither": float((~ok & ~ahead).mean()),
        "positiveMean": wins,
        "otherMean": losses,
        "positivePart": float(np.maximum(net, 0).mean()),
        "otherPart": float(np.minimum(net, 0).mean()),
        "tail": float(tail),
        "bottom": float(net.min()),
        "mean": float(net_mean),
        "median": float(np.median(net)),
        "index": float(np.mean(index)),
        "allPositive": float(ok.reshape(len(top), 5).all(axis=1).mean()),
        "allNonpositive": float((~ok).reshape(len(top), 5).all(axis=1).mean()),
        "basketBottom": float(np.min(by_day)),
        "basketPositive": float(np.mean(by_day > 0)),
    }


def pair(leaders, h, ref="blend", candidate="joint"):
    a = leaders[:, model.ORDERS.index(ref)]
    b = leaders[:, model.ORDERS.index(candidate)]
    ok = np.isfinite(a).all(axis=(1, 2)) & np.isfinite(b).all(axis=(1, 2))
    if not np.any(ok):
        return None
    if not np.array_equal(a[ok, :, 4], b[ok, :, 4]):
        raise ValueError("基准交易日不匹配")
    pairs = {"days": int(ok.sum()), "control": summary(a[ok]), "tested": summary(b[ok])}
    for k, j in (("hit", 2), ("net", 3)):
        daily = np.where(ok, b[:, :, j].mean(axis=1) - a[:, :, j].mean(axis=1), np.nan)
        pairs[k] = trial.summary(daily, h)
    return pairs
