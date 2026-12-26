from copy import deepcopy
from datetime import timedelta

import pytest

from fixtures_market import NOW
from test_plans import _prices, plan
from rl_quant_trading.studio import store as storage
from rl_quant_trading.studio.forward import freeze, track
from rl_quant_trading.studio.markets import MARKETS


def origin(mode="daily", day="2026-12-25"):
    return {
        "market": "cn",
        "asOf": day,
        "revision": "example",
        "mode": mode,
        "studies": {h: {"selected": "rolling"} for h in ("5", "63")},
        "risk": {"state": "平稳"},
        "coverage": {"rated": 42},
    }


def slate():
    p = {**plan(), "name": "模拟"}
    p["sizing"] = {"shares": 100, "reason": ""}
    b = {"items": [p], "diagnostic": {"notes": []}, "budget": 10000}
    return {"5": b, "63": {**b, "items": []}}


def test_editions_lock_first_preopen_market_view(store, monkeypatch):
    monkeypatch.setattr(storage, "stamp", lambda: NOW.isoformat())
    data = origin()
    groups = slate()
    assert not freeze(origin("inspect"), groups)
    first = freeze(data, groups)
    initial = store.publish(data, [], editions=first)
    update = deepcopy(first)
    update[0]["budget"] = 9000000
    store.publish(data, [], editions=update)
    record = store.editions("cn", 5)[0]
    assert record["budget"] == 10000 and record["id"] == initial
    monkeypatch.setattr(storage, "stamp", lambda: (NOW + timedelta(days=5)).isoformat())
    late = origin(day="2026-12-28")
    store.publish(late, [], editions=freeze(late, slate()))
    assert len(store.editions("cn", 5)) == len(store.editions("cn", 63)) == 1
    assert track(store, "cn", 5, NOW)["rows"][0]["state"] == "pending"
    with pytest.raises(ValueError):
        store.publish(late, [], editions=first)


def test_forward_paper_uses_original_cash_and_no_early_full_period_return(store, monkeypatch):
    monkeypatch.setattr(storage, "stamp", lambda: NOW.isoformat())
    data = origin()
    store.publish(data, [], editions=freeze(data, slate()))
    late = NOW + timedelta(days=21)
    gaps = track(store, "cn", 5, late)
    assert gaps["gaps"] == 1 and gaps["mean"] is None
    bars = _prices()
    store.write_bars("cn", "600001.SH", "fixture", bars)
    # A missing index must not silently replace a comparable observation with zero.
    assert track(store, "cn", 5, late)["mean"] is None
    store.write_bars("cn", MARKETS["cn"].benchmark, "fixture", bars)
    live = track(store, "cn", 5, NOW + timedelta(days=4))
    assert live["rows"][0]["state"] == "active" and live["matured"] == 0 and live["mean"] is None
    final = track(store, "cn", 5, late)
    assert final["mean"] == pytest.approx((11.5 * 0.997 - 10) * 100 / 10000)
    assert final["index"] == pytest.approx(0.15 * 10 * 100 / 10000)
    assert final["rows"][0]["items"][0]["review"]["sessions"] == 5
    assert final["triggered"] == final["matched"] == 1
    missed = bars.copy()
    missed[1, 1] = 10.6
    store.write_bars("cn", "600001.SH", "fixture", missed)
    empty = track(store, "cn", 5, late)
    assert empty["cash"] == 1 and empty["mean"] == empty["index"] == 0


def test_nonoverlap_grid_uses_expected_expiry_despite_unfilled_periods(store, monkeypatch):
    for day in ["2026-12-25", "2026-12-28", "2027-01-04"]:
        monkeypatch.setattr(storage, "stamp", lambda day=day: day + "T20:10:00+08:00")
        data = origin(day=day)
        b = slate()
        b["5"]["items"] = []
        store.publish(data, [], editions=freeze(data, b))
    results = track(store, "cn", 5, NOW + timedelta(days=32))
    assert results["matched"] == results["cash"] == 2
    assert results["mean"] == 0
    assert [r["independent"] for r in results["rows"]] == [True, False, True]
    with pytest.raises(ValueError):
        track(store, "uk", 5, NOW)


def record_with_watch(store, monkeypatch, *, also_funded=True):
    monkeypatch.setattr(storage, "stamp", lambda: NOW.isoformat())
    data = origin()
    baskets = slate()
    watch = deepcopy(baskets["5"]["items"][0])
    watch.update(
        symbol="600002.SH",
        score=81.5,
        blockers=["成本敏感"],
        sizing={"shares": 0, "reason": "成本敏感"},
    )
    if not also_funded:
        baskets["5"]["items"].clear()
    baskets["5"]["items"].append(watch)
    store.publish(data, [], editions=freeze(data, baskets))
    bars = _prices()
    store.write_bars("cn", "600001.SH", "fixture", bars)
    store.write_bars("cn", "600002.SH", "fixture", bars)
    store.write_bars("cn", MARKETS["cn"].benchmark, "fixture", bars)
    return bars


def test_zero_share_candidates_keep_a_price_path_but_no_paper_capital(store, monkeypatch):
    record_with_watch(store, monkeypatch, also_funded=False)
    early = track(store, "cn", 5, NOW)
    assert early["signals"]["watch"] == early["signals"]["total"] == 1
    assert early["signals"]["all"] is None
    pending = early["rows"][0]["items"][0]["observation"]
    assert pending["state"] == "pending" and "return" not in pending and "opening" not in pending
    partial = track(store, "cn", 5, NOW + timedelta(days=4))
    assert partial["signals"]["matured"] == 0 and partial["signals"]["all"] is None
    observed = partial["rows"][0]["items"][0]["observation"]
    assert observed["state"] == "active" and observed["last"] == "2026-12-30"
    assert observed["return"] == pytest.approx(1.1 * 0.997 - 1)
    assert "gain" not in observed and "_unitGain" not in observed
    final = track(store, "cn", 5, NOW + timedelta(days=21))
    group = final["rows"][0]
    assert group["gain"] == group["net"] == group["deployed"] == 0
    assert group["items"][0]["review"]["state"] == "watch"
    assert group["items"][0]["score"] == 81.5
    stats = final["signals"]
    assert stats["matured"] == stats["comparable"] == stats["inRange"] == 1
    assert stats["index"] == stats["bandIndex"] == pytest.approx(0.15)
    assert stats["all"] == stats["band"] == pytest.approx(1.15 * 0.997 - 1)
    assert stats["allStressed"] == stats["bandStressed"] == pytest.approx(1.15 * 0.995 - 1)
    assert stats["stressBps"] == 20


def test_conditional_comparison_keeps_unfilled_slot_in_cash_and_counts_other_candidates(
    store, monkeypatch
):
    quotes = record_with_watch(store, monkeypatch)
    quotes[1, 1] = 10.6
    quotes[5, 4] = quotes[5, 6] = 8.0
    store.write_bars("cn", "600002.SH", "fixture", quotes)
    final = track(store, "cn", 5, NOW + timedelta(days=12))
    stats = final["signals"]
    assert stats["total"] == stats["sampleSize"] == 2
    assert stats["inRange"] == stats["missed"] == 1
    hit = 1.15 * 0.997 - 1
    skipped = 8.0 / 10.6 * 0.997 - 1
    assert stats["all"] == pytest.approx((hit + skipped) / 2, abs=1e-7)
    assert stats["band"] == pytest.approx(hit / 2)
    assert stats["bandIndex"] == pytest.approx(0.15 / 2)
    assert stats["index"] == pytest.approx(0.15)
    assert final["mean"] == pytest.approx(hit * 1000 / 10000)
    assert final["rows"][0]["items"][1]["observation"]["inside"] is False


@pytest.mark.parametrize("gap", ["entry", "exit", "adjusted", "index", "invalid"])
def test_unresolved_watch_or_index_never_silently_drops_from_comparison(store, monkeypatch, gap):
    import numpy as np

    quotes = record_with_watch(store, monkeypatch)
    code = "600002.SH"
    if gap == "entry":
        quotes = np.delete(quotes, 1, axis=0)
    elif gap == "exit":
        quotes = np.delete(quotes, 5, axis=0)
    elif gap == "adjusted":
        quotes[0, 4] = 9.0
    elif gap == "index":
        code = MARKETS["cn"].benchmark
        quotes = np.delete(quotes, 5, axis=0)
    else:
        quotes[1, 1] = 0.0
    store.write_bars("cn", code, "fixture", quotes)
    r = track(store, "cn", 5, NOW + timedelta(days=21))
    assert r["signals"]["gaps"] == 1
    assert r["signals"]["all"] is r["signals"]["band"] is r["signals"]["index"] is None
    if gap != "index":
        assert r["mean"] is not None and r["gaps"] == 0


def test_rolling_display_limit_does_not_reset_the_historical_signal_grid(store, monkeypatch):
    from rl_quant_trading.studio import forward

    for day in ["2026-12-25", "2026-12-28", "2026-12-29"]:
        monkeypatch.setattr(storage, "stamp", lambda day=day: day + "T20:10:00+08:00")
        data = origin(day=day)
        basket = slate()
        basket["5"]["items"] = []
        store.publish(data, [], editions=freeze(data, basket))
    monkeypatch.setattr(forward, "MAX_EDITIONS", 2)
    result = track(store, "cn", 5, NOW + timedelta(days=35))
    assert result["count"] == 2
    assert not any(r["independent"] for r in result["rows"])
    assert result["signals"]["matured"] == 0 and result["signals"]["all"] is None
