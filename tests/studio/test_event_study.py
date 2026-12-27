"""The retrospective display is date anchored, descriptive and independent of scoring."""

from collections import Counter

import numpy as np
import pandas as pd
import pytest

from rl_quant_trading.studio import disclosures, event_study as event
from rl_quant_trading.studio.markets import MARKETS, iso
from rl_quant_trading.studio.store import Store


def daily(n=100):
    dates = pd.bdate_range("2021-03-01", periods=n).strftime("%Y%m%d").astype(int)
    return np.column_stack([dates, *[np.full(n, x) for x in (50, 55, 45, 50, 100, 50)]])


def test_multiple_same_day_forms_and_overlapping_intervals_are_not_summed():
    assert event.category("cn", [{"net": 500}, {"net": -100}]) == "mixed"
    assert event.category("cn", [{"net": 500}, {"net": None}]) is None
    assert event.category("hk", [{"delta": 0}]) == "mixed"
    assert event.category("us", [{"side": "P"}, {"side": "P"}]) == "plus"
    assert event.category("us", [{"side": "S"}, {"side": "P"}]) == "mixed"


def test_horizon_counts_sessions_from_second_subsequent_close():
    index = daily()
    candles = daily()
    candles[1, 6] = 61
    candles[7, 6] = 55
    candles[65, 6] = 45
    index[7, 4] = 52
    events = [(int(index[0, 0]), "plus"), (19901212, "plus"), (int(index[-3, 0]), "minus")]
    (h, reasons, x, y), (long, _, a, b) = list(event.reactions(index, candles, events))
    assert (h, long) == (5, 63)
    assert list(reasons) == ["ok", "before", "pending"]
    assert x[0] == pytest.approx(0.1) and y[0] == pytest.approx(0.06)
    assert a[0] == pytest.approx(-0.1) and b[0] == pytest.approx(-0.1)
    # Information after exit must not change either observation.
    candles[66:, 6] = 5000
    for _, status, move, _ in event.reactions(index, candles, events):
        assert status[0] == "ok" and abs(move[0]) == pytest.approx(0.1)


def test_no_exit_no_forward_fill_and_any_jump_is_visible():
    idx = daily()
    c = idx.copy()
    events = [(int(idx[0, 0]), "plus")]
    for bad, reason in [
        (None, "missing"),
        (np.delete(c, 2, axis=0), "missing"),
        (np.delete(c, 7, axis=0), "missingEnd"),
    ]:
        _, status, r, _ = next(event.reactions(idx, bad, events))
        assert status[0] == reason and np.isnan(r[0])
    c[4, 6] = 999
    _, status, r, _ = next(event.reactions(idx, c, events))
    assert status[0] == "jump" and np.isnan(r[0])


def test_daily_median_not_weighted_by_number_of_companies():
    panel = {20210101 + i: [(0.04, 0.03)] for i in range(12)}
    panel[20210101] = [(-0.5, -0.4)] * 1000
    stats = event.table(panel, Counter(ok=1011))["summary"]
    assert stats["median"] == 0.04 and stats["days"] == 12 and stats["count"] == 1011
    assert stats["beat"] == pytest.approx(11 / 12)
    other = {d: [(0.01, 0)] for d in panel if d != 20210101}
    other[20210202] = [(0.9, 0.8)]
    diff = event.contrast(panel, other)
    assert diff["summary"]["days"] == 11
    assert diff["summary"]["gap"] == pytest.approx(0.03)
    assert diff["years"]["2021"]["win"] == 1
    assert event.contrast({20210101: [(0, 0)]}, other)["summary"] == {"days": 0}


def test_pinned_disclosure_sheet_filters_reused_codes(store):
    raw = daily()
    symbol = "600001.SH"
    tape = Store(store.root / "history")
    tape.write_bars("bench_cn", MARKETS["cn"].benchmark, "idx", raw)
    store.write_bars("cn", symbol, "em", raw)
    events = {iso(row[0]): {symbol: [{"net": 123}]} for row in raw[:20]}
    disclosures.write(store, "cn", events)
    as_of = iso(raw[-1, 0])
    snap = {
        "market": "cn",
        "created": "2021-07-20T12:00:00+00:00",
        "asOf": as_of,
        "bars": store.bar_info("cn"),
        "windows": {
            symbol: {
                "historyDays": 98,
                "historyStart": int(raw[2, 0]),
                "historyEnd": int(raw[-1, 0]),
            }
        },
        "rows": {symbol: {"name": "公司", "listed": iso(raw[2, 0]), "quote": {"price": 50}}},
        "disclosures": disclosures.describe(store, "cn", as_of),
    }
    store.publish(snap, [])
    disclosures.write(store, "cn", {iso(raw[10, 0]): {symbol: [{"net": -10}]}})
    study = event.compute(store, tape, "cn")
    assert study["records"] == 20 and study["unmatched"] == 2
    assert study["windows"]["5"]["plus"]["summary"]["count"] == 18
    assert study["windows"]["63"]["minus"]["summary"]["count"] == 0
    assert store.get(event.KEY, "cn") == study
    assert "paired" not in store.latest("cn")
