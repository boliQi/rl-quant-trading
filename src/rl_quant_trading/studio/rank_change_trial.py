"""Compare changes in historical price-only ranks on identical securities.

Research only. All rearrangements depend on the two ranks, never future quotes.
"""

from __future__ import annotations
import numpy as np
from . import activity_trial as activity, rank_trial_cli, session_trial as trial
from .external_trial import _identity
from .markets import HORIZONS, iso

LAGS = (1, 5)
MIN_COMMON = 20
WEIGHT_DENOMINATOR = 5
VARIANTS = ("extend", "smooth", "previous")
METHODS = ("blend", "rolling", *(f"{rule}{lag}" for lag in LAGS for rule in VARIANTS))

PREVIOUS = {
    f"{method}{lag}": METHODS.index(f"previous{lag}")
    for lag in LAGS
    for method in ("smooth", "extend")
}


def adjust(now, before):
    """Compare positions inside the overlap. Missing old members keep today's slot."""
    x = np.asarray(now)
    y = np.asarray(before)
    if any(
        v.ndim != 1 or v.dtype.kind not in "iu" or len(np.unique(v)) != len(v) or (v < 0).any()
        for v in (x, y)
    ):
        raise ValueError("排序必须是一维、不重复的有效证券列")
    loc = np.flatnonzero(np.isin(x, y))
    n = len(loc)
    moves = np.full(len(x), np.nan)
    if n < MIN_COMMON or n * 2 < len(x):
        return [x.copy() for _ in VARIANTS], moves, n, None
    # Unique positions on the same n names, 0 first and n-1 last.
    order = np.argsort(y)
    prev = order[np.searchsorted(y[order], x[loc])]
    if not np.array_equal(y[prev], x[loc]):
        raise ValueError("证券交集未对齐")
    prev = np.argsort(np.argsort(prev))
    delta = prev - np.arange(n)
    moves[loc] = delta
    ranked = []
    # Integer keys keep exact ties in today's order. Positive movement means promotion.
    baseline = WEIGHT_DENOMINATOR * np.arange(n)
    for key in (baseline - delta, baseline + delta, prev):
        v = x.copy()
        v[loc] = x[loc[np.argsort(key, kind="stable")]]
        ranked.append(v)
    return ranked, moves, n, float(np.abs(delta).mean() / n)


def histories(p, h, reference, wide, *, check=None):
    """Build daily top tens and diagnostics. Price availability only affects observation."""
    if type(h) is not int or h not in HORIZONS:
        raise ValueError("持有期无效")
    start = min(trial.rt.cuts(wide).values())
    common = reference["blend"]
    scores = np.full((len(p.dates), len(METHODS), 4), np.nan)
    extra = np.full((len(p.dates), len(LAGS), 5), np.nan)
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
        diagnostics = []
        for lag in LAGS:
            # A gap is not a signal. Never substitute the last available ranking.
            prior = common.get(t - lag, np.empty(0, dtype=ref.dtype))
            revised, shifts, n, turn = adjust(ref, prior)
            diagnostics.append((shifts, n, turn))
            rank.extend(revised)
        changes = trial.decompose(p, h, t, ref)[3]
        counts[t] = (len(ref), np.isfinite(changes).sum())
        for i, (move, n, turn) in enumerate(diagnostics):
            raw = activity._factor_ic(move, changes) if turn is not None else np.nan
            extra[t, i] = (
                n,
                turn is not None,
                raw,
                turn,
                np.sum(np.abs(move) >= 0.2 * n) if turn is not None else np.nan,
            )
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
    x = slice(first, end)
    y = counts[x]
    valid = y[:, 0] > 0
    out = {
        "sessions": int(valid.sum()),
        "eligible": int(y[:, 0].sum()),
        "seen": int(y[:, 1].sum()),
        "methods": {},
        "changes": {},
    }
    stats = values[x]
    for j, lag in enumerate(LAGS):
        day = extra[x, j]
        yes = day[:, 1] == 1
        out["changes"][str(lag)] = dict(
            shared=int(day[valid, 0].sum()),
            enabled=int(yes.sum()),
            raw=trial.summary(day[:, 2], h),
            turn=float(day[yes, 3].mean()) if yes.any() else None,
            big=int(day[yes, 4].sum()),
        )
    for j, k in enumerate(METHODS):
        score = stats[:, j, 0]
        z = out["methods"][k] = dict(
            ic=trial.summary(score, h),
            spread=trial.summary(stats[:, j, 1], h),
            overlap=stats[valid, j, 2:4].mean(axis=0).tolist(),
        )
        if j > 1:
            z["vsBlend"] = trial.summary(score - stats[:, 0, 0], h)
            if k in PREVIOUS:
                prior = PREVIOUS[k]
                z["vsPrevious"] = trial.summary(score - stats[:, prior, 0], h)
    return out


def run(p, ranks, wide, *, funds=None, receipts=None, step=None, observe=None, check=None):
    out = {}
    for h, reference in ranks.items():
        if step:
            step(h, None, 0)
        boards, by_day, extra, counts = histories(p, h, reference, wide, check=check)
        if observe:
            observe(h, by_day, extra, counts)
        limits = trial.opening_limits(p, h, boards)
        bands = trial.lr.TradingBands(p)
        saved = {}
        periods = out[str(h)] = {}
        for key, cut in trial.rt.cuts(wide).items():
            eligible = np.flatnonzero((p.dates >= cut) & (counts[:, 0] > 0))
            if not len(eligible) or eligible[0] + 2 * h > len(p.dates):
                raise ValueError("可比较的完整起点不足")
            first = int(eligible[0])
            pool = section(h, by_day, extra, counts, first)
            rows = []
            for t in range(first, first + h):
                if step:
                    step(h, key, t - first)
                if t not in saved:
                    saved[t] = trial.phase(
                        p,
                        h,
                        boards,
                        limits,
                        bands,
                        t,
                        funds,
                        receipts or {"base": None},
                        check=check,
                    )
                rows.append(saved[t])
            periods[key] = {"pool": pool, "offsets": rows}
    return {
        "market": p.market.code,
        "configuration": {
            "lags": list(LAGS),
            "weight": 1 / WEIGHT_DENOMINATOR,
            "minimumShared": MIN_COMMON,
            "minimumFraction": 0.5,
            "methods": list(METHODS),
        },
        "wide": wide,
        "through": iso(p.dates[-1]),
        "columns": list(trial.rank_controls.STATISTICS),
        "windows": out,
    }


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
    rank_trial_cli.run(argv, "复核量价名次变化与策略表现，不改写推荐", evaluate)


if __name__ == "__main__":
    main()
