"""Synthetic checks for ex-date pricing, matched windows and missing fund observations."""

from datetime import date, datetime, time

import numpy as np
import pytest

from rl_quant_trading.studio import fund_comparison as fc
from rl_quant_trading.studio.long_range import annual
from rl_quant_trading.studio.markets import MARKETS
from rl_quant_trading.studio.net import FeedError
from rl_quant_trading.studio.timing import STRESS


def source():
    days = ["2023-12-29", "2024-01-02", "2024-01-03", "2024-12-31", "2025-01-02"]
    local = MARKETS["us"].tz
    ticks = [
        int(datetime.combine(date.fromisoformat(d), time(9, 30), local).timestamp()) for d in days
    ]
    close = [100, 96, 100, 108, 110]
    data = {
        "meta": {"symbol": "SPY", "currency": "USD", "dataGranularity": "1d"},
        "timestamp": ticks,
        "indicators": {
            "quote": [
                {
                    "open": [100, 95, 98, 107, 109],
                    "high": [101, 98, 101, 109, 112],
                    "low": [99, 94, 98, 105, 107],
                    "close": close,
                    "volume": [30] * 5,
                }
            ],
            "adjclose": [{"adjclose": [96, 96, 100, 108, 110]}],
        },
        "events": {"dividends": {"a": {"date": ticks[1], "amount": 4}}},
    }
    return {"chart": {"result": [data]}}


def checked(raw=None):
    return fc.checked_fund(raw or source(), MARKETS["us"], date(2024, 12, 31))


def test_no_distribution_on_purchase_date_and_exactly_one_round_trip():
    bars, events = checked()
    assert len(bars) == 4 and events == ["2024-01-02"]
    gross = 108 / 95
    fee = 0.0015
    fund = fc.annualized_fund(bars[1], bars[-1], 368, fee)
    assert fund["free"] == pytest.approx(annual(gross, 368))
    assert fund["raw"] == fund["adjusted"]
    half = (fee + STRESS) / 2
    assert fund["stress"] == pytest.approx(annual(gross * (1 - half) / (1 + half), 368))
    assert fund["stress"] < fund["adjusted"] < fund["free"]
    before = fc.annualized_fund(bars[0], bars[-1], 368, fee)
    assert before["free"] == pytest.approx(annual(108 / 96, 368))
    assert before["adjusted"] > before["raw"]


@pytest.mark.parametrize(
    "field,value", [("symbol", "SPX"), ("currency", "CNY"), ("dataGranularity", "1wk")]
)
def test_mismatched_fund_rejected(field, value):
    raw = source()
    raw["chart"]["result"][0]["meta"][field] = value
    with pytest.raises(FeedError):
        checked(raw)


@pytest.mark.parametrize(
    "tag", ["split", "unknown", "duplicate", "missing", "amount", "unexplained"]
)
def test_unverified_adjustments_fail_closed(tag):
    raw = source()
    data = raw["chart"]["result"][0]
    events = data["events"]
    if tag == "split":
        events["splits"] = {"z": {}}
    elif tag == "unknown":
        events["dividends"]["a"]["date"] += 86400 * 3
    elif tag == "duplicate":
        events["dividends"]["b"] = events["dividends"]["a"]
    elif tag == "missing":
        events.clear()
    elif tag == "amount":
        events["dividends"]["a"]["amount"] = 3.5
    else:
        data["indicators"]["adjclose"][0]["adjclose"][2] = 92
    with pytest.raises(FeedError):
        checked(raw)


def sample():
    bars, _ = checked()
    phase = {
        "start": "2023-12-29",
        "end": "2024-12-31",
        "days": 368,
        "cycles": 1,
        "stats": {
            "hold": {"annual": 0.01},
            "index": {"annual": 0.02},
            "blend": {"annual": 0.16, "stressAnnual": 0.15, "hardAnnual": 0},
            "rolling": {"annual": 0.08, "stressAnnual": 0.07, "hardAnnual": 0.065},
        },
    }
    return bars[:, 0].astype(int), [phase], bars


def test_interior_gap_does_not_change_the_matched_denominator_or_returns():
    dates, phases, bars = sample()
    result = fc.compare(dates, phases, bars, 0.0015)
    assert fc.compare(dates, phases, bars[[0, 1, 3]], 0.0015) == result
    assert result["pairs"][0]["entry"] == "2024-01-02"
    assert result["methods"]["blend"]["beats"] == 1
    assert result["methods"]["blend"]["beatsHard"] == 0
    assert result["methods"]["rolling"]["beats"] == 0
    assert result["methods"]["blend"]["edge"] == pytest.approx(0.15 - result["fund"]["stress"])


@pytest.mark.parametrize("missing,day", [(1, "2024-01-02"), (3, "2024-12-31")])
def test_missing_purchase_or_sale_removes_entire_pair_without_moving_trade(missing, day):
    dates, phases, bars = sample()
    result = fc.compare(dates, phases, np.delete(bars, missing, axis=0), 0.0015)
    assert result["excluded"][0]["missing"] == [day]
    assert result["pairs"] == []
    assert "methods" not in result


def test_invalid_calendar_or_insufficient_history_does_not_produce_annual_returns():
    dates, phases, bars = sample()
    phases[0]["days"] = 366
    with pytest.raises(ValueError, match="配对日期"):
        fc.compare(dates, phases, bars, 0.0015)
    phases[0].update(end="2024-01-03", days=5)
    assert fc.compare(dates, phases, bars, 0.0015)["excluded"][0]["short"]
