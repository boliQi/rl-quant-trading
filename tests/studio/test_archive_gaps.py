from datetime import date, timedelta
from types import SimpleNamespace

import numpy as np
import pytest

from rl_quant_trading.studio import history_sources as hist, library, tail_verify
from rl_quant_trading.studio.__main__ import desktop_threads
from rl_quant_trading.studio.net import Client, FeedError
from rl_quant_trading.studio.store import Store


def bars(n):
    days = [int((date(2026, 10, 1) + timedelta(i)).strftime("%Y%m%d")) for i in range(n)]
    close = np.arange(n, dtype=float) + 50
    return np.column_stack((days, close - 1, close + 2, close - 2, close, close + 5000, close / 2))


def example():
    x = bars(40)
    prior = np.delete(x[:38], [23, 24, 35], axis=0)
    current = x[12:].copy()
    current[:, 6] *= 2
    return prior, current


def apply(prior, current, origin="yahoo", source="yahoo+qt", price=89):
    return tail_verify.extend(prior, origin, current, source, {"price": price}, 20261109)


def test_recent_dates_preserve_the_old_values_and_adjustment_unit():
    prior, current = example()
    old = prior.copy()
    recent = current.copy()
    restored = apply(prior, current)
    np.testing.assert_array_equal(restored, bars(40))
    np.testing.assert_array_equal(prior, old)
    np.testing.assert_array_equal(current, recent)
    assert apply(prior, current, source="tencent") is None
    assert apply(prior, current, price=80) is None
    assert apply(restored, current) is None
    assert apply(prior[-19:], current) is None
    assert apply(prior, np.delete(current, 10, axis=0)) is None
    assert apply(prior, np.delete(current, -3, axis=0)) is None
    assert apply(prior, current[:-1]) is None


@pytest.mark.parametrize(
    "i,j,value",
    [
        (-1, 5, 0),
        (-1, 6, np.nan),
        (-1, 3, 409),
        (-5, 6, 4),
        (-6, 1, 120),
        (-7, 5, 123),
        (-8, 6, 1.1),
        (-3, 0, 20261131),
        (-5, 2, 0),
    ],
)
def test_recent_dates_reject_bad_anchor_or_extra_values(i, j, value):
    prior, current = example()
    current[i, j] = value
    assert apply(prior, current) is None


def test_extension_is_only_used_for_a_strictly_aligned_recent_window(store):
    archive = Store(store.root / "history")
    old, new = example()
    state = {"asOf": "2026-11-09", "market": "hk", "rows": {}}
    for code, source in (("00001.HK", "yahoo+qt"), ("00002.HK", "other")):
        archive.write_bars("hk", code, "yahoo", old)
        store.write_bars("hk", code, source, new)
        state["rows"][code] = {
            "quote": {"date": state["asOf"], "price": 89, "amount": 1, "change": 0}
        }
    assert library.advance(store, archive, state, Client(), lambda *_: None) == 1
    np.testing.assert_array_equal(archive.series("hk", "00001.HK"), bars(40))
    np.testing.assert_array_equal(archive.series("hk", "00002.HK"), old)
    assert library.advance(store, archive, state, Client(), lambda *_: None) == 0


def test_limit_research_to_adequate_breadth_without_deleting_a_lagging_stock():
    values = bars(20)
    stage = {str(j): {"last_day": values[-1 if j < 8 else -3, 0]} for j in range(11)}
    stage["old"] = {"last_day": values[0, 0]}
    delayed = hist.recent_members(stage, set(stage), {"10"}, values, values[-1, 0])
    assert delayed == {"8", "9"}
    prices = np.ones((20, 10))
    prices[-2:, -2:] = np.nan
    mask = np.ones_like(prices, dtype=bool)
    expected = np.full(20, 10)
    p = SimpleNamespace(dates=values[:, 0], symbols=list(map(str, range(10))), closes=prices)
    assert hist.member_cutoff(p, mask, expected, delayed) == 18
    assert hist.member_cutoff(p, mask, expected, {"old"}) == 20
    assert hist.member_cutoff(p, mask, expected, set()) == 20
    prices[-1, -1] = 1
    assert hist.member_cutoff(p, mask, expected, delayed) == 20
    prices[-11:, -3:] = np.nan
    with pytest.raises(FeedError):
        hist.member_cutoff(p, mask, expected, delayed)
    mask[-1, -2:] = False
    assert hist.member_cutoff(p, mask, expected, delayed) == 20


def test_desktop_uses_passive_wait_for_small_jobs_and_respects_local_choices():
    env = {"OPENBLAS_NUM_THREADS": "3"}
    desktop_threads(env)
    assert env["OPENBLAS_NUM_THREADS"] == "3"
    assert env["OMP_WAIT_POLICY"] == "PASSIVE" and env["KMP_BLOCKTIME"] == "0"
    assert env["OMP_NUM_THREADS"] == env["OMP_THREAD_LIMIT"] == "1"
    explicit = {"OMP_NUM_THREADS": "8", "OMP_WAIT_POLICY": "ACTIVE", "KMP_BLOCKTIME": "20"}
    keep = explicit.copy()
    desktop_threads(explicit)
    assert explicit == keep
