"""Rolling, matured-label cross-sectional ridge regression for ordinal targets."""

from __future__ import annotations

import numpy as np

from .factors import Factors, Panel, ranks, training_dates
from .markets import iso

HALF_LIFE = {5: 126, 63: 252}
RIDGE = 1.0
LOOKBACK = 756


def rolling_scores(
    p: Panel,
    f: Factors,
    target,
    end,
    horizon,
    evaluation,
    *,
    since=20210101,
    anchor=None,
    trained=None,
):
    """Predict daily from weighted second moments of past cross-sections.

    A training sample must have exited before the signal close. Sufficient statistics
    are cached per date, not per security. A large market never dominates by size.
    """
    half = HALF_LIFE[horizon]
    frame = f.days[evaluation]
    dims = len(f.names)
    eligible = training_dates(p, f.days, anchor=anchor)
    in_sample = (end < len(p.dates)) & eligible & (p.dates[f.days] >= since)
    valid_dates = np.flatnonzero(in_sample)
    fallback = ranks(f.rule[horizon][evaluation], f.valid[evaluation])
    if not len(valid_dates) or not len(evaluation):
        return fallback, {"matured": 0, "trainedDays": 0, "ready": False}
    xs, ys, finished = [], [], []
    for i in valid_dates:
        mask = np.isfinite(target[i]) & f.valid[i]
        size = int(mask.sum())
        if size < 12:
            continue
        # Cross-sectional rank standardization keeps a fixed penalty scale.
        features = (f.features[i, mask].astype(np.float64) - 50) / 28.867513
        features -= features.mean(axis=0)
        y = (ranks(target[i, mask]) - 50) / 28.867513
        xs.append((features.T @ features) / size)
        ys.append((features.T @ y) / size)
        finished.append(end[i])
    if len(xs) < 20:
        return fallback, {"matured": len(xs), "trainedDays": 0, "ready": False}
    ticks = np.array(finished)
    xx, xy = np.stack(xs), np.stack(ys)
    ident = np.eye(dims) * RIDGE
    train_count = 0
    last_beta = np.zeros(dims)
    dates_used = 0
    latest = None
    first_signal = None
    last_signal = None
    # Between training updates the weights are proportional, so the solution is identical.
    coefficients = {}
    prediction = np.full(fallback.shape, np.nan, np.float32)
    assigned = []
    for pos, t in enumerate(frame):
        left, right = np.searchsorted(ticks, [t - LOOKBACK, t])
        if right - left < 20:
            continue
        k = (int(left), int(right))
        if k not in coefficients:
            w = np.exp2((ticks[left:right] - int(t)) / half)
            w /= w.sum()
            cov = np.einsum("i,ijk->jk", w, xx[left:right])
            mean = np.einsum("i,ij->j", w, xy[left:right])
            coefficients[k] = np.linalg.solve(cov + ident, mean)
        beta = coefficients[k]
        prediction[pos] = np.einsum("ij,j->i", f.features[evaluation[pos]], beta)
        assigned.append(pos)
        train_count += 1
        dates_used = int(right - left)
        latest = iso(p.dates[ticks[right - 1]])
        last_signal = iso(p.dates[t])
        first_signal = first_signal or last_signal
        last_beta = beta
    if assigned:
        fallback[assigned] = ranks(prediction[assigned], f.valid[evaluation[assigned]])
        if trained is not None:
            trained[assigned] = True
    return fallback, {
        "ready": bool(assigned and assigned[-1] == len(frame) - 1),
        "matured": dates_used,
        "firstSignal": first_signal,
        "lastSignal": last_signal,
        "lastLabel": latest,
        "trainedDays": train_count,
        "halfLife": half,
        "lookback": LOOKBACK,
        "ridge": RIDGE,
        "terms": {name: round(float(v), 6) for name, v in zip(f.names, last_beta)},
    }
