"""Joint cost and benchmark hurdle, isolated from the published stock score."""

from __future__ import annotations

from dataclasses import dataclass
import warnings

import numpy as np

from .factors import training_dates
from .markets import HORIZONS, iso
from .validation import TEST_START, labels

ESTIMATORS = ("base", "linear", "tree", "joint")
ORDERS = ("blend", "rolling", "joint", "mixed", "matched", "together", "reverse")


def cost_factor(market):
    half = (market.cost_bps + 20) / 20000
    return (1 - half) / (1 + half)


def benchmark(p, days, h):
    start = p.index[days + 1, 1].astype(float)
    end = p.index[days + h, 4].astype(float)
    if not np.all(np.isfinite(start) & (start > 0) & np.isfinite(end) & (end > 0)):
        raise ValueError("基准开收区间无效")
    return end / start - 1


def training_set(p, f, target, end, split, h, *, since, anchor):
    """Include only the original grid and labels known before the model cutoff."""
    if h not in HORIZONS or not np.array_equal(end, f.days + h):
        raise ValueError("训练到期日不匹配")
    use = (end < len(p.dates)) & (p.dates[np.minimum(end, len(p.dates) - 1)] < split)
    use &= p.dates[f.days] >= since
    use &= training_dates(p, f.days, 5 if h == 5 else 10, anchor=anchor)
    rows = np.flatnonzero(use)
    usable = np.isfinite(target[rows]) & f.valid[rows]
    if len(rows) < 12 or usable.sum() < 700 or np.count_nonzero(usable.sum(axis=1) >= 12) < 10:
        raise ValueError("缺少足够的历史日期或可观察样本")
    i, j = np.nonzero(usable)
    day = f.days[rows[i]]
    index = benchmark(p, f.days[rows], h)[i]
    net = p.closes[day + h, j].astype(float) / p.opens[day + 1, j] * cost_factor(p.market) - 1
    if not np.isfinite(net).all():
        raise ValueError("训练价格与标签不匹配")
    y = (net > np.maximum(0, index)).astype(int)
    w = 1.0 / usable.sum(axis=1)[i]
    x = f.features[rows[i], j].astype(float)
    if not np.isfinite(x).all() or y.min() == y.max():
        raise ValueError("训练数据缺少有效特征或类别")
    meta = {
        "sessions": int(np.unique(i).size),
        "rows": len(i),
        "first": iso(p.dates[day.min()]),
        "lastLabel": iso(p.dates[day.max() + h]),
        "split": iso(split),
        "base": float(np.average(y, weights=w)),
    }
    return x, y, w, meta


@dataclass
class Fitted:
    linear: object
    tree: object
    metadata: dict

    def predict(self, x):
        if not len(x) or not np.isfinite(x).all():
            raise ValueError("没有有效预测特征")
        a = self.linear.predict_proba((x.astype(float) - 50) / 28.867513)[:, 1]
        b = self.tree.booster_.predict(x.astype(float), num_threads=2)
        out = np.stack((np.full(len(x), self.metadata["base"]), a, b, (a + b) / 2))
        if not np.isfinite(out).all() or np.any((out < 0) | (out > 1)):
            raise ValueError("双条件模型输出无效")
        return out


def estimate(p, f, target, end, split, h, *, since=20220101, anchor=None):
    from lightgbm import LGBMClassifier
    from sklearn.exceptions import ConvergenceWarning
    from sklearn.linear_model import LogisticRegression
    from threadpoolctl import threadpool_limits

    x, y, w, meta = training_set(p, f, target, end, split, h, since=since, anchor=anchor)
    linear = LogisticRegression(C=1.0, solver="lbfgs", fit_intercept=True, max_iter=300, tol=1e-7)
    with warnings.catch_warnings(), threadpool_limits(limits=2, user_api="blas"):
        warnings.filterwarnings("error", category=ConvergenceWarning)
        linear.fit((x - 50) / 28.867513, y, sample_weight=w)
    tree = LGBMClassifier(
        n_estimators=70,
        learning_rate=0.04,
        num_leaves=12,
        min_child_samples=80,
        reg_lambda=3.0,
        feature_fraction=0.85,
        random_state=104 + h,
        n_jobs=2,
        verbosity=-1,
        deterministic=True,
        force_col_wise=True,
    )
    tree.fit(x, y, sample_weight=w * (len(w) / w.sum()))
    return Fitted(linear, tree, meta)


def order(prob, blend, columns):
    """Use the original panel index as a stable secondary ordering."""
    if not (len(prob) == len(blend) == len(columns)) or np.any(np.diff(columns) <= 0):
        raise ValueError("共同候选顺序不完整")
    if not np.isfinite(prob).all() or (prob < 0).any() or (prob > 1).any():
        raise ValueError("无效概率")
    loc = np.searchsorted(columns, blend)
    if not np.array_equal(np.sort(loc), np.arange(len(columns))) or not np.array_equal(
        columns[loc], blend
    ):
        raise ValueError("量价与双条件的候选范围不一致")
    joint = np.argsort(-prob, kind="stable")
    mixed = np.argsort(np.argsort(joint) + np.argsort(loc), kind="stable")
    return columns[joint], columns[mixed]


def current(p, f, selected, blend):
    """Optional holdout research on the same predeclared price pool."""
    if f.days[-1] != len(p.dates) - 1 or p.dates[-1] < TEST_START:
        raise ValueError("需要检验期末的完整行情")
    positions = np.flatnonzero(f.valid[-1])
    by_code = {p.symbols[j]: int(j) for j in positions}
    if not selected or len(set(selected)) != len(selected) or not set(selected) <= by_code.keys():
        raise ValueError("当前研究名单不完整")
    cols = np.array(sorted(by_code[s] for s in selected))
    result = {}
    for h in HORIZONS:
        target, end = labels(p, f, h)
        trained = estimate(p, f, target, end, TEST_START, h)
        values = trained.predict(f.features[-1, cols])
        ref = np.array([by_code[s] for s in blend[h]])
        joint, mixed = order(values[-1], ref, cols)
        out = {}
        for j, idx in enumerate(cols):
            out[p.symbols[idx]] = {
                name: float(row[j]) for name, row in zip(ESTIMATORS, values, strict=True)
            }
        for name, r in (("jointRank", joint), ("mixedRank", mixed)):
            for pos, idx in enumerate(r, 1):
                out[p.symbols[idx]][name] = pos
        result[h] = {"training": trained.metadata, "values": out}
    return result
