from __future__ import annotations

import json
from datetime import date

import numpy as np
import pytest

from rl_quant_trading.studio.factors import panel
from rl_quant_trading.studio.holding_windows import _floor, measure, read
from rl_quant_trading.studio.markets import MARKETS, date_id, iso
from rl_quant_trading.studio.net import FeedError


def sample(n=525, m="us", start="2019-01-02", symbol=None):
    dates = np.busday_offset(start, np.arange(n), roll="forward")
    d = np.array([date_id(v) for v in dates.astype(object)])
    rows = np.column_stack((d, np.tile([100, 102, 98, 100, 10, 100], (n, 1)))).astype(float)
    return panel(MARKETS[m], rows.copy(), {symbol or ("000001.SZ" if m == "cn" else "ABCD"): rows})


@pytest.mark.parametrize("h", [5, 63])
def test_next_open_and_fixed_calendar(h):
    p = sample(n=1500)
    t = len(p.dates) - h - 1
    p.opens[t + 1, 0] = 98
    p.lows[t + 2, 0] = 88
    p.closes[-1, 0] = 105
    p.index[t + 1, 1] = 99
    p.index[-1, 4] = 103
    r = measure(p, h, 0, False, False)
    days = r["items"]
    assert all(a["day"] == b["end"] for a, b in zip(days, days[1:]))
    assert len(days) == r["count"] == (len(p.dates) - 1 - 14) // h
    assert r["status"] == {"ok": len(days)}
    assert r["sensitivity"]["phases"] == h
    x = days[0]
    assert (x["day"], x["open"], x["end"]) == tuple(iso(p.dates[k]) for k in (t, t + 1, -1))
    assert x["gap"] == pytest.approx(-0.02)
    assert x["adverse"] == r["adverse"] == pytest.approx(88 / 98 - 1, abs=1e-7)
    assert r["adverseStart"] == x["day"]
    assert x["benchmark"] == pytest.approx(103 / 99 - 1, abs=1e-7)
    cost = p.market.cost_bps / 10000
    assert x["net"] == pytest.approx(105 / 98 * (1 - cost) - 1, abs=1e-7)
    assert x["stress"] == pytest.approx(105 / 98 * (1 - cost - 0.002) - 1, abs=1e-7)
    assert r["stats"]["positive"] == r["stats"]["above"] == 1
    assert r["stats"]["medianSpread"] == pytest.approx(-cost)
    assert r["stats"]["medianStress"] == pytest.approx(-cost - 0.002)
    json.dumps(r, allow_nan=False)


def test_filters_use_only_complete_past_data():
    p = sample()
    p.opens[-5, 0] = 102
    p.highs[-5, 0] = 194
    assert measure(p, 5, 0, True, False)["items"][0]["state"] == "band"
    assert measure(p, 5, 0, False, False)["items"][0]["state"] == "ok"
    assert measure(p, 63, 0, True, False)["items"][0]["state"] == "ok"
    p.closes[-1, 0] = 99
    r = measure(p, 5, 0, False, True)
    assert r["trend"] == {"stock": False, "market": True}
    assert r["count"] == 0 and r["stats"] is None
    assert r["items"][0]["state"] == "trend"
    p.closes[-1, 0] = 100
    p.index[-1, 4] = 90
    assert measure(p, 5, 0, False, True)["items"][0]["state"] == "trend"
    p.volume[-1, 0] = 0
    with pytest.raises(FeedError):
        measure(p, 5, 0, False, True)


@pytest.mark.parametrize(("offset", "key"), [(-5, "unquoted"), (-1, "missing"), (-6, "history")])
def test_suspension_is_not_flat_or_shifted(offset, key):
    p = sample()
    original = measure(p, 5, 0, False, False)
    p.volume[offset, 0] = 0
    r = measure(p, 5, 0, False, False)
    assert [i["day"] for i in original["items"]] == [i["day"] for i in r["items"]]
    assert r["items"][0]["state"] == key
    assert "net" not in r["items"][0]
    assert sum(r["status"].values()) == len(r["items"])
    assert r["count"] == r["status"]["ok"]
    json.dumps(r, allow_nan=False)


@pytest.mark.parametrize("low", [0, np.nan])
def test_partial_path_does_not_masquerade_as_a_complete_low(low):
    p = sample()
    p.lows[-3, 0] = low
    r = measure(p, 5, 0, True, False)
    assert r["items"][0]["state"] == "ok"
    assert r["items"][0]["adverse"] is None
    assert r["paths"] == r["count"] - 1
    assert r["adverse"] == pytest.approx(-0.02)
    json.dumps(r, allow_nan=False)


def test_board_bands_and_locked_exit_are_visible():
    p = sample(m="cn")
    p.closes[-1, 0] = 90
    p.lows[-1, 0] = 81
    r = measure(p, 5, 0, True, False)
    assert r["items"][0]["state"] == "locked" and "net" not in r["items"][0]
    assert r["adverse"] == pytest.approx(-0.19)
    assert r["paths"] == r["count"] + 1
    p.opens[-5, 0] = 110
    assert measure(p, 5, 0, False, False)["items"][0]["state"] == "entry"
    for start, expected in (("2016-01-01", "entry"), ("2021-01-01", "ok")):
        p = sample(m="cn", symbol="300001.SZ", start=start)
        p.opens[-5, 0] = 110
        assert measure(p, 5, 0, False, False)["items"][0]["state"] == expected


def test_cutoff_excludes_warmup_but_does_not_discard_it():
    p = sample()
    assert _floor(20240229, 1) == 20230228
    assert _floor(20240901, 0) == 0
    r = measure(p, 5, 1, True, True)
    dates = [date.fromisoformat(i["day"]) for i in r["items"]]
    assert min(map(date_id, dates)) >= _floor(p.dates[-1], 1)
    assert r["count"] == len(dates)
    assert 50 <= len(dates) <= 53
    r = measure(p, 63, 1, True, False)
    assert r["sensitivity"]["phases"] == 0 and r["sensitivity"]["min"] is None


def test_no_mature_or_no_valid_windows():
    p = sample()
    p.volume[:-25, 0] = 0
    r = measure(p, 63, 0, True, False)
    assert r["count"] == r["paths"] == 0
    assert r["items"] == [] and r["stats"] is None
    p.volume[:-8, 0] = 0
    with pytest.raises(FeedError):
        measure(p, 63, 0, True, False)
    with pytest.raises(ValueError):
        measure(p, 3, 0, False, False)
    with pytest.raises(ValueError):
        read(None, {"rows": {"XXX": {}}}, "XXX", 5, 2, True, True)


def test_read_stops_at_price_snapshot(monkeypatch):
    p = sample()

    class Tape:
        def series(self, m, symbol):
            return p.index

    from rl_quant_trading.studio import views

    monkeypatch.setattr(views, "_price_window", lambda *a, **kw: (p.index, "local"))
    state = {
        "rows": {"AA": {}},
        "asOf": iso(p.dates[-5]),
        "market": "us",
        "index": {"name": "base"},
        "id": 24,
    }
    r = read(Tape(), state, "AA", 5, 0, True, False)
    assert r["last"] == r["cutoff"] == r["items"][0]["end"] == state["asOf"]
    assert r["id"] == 24 and r["source"] == "local"
    p.index[-5, 4] = np.nan
    with pytest.raises(FeedError):
        read(Tape(), state, "AA", 5, 0, True, False)
