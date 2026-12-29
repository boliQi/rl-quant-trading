from datetime import date

import numpy as np
import pytest

from fixtures_market import histories, NOW
from rl_quant_trading.studio import indices, prices, sync
from rl_quant_trading.studio.markets import MARKETS, date_id
from rl_quant_trading.studio.net import Client, FeedError

CN = MARKETS["cn"]
DAY = CN.completed(NOW)


def test_session_gap_excludes_closed_days():
    assert CN.sessions_behind("2026-12-25", "2026-12-29") == 2
    for m in ("us", "hk"):
        market = MARKETS[m]
        assert market.sessions_behind("2026-12-24", "2026-12-28") == 1
        assert market.sessions_behind("2026-12-24", "2026-12-29") == 2
        assert market.sessions_behind("2026-12-24", "2026-12-24") == 0
        assert market.sessions_behind("2026-12-25", "2026-12-29") is None
        assert market.sessions_behind("2025-12-29", "2026-12-29") is None
        assert market.sessions_behind("2026-12-29", "2026-12-24") is None
        assert market.sessions_behind("", "2026-12-24") is None


def test_delayed_close_requires_complete_matching_ohlc_and_real_dates():
    bars = histories("cn", 1, 330)[CN.benchmark]
    prior, supplement, check = bars[:-1], bars[-21:], bars[-1:]
    stitched = prices.confirmed_last_close(prior, supplement, check, CN, DAY)
    np.testing.assert_array_equal(stitched[:-1], prior)
    np.testing.assert_array_equal(stitched[-1, :5], bars[-1, :5])
    assert stitched[-1, 5] == 0 and stitched[-1, 6] == bars[-1, 4]
    assert bars[-1, 5] > 0
    for j in range(5):
        stale = check.copy()
        stale[-1, j] += 0.1
        with pytest.raises(FeedError):
            prices.confirmed_last_close(prior, supplement, stale, CN, DAY)
        moved = supplement.copy()
        moved[1, j] += 0.1
        with pytest.raises(FeedError):
            prices.confirmed_last_close(prior, moved, check, CN, DAY)
    for bad in (prior[:-1], prior[-299:]):
        with pytest.raises(FeedError):
            prices.confirmed_last_close(bad, supplement, check, CN, DAY)
    with pytest.raises(FeedError):
        prices.confirmed_last_close(prior, supplement, check, MARKETS["hk"], DAY)
    with pytest.raises(FeedError):
        prices.confirmed_last_close(prior, supplement, check, CN, date(2026, 12, 26))
    bad = np.delete(bars, -7, axis=0)
    with pytest.raises(FeedError, match="不连续"):
        prices.confirmed_last_close(bad[:-1], bad[-21:], check, CN, DAY)


def test_try_official_first_keep_confirmed_backup_if_official_still_late(store, monkeypatch):
    bars = histories("cn", 1, 330)[CN.benchmark]
    selected = {
        "data": [
            dict(
                indexCode="000300", tradeDate=int(t), open=o, high=h, low=lo, close=c, tradingVol=v
            )
            for t, o, h, lo, c, v, _ in bars
        ]
    }
    last = selected["data"].pop()
    client = Client()
    monkeypatch.setattr(client, "json", lambda *a, **k: selected)
    monkeypatch.setattr(indices, "read_cn_hk", lambda *a: bars[-21:])
    monkeypatch.setattr(prices, "_yahoo", lambda *a, **k: bars[-1:])
    info = sync._benchmark(store, client, CN, DAY, False)
    assert info["source"] == "csi_checked"
    assert info["last_day"] == date_id(DAY)
    monkeypatch.setattr(prices, "_yahoo", lambda *a, **k: bars[-2:-1])
    assert sync._benchmark(store, client, CN, DAY, False)["source"] == "csi_checked"
    selected["data"].append(last)
    assert sync._benchmark(store, client, CN, DAY, True)["source"] == "csi_checked"
    assert sync._benchmark(store, client, CN, DAY, False)["source"] == "csi"
    np.testing.assert_array_equal(store.series("cn", CN.benchmark), bars)
    with pytest.raises(FeedError):
        sync._benchmark(store, client, CN, CN.shift(DAY, 1), True)
