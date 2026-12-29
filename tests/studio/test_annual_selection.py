"""Calendar selection is an offline sensitivity test, never a live plan override."""

from copy import deepcopy

import numpy as np
import pytest
from fixtures_market import histories

from rl_quant_trading.studio import annual_selection as annual
from rl_quant_trading.studio.factors import panel
from rl_quant_trading.studio.long_range import Signals
from rl_quant_trading.studio.markets import MARKETS


def fixture(sessions):
    mk = MARKETS["us"]
    data = histories("us", 22, sessions)
    p = panel(mk, data.pop(mk.benchmark), data)
    signals = Signals.empty(len(p.dates))
    signals.ready[:] = True
    signals.count[:] = 22
    for key in signals.top:
        signals.top[key][:] = np.arange(10)
    signals.atr = {k: np.full(v.shape, 0.025) for k, v in signals.top.items()}
    return p, signals


def test_ties_prefer_blend_and_post_cutoff_changes_cannot_change_selection():
    p, s = fixture(1350)
    reference = annual.decisions(p, s, 63)
    first = min(reference)
    assert reference[first]["method"] == "blend"
    assert reference[first]["through"] < f"{first}-01-01"
    cutoff = np.searchsorted(p.dates, first * 10000 + 101)
    # An unexpired forecast before the turn of the year must never influence the pick.
    s.top["momentum"][cutoff - 62 :] = np.arange(10, 20)
    p.closes[cutoff:, 0:10] *= 0.1
    p.opens[cutoff:, 10:20] *= 0.1
    changed = annual.decisions(p, s, 63)
    assert reference[first] == changed[first]
    assert first >= int(p.dates[0] // 10000) + 4


def test_paused_strategy_stays_in_cash_and_windows_are_identical():
    p, s = fixture(700)
    schedule = {
        y: {"method": "blend", "active": False, "through": f"{y - 1}-12-31"} for y in (2025, 2026)
    }
    assert not annual.replay(p, s, {}, 5, "wide")
    result = annual.replay(p, s, schedule, 5, "wide")
    for phases in result.values():
        assert len(phases) == 5
        for row in phases:
            methods = row["methods"]
            assert methods["blend"] == methods["annual"]
            assert methods["paused"]["active"] == 0
            assert methods["paused"]["stressAnnual"] == 0
            assert row["start"] >= "2025-01-01"


def test_crossing_new_year_does_not_change_earlier_signal_and_bad_timestamps_are_rejected():
    p, s = fixture(700)
    s.top["rule"][:] = np.arange(10, 20)
    schedule = {
        2025: {"method": "rule", "active": False, "through": "2024-12-31"},
        2026: {"method": "blend", "active": True, "through": "2025-12-31"},
    }
    which = annual.apply_decisions(p, s, schedule)
    cutoff = np.searchsorted(p.dates, 20260101)
    mode = which["annual"]
    assert mode.top["annual"][cutoff - 1].tolist() == list(range(10, 20))
    assert mode.top["annual"][cutoff].tolist() == list(range(10))
    assert not which["paused"].ready[cutoff - 1] and which["paused"].ready[cutoff]
    assert not which["annual"].ready[0]
    broken = deepcopy(schedule)
    broken[2026]["through"] = "2026-01-02"
    with pytest.raises(ValueError, match="时间"):
        annual.apply_decisions(p, s, broken)


def test_remove_highest_relative_year_on_both_returns_and_index():
    score = annual.omit_peak([0.25, 0.11, -0.01], [0.30, 0.05, -0.25], [2001, 2002, 2003])
    assert score["peak"] == 2003
    assert score["rest"] == pytest.approx((1.25 * 1.11) ** 0.5 - 1)
    assert score["restHold"] == pytest.approx((1.30 * 1.05) ** 0.5 - 1)
    with pytest.raises(ValueError):
        annual.omit_peak([0.25, 0.11], [0.05, -0.25], [2001, 2002])
    with pytest.raises(ValueError):
        annual.omit_peak([0.25, 0.11, -1], [0.30, 0.05, -0.25], [2001, 2002, 2003])


def test_calendar_sensitivity_keeps_only_whole_years_common_to_all_starts():
    p, s = fixture(1660)
    result = annual.complete_years(p, s)
    assert len(result["phases"]) == 63
    assert result["cost"] == p.market.cost_bps + 20
    assert len(result["years"]) >= 3
    for row in result["phases"]:
        assert list(row["calendar"]) == result["years"]
        assert int(row["start"][:4]) < min(result["years"])
        assert int(row["end"][:4]) > max(result["years"])
        for m in row["methods"].values():
            assert m["peak"] in result["years"]

    def cancel():
        raise RuntimeError("stop")

    with pytest.raises(RuntimeError, match="stop"):
        annual.complete_years(p, s, check=cancel)
