"""Measure market and stock movement separately on the same full set of dates."""

from __future__ import annotations

import numpy as np
from . import (
    activity_trial as activity,
    rank_trial_cli,
    session_trial as trial,
    market_component as signal,
)
from .markets import HORIZONS
from .external_trial import _identity


METHODS = ("blend", "rolling", *signal.BLENDS)
COMPARISONS = ("blend", "movement", "scaled", "residual")


def histories(p, h, reference, wide, *, check=None):
    """Build daily top tens and diagnostics. Price availability only affects observation."""
    if type(h) is not int or h not in HORIZONS:
        raise ValueError("持有期无效")
    start = min(trial.rt.cuts(wide).values())
    common = reference["blend"]
    scores = np.full((len(p.dates), len(METHODS), 4), np.nan)
    extra = np.full((len(p.dates), 8), np.nan)
    counts = np.zeros((len(p.dates), 2), np.int32)
    idx = np.full(len(p.symbols), -1, np.int32)
    baskets = {k: {} for k in METHODS}
    if not common or common.keys() != reference["rolling"].keys():
        raise ValueError("量价与滚动对照的日期不一致")
    for j, t in enumerate(sorted(common)):
        if (
            isinstance(t, bool)
            or not isinstance(t, (int, np.integer))
            or t < 0
            or t + h >= len(p.dates)
        ):
            raise ValueError("无效信号日或尚未到期")
        if p.dates[t] < start:
            continue
        if check and j % 100 == 0:
            check()
        ref = np.asarray(common[t])
        rank = [ref, np.asarray(reference["rolling"][t])]
        for board in rank:
            if (
                board.ndim != 1
                or board.dtype.kind not in "iu"
                or not board.size
                or np.any(board >= len(p.symbols))
                or np.any(board < 0)
            ):
                raise ValueError("当前证券列越界")
        points = signal.changes(p, t, ref, h)
        revised, observed, enabled = signal.arrange(ref, points)
        rank.extend(revised[key] for key in signal.BLENDS)
        changes = trial.decompose(p, h, t, ref)[3]
        counts[t] = (len(ref), np.isfinite(changes).sum())
        extra[t, 0:2] = (observed, enabled)
        if enabled:
            for i in range(len(signal.BASE)):
                extra[t, 2 + i] = activity._factor_ic(points[:, i], changes)
            extra[t, 6:] = np.nanmedian(points[:, 4:6], axis=0)
        idx[ref] = np.arange(len(ref))
        for i, (name, board) in enumerate(zip(METHODS, rank, strict=True)):
            ordered = idx[board]
            if not np.array_equal(np.sort(ordered), np.arange(len(ref))) or not np.array_equal(
                ref[ordered], board
            ):
                raise ValueError("候选不一致")
            *_, ic, spread = trial.rt.measure(ordered, changes[ordered])
            scores[t, i] = (ic, spread, np.sum(ordered[:5] < 5), np.sum(ordered[:10] < 10))
            baskets[name][t] = board[:10].copy()
    return baskets, scores, extra, counts


def section(h, values, extra, counts, first):
    end = np.flatnonzero(counts[:, 0])[-1] + 1
    use = slice(first, end)
    n = counts[use]
    eligible = n[:, 0] > 0
    stat = values[use]
    detail = extra[use]
    enabled = detail[:, 1] == 1
    out = dict(
        sessions=int(eligible.sum()),
        eligible=int(n[:, 0].sum()),
        seen=int(n[:, 1].sum()),
        methods={},
        observed=int(detail[eligible, 0].sum()),
        enabled=int(enabled.sum()),
        indicators={},
        sensitivity=float(detail[enabled, 6].mean()) if enabled.any() else None,
        stockVol=float(detail[enabled, 7].mean()) if enabled.any() else None,
    )
    for j, rule in enumerate(signal.BASE):
        out["indicators"][rule] = trial.summary(detail[:, j + 2], h)
    for j, key in enumerate(METHODS):
        row = stat[:, j]
        obj = out["methods"][key] = dict(
            ic=trial.summary(row[:, 0], h),
            spread=trial.summary(row[:, 1], h),
            overlap=row[eligible, 2:4].mean(axis=0).tolist(),
        )
        if key != "blend":
            obj["vsBlend"] = trial.summary(row[:, 0] - stat[:, 0, 0], h)
        if key == "neutral":
            for other in COMPARISONS[1:]:
                obj["vs" + other.capitalize()] = trial.summary(
                    row[:, 0] - stat[:, METHODS.index(other), 0], h
                )
    return out


def run(p, ranks, wide, *, funds=None, receipts=None, step=None, observe=None, check=None):
    return rank_trial_cli.replay(
        p,
        ranks,
        wide,
        histories=histories,
        section=section,
        configuration={
            "window": signal.WINDOW,
            "minimum": signal.MINIMUM,
            "bands": {str(k): list(v) for k, v in signal.BANDS.items()},
            "weight": 1 / signal.WEIGHT_DENOMINATOR,
            "methods": list(METHODS),
        },
        funds=funds,
        receipts=receipts,
        step=step,
        observe=observe,
        check=check,
    )


def evaluate(p, member, *, funds=None, receipts=None, progress=None, check=None):
    """All simulation outputs are local. Production scores are untouched."""

    def step(h, key, offset):
        if progress and not offset:
            progress(f"{h} 日 · {key or '逐日核对'}")

    ranks = trial.collect(p, member, price_only=True, progress=progress, check=check)
    result = run(p, ranks, member is None, funds=funds, receipts=receipts, step=step, check=check)
    result.update(panel=_identity(p, member), schema=1)
    return result


def main(argv=None):
    rank_trial_cli.run(argv, "核对剔除大盘与波动调整的效果，不改变评分", evaluate)


if __name__ == "__main__":
    main()
