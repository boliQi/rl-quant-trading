"""Use common dates, eligible stocks, costs and outcomes for calibration tests."""

from __future__ import annotations

import numpy as np

from . import long_range as lr, rank_timing as timing, session_trial as trial, target_model as model
from .markets import HORIZONS, iso
from . import risk_match, target_payout

LOSS_NAMES = ("mean", "brier", "logLoss")
GROUPS = ("positive", "ahead", "both", "net", "index")


def observe(p, t, h, columns, bands, wide):
    """Match label availability, including the China historical exchange restrictions."""
    if t < 0 or t + h >= len(p.dates) or h not in HORIZONS:
        raise ValueError("没有完整的持有期")
    op, cl = p.opens[t + 1, columns], p.closes[t + h, columns]
    with np.errstate(invalid="ignore", divide="ignore"):
        valid = np.isfinite(cl / op - 1)
    if not wide and p.market.code == "cn":
        valid &= bands.entry(p, t + 1, columns) & bands.exit(p, t + h, columns)
    else:
        rates = bands.current[columns]
        valid &= op / p.closes[t, columns] - 1 < rates
        valid &= cl / p.closes[t + h - 1, columns] - 1 > -rates
    net = cl.astype(float) / op * model.cost_factor(p.market) - 1
    index = float(model.benchmark(p, np.array([t]), h)[0])
    if not np.isfinite(net[valid]).all():
        raise ValueError("观察收益与训练有效范围不一致")
    net[~valid] = np.nan
    return net, index


def reliability(prob, hit):
    """Report probability losses and bins. Each eligible date receives equal mass."""
    if (
        prob.shape != (len(model.ESTIMATORS), len(hit))
        or not len(hit)
        or not np.isfinite(prob).all()
        or np.any((prob < 0) | (prob > 1))
    ):
        raise ValueError("概率列缺失")
    q = np.clip(prob, 1e-6, 1 - 1e-6)
    losses = np.stack(
        (
            prob.mean(axis=1),
            np.mean((prob - hit) ** 2, axis=1),
            -np.mean(np.where(hit, np.log(q), np.log1p(-q)), axis=1),
        ),
        axis=1,
    )
    bins = np.zeros((len(prob), 10, 4))
    for i, raw in enumerate(prob):
        ids = np.minimum(9, (raw * 10).astype(int))
        n = np.bincount(ids, minlength=10)
        bins[i, :, 0] = n
        bins[i, :, 1] = n / len(hit)
        bins[i, :, 2] = np.bincount(ids, weights=raw, minlength=10) / len(hit)
        bins[i, :, 3] = np.bincount(ids, weights=hit, minlength=10) / len(hit)
    return losses, bins


def measure(p, h, wide, obs, ref, exposures, *, check=None):
    n = len(p.dates)
    k = len(model.ORDERS)
    c = len(model.ESTIMATORS)
    coverage = np.zeros((n, 3), np.int32)
    scores = np.full((n, c, len(LOSS_NAMES)), np.nan)
    rates = np.full(n, np.nan)
    bins = np.zeros((n, c, 10, 4))
    leaders = np.full((n, k, 5, len(GROUPS)), np.nan)
    exposure = np.full((n, k, 5, 4), np.nan)
    common = np.full((n, k), np.nan)
    vol, amount = exposures
    boards = {name: {} for name in model.ORDERS}
    if not obs or any(ref[name].keys() != obs.keys() for name in ("blend", "rolling")):
        raise ValueError("需要相同的入选日")
    bands = lr.TradingBands(p)
    for i, (t, (cols, z)) in enumerate(obs.items()):
        if check and i % 70 == 0:
            check()
        joint, mixed = model.order(z[-1], ref["blend"][t], cols)

        orders, factors = risk_match.compare(
            cols, ref["blend"][t], z[-1], vol[t, cols], amount[t, cols]
        )
        if not np.array_equal(orders["joint"], joint[:10]):
            raise ValueError("原双条件名次不匹配")
        orders.update(rolling=ref["rolling"][t][:10], mixed=mixed[:10])
        net, index = observe(p, t, h, cols, bands, wide)
        valid = np.isfinite(net)
        hit = net > max(0, index)
        coverage[t] = [len(cols), int(valid.sum()), int(hit.sum())]
        if 10 * valid.sum() >= 9 * len(cols):
            rates[t] = hit[valid].mean()
            scores[t], bins[t] = reliability(z[:, valid], hit[valid])
        for j, name in enumerate(model.ORDERS):
            order = orders[name]
            if (
                order.shape != (10,)
                or len(np.unique(order)) != 10
                or not np.isin(order, cols).all()
            ):
                raise ValueError("前十名不在共同候选内或有重复")
            boards[name][int(t)] = order
            idx = np.searchsorted(cols, order[:5])
            exposure[t, j] = factors[idx]
            common[t, j] = np.isin(order[:5], orders["blend"][:5]).sum()
            x = net[idx]
            leaders[t, j] = np.column_stack((x > 0, x > index, hit[idx], x, np.full(5, index)))
            leaders[t, j, ~valid[idx]] = np.nan
    return boards, dict(
        coverage=coverage,
        scores=scores,
        rates=rates,
        bins=bins,
        leaders=leaders,
        exposure=exposure,
        common=common,
    )


def mean(x):
    values = x[np.isfinite(x)]
    return float(values.mean()) if len(values) else None


def boundaries(n, k, hits):
    if not n or not 0 <= hits <= k <= n:
        raise ValueError("有效记录数量不正确")
    return {
        "total": int(n),
        "seen": int(k),
        "hits": int(hits),
        "bounds": [float(hits / n), float((hits + n - k) / n)],
    }


def calibration(x, base, actual, bins, h):
    n = int(np.isfinite(actual).sum())
    freq = bins.sum(axis=0)
    if not np.isclose(freq[:, 1].sum(), n) or not n:
        raise ValueError("没有足够的概率检验日期")
    out = {k: mean(x[:, j]) for j, k in enumerate(LOSS_NAMES)}
    out.update(
        bias=mean(x[:, 0] - actual),
        error=float(np.sum(np.abs(freq[:, 2] - freq[:, 3])) / n),
        improvement={
            k: trial.summary(base[:, j] - x[:, j], h) for j, k in enumerate(LOSS_NAMES) if j
        },
        bins=[
            {
                "n": int(raw),
                "share": float(mass / n),
                "expected": float(pred / mass) if mass > 0 else None,
                "actual": float(hit / mass) if mass > 0 else None,
            }
            for raw, mass, pred, hit in freq
        ],
    )
    return out


def top_stats(data):
    x = data[:, :, 2]
    rows = data.mean(axis=1)
    complete = np.isfinite(rows[:, 2])
    with_hit = x[np.isfinite(x)]
    net = data[:, :, 3]
    z = net[np.isfinite(net)]
    info = boundaries(x.size, len(with_hit), int(with_hit.sum()))
    info.update(
        days=int(complete.sum()),
        complete={k: mean(rows[:, j]) for j, k in enumerate(GROUPS)},
        observed={k: mean(data[:, :, j]) for j, k in enumerate(GROUPS)},
        q10=float(np.quantile(z, 0.1)) if len(z) else None,
    )
    return info


def risk_comparison(exposure, j):
    sample = exposure[:, j]
    ref = exposure[:, 0]
    table = {}
    for i, k in enumerate(("volatility", "risk", "liquidity")):
        valid = np.isfinite(sample[:, :, i]) & np.isfinite(ref[:, :, i])
        dif = sample[:, :, i] - ref[:, :, i]
        table[k] = {
            "n": int(np.isfinite(sample[:, :, i]).sum()),
            "mean": mean(sample[:, :, i]),
            "gap": mean(dif[valid]),
            "absolute": mean(np.abs(dif[valid])),
        }
    return table


def describe(data, h, first, stop):
    window = slice(first, stop)
    rows = data["coverage"][window]
    present = rows[:, 0] > 0
    raw, seen, hits = rows.sum(axis=0).tolist()
    actual = data["rates"][window]
    scores = data["scores"][window]
    bins = data["bins"][window]
    leaders = data["leaders"][window]
    stats = boundaries(raw, seen, hits)
    stats.update(
        eligible=int(present.sum()),
        days=int(np.isfinite(actual).sum()),
        rate=mean(actual),
        estimates={
            key: calibration(scores[:, i], scores[:, 0], actual, bins[:, i], h)
            for i, key in enumerate(model.ESTIMATORS)
        },
    )
    ranks = {}
    for j, name in enumerate(model.ORDERS):
        # Keep calendar gaps inside the moving blocks. Missing signal dates
        # are excluded from counts and contribute no samples to the bounds.
        obs = leaders[:, j]
        vals = top_stats(obs[present])
        vals["common"] = target_payout.pair(leaders, h, candidate=name)
        vals["exposure"] = risk_comparison(data["exposure"][window], j)
        vals["overlap"] = mean(data["common"][window, j])
        ranks[name] = vals
    return {"pool": stats, "leaders": ranks}


def run(p, h, wide, obs, ref, exposures, *, funds=None, receipts=None, check=None, step=None):
    boards, data = measure(p, h, wide, obs, ref, exposures, check=check)
    limits = trial.opening_limits(p, h, boards)
    bands = lr.TradingBands(p)
    saved = {}
    result = {}
    for key, cut in timing.cuts(wide).items():
        eligible = np.flatnonzero((p.dates >= cut) & (data["coverage"][:, 0] > 0))
        if not len(eligible) or eligible[0] + 2 * h > len(p.dates):
            raise ValueError("可对照的起点不足")
        first = int(eligible[0])
        result[key] = describe(data, h, first, int(eligible[-1]) + 1)
        result[key]["first"] = iso(p.dates[first])
        result[key]["last"] = iso(p.dates[eligible[-1]])
        rows = result[key]["offsets"] = []
        for t in range(first, first + h):
            if step:
                step(h, key, t - first)
            if t not in saved:
                saved[t] = trial.phase(
                    p, h, boards, limits, bands, t, funds, receipts or {"base": None}, check=check
                )
            rows.append(saved[t])
    return result
