"""Reweight prior, completed ranking samples by lagged external observations."""

from __future__ import annotations

import numpy as np

from . import learning, long_range as lr, rate_archive, rate_study
from . import session_trial as trial
from .factors import factors, ranks, training_dates
from .markets import HORIZONS, iso
from .validation import labels

LAGS = {"macro": (30, 3), "delayed": (60, 30), "priorYear": (395, 368)}
METHODS = ("blend", "rolling", *LAGS)
FX = {"cn": "dollar", "hk": "yuan", "us": "euro"}


def macro_table(p, archive):
    """Never use a value from the future or assume an unavailable reading was unchanged."""
    market = p.market.code
    keys = (rate_archive.DEFAULT[market], "us10", "slope", FX[market])
    days = rate_study._days(p.dates)
    if not isinstance(archive, dict) or not isinstance(archive.get("points"), dict):
        raise ValueError("请先更新宏观长期档案")
    latest = {}
    frames = {k: np.full((len(days), len(keys)), -1, np.int8) for k in LAGS}
    for j, key in enumerate(keys):
        points = archive["points"].get(key)
        if not points:
            raise ValueError("缺少所需的历史经济序列")
        source = rate_archive.METRICS[key]
        dates = np.array([v[0] for v in points], np.int64)
        observed = rate_study._days(dates)
        values = np.array([v[1] for v in points], float)
        if not np.isfinite(values).all():
            raise ValueError("经济序列缺少读数")
        for name, periods in LAGS.items():
            lag = periods[int(j != 0)]
            ok, last, old, score, bucket = rate_study._calendar(
                days, observed, values, source, lag=lag
            )
            if np.any(observed[last[ok]] + lag > days[ok]):
                raise ValueError("宏观数据延迟检查失败")
            frames[name][ok, j] = bucket[ok]
            seen = bool(ok[-1])
            latest.setdefault(name, {})[key] = dict(
                name=source.name,
                source=source.source,
                url=source.url,
                rule=source.rule,
                threshold=source.threshold,
                lag=lag,
                day=iso(dates[last[-1]]) if seen else None,
                previous=iso(dates[old[-1]]) if seen and key != "slope" else None,
                value=float(values[last[-1]]) if seen else None,
                change=float(score[-1]) if seen else None,
                bucket=int(bucket[-1]) if seen else None,
            )
    return frames, latest


def likeness(past, at):
    if past.shape != (len(past), 4) or at.shape != (4,):
        raise ValueError("外部环境需要四项同口径记录")
    both = (past >= 0) & (at >= 0)
    scores = np.where(both, np.where(past == at, 1, -1), 0).sum(axis=1)
    return np.exp2(scores / 4)


def scores(p, f, target, end, h, rows, tables, *, wide, offset, check=None):
    """Match the original daily ridge fit exactly before changing weights."""
    if h not in HORIZONS or not np.array_equal(end, f.days + h) or not len(rows):
        raise ValueError("到期日或信号日有误")
    if (
        set(tables) != set(LAGS)
        or offset < 0
        or any(
            data.ndim != 2 or data.shape[1] != 4 or len(data) < offset + f.days[-1] + 1
            for data in tables.values()
        )
    ):
        raise ValueError("价格和外部日期范围不一致")
    half = learning.HALF_LIFE[h]
    eligible = training_dates(p, f.days, anchor=None if wide else -offset)
    eligible &= (end < len(p.dates)) & (p.dates[f.days] >= (20210101 if wide else 0))
    dates = []
    xs = []
    ys = []
    for i in np.flatnonzero(eligible):
        mask = np.isfinite(target[i]) & f.valid[i]
        n = int(mask.sum())
        if n < 12:
            continue
        x = (f.features[i, mask].astype(float) - 50) / 28.867513
        x -= x.mean(axis=0)
        y = (ranks(target[i, mask]) - 50) / 28.867513
        dates.append(int(end[i]))
        xs.append((x.T @ x) / n)
        ys.append((x.T @ y) / n)
    if not dates:
        raise ValueError("缺少训练样本")
    ticks = np.array(dates)
    xy = np.stack(ys)
    xx = np.stack(xs)
    ident = np.eye(len(f.names)) * learning.RIDGE
    coefs = {}
    methods = ("rolling", *LAGS)
    state = {k: x[ticks - h + offset] for k, x in tables.items()}
    predictions = {
        name: np.full((len(rows), f.valid.shape[1]), np.nan, np.float32) for name in methods
    }
    stats = {name: np.zeros((len(rows), 4), float) for name in methods}
    for j, row in enumerate(rows):
        if check and j % 40 == 0:
            check()
        t = int(f.days[row])
        left, right = np.searchsorted(ticks, [t - learning.LOOKBACK, t])
        if right - left < 20 or ticks[right - 1] >= t:
            raise ValueError("缺少同期已到期的滚动训练日期")
        coeff = np.exp2((ticks[left:right] - t) / half)
        for name in methods:
            v = tables[name][t + offset] if name in tables else None
            key = (name, left, right, () if v is None else tuple(v))
            if key not in coefs:
                w = coeff.copy()
                if v is not None:
                    w *= likeness(state[name][left:right], v)
                w /= w.sum()
                a = np.einsum("i,ijk->jk", w, xx[left:right])
                b = np.einsum("i,ij->j", w, xy[left:right])
                coefs[key] = (np.linalg.solve(a + ident, b), 1.0 / (w @ w))
            beta, effective = coefs[key]
            predictions[name][j] = np.einsum("ij,j->i", f.features[row], beta)
            stats[name][j] = [
                right - left,
                effective,
                int(p.dates[ticks[right - 1]]),
                np.count_nonzero(v >= 0) if v is not None else 0,
            ]
    return {key: ranks(value, f.valid[rows]) for key, value in predictions.items()}, stats


class Builder(trial.Builder):
    def __init__(self, p, archive, *, check=None):
        super().__init__(check)
        self.boards = {h: {k: {} for k in METHODS} for h in HORIZONS}
        self.states, self.latest = macro_table(p, archive)
        self.diagnostics = {
            h: {k: np.full((len(p.dates), 4), np.nan) for k in METHODS[1:]} for h in HORIZONS
        }

    def capture(self, p, cols, f, t, first, signals, *, wide=False):
        offset = int(t[0] - f.days[0])
        if not np.array_equal(f.days + offset, t) or offset < 0:
            raise ValueError("历史日期分段不一致")
        for h, s in signals.items():
            rows = np.flatnonzero((t >= first) & s.ready[t])
            if not len(rows):
                continue
            target, end = labels(p, f, h) if wide else lr._training_target(p, f, h)
            forecasts, data = scores(
                p, f, target, end, h, rows, self.states, wide=wide, offset=offset, check=self.check
            )
            for name, pred in forecasts.items():
                self.record(name, h, t[rows], cols, f.valid[rows], pred)
                self.diagnostics[h][name][t[rows]] = data[name]


def collect(p, archive, member=None, *, progress=None, check=None):
    b = Builder(p, archive, check=check)
    if member is None:
        f = factors(p)
        s = {
            h: trial.experiments._current_signals(p, f, h, observe_scores=b.blend) for h in HORIZONS
        }
        b.capture(p, np.arange(len(p.symbols)), f, f.days, 0, s, wide=True)
    else:
        s = lr.forecast(p, member, progress, observer=b, observe_scores=b.blend)
    b.finish(p, s)
    return b


def research(p, archive, stocks):
    f = factors(p)
    states, latest = macro_table(p, archive)
    ok = np.flatnonzero(f.valid[-1])
    selected = set(stocks)
    if not selected or len(selected) != len(stocks) or not selected <= {p.symbols[j] for j in ok}:
        raise ValueError("研究池范围不完整")
    rows = np.array([len(f.days) - 1])
    info = {}
    for h in HORIZONS:
        target, end = labels(p, f, h)
        output, data = scores(p, f, target, end, h, rows, states, wide=True, offset=0)
        for name, values in output.items():
            if not np.isfinite(values[0, ok]).all():
                raise ValueError("缺少有效名次")
            order = ok[np.argsort(-values[0, ok], kind="stable")]
            ranks_now = {
                p.symbols[k]: j for j, k in enumerate(order, 1) if p.symbols[k] in selected
            }
            if set(ranks_now) != selected:
                raise ValueError("名单核对失败")
            n, eff, last, count = data[name][0]
            info.setdefault(str(h), {})[name] = dict(
                places=ranks_now,
                trained=int(n),
                effective=float(eff),
                last=iso(last),
                usable=int(count),
            )
    return {"latest": latest, "orders": info}
