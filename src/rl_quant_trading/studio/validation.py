"""Walk-forward evaluation for a price-only ranking. No present-day reports in historical scores."""

from __future__ import annotations

from dataclasses import dataclass
import math

import numpy as np
import pandas as pd

from .challengers import latest_ranks
from .factors import Factors, Panel, ranks, training_dates
from .learning import rolling_scores
from .timing import sample_rows, select, sensitivity, STRESS, sufficient
from .markets import cn_limit, iso

VALID_START = 20240101
TEST_START = 20250101
PICKS = 10


@dataclass
class Study:
    summary: dict
    score: np.ndarray
    ml: np.ndarray | None
    current: dict | None = None


def limits(p):
    if p.market.code != "cn":
        return np.full(len(p.symbols), np.inf)
    return np.array([cn_limit(s) for s in p.symbols])


def labels(p: Panel, f: Factors, horizon: int):
    """Open t+1 to close t+h, with both ends observable and no cross-boundary imputation."""
    start = f.days + 1
    end = f.days + horizon
    out = np.full(f.valid.shape, np.nan, dtype="float32")
    ready = end < len(p.dates)
    entry = p.opens[start[ready]]
    prior = p.closes[start[ready] - 1]
    exit_price = p.closes[end[ready]]
    ret = exit_price / entry - 1
    good = (
        f.valid[ready]
        & np.isfinite(ret)
        & (entry / prior - 1 < limits(p))
        & (exit_price / p.closes[end[ready] - 1] - 1 > -limits(p))
    )
    out[ready] = np.where(good, ret, np.nan)
    return out, end


def _training_window(p, f, target, end, split: int, horizon: int, *, since=20220101, anchor=None):
    """Fit only on labels that have matured before the split (including the exit)."""
    report = {"backend": "rule", "rows": 0, "lastLabel": None, "split": iso(split)}
    ready = (end < len(p.dates)) & (p.dates[np.minimum(end, len(p.dates) - 1)] < split)
    ready &= p.dates[f.days] >= since
    # Training dates are fixed by the calendar, independent of any out-of-sample prices.
    samples = np.flatnonzero(
        ready & training_dates(p, f.days, 5 if horizon == 5 else 10, anchor=anchor)
    )
    if len(samples) < 12:
        return None, report
    y = target[samples]
    usable = np.isfinite(y)
    if usable.sum() < 700 or np.count_nonzero(usable.sum(axis=1) >= 12) < 10:
        return None, report
    try:
        from lightgbm import LGBMRegressor
    except ImportError:
        return None, report
    row, col = np.nonzero(usable)
    data = f.features[samples[row], col]
    # A target relative to the cross-section downweights extreme individual returns.
    target_rank = ranks(y, usable)[usable]
    weights = np.broadcast_to(1 / np.maximum(1, usable.sum(axis=1))[:, None], y.shape)[usable]
    weights *= len(weights) / weights.sum()

    def fit(offset=0):
        model = LGBMRegressor(
            n_estimators=70,
            learning_rate=0.04,
            num_leaves=12,
            min_child_samples=80,
            reg_lambda=3.0,
            feature_fraction=0.85,
            random_state=104 + horizon + offset,
            n_jobs=4,
            verbosity=-1,
            deterministic=True,
            force_col_wise=True,
        )
        model.fit(data, target_rank, sample_weight=weights)
        return model

    report.update(
        backend="lightgbm",
        rows=len(target_rank),
        sessions=len(samples),
        lastLabel=iso(p.dates[end[samples].max()]),
    )
    return fit, report


def _train(p, f, target, end, split: int, horizon: int, *, since=20220101, anchor=None):
    fit, report = _training_window(p, f, target, end, split, horizon, since=since, anchor=anchor)
    return (fit() if fit is not None else None), report


def _predict(model, f, rows):
    if model is None:
        return None
    # An ineligible security never participates in a rank. Only gather usable
    # date/symbol pairs, in bounded batches so a wide universe fits on a PC.
    valid = f.valid[rows]
    scores = np.full(valid.shape, np.nan)
    chunk_size = max(1, 131072 // max(1, valid.shape[1]))
    for start in range(0, len(rows), chunk_size):
        local, col = np.nonzero(valid[start : start + chunk_size])
        if not len(local):
            continue
        pos = local + start
        data = f.features[rows[pos], col]
        scores[pos, col] = model.booster_.predict(data, num_threads=4)
    return ranks(scores, valid)


def _raw_correlation(s, y, valid):
    use = valid & np.isfinite(y)
    if use.sum() < 10:
        return None
    a, b = ranks(s[use]), ranks(y[use])
    if a.std() < 1e-5 or b.std() < 1e-5:
        return None
    return float(np.corrcoef(a, b)[0, 1])


def _metrics(curve, series):
    path = np.r_[1.0, curve]
    dd = path / np.maximum.accumulate(path) - 1
    returns = np.asarray(series)
    return {
        "return": round(float(path[-1] - 1), 6),
        "drawdown": round(float(dd.min()), 6),
        "mean": round(float(returns.mean()), 6),
        "win": round(float(np.mean(returns > 0)), 4),
        "worst": round(float(returns.min()), 6),
        "best": round(float(returns.max()), 6),
    }


def _window(p, f, horizon, begin, until):
    i = max(126, int(np.searchsorted(p.dates, begin)))
    end = np.searchsorted(p.dates, until)
    days = np.arange(i, end - horizon, horizon)
    positions = np.searchsorted(f.days, days)
    if not np.array_equal(f.days[positions], days):
        raise ValueError("Missing evaluation signal date")
    return positions


def simulate(p: Panel, f: Factors, rows, target, horizon, scores, *, k=PICKS):
    """Disjoint holding windows. A blocked purchase remains in cash without reselection.

    Equal notional slots, proportional costs and fractional shares. The simulation
    measures ranking quality. Missing marks and blocked exits are explicitly counted.
    """
    costs = p.market.cost_bps / 10_000
    limit = limits(p)
    strategies = {
        name: {
            "segments": [],
            "blocks": [],
            "ic": [],
            "missedEntries": 0,
            "unresolvedExits": 0,
            "stalePositionDays": 0,
            "positions": 0,
            "stressed": 1.0,
        }
        for name in scores
    }
    benchmarks, peers, days = [], [], []
    tests = []
    for j, row in enumerate(rows):
        t = int(f.days[row])
        valid = f.valid[row]
        if valid.sum() < max(10, k):
            continue
        stop = t + horizon
        if stop >= len(p.dates):
            raise ValueError("Evaluation spills beyond available bars")
        entry = p.opens[t + 1]
        can_buy = np.isfinite(entry) & (entry / p.closes[t] - 1 < limit)
        end = p.closes[stop]
        can_sell = np.isfinite(end) & (end / p.closes[stop - 1] - 1 > -limit)
        benchmark = p.index[t + 1 : stop + 1, 4] / p.index[t + 1, 1]
        benchmarks.append(benchmark)
        days.extend(p.dates[t + 1 : stop + 1])
        tests.append(
            {
                "signal": iso(p.dates[t]),
                "entry": iso(p.dates[t + 1]),
                "exit": iso(p.dates[stop]),
                "count": int(valid.sum()),
                "index": round(float(benchmark[-1] - 1), 6),
            }
        )
        y = target[row]
        # Missing marks keep the last quoted value for the equal-weight reference too.
        price = p.closes[t + 1 : stop + 1]
        if np.isnan(price).any():
            price = pd.DataFrame(price).ffill().to_numpy()
        paths = price / entry
        liquid = valid & can_buy
        peer = 1 + (np.nansum(paths[-1, liquid] * (1 - costs) - 1) / valid.sum())
        peers.append(float(peer))
        for name, ranking in scores.items():
            s = ranking[j]
            picked = np.argsort(-np.where(valid, s, -np.inf), kind="stable")[:k]
            held = picked[can_buy[picked]]
            info = strategies[name]
            info["positions"] += len(held)
            info["missedEntries"] += k - len(held)
            info["unresolvedExits"] += int((~can_sell[held]).sum())
            info["stalePositionDays"] += int(np.isnan(p.closes[t + 1 : stop + 1, held]).sum())
            held_path = paths[:, held].astype("float64")
            # Full round-trip per cycle. No ability to trade on a carried price is assumed.
            marks = 1 + (held_path * (1 - 0.5 * costs) - 1).sum(axis=1) / k
            marks[-1] = 1 + (held_path[-1] * (1 - costs) - 1).sum() / k
            stressed = 1 + (held_path[-1] * (1 - costs - STRESS) - 1).sum() / k
            if not np.isfinite(marks).all():
                raise ValueError("Invalid mark in holdout")
            info["segments"].append(marks)
            info["blocks"].append(float(marks[-1] - 1))
            info["stressed"] *= float(stressed)
            value = _raw_correlation(s, y, valid)
            if value is not None:
                info["ic"].append(value)
            tests[-1][name] = round(float(marks[-1] - 1), 6)
    if not tests:
        return {"periods": 0}

    def combine(segments):
        a = np.array(segments)
        return (a * np.r_[1.0, np.cumprod(a[:-1, -1])][:, None]).ravel()

    idx_path = combine(benchmarks)
    idx_stat = _metrics(idx_path, [s[-1] - 1 for s in benchmarks])
    report = {
        "periods": len(tests),
        "start": tests[0]["signal"],
        "end": tests[-1]["exit"],
        "index": idx_stat,
        "equalUniverse": round(float(math.prod(peers) - 1), 6),
        "cycles": tests,
        "curve": [],
        "metrics": {},
    }
    series = {"index": idx_path}
    for name, info in strategies.items():
        path = combine(info.pop("segments"))
        series[name] = path
        blocks = info.pop("blocks")
        ic = info.pop("ic")
        report["metrics"][name] = {
            **_metrics(path, blocks),
            **info,
            "stressed": round(info["stressed"] - 1, 6),
            "beat": round(
                float(np.mean(np.array(blocks) > np.array([v[-1] for v in benchmarks]) - 1)), 4
            ),
            "ic": round(float(np.mean(ic)), 5) if ic else None,
        }
    report["curve"].append({"day": tests[0]["signal"], **{name: 0 for name in series}})
    for i, day in enumerate(days):
        report["curve"].append(
            {
                "day": iso(day),
                **{name: round(float(line[i] - 1), 6) for name, line in series.items()},
            }
        )
    return report


def study(p: Panel, f: Factors, horizon: int) -> Study:
    if horizon not in (5, 63):
        raise ValueError("Unsupported horizon")
    target, end = labels(p, f, horizon)
    valid = sample_rows(p, f, horizon, VALID_START, TEST_START)
    test = sample_rows(p, f, horizon, TEST_START, 99991231)
    all_rows = np.r_[valid, test, len(f.days) - 1]
    rolling, rolling_meta = rolling_scores(p, f, target, end, horizon, all_rows)
    rule = f.rule[horizon]

    def scored(rows, rolling_start, model):
        scores = {"rule": rule[rows], "momentum": f.momentum[rows]}
        if not len(rows):
            return scores, None
        first = rolling_meta.get("firstSignal")
        if first and first <= iso(p.dates[f.days[rows[0]]]):
            scores["rolling"] = rolling[rolling_start : rolling_start + len(rows)]
        pred = _predict(model, f, rows)
        if pred is not None:
            scores["blend"] = 0.65 * ranks(rule[rows], f.valid[rows]) + 0.35 * pred
        return scores, pred

    def evaluate(rows, scores, begin, until):
        # Phase zero forms the chart. Offsets deliberately overlap and remain separate.
        signals = _window(p, f, horizon, begin, until)
        pos = np.searchsorted(rows, signals)
        return simulate(p, f, signals, target, horizon, {k: v[pos] for k, v in scores.items()})

    first, train_meta = _train(p, f, target, end, VALID_START, horizon)
    valid_scores, _ = scored(valid, 0, first)
    validation = evaluate(valid, valid_scores, VALID_START, TEST_START)
    valid_timing = sensitivity(p, f, valid, horizon, valid_scores, limits(p), PICKS)
    selected = select(valid_timing, horizon=horizon)
    supported = sufficient(valid_timing.get(selected, {}).get("open", {}), horizon)
    del valid_scores, first

    second, test_meta = _train(p, f, target, end, TEST_START, horizon)
    matrices, pred = scored(np.r_[test, len(f.days) - 1], len(valid), second)
    if selected not in matrices:
        selected, supported = "rule", False
    ranked = {key: v[:-1] for key, v in matrices.items()}
    holdout = evaluate(test, ranked, TEST_START, 99991231)
    timing = sensitivity(p, f, test, horizon, ranked, limits(p), PICKS, audit=selected)
    score = ranks(rule[-1], f.valid[-1]) if selected == "rule" else matrices[selected][-1]
    summary = {
        "horizon": horizon,
        "selected": selected,
        "costBps": p.market.cost_bps,
        "picks": PICKS,
        "validFit": train_meta,
        "testFit": test_meta,
        "validation": {k: v for k, v in validation.items() if k not in ("cycles", "curve")},
        "validationTiming": valid_timing,
        "timing": timing,
        "rollingFit": rolling_meta,
        "validationSupported": supported,
        "stressBps": int(STRESS * 10000),
        "test": holdout,
        "universe": len(p.symbols),
        "selection": "current_liquid_universe",
        "features": len(f.names),
        "benchmark": p.market.index_name,
        "conditional": timing.get(selected, {}).pop("paired", None),
    }
    return Study(
        summary,
        score.copy(),
        pred[-1].copy() if pred is not None else None,
        latest_ranks(f, horizon, matrices, pred) if rolling_meta.get("ready") else None,
    )
