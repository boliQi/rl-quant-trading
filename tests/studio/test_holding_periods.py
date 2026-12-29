from dataclasses import replace

import numpy as np
import pytest
from rl_quant_trading.studio import holding_periods as study, long_range as lr
from rl_quant_trading.studio.markets import iso
from test_experiments import sample


def mock_forecast(p):
    s = lr.Signals.empty(len(p.dates))
    s.ready[400:-5] = True
    s.top["blend"][:] = np.arange(10)
    return s


@pytest.mark.parametrize("h", [5, 63])
def test_matched_bounds_and_no_valuation_after_last_joint_window(h):
    p = sample()
    s = mock_forecast(p)
    periods = study.INTERVALS[h]

    def replay():
        return study.paired(p, s, "full", h, 5, lr.TradingBands(p))

    rows = replay()
    assert len(rows) == periods[-1]
    for i, r in enumerate(rows):
        start = i + 400
        end = start + ((len(p.dates) - 1 - start) // periods[-1]) * periods[-1]
        assert r["entry"] == iso(p.dates[start + 1]) and r["end"] == iso(p.dates[end])
        assert r["hold"] == pytest.approx(
            lr.annual(p.index[end, 4] / p.index[start + 1, 1], r["days"]), abs=1e-6
        )
        for k, b in r["methods"].items():
            assert b["cycles"] == b["active"] == (end - start) // int(k)
    # Price changes outside the first aligned window cannot change that result.
    cutoff = (len(p.dates) - 1 - 400) // periods[-1] * periods[-1] + 401
    assert cutoff < len(p.dates)
    p.closes[cutoff:] *= 2.0
    assert replay()[0] == rows[0]


def test_subyear_paths_are_never_displayed_as_annual():
    p = sample()
    s = mock_forecast(p)
    s.ready[:-180] = False
    with pytest.raises(ValueError, match="短于一年"):
        study.paired(p, s, "full", 5, 10, lr.TradingBands(p))
    with pytest.raises(ValueError, match="没有覆盖"):
        study.paired(p, s, "full", 63, 10, lr.TradingBands(p))


def test_paired_summary_uses_original_cost_and_is_cancellable():
    p = sample()
    s = mock_forecast(p)
    bands = lr.TradingBands(p)
    rows = study.paired(p, s, "full", 5, 5, bands)
    stats = study.summarize({"5": {"five": rows}})["5"]["five"]
    assert stats["count"] == 20 and stats["methods"]["5"]["difference"] == 0
    diffs = [r["methods"]["20"]["stressAnnual"] - r["methods"]["5"]["stressAnnual"] for r in rows]
    assert stats["methods"]["20"]["difference"] == pytest.approx(np.median(diffs))
    with pytest.raises(ValueError):
        study.summarize({"5": {"five": rows[:19]}})

    def stop():
        raise RuntimeError("cancelled")

    with pytest.raises(RuntimeError, match="cancelled"):
        study.paired(p, s, "full", 5, 5, bands, check=stop)


def test_fee_decomposition_replays_zero_fees_and_compares_same_overnight_gaps():
    p = sample()
    s = mock_forecast(p)
    p.market = replace(p.market, cost_bps=0)
    # Even a zero base fee still pays the extra stress charge.
    p.index[:, 1] = p.index[:, 4]
    rows = study.paired(p, s, "full", 5, 5, lr.TradingBands(p))
    for row in rows:
        for case in row["methods"].values():
            assert case["grossAnnual"] == case["annual"]
    stats = study.summarize({"5": {"five": rows}})["5"]["five"]
    effect = stats["methods"]["20"]["effects"]
    assert effect["total"] == pytest.approx(effect["fees"] + effect["marketGaps"] + effect["other"])
    assert effect["fees"] > 0
    assert all(v == 0 for v in stats["methods"]["5"]["effects"].values())
    # Removing the gap between each close and the following open makes all
    # synchronized index paths agree on the same annualized return.
    p.index[1:, 1] = p.index[:-1, 4]
    rows = study.paired(p, s, "full", 5, 5, lr.TradingBands(p))
    neutral = study.summarize({"5": {"five": rows}})["5"]["five"]["methods"]["20"]["effects"]
    assert neutral["marketGaps"] == pytest.approx(0, abs=2e-6)
