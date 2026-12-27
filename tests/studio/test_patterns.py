from types import SimpleNamespace

import numpy as np
import pytest

from rl_quant_trading.studio.markets import MARKETS

from rl_quant_trading.studio.patterns import RULES, snapshot, valid_selection
from rl_quant_trading.studio.watch_rules import criteria, CHOICES, TEXT, NUMBERS, TOGGLES


def panel():
    c = np.column_stack(
        [np.arange(1, 71), np.arange(70, 0, -1), np.full(70, 14), np.full(70, 65)]
    ).astype(float)
    v = np.full_like(c, 100)
    v[-1] = (150, 200, 50, 120)
    c[-1, 3] = 72
    return SimpleNamespace(
        closes=c,
        volume=v,
        highs=c + 1,
        lows=c - 0.5,
        dates=np.char.replace(
            np.busday_offset("2026-06-01", np.arange(70)).astype(str), "-", ""
        ).astype(int),
        market=MARKETS["us"],
        index=np.full((70, 7), 100),
        symbols=list("ABCD"),
    )


def test_patterns_are_independent_of_split_scale_and_unit_of_volume():
    p = panel()
    found = snapshot(p)
    assert set(found["A"]["patterns"]) == {
        "bull",
        "rise3",
        "vUp",
        "vHigh",
        "hi20",
        "hi63",
        "beat5",
        "beat63",
    }
    assert set(found["B"]["patterns"]) == {"bear", "fall3", "vDown", "vHigh", "lo20", "lo63"}
    assert found["B"]["streak"] == -63 and found["A"]["streak"] == 63
    assert found["C"]["patterns"] == ["vLow"] and found["C"]["streak"] == 0
    assert "maUp" in found["D"]["patterns"]
    assert found["A"]["volRatio"] == 1.5
    assert found["A"]["gap5"] == pytest.approx(70 / 68 - 1, abs=0.000001)
    assert found["A"]["amplitude"] == pytest.approx(1.5 / 69, abs=0.000001)
    p.volume *= 20
    p.closes *= 0.5
    p.highs *= 0.5
    p.lows *= 0.5
    assert snapshot(p) == found
    p.closes[-1, 3] = 30
    assert "maDown" in snapshot(p)["D"]["patterns"]


def test_void_sessions_never_qualify_a_ticker():
    p = panel()
    p.volume[-3, 0] = 0
    p.closes[-1, 1] = np.nan
    p.volume[-1, 2] = 0
    p.closes[-21, 3] = np.nan
    found = snapshot(p)
    assert sorted(found) == ["A", "D"]
    assert not found["A"]["patterns"] and found["A"]["streak"] == 1
    assert "volRatio" not in found["A"] and "gap20" not in found["A"]
    assert "maUp" not in found["D"]["patterns"]
    assert "hi20" not in found["D"]["patterns"]
    assert "beat5" in found["D"]["patterns"]
    p.index[-2, 4] = 0
    assert "beat5" not in snapshot(p)["D"]["patterns"]


def test_short_session_has_no_daily_volume_signal_and_does_not_distort_next_day():
    p = panel()
    p.dates[-1] = 20261224
    found = snapshot(p)
    assert all("volRatio" not in f for f in found.values())
    assert "vUp" not in found["A"]["patterns"] and "hi20" in found["A"]["patterns"]
    p.dates[-2:] = [20261224, 20261228]
    p.volume[-2, 0] = 9999
    assert snapshot(p)["A"]["volRatio"] == 1.5


def test_old_custom_filters_survive_and_rules_are_bounded():
    raw = (
        {k: v[0] for k, v in CHOICES.items()}
        | dict.fromkeys(TEXT | NUMBERS.keys(), "")
        | dict.fromkeys(TOGGLES, False)
    )
    del raw["anyPattern"], raw["chartRules"]
    assert criteria(raw, "cn")["chartRules"] == ""
    all_signals = ",".join(sorted(RULES))
    assert (
        criteria({**raw, "chartRules": all_signals, "view": "技术选股", "sort": "gap5"}, "cn")[
            "chartRules"
        ]
        == all_signals
    )
    for x in ("cross", None, 1, "hi20,hi20", "vUp,maUp,", ["vUp"]):
        assert not valid_selection(x)
        with pytest.raises(ValueError):
            criteria({**raw, "chartRules": x}, "hk")
