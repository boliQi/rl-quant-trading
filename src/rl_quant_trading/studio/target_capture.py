"""Out-of-sample cross-sectional joint-event research, never used for allocation."""

from __future__ import annotations

import numpy as np

from . import experiments, long_range as lr, target_model as model
from .factors import factors
from .markets import HORIZONS
from .validation import TEST_START, labels


class Collector:
    def __init__(self, *, check=None):
        self.check = check
        self.forecasts = {h: {} for h in HORIZONS}
        self.fits = {h: {} for h in HORIZONS}
        self.blend = {h: {} for h in HORIZONS}
        self.rolling = {h: {} for h in HORIZONS}

    def observe(self, h, t, columns, valid, scores, atr):
        order = lr._leaders(scores, valid, len(columns))
        for day, n, idx in zip(t, valid.sum(axis=1), order, strict=True):
            if n < lr.POOL or day in self.blend[h]:
                raise ValueError("训练范围不足或重复")
            self.blend[h][int(day)] = columns[idx[:n]].astype(np.int32)

    def capture(self, p, cols, f, t, first, signals, *, wide=False):
        offset = int(t[0] - f.days[0])
        if not np.array_equal(t, f.days + offset):
            raise ValueError("历史分段日期不匹配")
        for h, s in signals.items():
            use = np.flatnonzero((t >= first) & s.ready[t])
            if not len(use):
                continue
            target, end = labels(p, f, h) if wide else lr._training_target(p, f, h)
            cut = (
                np.full(len(use), TEST_START)
                if wide
                else p.dates[f.days[use]] // 10000 * 10000 + 101
            )
            for split in np.unique(cut):
                if self.check:
                    self.check()
                kw = {} if wide else {"since": int(split) - 30000, "anchor": -offset}
                fit = model.estimate(p, f, target, end, int(split), h, **kw)
                if fit.metadata["lastLabel"] >= fit.metadata["split"] or int(split) in self.fits[h]:
                    raise ValueError("模型切分点重复或发生未来泄漏")
                self.fits[h][int(split)] = fit.metadata
                rows = use[cut == split]
                if not np.all(p.dates[f.days[rows]] >= split):
                    raise ValueError("检验日期早于训练截止日")
                for block in np.array_split(
                    rows, max(1, (len(rows) * len(cols) + 99999) // 100000)
                ):
                    if not len(block):
                        continue
                    if self.check:
                        self.check()
                    i, j = np.nonzero(f.valid[block])
                    pred = fit.predict(f.features[block[i], j])
                    ends = np.cumsum(f.valid[block].sum(axis=1))
                    for row, left, right in zip(block, np.r_[0, ends[:-1]], ends, strict=True):
                        day = int(t[row])
                        if day in self.forecasts[h]:
                            raise ValueError("相同入选日出现多次")
                        ix = cols[j[left:right]].astype(np.int32)
                        self.forecasts[h][day] = (ix, pred[:, left:right].copy())

    def finish(self, p, signals):
        for h, forecasts in self.forecasts.items():
            s = signals[h]
            if not forecasts or forecasts.keys() != set(np.flatnonzero(s.ready)):
                raise ValueError("预测日不完整")
            if self.blend[h].keys() != forecasts.keys():
                raise ValueError("量价对照日期不匹配")
            for t, (cols, pred) in forecasts.items():
                ref = self.blend[h][t]
                self.rolling[h][t] = s.top["rolling"][t].copy()
                if (
                    cols.size != s.count[t]
                    or np.any(cols < 0)
                    or np.any(cols >= len(p.symbols))
                    or not np.array_equal(np.sort(ref), cols)
                    or np.any(np.diff(cols) <= 0)
                    or not np.array_equal(ref[: s.top["blend"].shape[1]], s.top["blend"][t])
                    or pred.shape != (len(model.ESTIMATORS), len(cols))
                    or not np.isfinite(pred).all()
                    or np.any((pred < 0) | (pred > 1))
                    or not np.allclose(pred[-1], (pred[1] + pred[2]) / 2, rtol=0, atol=1e-13)
                ):
                    raise ValueError("双条件与原排序样本不一致")
        return self


def collect(p, membership=None, *, progress=None, check=None):
    c = Collector(check=check)
    if membership is None:
        f = factors(p)
        signals = {}
        for h in HORIZONS:
            if check:
                check()
            signals[h] = experiments._current_signals(p, f, h, observe_scores=c.observe)
        c.capture(p, np.arange(len(p.symbols)), f, f.days, 0, signals, wide=True)
    else:
        signals = lr.forecast(p, membership, progress, observer=c, observe_scores=c.observe)
    return c.finish(p, signals)
