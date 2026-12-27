"""Coverage in the screener must agree with the chart and must never promote an inactive stock."""

from datetime import date

import numpy as np
import pandas as pd
import pytest

from rl_quant_trading.studio import depth, retired, watch_rules
from rl_quant_trading.studio.markets import MARKETS, iso
from rl_quant_trading.studio.store import Store
from rl_quant_trading.studio.views import chart_bundle


def bars():
    days = pd.bdate_range(end="2024-02-29", periods=1590).strftime("%Y%m%d").astype(int)
    return np.column_stack((days, *[np.full(len(days), v) for v in (10, 11, 9, 10, 300, 10)]))


def test_calendar_returns_have_minimum_observations_and_lag_guards():
    a = bars()
    a[-100, 6] = 15
    a[-1, 6] = 12
    values = depth.profile(a, "yahoo+quote")
    assert values["historyEnd"] == 20240229 and values["historyDays"] == len(a)
    assert values["r1y"] == pytest.approx(0.2)
    assert values["dd1y"] == pytest.approx(-1 / 3, abs=1e-6)
    for n in (3, 5):
        assert (1 + values[f"r{n}y"]) ** n == pytest.approx(1.2, abs=0.001)
    assert "r1y" not in depth.profile(a[1::2], "yahoo")
    assert "r1y" not in depth.profile(a[(a[:, 0] < 20230201) | (a[:, 0] > 20230305)], "yahoo")
    a[-4, 6] = 100
    assert "r1y" not in depth.profile(a, "em")
    assert "r5y" not in depth.profile(a, "em")


def test_archive_windows_follow_charts_and_invalidate_on_source_changes(store):
    archive = Store(store.root / "history")
    a = bars()
    day = date(2024, 2, 29)
    q = {"date": str(day), "price": 10, "amount": 200}
    rows = {
        "AA": {"quote": q, "listed": iso(a[48, 0])},
        "BB": {"quote": {**q, "amount": 0}},
        "CC": {"quote": q},
    }
    store.write_bars("us", "AA", "em", a[-666:])
    store.write_bars("us", MARKETS["us"].benchmark, "em", a)
    meta = {"AA": store.bar_info("us")["AA"]}
    archive.write_bars("us", "AA", "yahoo", a)
    archive.write_bars("idle_us", "BB", "yahoo", a[:-16])
    archive.write_bars("idle_us", "CC", "yahoo", a[:-16])

    def get():
        return depth.screen(store, "us", day, rows, {"AA": a[-666:]}, meta, lambda: None)

    first = get()
    assert first == get()
    assert first["AA"]["historyDays"] == len(a) - 48
    assert first["AA"]["historyFeed"] == "Yahoo Finance"
    assert first["BB"]["historyEnd"] == int(a[-17, 0])
    assert "CC" not in first
    data = {"bars": meta, "market": "us", "rows": rows, "asOf": str(day)}
    for key in ("AA", "BB"):
        data_rows, source = chart_bundle(store, data, key, full=True)
        assert len(data_rows) == first[key]["historyDays"]
        assert iso(first[key]["historyStart"]) == data_rows[0][0]
        assert source == first[key]["historyFeed"]
    rows["BB"]["quote"]["price"] = 15
    assert "BB" not in get()
    archive.write_bars("us", "AA", "yahoo", a[:-1])
    # A newer chart is never overwritten by an older alternative source.
    assert get()["AA"]["historyDays"] == len(a) - 48
    alt = a.copy()
    alt[-12, 6] = 20
    archive.write_bars("us", "AA", "tencent", alt)
    assert get()["AA"]["historyDays"] == 666


def test_paired_exports_preserve_nominal_and_adjusted_units():
    a = bars()[-100:]
    code = "sz.000001"
    prices = pd.DataFrame(
        {
            "date": [iso(x) for x in a[:, 0]],
            "code": code,
            "open": 10,
            "high": 11,
            "low": 9,
            "close": 10,
            "volume": 300,
            "amount": 3000,
            "adjustflag": "3",
            "tradestatus": "1",
            "isST": "0",
            "pctChg": "0.00",
        }
    )
    adjusted = prices.assign(open=40, high=44, low=36, close=40, adjustflag="1")
    checks = (code, date.fromisoformat(prices.date.iloc[0]), date(2024, 2, 29), 10, a[-60:])
    combined = retired.paired_bars(adjusted, prices, *checks)
    assert np.array_equal(combined[:, 4], a[:, 4]) and np.all(combined[:, 6] == 40)
    for bad in [prices.assign(volume=200), prices.assign(pctChg=1), prices.assign(adjustflag="1")]:
        with pytest.raises(ValueError):
            retired.paired_bars(adjusted, bad, *checks)


def test_saved_screens_keep_older_format_but_reject_unknown_filters():
    preset = {k: v[0] for k, v in watch_rules.CHOICES.items()}
    preset.update(dict.fromkeys(watch_rules.TOGGLES, False))
    preset.update(dict.fromkeys(watch_rules.TEXT | watch_rules.NUMBERS.keys(), ""))
    del preset["exclusion"], preset["depth"]
    assert watch_rules.criteria(preset, "hk")["depth"] == ""
    updated = watch_rules.criteria(
        {**preset, "view": "历史覆盖", "scope": "unrated", "depth": "old", "sort": "historyDays"},
        "hk",
    )
    assert updated["exclusion"] == ""
    with pytest.raises(ValueError):
        watch_rules.criteria({**updated, "depth": "*"}, "cn")
