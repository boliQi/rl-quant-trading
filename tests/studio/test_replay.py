"""Deterministic replay uses only the selected local series and actual benchmark dates."""

from datetime import date, timedelta

import numpy as np
import pytest

from rl_quant_trading.studio import replay as play, replay_archive as books
from rl_quant_trading.studio.markets import date_id, iso
from rl_quant_trading.studio.store import Store

AS_OF = "2026-12-25"


def candles(n=130, *, start=date(1998, 4, 1), amount=10):
    dates = [date_id(start + timedelta(days=i)) for i in range(n)]
    p = np.arange(n, dtype=float) * 0.2 + amount
    return np.column_stack([dates, p, p + 1, p - 1, p, 100 + p, p])


def bundle(m="cn"):
    return {"asOf": AS_OF, "id": 7, "market": m, "windows": {}, "rows": {}}


def test_no_return_or_future_price_before_reveal_and_no_future_adjustment():
    stock, bench = candles(1000), candles(1000, amount=100)
    stock[:800, 6] /= 2
    result = play.view(stock, bench, AS_OF, iso(stock[819, 0]))
    assert result["available"] == 820 and len(result["chart"]) == play.MAX_CHART
    assert result["outcomes"] == []
    assert result["chart"][-1][0] == result["day"] == iso(stock[819, 0])
    assert result["chart"][-1][1:5] == pytest.approx(stock[819, 1:5])
    assert result["chart"][0][1:5] == pytest.approx(stock[60, 1:5] / 2)
    assert result["chart"][0][6] == pytest.approx(bench[60, 4])
    assert result["change"]["63"] == pytest.approx(stock[819, 6] / stock[756, 6] - 1)
    # A later revision that uniformly rescales adjusted prices must cancel at T.
    stock[:, 6] *= 2
    stock[820:, 1:] *= 7
    bench[820:, 4] *= 11
    assert play.view(stock, bench, AS_OF, result["day"]) == result
    assert len(play.view(stock, bench, AS_OF, result["day"], full=True)["chart"]) == 820
    first = play.view(stock, None, AS_OF, iso(stock[0, 0]))
    assert first["step"]["1"] == iso(stock[1, 0]) and "-1" not in first["step"]
    assert set(first["change"].values()) == {None} and first["chart"][0][6] is None


def test_missing_interior_day_is_a_hole_and_a_missing_exit_is_never_rolled():
    stock, index = candles(), candles(amount=80)
    stock[1, 6] = 8
    day = iso(stock[0, 0])
    short, long = play.view(stock, index, AS_OF, day, reveal=True)["outcomes"]
    assert (short["h"], long["h"]) == (5, 63)
    assert short["low"] == -0.2 and short["path"][0] == [day, 0, 0]
    assert short["change"] == pytest.approx(0.1)
    assert short["relative"] == pytest.approx(0.1 - 1 / 80)
    assert long["end"] == iso(index[63, 0]) and len(long["path"]) == 64
    hole = np.delete(stock, [1, 63], axis=0)
    hidden = play.view(hole, index, AS_OF, iso(stock[1, 0]))
    assert hidden["requested"] != hidden["day"] == day and hidden["step"]["1"] == iso(stock[2, 0])
    short, long = play.view(hole, index, AS_OF, day, reveal=True)["outcomes"]
    assert short["status"] == "ok" and short["low"] is None and short["missing"] == 1
    assert short["path"][1][1] is None and short["end"] == iso(stock[5, 0])
    assert long["status"] == "exit" and long["missing"] == 2 and long["path"] == []
    assert long["end"] == iso(index[63, 0]) and long["change"] is None


def test_fail_closed_on_missing_or_broken_calendars_and_unresolved_jumps():
    bars, index = candles(), candles()

    def outcome(stocks, benchmark):
        return play.view(stocks, benchmark, AS_OF, iso(bars[0, 0]), reveal=True)["outcomes"][0]

    assert outcome(bars, None)["status"] == "index"
    assert outcome(bars, index[1:])["status"] == "index"
    assert outcome(bars, index[:5])["status"] == "pending"
    assert outcome(bars[:5], index)["status"] == "ended"
    assert outcome(bars, np.delete(index, 1, axis=0))["status"] == "calendar"
    assert outcome(bars, np.delete(index, range(1, 20), axis=0))["status"] == "gap"
    bars[2, 6] *= 6
    result = outcome(bars, index)
    assert result["status"] == "jump" and result["change"] is None


@pytest.mark.parametrize("left, right", sorted(play.MAINLAND_BREAKS))
def test_long_breaks_are_scoped_to_exact_mainland_dates(left, right):
    bars = candles(7, start=date.fromisoformat(iso(right)))
    bars = np.vstack([candles(1, start=date.fromisoformat(iso(left))), bars])

    def check(m):
        return play.view(bars, bars, AS_OF, iso(bars[0, 0]), reveal=True, market=m)["outcomes"][0]

    assert check("cn")["status"] == "ok"
    assert check("hk")["status"] == "gap"
    bars[0, 0] = date_id(date.fromisoformat(iso(left)) - timedelta(days=1))
    assert check("cn")["status"] == "gap"


@pytest.mark.parametrize("day", ["1998-02-30", "1990-01-01", "2027-01-05", "20250101", "yesterday"])
def test_replay_rejects_unavailable_or_noncanonical_dates(day):
    with pytest.raises(ValueError):
        play.view(candles(), None, AS_OF, day)


def test_reject_reversed_days_zero_volume_and_future_archives():
    bars = candles()
    for broken in [bars[::-1], np.repeat(bars[:1], 3, axis=0), candles(start=date(2027, 1, 1))]:
        with pytest.raises(ValueError):
            play.view(broken, None, AS_OF)
    bars[7, 5] = 0
    with pytest.raises(ValueError):
        play.view(bars, None, AS_OF)


def test_catalog_without_history_is_read_only(tmp_path):
    db = Store(tmp_path)
    assert books.catalog(db, bundle())["groups"][0]["items"] == []
    with pytest.raises(ValueError):
        books.price_file(db, bundle(), "retired", "600000.SH")
    assert not (db.root / "history").exists()


def test_no_name_bleed_or_cross_book_read_and_stale_index_is_ignored(tmp_path):
    db = Store(tmp_path)
    tape = Store(tmp_path / "history")
    state, sym = bundle(), "600000.SH"
    state["rows"][sym] = {"name": "同号新上市"}
    state["windows"][sym] = {"historyStart": 20261224, "historyEnd": 20261225, "historyDays": 2}
    tape.write_bars("retired_cn", sym, "baostock", candles())
    tape.write_bars("retired_cn", "OTHER", "foreign-provider", candles())
    tape.write_bars("retired_cn", "ABCD", "baostock", candles(start=date(2027, 1, 1)))
    groups = books.catalog(db, state)["groups"]
    assert [g["key"] for g in groups] == ["live", "retired"]
    assert len(groups[1]["items"]) == 1
    old = groups[1]["items"][0]
    assert not old["name"] and old["start"] is None
    assert books.price_file(db, state, "retired", sym)["source"] == "BaoStock"
    for key, s in [
        ("wiki", sym),
        ("retired", "OTHER"),
        ("retired", "../foo"),
        ("retired", "ABCD"),
        ("live", "NONE"),
    ]:
        with pytest.raises(ValueError):
            books.price_file(db, state, key, s)
    payload = books.prepare(tape, "cn")
    payload["books"]["retired"][sym][2] = "历史名"
    tape.put(books.KEY, "cn", payload)
    old = books.catalog(db, state)["groups"][1]["items"][0]
    assert old["start"] == 19980401 and old["name"] == "历史名"
    tape.write_bars("retired_cn", sym, "baostock", candles(131))
    old = books.catalog(db, state)["groups"][1]["items"][0]
    assert old["start"] is None and not old["name"]
    assert not books.price_file(db, state, "retired", sym)["name"]


def test_only_explicit_exact_day_can_reveal_and_old_index_is_preserved(tmp_path):
    db = Store(tmp_path)
    tape = Store(tmp_path / "history")
    state = bundle()
    full = candles(201)
    bars = np.delete(full[:150], 1, axis=0)
    tape.write_bars("retired_cn", "600999.SH", "baostock", bars)
    tape.write_bars("bench_cn", "000001.SH", "mock", full[:-10])
    db.write_bars("index_cn", "000001.SH", "mock", full[100:])
    params = {"book": "retired", "symbol": "600999.SH"}
    result = play.read(db, state, params)
    assert result["day"] == iso(bars[-64, 0]) and result["outcomes"] == []
    result = play.read(db, state, {**params, "day": iso(full[1, 0])})
    assert result["day"] == iso(full[0, 0]) and result["benchmark"] == "上证综指"
    entry = {**params, "reveal": "1", "day": result["day"]}
    shown = play.read(db, state, entry)
    assert shown["chart"] == result["chart"] and shown["outcomes"][1]["status"] == "ok"
    for bad in [{"reveal": "true"}, {"day": ""}, {"day": iso(full[1, 0])}, {"full": "3"}]:
        with pytest.raises(ValueError):
            play.read(db, state, {**entry, **bad})
