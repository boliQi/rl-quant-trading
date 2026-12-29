"""Sensitivity to offset, entry band and round-trip costs. Offsets are not independent trials."""

from __future__ import annotations

from typing import TYPE_CHECKING

import numpy as np

from .reliability import paired

if TYPE_CHECKING:
    from .factors import Factors, Panel

STRESS = 0.002
OPEN_WINDOWS = {5: (-0.65, 0.25), 63: (-1.35, 0.35)}
INVALID_DISTANCE = {5: 1.25, 63: 2.0}


def in_opening_window(relative, atr, horizon):
    """Unrounded, split-adjusted research approximation to the plan watch range."""
    low, high = OPEN_WINDOWS[horizon]
    spread = np.maximum(atr, 0.003)
    return (relative >= spread * low) & (relative <= spread * high)


def sample_rows(p, f, horizon, start, stop):
    signals = f.days
    return np.flatnonzero(
        (p.dates[signals] >= start) & (signals + horizon < np.searchsorted(p.dates, stop))
    )


def _compress(values, reference, stressed, filled, offsets, horizon):
    by_phase = []
    for i in range(horizon):
        window = offsets == i
        if not window.any():
            continue
        gross = np.prod(1 + values[window]) - 1
        base = np.prod(1 + reference[window]) - 1
        net = np.prod(1 + stressed[window]) - 1
        by_phase.append(
            [gross, base, net, np.mean(stressed[window] - reference[window]), int(window.sum())]
        )
    if not by_phase:
        return {"count": 0}
    results = np.asarray(by_phase)
    raw, ref, extra, increment, length = results.T

    def r(value):
        return round(float(value), 6)

    return {
        "count": len(by_phase),
        "minPeriods": int(length.min()),
        "maxPeriods": int(length.max()),
        "median": r(np.median(raw)),
        "lo": r(np.quantile(raw, 0.10)),
        "hi": r(np.quantile(raw, 0.90)),
        "medianIndex": r(np.median(ref)),
        "medianStressed": r(np.median(extra)),
        "positive": r(np.mean(raw > 0)),
        "positiveStressed": r(np.mean(extra > 0)),
        "fractionBeating": r(np.mean(raw > ref)),
        "stressedBeating": r(np.mean(extra > ref)),
        "lowerQuartile": r(np.quantile(increment, 0.25)),
        "medianExcess": r(np.median(increment)),
        "fill": r(np.mean(filled)),
        "cash": r(1 - np.mean(filled)),
    }


def sensitivity(p: Panel, f: Factors, rows, horizon, scores, limit, k=10, *, audit=None):
    """Compute all phase-shifted block outcomes with one stable top-k selection per day.

    Also measure an idealized opening-range scenario. Position slots rejected by the band
    remain in cash. The second reference is scaled to the actual fraction of filled slots.
    """
    if not len(rows):
        return {}
    start = f.days[rows[0]]
    eligible = f.valid[rows]
    use = eligible.sum(axis=1) >= max(10, k)
    if not use.any():
        return {}
    rows = rows[use]
    signal = f.days[rows]
    eligible = eligible[use]
    entry = signal + 1
    exit_day = signal + horizon
    market_ret = p.index[exit_day, 4] / p.index[entry, 1] - 1
    cost = p.market.cost_bps / 10000
    phases = (signal - start) % horizon
    result = {}
    for name, ranking in scores.items():
        valid = np.where(eligible, ranking[use], -np.inf)
        picked = np.argsort(-valid, axis=1, kind="stable")[:, :k]

        def at(x, t):
            return x[t[:, None], picked].astype(np.float64)

        prior = at(p.closes, signal)
        price = at(p.opens, entry)
        marks = at(p.closes, exit_day)
        if name == audit:
            prior_exit = at(p.closes, exit_day - 1)
            unresolved = ~(np.isfinite(marks) & (marks / prior_exit - 1 > -limit[picked]))
        # Carry a prior mark, without implying a sale at a stale quote.
        for i, j in zip(*np.nonzero(~np.isfinite(marks))):
            path = p.closes[entry[i] : exit_day[i] + 1, picked[i, j]]
            last = path[np.isfinite(path)]
            if len(last):
                marks[i, j] = last[-1]
        relative = price / prior - 1
        can_enter = np.isfinite(price) & np.isfinite(marks) & (relative < limit[picked])
        multiple = marks / price

        def basket(mask, matched):
            slots = mask.mean(axis=1)
            outcomes = np.where(mask, multiple * (1 - cost) - 1, 0).mean(axis=1)
            stress = np.where(mask, multiple * (1 - cost - STRESS) - 1, 0).mean(axis=1)
            index = market_ret * slots if matched else market_ret
            return _compress(outcomes, index, stress, slots, phases, horizon)

        band = can_enter & in_opening_window(relative, at(f.raw["atr"], rows), horizon)
        result[name] = {"open": basket(can_enter, False), "range": basket(band, True)}
        if name == audit:
            first = phases == 0
            result[name]["paired"] = paired(
                p.dates[signal[first]],
                market_ret[first],
                multiple[first],
                band[first],
                unresolved[first],
                cost,
            )
    return result


def sufficient(record, horizon):
    return record.get("count", 0) == horizon and record.get("minPeriods", 0) >= (
        25 if horizon == 5 else 2
    )


def select(valid, *, horizon):
    """Only the validation period chooses a family. Test returns are excluded."""
    usable = {name: v["open"] for name, v in valid.items() if sufficient(v["open"], horizon)}
    if not usable:
        return "rule"
    return max(usable, key=lambda key: (usable[key]["lowerQuartile"], usable[key]["medianExcess"]))
