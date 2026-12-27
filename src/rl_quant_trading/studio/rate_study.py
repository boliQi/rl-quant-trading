"""Historical index closes conditional on dated interest and currency observations.

Descriptive sensitivity check only. This module does not modify current plans.
Each phase spaces the forward windows by the full holding horizon. Gaps never
compress time. Counts across phases are not independent observations.
"""

from __future__ import annotations

from datetime import date
from functools import lru_cache

import numpy as np

from . import indices, rate_archive as archive
from .markets import HORIZONS, date_id, iso

LAG = 3
MAX_AGE = 10
LOOKBACK = 90
INDEX_GAP = 14
MIN_WINDOWS = 5


@lru_cache(maxsize=80000)
def _ordinal(day):
    return date(day // 10000, day // 100 % 100, day % 100).toordinal()


def _days(values):
    x = np.asarray(values, dtype=np.int64)
    if not len(x) or np.any(np.diff(x) <= 0):
        raise ValueError("日期缺失、重复或未依次递增")
    return np.fromiter((_ordinal(int(k)) for k in x), dtype=int, count=len(x))


def _calendar(days, observations, values, metric, *, lag=LAG):
    """Only inspect two backward-looking endpoints, irrespective of future returns."""
    target = days - lag
    recent = np.searchsorted(observations, target, side="right") - 1
    valid = recent >= 0
    recent = np.maximum(recent, 0)
    valid &= target - observations[recent] <= MAX_AGE
    prior = recent.copy()
    score = values[recent].copy()
    if metric.rule == "slope":
        group = np.where(score < 0, 0, np.where(score < 100, 1, 2))
    else:
        base = observations[recent] - LOOKBACK
        prior = np.searchsorted(observations, base, side="right") - 1
        valid &= prior >= 0
        prior = np.maximum(prior, 0)
        valid &= base - observations[prior] <= MAX_AGE
        if metric.split:
            split = _ordinal(metric.split)
            valid &= (observations[prior] >= split) | (observations[recent] < split)
        if metric.rule == "rate":
            score = (values[recent] - values[prior]) * 100
        else:
            if np.any(values <= 0):
                raise ValueError("参考汇率需要正数")
            score = (values[recent] / values[prior] - 1) * 100
        score = np.round(score, 8)
        group = np.where(score <= -metric.threshold, 0, np.where(score >= metric.threshold, 2, 1))
    return valid, recent, prior, score, group


def _rounded(x):
    return round(float(x), 8)


def _stats(returns, labels, offset, h):
    buckets = []
    selection = range(h)
    baseline = [returns[offset == o] for o in selection]
    medians = [np.median(x) if len(x) else None for x in baseline]
    for tag in (-1, 0, 1, 2):
        keep = np.ones(len(returns), bool) if tag == -1 else labels == tag
        pool = [returns[keep & (offset == o)] for o in selection]
        picked = [o for o in selection if len(pool[o]) >= MIN_WINDOWS]
        row = {
            "group": int(tag),
            "windows": int(keep.sum()),
            "offsets": len(picked),
            "minCount": min(map(len, pool)),
            "maxCount": max(map(len, pool)),
        }
        if picked:
            typical = [np.median(pool[o]) for o in picked]
            row.update(
                {
                    "median": _rounded(np.median(typical)),
                    "low": _rounded(min(typical)),
                    "high": _rounded(max(typical)),
                    "positive": _rounded(np.median([np.mean(pool[o] > 0) for o in picked])),
                    "relative": _rounded(
                        np.median([t - medians[o] for t, o in zip(typical, picked)])
                    ),
                    "worst": _rounded(returns[keep].min()),
                }
            )
        buckets.append(row)
    return buckets


def evaluate(bars, points, metric, h, *, start=0, detail=False, validation=False):
    if h not in HORIZONS:
        raise ValueError("周期应为 5 或 63 日")
    bars = np.asarray(bars)
    tape = np.asarray(points, dtype=float)
    if bars.ndim != 2 or bars.shape[1] < 5 or tape.ndim != 2 or tape.shape[1] != 2:
        raise ValueError("缺少历史记录")
    d = bars[:, 0].astype(int)
    close = bars[:, 4].astype(float)
    fixes = tape[:, 0].astype(int)
    levels = tape[:, 1]
    if np.any(~np.isfinite(close)) or np.any(close <= 0) or np.any(~np.isfinite(levels)):
        raise ValueError("缺少有效收盘价或经济读数")
    days = _days(d)
    observed = _days(fixes)
    ok, latest, prior, state, labels = _calendar(days, observed, levels, metric)
    eligible = d >= start
    last = len(d) - 1

    def context(i):
        new, old = latest[i], prior[i]
        return {
            "day": iso(d[i]),
            "fixing": iso(fixes[new]),
            "value": _rounded(levels[new]),
            "prior": iso(fixes[old]) if old != new else None,
            "previous": _rounded(levels[old]) if old != new else None,
            "metric": _rounded(state[i]),
            "group": int(labels[i]),
        }

    # T is the local close used for classification. Measure the index from
    # the NEXT close through h later closes, never on the observation date.
    candidates = np.arange(max(0, len(d) - h - 1))
    candidates = candidates[eligible[candidates]]
    earliest = observed[0] + LAG + (0 if metric.rule == "slope" else LOOKBACK)
    possible = candidates[days[candidates] >= earliest]
    valid = possible[ok[possible]]
    breaks = np.r_[0, np.cumsum(np.diff(days) > INDEX_GAP)]
    selected = valid[breaks[valid] == breaks[valid + h + 1]]
    data = {
        "current": context(last) if eligible[last] and ok[last] else None,
        "first": iso(d[selected[0]]) if len(selected) else None,
        "last": iso(d[selected[-1]]) if len(selected) else None,
        "end": iso(d[selected[-1] + 1 + h]) if len(selected) else None,
        "uncovered": len(candidates) - len(possible),
        "missing": len(possible) - len(valid),
        "gaps": len(valid) - len(selected),
        "pending": int(np.count_nonzero(ok[-(h + 1) :] & eligible[-(h + 1) :])),
        "total": len(candidates),
        "rows": [],
        "examples": [],
        "chart": [],
    }
    if validation:
        from .rate_validation import STRICT_LAG, compare

        data["validation"] = compare(
            d,
            close,
            breaks,
            fixes,
            (ok, latest, prior, state, labels),
            _calendar(days, observed, levels, metric, lag=STRICT_LAG),
            h,
            start,
            MIN_WINDOWS,
            detail=detail,
        )
    if not len(selected) or validation:
        return data
    offsets = (selected - selected[0]) % h
    gains = close[selected + h + 1] / close[selected + 1] - 1
    data["rows"] = _stats(gains, labels[selected], offsets, h)
    k = selected[0]
    # The chart is sampled only for display. Include visible data gaps and
    # never connect two policy definitions at a methodology break.
    chart = np.unique(
        np.r_[
            np.linspace(k, last, min(last - k + 1, 680), dtype=int),
            np.flatnonzero(np.diff(ok[k:])) + k,
            np.flatnonzero(np.diff(ok[k:])) + k + 1,
        ]
    )
    data["chart"] = [
        [
            int(d[i]),
            int(fixes[latest[i]]) if ok[i] else None,
            _rounded(levels[latest[i]]) if ok[i] else None,
            _rounded(close[i]),
            int(labels[i]) if ok[i] else None,
        ]
        for i in chart
    ]
    breakdown = []
    for flag in (0, 1, 2):
        group = np.flatnonzero(labels[selected] == flag)
        for j in group[-5:]:
            i = selected[j]
            breakdown.append(
                {
                    **context(i),
                    "offset": int(offsets[j]),
                    "entry": iso(d[i + 1]),
                    "exit": iso(d[i + h + 1]),
                    "change": _rounded(gains[j]),
                }
            )
    data["examples"] = sorted(breakdown, key=lambda e: e["day"], reverse=True)
    if detail:
        data["details"] = [
            [
                int(d[i]),
                int(fixes[latest[i]]),
                _rounded(levels[latest[i]]),
                int(fixes[prior[i]]) if latest[i] != prior[i] else None,
                _rounded(levels[prior[i]]) if latest[i] != prior[i] else None,
                _rounded(state[i]),
                int(labels[i]),
                int(offsets[j]),
                int(d[i + 1]),
                _rounded(close[i + 1]),
                int(d[i + h + 1]),
                _rounded(close[i + h + 1]),
                _rounded(gains[j]),
            ]
            for j, i in enumerate(selected)
        ]
    return data


def _catalog(cached):
    out = []
    for key, v in archive.METRICS.items():
        points = cached.get("points", {}).get(key, ())
        if not points:
            continue
        out.append(
            {
                "key": key,
                "name": v.name,
                "source": v.source,
                "url": v.url,
                "note": v.note,
                "rule": v.rule,
                "threshold": v.threshold,
                "count": len(points),
                "first": iso(points[0][0]),
                "last": iso(points[-1][0]),
                "value": points[-1][1],
            }
        )
    return out


def read(db, state, options):
    m = state["market"]
    key = options.get("series", "") or archive.DEFAULT[m]
    code = options.get("index", "") or indices.BOOK[m][0].key
    horizon = options.get("h", "5")
    from_year = options.get("since", "0")
    detail = options.get("detail", "0")
    validation = options.get("validation", "0")
    # VIX measures implied volatility. Do not label its movements stock returns.
    choices = [s for s in indices.BOOK[m] if s.key != "^VIX"]
    day = date.fromisoformat(state["asOf"])
    if (
        key not in archive.METRICS
        or code not in {s.key for s in choices}
        or horizon not in ("5", "63")
        or not isinstance(from_year, str)
        or not from_year.isascii()
        or not from_year.isdigit()
        or len(from_year) > 4
        or from_year != "0"
        and not 1950 <= int(from_year) <= day.year
        or detail not in ("1", "0")
        or validation not in ("1", "0")
    ):
        raise ValueError("请选择有效的市场、指数、指标和观察期")
    data = db.get(archive.KEY, "global") or {}
    check = db.get(archive.STATUS, "global") or {}
    records = db.bar_info(indices.key(m))
    options = [
        {"key": s.key, "name": s.name, "count": records.get(s.key, {}).get("count", 0)}
        for s in choices
    ]
    info = records.get(code)
    response = {
        "market": m,
        "id": state["id"],
        "asOf": state["asOf"],
        "fetched": data.get("fetched"),
        "failed": bool(check.get("failure")),
        "index": code,
        "indexes": options,
        "series": key,
        "catalog": _catalog(data),
        "h": int(horizon),
        "since": int(from_year),
        "lag": LAG,
        "lookback": LOOKBACK,
        "maxAge": MAX_AGE,
        "maxGap": INDEX_GAP,
        "minimum": MIN_WINDOWS,
        "result": None,
    }
    if not info or not data:
        return response
    bars = db.series(indices.key(m), code)
    if bars is None:
        return response
    bars = bars[bars[:, 0] <= date_id(day)]
    if not len(bars):
        return response
    response.update(
        {
            "start": iso(bars[0, 0]),
            "end": iso(bars[-1, 0]),
            "indexFetched": info["fetched"],
            "source": indices.PROVIDERS.get(info.get("source", "").split("+")[0], "本地指数库"),
            "result": evaluate(
                bars,
                data["points"][key],
                archive.METRICS[key],
                int(horizon),
                start=int(from_year) * 10000,
                detail=detail == "1",
                validation=validation == "1",
            ),
        }
    )
    return response
