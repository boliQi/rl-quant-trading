"""Research-only paired close-to-open and open-to-close characteristics.

Keep the production factor set and the personal recommendation path separate.
The two extended designs use identical calendars, missing values and dimensions.
"""

from __future__ import annotations

from dataclasses import replace
import numpy as np

from .factors import Factors, Panel, ranks, rolling
from .learning import rolling_scores
from .markets import HORIZONS, iso
from .validation import labels

WINDOWS = (5, 20, 63)
DESIGNS = ("rolling", "duplicate", "split")


def log_moves(p: Panel):
    """Paired, consecutive sessions. Do not bridge a missing or inactive day."""
    open_ = p.opens[1:]
    last = p.closes[:-1]
    close = p.closes[1:]
    low = p.lows[1:]
    high = p.highs[1:]
    keep = np.ones_like(close, dtype=bool)
    for v in (last, open_, close, low, high, p.volume[1:], p.volume[:-1]):
        keep &= np.isfinite(v) & (v > 0)
    keep &= (low <= open_) & (open_ <= high) & (low <= close) & (close <= high)
    gap = np.full(p.closes.shape, np.nan, dtype=float)
    session = np.full_like(gap, np.nan)
    gap[1:][keep] = np.log(open_[keep].astype(float) / last[keep])
    session[1:][keep] = np.log(close[keep].astype(float) / open_[keep])
    return gap, session


def extra(p: Panel, f: Factors):
    """Fit both controls using each date's eligible securities only.

    The duplicated close return is computed on *the same day pairs*, so a
    difference between designs cannot be explained by a denser price history.
    """
    if len(f.days) == 0 or f.days.min() < max(WINDOWS) or f.days.max() >= len(p.dates):
        raise ValueError("时段特征缺少历史区间")
    if f.valid.shape != (len(f.days), len(p.symbols)) or f.features.shape[:2] != f.valid.shape:
        raise ValueError("候选范围与特征不一致")
    night, session = log_moves(p)
    parts = {}
    for name, x in (("close", night + session), ("night", night), ("day", session)):
        for n in WINDOWS:
            series = rolling(x, n, minimum=(4 * n + 4) // 5)[f.days]
            parts[f"{name}{n}"] = ranks(series, f.valid)
    return parts


def extended(f: Factors, parts: dict, design: str):
    if design == "rolling":
        return f
    if design not in DESIGNS:
        raise ValueError("未知时段对照方法")
    names = []
    xs = []
    for n in WINDOWS:
        for leg in ("night", "day"):
            key = f"{leg}{n}"
            other = f"close{n}"
            xs.append(parts[key if design == "split" else other])
            names.append(key if design == "split" else f"copy_{leg}_{other}")
    matrix = np.concatenate([f.features, np.stack(xs, axis=-1)], axis=-1)
    return replace(f, names=[*f.names, *names], features=matrix)


def research_ranks(p: Panel, f: Factors, symbols):
    """Return the three latest research ranks in an already published universe.

    Scores are fitted in the original price pool. Restricting to published
    symbols is only for comparing orders on a common, smaller population.
    """
    if f.days[-1] != len(p.dates) - 1 or not symbols or len(set(symbols)) != len(symbols):
        raise ValueError("当前截面或研究股票不正确")
    ids = {s: j for j, s in enumerate(p.symbols)}
    if any(s not in ids or not f.valid[-1, ids[s]] for s in symbols):
        raise ValueError("当前评分股票未全部进入同一截面")
    keep = set(symbols)
    fields = extra(p, f)
    out = {h: {} for h in HORIZONS}
    rows = np.array([len(f.days) - 1])
    for design in DESIGNS:
        features = extended(f, fields, design)
        for h in HORIZONS:
            target, end = labels(p, f, h)
            result, meta = rolling_scores(p, features, target, end, h, rows)
            if not meta.get("ready") or meta["lastLabel"] >= iso(p.dates[-1]):
                raise ValueError("缺少更早到期的训练样本")
            valid = np.flatnonzero(f.valid[-1])
            if not np.isfinite(result[0, valid]).all():
                raise ValueError("当前时段评分不完整")
            sorted_ids = valid[np.argsort(-result[0, valid], kind="stable")]
            selected = {
                p.symbols[j]: i for i, j in enumerate(sorted_ids, 1) if p.symbols[j] in keep
            }
            if set(selected) != keep:
                raise ValueError("当前名次核对失败")
            out[h][design] = dict(
                places=selected,
                lastLabel=meta["lastLabel"],
                trainedDays=meta["matured"],
                total=len(valid),
            )
        del features
    return out
