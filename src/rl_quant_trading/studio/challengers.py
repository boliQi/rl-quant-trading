"""Pre-specified price-only ranking alternatives. See docs/studio_experiments.md."""

from __future__ import annotations

import numpy as np

from .factors import Factors, ranks

TITLES = {
    "equal": "四法等权",
    "defensive": "低波动",
    "pullback": "短期回落",
}


def challengers(f: Factors, rows, horizon: int, rule_rank, tree_rank, rolling_rank):
    """Each input uses just its signal date's eligible cross-section, scaled to [0, 100]."""

    def pct(key):
        return f.features[rows, :, f.names.index(key)]

    scores = {
        "equal": (rule_rank + f.momentum[rows] + tree_rank + rolling_rank) / 4,
        "defensive": (
            0.40 * rule_rank
            + 0.30 * (100 - pct("vol63"))
            + 0.15 * (100 - pct("downside"))
            + 0.15 * (100 - pct("jump"))
        ),
    }
    if horizon == 5:
        scores["pullback"] = (
            0.35 * (100 - pct("r5"))
            + 0.25 * (100 - pct("r1"))
            + 0.20 * pct("amount20")
            + 0.20 * (100 - pct("vol20"))
        )
    return scores


def latest_ranks(f, horizon, matrices, prediction):
    """Exact ordinal places in the signal's price universe, never votes or probabilities."""
    valid = f.valid[-1]
    eligible = np.flatnonzero(valid)
    if len(eligible) < 2 or prediction is None or "rolling" not in matrices:
        return None
    views = {key: scores[-1] for key, scores in matrices.items()}
    views["tree"] = prediction[-1]
    views.update(
        challengers(f, -1, horizon, ranks(views["rule"], valid), views["tree"], views["rolling"])
    )
    positions = {}
    for key, scores in views.items():
        if not np.isfinite(scores[valid]).all():
            return None
        order = eligible[np.argsort(-scores[eligible], kind="stable")]
        places = np.zeros(len(valid), np.int32)
        places[order] = np.arange(1, len(order) + 1)
        positions[key] = places.tolist()
    return {"total": len(eligible), "places": positions}


def comparison(current, index, method):
    """Only expose ranks for securities present in the original price universe."""
    if not current or not current["places"]["rule"][index]:
        return None
    return {
        "total": current["total"],
        "method": method,
        "places": {key: places[index] for key, places in current["places"].items()},
    }
