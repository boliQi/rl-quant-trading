"""Fast desktop paths compared to the dense reference with gaps, ties and small samples."""

from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

from rl_quant_trading.studio.factors import ranks, rolling
from rl_quant_trading.studio.validation import _predict


def dense_rank(x, eligible):
    v = np.where(eligible & np.isfinite(x), x, np.nan)
    p = pd.DataFrame(v).rank(axis=1, method="average", na_option="keep").to_numpy()
    n = np.isfinite(v).sum(axis=1, keepdims=True)
    return np.where((n > 1) & np.isfinite(p), (p - 1) * 100 / np.maximum(1, n - 1), 50).astype(
        "float32"
    )


def test_rank_preserves_midpoint_ties_including_singletons_and_empty_rows():
    rng = np.random.default_rng(611)
    v = rng.integers(-11, 12, size=(75, 511)).astype(np.float32)
    mask = rng.random(v.shape) > 0.4
    mask[:2] = False
    mask[1, 0] = True
    v[2] = 1
    v[3:6, :4] = [np.inf, -np.inf, np.nan, 0.0]
    expect = dense_rank(v, mask)
    np.testing.assert_array_equal(ranks(v, mask), expect)
    np.testing.assert_array_equal(ranks(v[3], mask[3]), expect[3])
    np.testing.assert_array_equal(
        ranks(v[:, ::2], mask[:, ::2]), dense_rank(v[:, ::2], mask[:, ::2])
    )
    assert ranks(np.empty(0)).shape == (0,)


@pytest.mark.parametrize(
    "kind,n,minimum",
    [
        ("mean", 3, 2),
        ("mean", 20, 16),
        ("mean", 120, 117),
        ("median", 20, 16),
        ("min", 20, 17),
        ("max", 63, 55),
        ("sum", 126, 126),
        ("std", 63, 52),
        ("mean", 300, 180),
    ],
)
def test_rolling_matches_reference_through_suspensions(kind, n, minimum):
    rng = np.random.default_rng(362)
    values = rng.lognormal(3, 1, size=(250, 24)).astype("float32")[:, ::2]
    values[35:69, 1:5] = np.nan
    values[120:123, 2:] = np.nan
    values[:, 0] = np.nan
    ref = getattr(pd.DataFrame(values).rolling(n, min_periods=minimum), kind)()
    np.testing.assert_array_equal(rolling(values, n, kind, minimum), ref.to_numpy(dtype=np.float32))


def test_predict_skips_invalid_securities_without_changing_rank():
    rng = np.random.default_rng(3)
    valid = rng.random((31, 6000)) < 0.63
    valid[0:23] = False
    features = rng.integers(0, 22, size=(3, *valid.shape)).astype(np.float32)
    f = SimpleNamespace(valid=valid, features=np.moveaxis(features, 0, -1))
    rows = np.r_[np.arange(22), 29, 24, 26, 30]
    sizes = []

    def predict(x, num_threads):
        sizes.append(len(x))
        return x[:, 0] + x[:, 2] - x[:, 1]

    model = SimpleNamespace(booster_=SimpleNamespace(predict=predict))
    result = _predict(model, f, rows)
    assert len(sizes) == 1 and sizes[0] == valid[rows].sum()
    expect = dense_rank((features[0] + features[2] - features[1])[rows], valid[rows])
    np.testing.assert_array_equal(result, expect)
