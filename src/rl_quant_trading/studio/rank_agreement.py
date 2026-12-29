"""Compare one frozen signal with simultaneous short and long ranks."""

from __future__ import annotations

import numpy as np

METHODS = ("blend", "other", "agreement", "opposite", "upper", "lower")


def _check(v):
    if v.ndim != 1 or v.dtype.kind not in "iu" or np.any(v < 0):
        raise ValueError("证券编号必须为一维非负整数")


def combine(main, other):
    """Return six permutations of the same stock IDs. Ties keep the primary order."""
    _check(main)
    _check(other)
    n = len(main)
    if n < 20 or other.shape != main.shape:
        raise ValueError("双周期共同范围不足")
    idx = np.argsort(other)
    s = other[idx]
    if np.any(s[1:] == s[:-1]) or not np.array_equal(s, np.sort(main)):
        raise ValueError("共同股票范围不一致或存在重复代码")
    x = np.arange(n)
    y = idx[np.searchsorted(s, main)]
    ahead = y < (n + 1) // 2
    data = dict(
        blend=x,
        other=np.argsort(y),
        agreement=np.argsort(x + y, kind="stable"),
        opposite=np.argsort(x - y, kind="stable"),
        upper=np.argsort(~ahead, kind="stable"),
        lower=np.argsort(ahead, kind="stable"),
    )
    corr = 1 - 6 * float(np.sum((x - y) ** 2)) / (n * (n * n - 1))
    return {k: main[v] for k, v in data.items()}, corr


def match(a, b):
    """Match at the same close, never by the validity of future price labels."""
    for v in (a, b):
        _check(v)
        if len(np.unique(v)) != len(v):
            raise ValueError("同一周期证券重复")
    common = np.intersect1d(a, b)
    return (a[np.isin(a, common)], b[np.isin(b, common)])
