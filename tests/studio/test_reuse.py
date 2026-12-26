"""Staged updates retain exactly the same day, cross-section and ranking."""

from datetime import date

import numpy as np
import pytest

from fixtures_market import NOW, seed
from rl_quant_trading.studio import engine, prices
from rl_quant_trading.studio.net import Client
from rl_quant_trading.studio.markets import MARKETS


def test_batch_is_atomic_and_a_stale_chunk_cannot_replace_newer_bars(store):
    prior = np.array([[20261223, 10, 11, 9, 10, 150, 9]], dtype=float)
    today = np.vstack([prior, [20261224, 10, 12, 8, 11, 180, 9.9]])
    with pytest.raises(ValueError):
        store.write_bars_many("cn", [("a", "ok", prior), ("b", "invalid", today[::-1])])
    assert store.bar_info("cn") == {}
    store.write_bars_many("cn", [("a", "new", today), ("b", "new", today)])
    store.write_bars_many("cn", [("a", "stale", prior), ("c", "stale", prior)])
    assert store.bar_info("cn")["a"]["source"] == "new"
    np.testing.assert_array_equal(store.series("cn", "a"), today)


def test_next_close_batches_and_preserves_download_priority(store, monkeypatch):
    prior = np.array([[20261223, 10, 11, 9, 10, 150, 9]], dtype=float)
    q = dict(date="2026-12-24", price=10.5, open=10, high=11, low=9.5, prev=10, shares=100)
    keys = [str(i) for i in range(300)]
    rows = {k: {"symbol": k, "quote": dict(q)} for k in keys}
    store.write_bars_many("cn", [(k, "fixture+qt", prior) for k in keys[1:]])
    rows["1"]["quote"]["prev"] = 9
    rows["251"]["quote"]["open"] = 0
    day = date.fromisoformat(q["date"])

    def download(_, mk, row, when):
        assert when == day and row["symbol"] == "0"
        return "online", prices.append_session(prior, q, date(2026, 12, 23), day)

    monkeypatch.setattr(prices, "fetch_history", download)
    feedback = []
    reader = Client()
    reader.report = lambda *event: feedback.append(event)
    result = prices.update_panel(reader, store, MARKETS["cn"], rows, keys, day, network_budget=1)
    assert result == {"incremental": 297, "online": 1, "deferred": 2}
    assert [event[2] for event in feedback] == sorted(event[2] for event in feedback)
    assert feedback[-1] == ("cn", "bars", 300, 300)
    assert store.bar_info("cn")["120"]["source"] == "fixture+qt"
    result = prices.update_panel(reader, store, MARKETS["cn"], rows, keys, day, network_budget=0)
    assert result == {"cache": 298, "deferred": 2}


def test_same_day_reuses_scores_but_historical_correction_invalidates_cache(store, monkeypatch):
    seed(store, "cn", count=18, sessions=480)
    original = engine.factors
    calls = []

    def measured(*args):
        calls.append(1)
        return original(*args)

    monkeypatch.setattr(engine, "factors", measured)

    def run():
        return engine.calculate(store, Client(), "cn", mode="cached", publish=False, now=NOW)

    before = run()
    after = run()
    assert after["coverage"]["studyReused"] and len(calls) == 1
    for k in ("stats", "candidates", "ratings", "studies", "reasons"):
        assert before[k] == after[k]
    vals = store.series("cn", "600000.SH").copy()
    vals[-10, 5] *= 1.1
    store.write_bars("cn", "600000.SH", "fixture", vals)
    updated = run()
    assert not updated["coverage"]["studyReused"] and len(calls) == 2
    assert before["stats"]["600000.SH"] != updated["stats"]["600000.SH"]
