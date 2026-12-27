"""Cross-sectional return windows are for browsing current industries only."""

from types import SimpleNamespace

import numpy as np
import pytest

from fixtures_market import histories
from rl_quant_trading.studio import rotation
from rl_quant_trading.studio.factors import panel
from rl_quant_trading.studio.markets import MARKETS, iso
from rl_quant_trading.studio.store import Store


def prepared(n=800):
    market = MARKETS["us"]
    series = histories("us", 8, sessions=n)
    return panel(market, series[market.benchmark], series)


def state(p):
    return {"id": 13, "asOf": iso(p.dates[-1]), "rotation": rotation.prepare(p)}


def test_non_overlapping_windows_and_exact_endpoints(tmp_path):
    p = prepared()
    p.closes[:, 0] = np.arange(len(p.dates)) + 1
    snap = state(p)
    store = Store(tmp_path)
    store.put("test-rotation", "us", snap)
    frozen = store.get("test-rotation", "us")
    for n in rotation.SPANS:
        observed = rotation.read(frozen, n)
        assert observed["id"] == 13
        data = observed["data"]
        assert len(data["dates"]) == 13
        assert data["dates"][-1] == snap["asOf"]
        assert data["dates"][0] == iso(p.dates[-(12 * n + 1)])
        assert data["benchmark"][-1] == pytest.approx(
            p.index[-1, 4] / p.index[-1 - n, 4] - 1, abs=1e-6
        )
        values = data["changes"][p.symbols[0]]
        assert values[-1] == pytest.approx(800 / (800 - n) - 1, abs=1e-6)
        assert values[-2] == pytest.approx((800 - n) / (800 - 2 * n) - 1, abs=1e-6)


def test_halts_and_missing_endpoints_are_never_flat_returns():
    p = prepared(310)
    p.closes[-1, 0] = np.nan
    p.closes[-21, 1] = np.nan
    p.closes[-9:-5, 2] = np.nan
    p.closes[-8:-5, 3] = np.nan
    p.closes[-1, 4] = 0
    r = rotation.read(state(p), 20)["data"]["changes"]
    assert all(r[p.symbols[i]][-1] is None for i in (0, 1, 2, 4))
    assert np.isfinite(r[p.symbols[3]][-1])
    assert r[p.symbols[1]][-2] is None
    assert len(rotation.read(state(p), 63)["data"]["benchmark"]) == 4


def test_untrusted_horizons_and_misaligned_dates():
    for bad in [0, True, 63.0, 252, "20"]:
        with pytest.raises(ValueError):
            rotation.read({}, bad)
    assert rotation.read({"id": 1}, 5)["data"] is None
    p = prepared()
    with pytest.raises(ValueError):
        rotation.read({**state(p), "asOf": "2000-01-04"}, 5)
    x = SimpleNamespace(
        dates=p.dates[-20:], closes=p.closes[-20:], symbols=p.symbols, index=p.index[-20:]
    )
    assert rotation.read(state(x), 20)["data"] is None
