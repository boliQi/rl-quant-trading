from copy import deepcopy
from datetime import date, datetime, timedelta

import numpy as np
import pytest

from fixtures_market import NOW
from test_forward import record_with_watch
from rl_quant_trading.studio import batch_path
from rl_quant_trading.studio.forward import track
from rl_quant_trading.studio.markets import HORIZONS, MARKETS, date_id

BENCH = MARKETS["cn"].benchmark


def current(db, now):
    rec = db.editions("cn", 5)[-1]
    return batch_path.read(
        db, "cn", 5, db.latest("cn", version_only=True), rec["day"], rec["id"], now
    )


def test_waits_for_closes_and_separates_first_day_from_expiry(store, monkeypatch):
    raw = record_with_watch(store, monkeypatch)
    raw[1, 1] = 10.1
    raw[:, 6] *= 0.8
    store.write_bars("cn", "600001.SH", "fixture", raw)
    opened = datetime.fromisoformat(store.editions("cn", 5)[0]["opening"])
    assert not current(store, NOW)["opened"]
    before_close = current(store, opened + timedelta(minutes=45))
    assert before_close["opened"] and before_close["items"] == before_close["rows"] == []
    clock = MARKETS["cn"].close(opened.date())
    first = current(store, clock)
    assert first["items"][0]["gap"] == pytest.approx(0.01)
    assert first["items"][0]["session"] == pytest.approx(9.2 / 10.1 - 1)
    (x,) = first["rows"]
    assert x["items"][0]["sinceFirst"] == 0
    assert x["items"][0]["net"] == pytest.approx(9.2 * 0.997 / 10.1 - 1)
    assert x["portfolio"] == pytest.approx((9.2 * 0.997 - 10.1) * 100 / 10000)
    assert x["items"][0]["invalidOn"] == "2026-12-28" and x["items"][0]["reviewOn"] is None
    now = clock + timedelta(days=60)
    mature = current(store, now)
    assert mature["rows"][0] == x and len(mature["rows"]) == 5
    end = mature["rows"][-1]
    assert end["day"] == mature["expires"] == "2027-01-04"
    assert end["items"][0]["sinceFirst"] == pytest.approx(11.5 / 9.2 - 1)
    assert end["items"][0]["reviewOn"] == "2026-12-31"
    official = track(store, "cn", 5, now)["rows"][0]
    assert end["portfolio"] == official["net"]
    assert end["benchmark"] == official["index"]
    assert end["exposure"] == official["deployed"]
    for key in ("all", "index", "band", "bandIndex", "bandStressed"):
        assert end[key] == official["signals"][key]
    assert end["stressed"] == official["signals"]["allStressed"]


def test_entry_rounding_no_look_ahead_cash_and_index_match(store, monkeypatch):
    raw = record_with_watch(store, monkeypatch, also_funded=False)
    raw[1, 2] = 10.4
    raw[1, 1] = float(np.float32(10.3))
    store.write_bars("cn", "600002.SH", "fixture", raw)
    end = NOW + timedelta(days=40)
    hit = current(store, end)
    assert hit["items"][0]["inside"] and hit["items"][0]["open"] == 10.3
    assert hit["rows"][-1]["portfolio"] == hit["rows"][-1]["benchmark"] == 0
    assert hit["rows"][-1]["band"] == hit["rows"][-1]["all"] != 0
    raw[1, 1] = 10.301
    store.write_bars("cn", "600002.SH", "fixture", raw)
    missed = current(store, end)
    assert all(r["band"] == r["bandIndex"] == 0 for r in missed["rows"])
    assert not missed["items"][0]["inside"] and missed["rows"][-1]["all"] > 0


@pytest.mark.parametrize("symbol", ["600001.SH", "600002.SH", BENCH])
def test_absent_inner_price_creates_a_gap_without_breaking_later_prices(store, monkeypatch, symbol):
    raw = record_with_watch(store, monkeypatch)
    store.write_bars("cn", symbol, "fixture", np.delete(raw, 2, axis=0))
    path = current(store, NOW + timedelta(days=21))
    first, second, third = path["rows"][:3]
    assert first["known"] and third["known"] and not second["known"]
    assert second["all"] is second["band"] is second["bandIndex"] is second["index"] is None
    assert second["matched"] == (0 if symbol == BENCH else 1)
    if symbol == BENCH:
        assert second["priced"] == 2 and second["benchmark"] is None
    else:
        assert second["priced"] == 1
        assert second["items"][int(symbol.startswith("600002"))]["net"] is None
        assert (second["portfolio"] is None) == symbol.startswith("600001")


@pytest.mark.parametrize("source", ["missing", "changed"])
def test_missing_open_or_adjusted_prices_cannot_be_replaced(store, monkeypatch, source):
    raw = record_with_watch(store, monkeypatch)
    if source == "changed":
        raw[0, 4] *= 2
    else:
        raw = np.delete(raw, 1, axis=0)
    store.write_bars("cn", "600002.SH", "fixture", raw)
    path = current(store, NOW + timedelta(days=30))
    assert all(r["all"] is r["index"] is None for r in path["rows"])
    assert path["items"][1]["session"] is path["items"][1]["open"] is None
    assert path["rows"][-1]["portfolio"] > 0


def test_version_edition_and_calendar_guards(store, monkeypatch):
    record_with_watch(store, monkeypatch)
    ref = store.editions("cn", 5)[0]
    v = store.latest("cn", version_only=True)
    for args in [
        ("cn", 5, v + 1, ref["day"], ref["id"]),
        ("cn", 5, v, ref["day"], ref["id"] + 1),
        ("cn", 63, v, "2025-12-01", ref["id"]),
        ("cn", 7, v, ref["day"], ref["id"]),
    ]:
        with pytest.raises(ValueError):
            batch_path.read(store, *args)
    for field in ["expires", "entry", "created"]:
        broken = deepcopy(ref)
        broken[field] = "2027-01-05" if field != "created" else ref["opening"]
        with pytest.raises(ValueError):
            batch_path.replay(broken, {}, NOW)
    broken = deepcopy(ref)
    broken["items"][0]["asOf"] = "2026-12-24"
    with pytest.raises(ValueError):
        batch_path.replay(broken, {}, NOW)
    versions = iter([v, v + 1])
    monkeypatch.setattr(store, "latest", lambda *a, **kw: next(versions))
    with pytest.raises(ValueError, match="版本已变化"):
        batch_path.read(store, "cn", 5, v, ref["day"], ref["id"])


@pytest.mark.parametrize("m", MARKETS)
@pytest.mark.parametrize("h", HORIZONS)
def test_exact_number_of_sessions_and_half_days(store, monkeypatch, m, h):
    raw = record_with_watch(store, monkeypatch)
    ref = store.editions("cn", 5)[0]
    mk = MARKETS[m]
    signal = date(2026, 12, 23)
    dates = [mk.shift(signal, i) for i in range(h + 1)]
    opens = datetime.combine(dates[1], datetime.min.time().replace(hour=9, minute=30), mk.tz)
    ref.update(
        day=str(signal),
        entry=str(dates[1]),
        expires=str(dates[-1]),
        opening=opens.isoformat(),
        created=(opens - timedelta(hours=8)).isoformat(),
        market=m,
        horizon=h,
    )
    path = np.repeat(raw[:1], h + 1, axis=0)
    path[:, 0] = [date_id(d) for d in dates]
    prices = {mk.benchmark: path}
    for item in ref["items"]:
        item.update(
            asOf=ref["day"],
            entry=ref["entry"],
            expires=ref["expires"],
            opening=ref["opening"],
            market=m,
            horizon=h,
        )
        prices[item["symbol"]] = path
    early = batch_path.replay(ref, prices, mk.close(dates[1]) - timedelta(seconds=1))
    assert not early["rows"]
    assert len(batch_path.replay(ref, prices, mk.close(dates[1]))["rows"]) == 1
    series = batch_path.replay(ref, prices, mk.close(dates[-1]))
    assert [r["day"] for r in series["rows"]] == list(map(str, dates[1:]))
    assert all(r["known"] for r in series["rows"])


def test_future_duplicate_is_irrelevant_and_mismatch_at_entry_creates_a_gap(store, monkeypatch):
    raw = record_with_watch(store, monkeypatch)
    rec = store.editions("cn", 5)[0]
    clock = MARKETS["cn"].close(date.fromisoformat(rec["entry"]))
    prices = {p["symbol"]: raw for p in rec["items"]}
    prices[BENCH] = raw
    prices["600001.SH"] = np.insert(raw, 3, raw[3], axis=0)
    assert batch_path.replay(rec, prices, clock)["rows"][0]["known"]
    with pytest.raises(ValueError, match="重复"):
        batch_path.replay(rec, prices, clock + timedelta(days=60))
    prices["600001.SH"] = raw.copy()
    prices["600001.SH"][0, 6] *= 0.98
    x = batch_path.replay(rec, prices, clock)["rows"][0]
    assert x["items"][0]["state"] == "adjusted"
    assert x["portfolio"] is x["all"] is x["band"] is None
