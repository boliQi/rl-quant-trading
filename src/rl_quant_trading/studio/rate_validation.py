"""Paired, annual walk-forward checks for the incremental information in one macro series.

No live inference. All models use the same historical rows, labels, price features and
calendar. Lags are sensitivity assumptions, not reconstruction of real-time vintages.
"""

from __future__ import annotations

import numpy as np

from .markets import iso

STRICT_LAG = 30
PRICE_HISTORY = 63
TRAIN_YEARS = 10
MIN_YEARS = 5
MIN_TRAIN = 1000
PENALTY = 0.1
NAMES = ("prior", "price", "plus", "delayed")


def _price_features(close, pos):
    """For each T expose only the 64 closes ending at T, without a future fill."""
    logs = np.log(close)
    panel = np.lib.stride_tricks.sliding_window_view(logs, PRICE_HISTORY + 1)[pos - PRICE_HISTORY]
    latest = panel[:, -1]
    return np.column_stack(
        [
            *(latest - panel[:, -h - 1] for h in (5, 20, 63)),
            np.std(np.diff(panel[:, -21:], axis=1), axis=1, ddof=1),
            latest - np.max(panel, axis=1),
        ]
    )


def _estimate(features, y, train, test):
    """Ridge linear probability estimates with an unpenalized intercept. Fit scales on train."""
    x = features[train]
    scale = x.std(axis=0)
    columns = scale > 1e-8
    target = y[train]
    if not columns.any():
        return np.full(len(test), target.mean())
    location = x.mean(axis=0)[columns]

    def z(a):
        return np.clip((a[:, columns] - location) / scale[columns], -5, 5)

    history = z(x)
    center = history.mean(axis=0)
    history -= center
    penalty = np.eye(history.shape[1]) * PENALTY * len(train)
    weights = np.linalg.solve(history.T @ history + penalty, history.T @ (target - target.mean()))
    return np.clip(target.mean() + (z(features[test]) - center) @ weights, 0.0, 1.0)


def _round(x):
    return round(float(x), 10)


def _loss(y, estimates):
    return np.square(estimates - y[:, None])


def _phase_effect(loss, phase, h, minimum):
    """Aggregate on the original trading-day grid. Keep holes in that grid."""
    data = []
    for offset in range(h):
        keep = phase == offset
        count = int(keep.sum())
        if count < minimum:
            continue
        scores = loss[keep].mean(axis=0)
        data.append(
            {
                "offset": offset,
                "count": count,
                "plus": _round(scores[1] - scores[2]),
                "delayed": _round(scores[1] - scores[3]),
            }
        )
    return data


def compare(d, close, breaks, fixes, primary, delayed, h, start, minimum, *, detail=False):
    """Test pre-specified signals at equal admission dates. A full test year is held out.

    A year's training outcomes must have *finished* before that calendar year.
    The selected lower bound limits displayed evaluations only, never estimator fitting.
    """
    ok, cur, _, _, group = primary
    older_ok, older, _, _, older_group = delayed
    eligible = np.arange(max(0, len(d) - h - 1))
    keep = eligible[ok[eligible] & (breaks[eligible] == breaks[eligible + h + 1])]
    ready = keep[(keep >= PRICE_HISTORY) & older_ok[keep]]
    pos = ready[breaks[ready] == breaks[ready - PRICE_HISTORY]]
    out = {
        "delay": STRICT_LAG,
        "history": PRICE_HISTORY,
        "minYears": MIN_YEARS,
        "yearsBack": TRAIN_YEARS,
        "minTrain": MIN_TRAIN,
        "penalty": PENALTY,
        "minPhase": minimum,
        "original": int(np.count_nonzero(d[keep] >= start)),
        "common": int(np.count_nonzero(d[pos] >= start)),
        "tested": 0,
        "years": [],
        "phases": [],
        "scores": [],
        "first": None,
        "end": None,
    }
    if not out["common"]:
        return out
    years = d[pos] // 10000
    end = d[pos + h + 1]
    y = (close[pos + h + 1] > close[pos + 1]).astype(float)
    price = _price_features(close, pos)
    features = [
        price,
        *(np.column_stack([price, np.eye(3)[labels[pos]]]) for labels in (group, older_group)),
    ]
    predictions = np.full((len(pos), len(NAMES)), np.nan)
    for year in np.unique(years[d[pos] >= start]):
        train = np.flatnonzero((years >= year - TRAIN_YEARS) & (end < year * 10000 + 101))
        if len(train) < MIN_TRAIN or len(np.unique(years[train])) < MIN_YEARS:
            continue
        test = np.flatnonzero((years == year) & (d[pos] >= start))
        predictions[test, 0] = y[train].mean()
        for j, x in enumerate(features, 1):
            predictions[test, j] = _estimate(x, y, train, test)
        scores = _loss(y[test], predictions[test]).mean(axis=0)
        out["years"].append(
            {
                "year": int(year),
                "count": len(test),
                "train": len(train),
                "from": iso(d[pos[train[0]]]),
                "through": iso(end[train[-1]]),
                "first": iso(d[pos[test[0]]]),
                "last": iso(d[pos[test[-1]]]),
                "end": iso(end[test[-1]]),
                "loss": [_round(v) for v in scores],
                "plus": _round(scores[1] - scores[2]),
                "delayed": _round(scores[1] - scores[3]),
            }
        )
    tested = np.flatnonzero(np.isfinite(predictions[:, 0]))
    if not len(tested):
        return out
    days = pos[tested]
    phase = (days - days[0]) % h
    estimate = predictions[tested]
    truth = y[tested]
    loss = _loss(truth, estimate)
    out.update(
        {
            "tested": len(tested),
            "first": iso(d[days[0]]),
            "end": iso(end[tested[-1]]),
            "positive": _round(truth.mean()),
            "phases": _phase_effect(loss, phase, h, minimum),
        }
    )
    scores = loss.mean(axis=0)
    for j, method in enumerate(NAMES):
        out["scores"].append(
            {
                "name": method,
                "brier": _round(scores[j]),
                "accuracy": _round(np.mean((estimate[:, j] > 0.5) == truth)),
                "change": _round(scores[1] - scores[j]),
            }
        )
    if detail:
        out["details"] = [
            [
                int(d[i]),
                int(phase[row]),
                int(fixes[cur[i]]),
                int(group[i]),
                int(fixes[older[i]]),
                int(older_group[i]),
                int(d[i + 1]),
                float(close[i + 1]),
                int(d[i + h + 1]),
                float(close[i + h + 1]),
                int(truth[row]),
                *[_round(v) for v in estimate[row]],
            ]
            for row, i in enumerate(days)
        ]
    return out
