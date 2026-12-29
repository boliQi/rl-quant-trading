"""Extend a same-source series with verified extra trade dates at the recent boundary."""

from __future__ import annotations

from datetime import date

import numpy as np

from .markets import iso
from .prices import _agrees


def extend(prior, origin, current, source, quote, through):
    """An append-only fallback when a recent source has extra trading dates.

    At least twenty old observations have to be confirmed, including
    the last one. Earlier dates, adjustments and recorded trades do not move.
    """
    if (
        prior is None
        or current is None
        or min(len(prior), len(current)) < 20
        or not origin
        or not source
        or origin.split("+")[0] != source.split("+")[0]
        or prior[-1, 0] >= through
        or current[-1, 0] != through
        or not _agrees(current[-1, 4], quote.get("price"))
    ):
        return None
    old = prior[-20:]
    recent = current[current[:, 0] >= old[0, 0]]
    if (
        len(recent) <= 20
        or len(recent) > 40
        or not np.isfinite(recent).all()
        or not (recent[:, 1:] > 0).all()
        or np.any(np.diff(recent[:, 0]) <= 0)
        or np.any(np.diff(old[:, 0]) <= 0)
        or not np.isfinite(old).all()
        or not (old[:, 1:] > 0).all()
    ):
        return None
    try:
        dates = [date.fromisoformat(iso(t)) for t in recent[:, 0]]
        gap = (dates[-1] - date.fromisoformat(iso(old[-1, 0]))).days
    except (TypeError, ValueError, OverflowError):
        return None
    if gap > 16:
        return None
    where = np.searchsorted(recent[:, 0], old[:, 0])
    if not np.array_equal(recent[where, 0], old[:, 0]) or np.any(np.diff(where) > 4):
        return None
    anchors = recent[where]
    ratio = old[:, 6] / anchors[:, 6]
    if not (
        np.allclose(old[:, 1:5], anchors[:, 1:5], rtol=0.00025, atol=0.00005)
        and np.allclose(old[:, 5], anchors[:, 5], rtol=0.001, atol=2)
        and np.allclose(ratio, ratio[-1], rtol=0.00008, atol=1e-9)
    ):
        return None
    tail = recent.copy()
    tail[:, 6] *= ratio[-1]
    tail[where] = old
    if (
        np.any(tail[:, 2] < np.maximum(tail[:, 1], tail[:, 4]) * 0.9999)
        or np.any(tail[:, 3] > np.minimum(tail[:, 1], tail[:, 4]) * 1.0001)
        or not np.isfinite(tail).all()
        or np.any(np.abs(tail[1:, 6] / tail[:-1, 6] - 1) > 0.5)
    ):
        return None
    return np.vstack((prior[:-20], tail))
