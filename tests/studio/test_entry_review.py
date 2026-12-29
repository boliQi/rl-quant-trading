"""Synthetic fills and shifted masks for the timing and rank depth experiment."""

from datetime import date, timedelta
from types import SimpleNamespace

import numpy as np
import pytest

from rl_quant_trading.studio import entry_review as entry, long_range as lr
from rl_quant_trading.studio.markets import MARKETS, date_id
from rl_quant_trading.studio.timing import STRESS


def setup(n=20):
    prices = np.full((n, 20), 10.0)
    panel = SimpleNamespace(
        market=MARKETS["us"],
        symbols=[f"TEST{i}" for i in range(20)],
        opens=prices.copy(),
        closes=prices.copy(),
        index=np.full((n, 7), 10.0),
        dates=np.array([date_id(date(2025, 1, 1) + timedelta(days=i)) for i in range(n)]),
        constraints=None,
    )
    signals = lr.Signals.empty(n)
    signals.ready[:] = True
    signals.count[:] = 20
    signals.top["blend"][:] = np.arange(10)
    signals.reserve = np.tile(np.arange(10, 20), (n, 1))
    signals.atr = {"blend": np.full((n, 10), 0.1)}
    return panel, signals


def test_selection_only_uses_the_first_session_and_four_controls_have_identical_sizes():
    p, s = setup()
    p.opens[1, :5] = [10, 10.5, 11, 9, 9.5]
    p.closes[1, :5] = [11, 10, 9.9, 8, 9]
    r = entry.orders(p, s, 0, 5)
    assert r["window"].tolist() == [0, 4]
    assert r["ceiling"].tolist() == [0, 3, 4]
    assert r["confirm"].tolist() == [1, 2]
    assert r["second"].tolist() == [5, 6, 7, 8, 9]
    assert r["third"].tolist() == [10, 11, 12, 13, 14]
    assert r["fourth"].tolist() == [15, 16, 17, 18, 19]
    assert r["leader"].tolist() == [0]
    masks = [r[key] for key in ("confirm", *entry.SHIFTS)]
    assert all(len(row) == 2 for row in masks)
    assert np.bincount(np.concatenate(masks)).tolist() == [2] * 5
    p.opens[2:] *= 0.25
    p.closes[2:] *= 10
    after = entry.orders(p, s, 0, 5)
    for name in entry.ARMS:
        np.testing.assert_array_equal(r[name], after[name])


@pytest.mark.parametrize("h", [5, 63])
def test_only_one_late_open_is_used_and_the_original_end_is_preserved(h):
    p, s = setup(h + 2)
    p.opens[2] = 20
    p.closes[h] = 12
    p.closes[h + 1] = 500
    row = entry.phase(p, s, lr.TradingBands(p), h, 0)
    assert row["cycles"] == 1 and row["end"] == lr.iso(p.dates[h])
    half = (p.market.cost_bps / 10000 + STRESS) / 2
    cost = (1 - half) / (1 + half)
    for name in entry.ARMS:
        value = row["arms"][name]
        assert value["annual"] is None
        assert value["stressedNet"] == pytest.approx(
            cost * 12 / (20 if name in entry.DELAYED else 10) - 1
        )
        assert value["entered"] == (1 if name == "leader" else 5)
    out = entry.summarize([row])
    assert not out["annualized"]
    assert out["matched"] == pytest.approx(0.0)
    assert out["arms"]["later"]["fill"] == 1


def test_accounts_do_not_discard_suspended_names_while_waiting_a_day():
    p, s = setup(11)
    p.closes[5, 0] = np.nan
    p.closes[6, 0] = 11
    # The suspended stock drops out at the next signal.
    s.top["blend"][5, 0], s.reserve[5, -1] = 19, 0
    p.closes[10, 19] = np.nan
    v = entry.phase(p, s, lr.TradingBands(p), 5, 0)
    for arm in ("later", "confirm"):
        a = v["arms"][arm]
        assert a["entered"] == 10 and a["locked"] == 1
        assert a["hardNet"] < 0 < a["stressedNet"]


def test_open_only_fill_uses_its_own_price_until_a_close_and_is_still_locked():
    p, _ = setup(6)
    bands = lr.TradingBands(p)
    p.opens[1, 0] = 15
    p.closes[1:3, 0] = np.nan
    p.closes[3, 0] = 20
    book = lr.Account(0.002)
    path, _ = book.step(p, bands, 0, 2, np.array([0]), 1.0, picks=1)
    np.testing.assert_allclose(path, np.full(2, 1 / 1.001))
    assert book.stale == 2 and 0 in book.locked
    assert np.isnan(p.closes[1, 0])
    next_path, _ = book.step(p, bands, 2, 1, None, 0.0)
    assert next_path[0] == pytest.approx(20 / 15 * 0.999 / 1.001)
    assert not book.locked


def test_direct_and_window_exactly_reproduce_five_slot_reference():
    p, s = setup(406)
    p.opens[1::4, 0] = 7.5
    p.opens[5::6, 1] = 11.5
    p.opens[8::11, 2] = np.nan
    p.closes[10::9, 4] = np.nan
    s.ready[~np.isfinite(p.closes).all(axis=1)] = False
    bands = lr.TradingBands(p)
    out = entry.compare(p, {5: s}, "wide")
    for offset, r in enumerate(out["5"]):
        for k in ["direct", "window"]:
            base = lr.run_phase(
                p, s, 5, offset, None, bands, arms=("blend",), conditional=k == "window", picks=5
            )
            ref = base["stats"]["blend"]
            assert r["arms"][k]["stress"] == pytest.approx(ref["stressAnnual"])
            assert r["arms"][k]["drawdown"] == pytest.approx(ref["drawdown"])
            assert r["arms"][k]["entered"] == ref["entries"]
            assert r["arms"][k]["locked"] == ref["unresolved"]


def test_missing_duplicate_and_unready_ranks_do_not_turn_into_orders():
    p, s = setup()
    s.ready[0] = False
    assert all(v is None for v in entry.orders(p, s, 0, 5).values())
    s.reserve[1, 0] = 9
    with pytest.raises(ValueError, match="重复"):
        entry.compare(p, {5: s}, "wide")
    s.reserve = None
    with pytest.raises(ValueError, match="重新生成"):
        entry.compare(p, {5: s}, "wide")
