"""Aggregate the six independent order lists without inventing currency conversions."""

from __future__ import annotations

from collections import defaultdict
from datetime import date
import math

import numpy as np

from .markets import MARKETS, date_id, iso
from .ranking import rounded

LOOKBACK = 126
MIN_PAIRS = 60
HIGH_CORRELATION = 0.7


def _stats(prices, plans, benchmark, through, total):
    """Historical sensitivity of fixed current weights. Cash earns zero in this scenario."""
    empty = {
        "samples": 0,
        "span": 0,
        "pairs": [],
        "beta": None,
        "worst": None,
        "vol": None,
        "maxPair": None,
    }
    index = prices.get(benchmark)
    if not plans or not total or index is None:
        return empty
    idx = index[index[:, 0] <= through][-LOOKBACK - 1 :]
    if len(idx) < 2:
        return empty
    path = np.full((len(idx), len(plans)), np.nan)
    for j, plan in enumerate(plans):
        bars = prices.get(plan["symbol"])
        if bars is None:
            continue
        subset = bars[np.isin(bars[:, 0], idx[:, 0])]
        path[np.searchsorted(idx[:, 0], subset[:, 0]), j] = subset[:, 6]
    weights = np.array([v["sizing"]["shares"] * v["levels"]["high"] / total for v in plans])
    changes = path[1:] / path[:-1] - 1
    market = idx[1:, 4] / idx[:-1, 4] - 1
    paired = np.isfinite(market) & np.isfinite(changes).all(axis=1)
    data = {**empty, "samples": int(paired.sum()), "span": len(market)}
    if paired.sum() < MIN_PAIRS:
        return data
    # Every stock and the index use exactly the same dates. Never bridge a suspended day.
    moves = changes[paired]
    returns = moves @ weights
    low = int(np.argmin(returns))
    base = market[paired]
    beta = None
    if base.std() > 1e-9:
        beta = rounded(np.mean((base - base.mean()) * (returns - returns.mean())) / np.var(base))
    pairs = []
    for i, a in enumerate(plans):
        for j in range(i):
            if min(moves[:, i].std(), moves[:, j].std()) > 1e-9:
                rho = float(np.corrcoef(moves[:, i], moves[:, j])[0, 1])
                pairs.append({"a": a["symbol"], "b": plans[j]["symbol"], "rho": rounded(rho, 4)})
    pairs.sort(key=lambda v: -v["rho"])
    return {
        **data,
        "beta": beta,
        "vol": rounded(returns.std(ddof=1) * math.sqrt(252)),
        "worst": rounded(returns[low]),
        "worstDay": iso(idx[1:, 0][paired][low]),
        "pairs": [p for p in pairs if p["rho"] >= HIGH_CORRELATION],
        "maxPair": pairs[0] if pairs else None,
    }


def overview(db, snapshot, allocation, prefs, *, inventory=None):
    """Risk illustration for a single opening. Saved observations are separate experiments."""
    m = snapshot["market"]
    all_items = [item for basket in allocation.values() for item in basket["items"]]
    plans = [v for v in all_items if v["sizing"]["shares"] > 0]
    new_count = len(plans)
    total = prefs["budget"][m]
    additions = sum(p["sizing"]["cost"] for p in plans)
    if inventory:
        for holding in inventory["items"]:
            if holding["price"] is not None:
                plans.append(
                    {
                        "symbol": holding["symbol"],
                        "sector": holding["sector"],
                        "levels": {"high": holding["price"]},
                        "sizing": {
                            "shares": holding["shares"],
                            "cost": holding["value"],
                            "loss": holding["risk"],
                        },
                    }
                )
    cost = additions + (inventory["value"] if inventory else 0.0)
    notional = sum(p["sizing"]["shares"] * p["levels"]["high"] for p in plans)
    invalid = sum(p["sizing"]["loss"] for p in plans)
    sectors = defaultdict(float)
    for item in plans:
        sectors[item["sector"]] += item["sizing"]["cost"]
    benchmark = MARKETS[m].benchmark
    prices = db.read_market(m, {p["symbol"] for p in plans} | {benchmark}) if plans else {}
    incomplete = bool(inventory and inventory["missing"])
    stats = _stats(
        prices,
        plans if not incomplete else [],
        benchmark,
        date_id(date.fromisoformat(snapshot["asOf"])),
        total,
    )
    return {
        "count": new_count,
        "watch": len(all_items) - new_count,
        "budget": total,
        "cost": round(cost, 2),
        "cash": None if incomplete else max(0.0, round(total - cost, 2)),
        "notional": round(notional, 2),
        "costReserve": max(0.0, round(cost - notional, 2)),
        "loss": round(invalid, 2),
        "cap": round(total * prefs["riskCapPct"] / 100, 2),
        "sectorCap": round(total * prefs["sectorPct"] / 100, 2),
        "sectors": [
            {"name": s, "cost": round(n, 2), "weight": rounded(n / total if total else 0)}
            for s, n in sorted(sectors.items(), key=lambda v: -v[1])
        ],
        "stats": stats,
    }
