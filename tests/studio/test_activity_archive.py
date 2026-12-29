"""Archive visibility, checksums, eligibility, frozen report dates and time lags."""

from datetime import date, timedelta

import numpy as np
import pytest

from rl_quant_trading.studio import (
    activity as raw,
    activity_archive as archive,
    activity_signal as signals,
    candidate_activity as candidates,
)
from rl_quant_trading.studio.markets import date_id
from rl_quant_trading.studio.store import Store

FIRST = date(2018, 8, 1)


def events(m, d):
    if m == "us":
        url = raw.FILES + d.strftime("%Y%m%d") + ".txt"
        rows = {"X": [float(d.day), 1, 100, d.day], "Y": [15.0, 1, 20, 75]}
    else:
        url = raw.CN
        rows = {s: [100, 30, 10, 20, None, 0, 1] for s in ("600000.SH", "000001.SZ")}
    return dict(
        market=m,
        source=url,
        day=str(d),
        fetched="2026-12-25T04:10:00+00:00",
        items=rows,
        digest=archive.checksum(rows),
    )


def sample(store, m="us"):
    earlier = FIRST
    next_day = FIRST + timedelta(days=1)
    rows = events(m, next_day)["items"]
    raw.save(store, m, next_day, events(m, next_day)["source"], rows)
    summary = archive.install(store, m, [earlier, next_day], events)
    assert summary == dict(market=m, first=str(earlier), last=str(next_day), days=2, records=4)
    return {
        "id": 3,
        "market": m,
        "asOf": str(next_day),
        "rows": {s: dict(name=s, sector="", listed=None) for s in rows},
        "activity": raw.catalog(store, m, next_day),
        "ratings": {"5": rows},
    }


@pytest.mark.parametrize("m,code", [("cn", "600000.SH"), ("us", "X")])
def test_loaded_dates_merge_by_latest_revision_but_pinned_is_unchanged(store, m, code):
    state = sample(store, m)
    latest = state["asOf"]
    fixed = raw.read(store, state, symbol=code)
    assert len(fixed["sheets"]) == len(fixed["items"]) == 1
    result = raw.read(store, state, symbol=code, archived=True)
    assert len(result["sheets"]) == len(result["items"]) == 2 and result["different"]
    assert result["items"][0]["previous"] == str(FIRST)
    assert result["sheets"][1]["complete"]
    daily = raw.read(store, state, day=str(FIRST), archived=True)
    assert next(row for row in daily["items"] if row["symbol"] == code) == result["items"][1]
    assert len(raw.catalog(store, m, latest)) == 1
    if m == "us":
        raw.save(store, m, latest, raw.US, {"X": [50, 0, 100, 50], "Y": [10, 0, 10, 100]})
        changed = raw.read(store, state, symbol=code, archived=True)
        assert changed["items"][0]["volumeRatio"] == 50 and changed["items"][0]["delta"] == 49
    assert raw.read(store, state, symbol=code) == fixed
    with pytest.raises(FileExistsError):
        archive.install(store, m, [FIRST], events)
    with pytest.raises(ValueError):
        raw.read(store, state, day=str(FIRST))


def test_timeline_breaks_on_missing_sessions_and_changes_in_reporting_scope(store):
    state = sample(store)
    d = date(2018, 8, 6)
    raw.save(store, "us", d, events("us", d)["source"], events("us", d)["items"])
    state["asOf"] = str(d)
    result = raw.read(store, state, symbol="X", archived=True)
    assert result["breakAfter"] == [str(d)]
    assert result["breaks"] == 1 and "previous" not in result["items"][0]
    assert raw.read(store, state, symbol="X", archived=True, day=str(FIRST))["breakAfter"] == []
    for stamp in ("2017-03-10", "2017-03-17", "2017-03-24"):
        raw.save(store, "hk", stamp, raw.LINKS["hk"], {"00001.HK": [125, 1000]})
    rows = {"00001.HK": dict(name="Example", sector="")}
    data = raw.catalog(store, "hk", "2017-03-24")
    hk = dict(market="hk", rows=rows, activity=data, asOf="2017-03-24", id=2)
    result = raw.read(store, hk, symbol="00001.HK")
    assert result["breakAfter"] == ["2017-03-17"] and result["breaks"] == 0
    assert "previous" not in result["items"][1]
    assert result["items"][0]["previous"] == "2017-03-17"


def test_venues_use_the_bse_reporting_start_and_calendar_respects_local_benchmark(store):
    assert raw.complete("cn", {"day": "2023-02-10", "venues": "SH,SZ"})
    assert not raw.complete("cn", {"day": "2023-02-13", "venues": "SH,SZ"})
    assert not raw.complete("cn", {"day": "2020-02-13", "venues": "SH"})
    hist = Store(store.root / "history")
    hist.write_bars(
        "bench_us",
        "^GSPC",
        "yahoo",
        np.array(
            [
                [20180703, 1, 1, 1, 1, 1, 1],
                [20180705, 1, 1, 1, 1, 1, 1],
                [20180706, 1, 1, 1, 1, 1, 1],
            ],
            float,
        ),
    )
    calendar = archive.calendar(store, "us", "2018-07-05")
    assert calendar == {"2018-07-05": "2018-07-03"}
    assert raw.adjacent("us", "2018-07-05", "2018-07-03", calendar)
    assert not raw.adjacent("us", "2018-07-05", "2018-07-02", calendar)


def test_read_multiple_blocks_and_skip_ineligible_symbol(store, monkeypatch):
    monkeypatch.setattr(archive, "_BARS", 1)
    state = sample(store)
    state["rows"]["X"]["listed"] = state["asOf"]
    assert len(raw.read(store, state, symbol="X", archived=True)["items"]) == 1
    result = raw.read(store, state, symbol="Y", archived=True)
    assert len(result["items"]) == 2 and result["items"][0]["volumeRatio"] == 75
    del state["rows"]["X"]
    assert len(raw.read(store, state, day=str(FIRST), archived=True)["items"]) == 1


def test_partial_write_never_publishes_an_invalid_activity_archive(store, monkeypatch):
    monkeypatch.setattr(archive, "_BARS", 1)

    def corrupt(m, d):
        r = events(m, d)
        if d > FIRST:
            r["items"]["X"][0] += 1
        return r

    with pytest.raises(ValueError):
        archive.install(store, "us", [FIRST, FIRST + timedelta(days=1)], corrupt)
    assert not archive.path(store, "us").exists()
    assert not list((store.root / "history").glob("*.tmp"))
    with pytest.raises(ValueError):
        archive.install(store, "cn", [FIRST, FIRST], events)


@pytest.mark.parametrize(
    "m,field,value",
    [("cn", 3, 21), ("us", 3, 20), ("us", 2, 0), ("cn", 4, 101), ("us", 0, -1), ("cn", 0, True)],
)
def test_invalid_fields_rejected_even_after_rehash(m, field, value):
    rec = events(m, FIRST)
    rec["items"][next(iter(rec["items"]))][field] = value
    rec["digest"] = archive.checksum(rec["items"])
    with pytest.raises(ValueError):
        archive.validate(rec, m, FIRST)


@pytest.mark.parametrize(
    "key,val",
    [
        ("day", "2026-12-13"),
        ("source", "bogus"),
        ("market", "hk"),
        ("fetched", "2017-01-01T00:00:00+00:00"),
    ],
)
def test_validate_source_and_date(key, val):
    with pytest.raises(ValueError):
        archive.validate({**events("us", FIRST), key: val}, "us", FIRST)


def test_candidate_activity_is_frozen_excludes_unlisted_and_requires_same_version(
    store, monkeypatch
):
    state = sample(store)
    monkeypatch.setattr(store, "latest", lambda *a, **kw: 3)

    def read():
        return candidates.read(store, state, ["X", "Y"], 5, 3)

    report = read()
    assert report["days"] == [state["asOf"]] and report["items"][0]["latest"] == 2
    raw.save(store, "us", state["asOf"], raw.US, {"X": [50, 0, 100, 50], "Y": [10, 0, 10, 100]})
    assert read() == report
    for symbols, h, v in [
        ([], 5, 3),
        (["X", "X"], 5, 3),
        (["Z"], 5, 3),
        (["Y"], 9, 3),
        (["X"], 5, 4),
    ]:
        with pytest.raises(ValueError):
            candidates.read(store, state, symbols, h, v)
    state["rows"]["Y"]["listed"] = "2018-08-03"
    assert read()["items"][1]["latest"] is None
    monkeypatch.setattr(store, "latest", lambda *a, **kw: 4)
    with pytest.raises(ValueError):
        read()


def test_candidate_uses_distinct_aggregate_windows_and_keeps_zero():
    q = candidates.summarize
    assert q("cn", [[10, 0]] * 250, [True] * 249)["percentile"] == 0.5
    assert q("cn", [[10, 2]] * 20, [True] * 19)["long"] == 40
    assert q("cn", [[10, 2]] * 20, [True] * 3 + [False] + [True] * 15)["short"] is None
    hk = [[0, 100]] + [[80, 100]] * 13
    assert q("hk", hk, [True] * 13)["short"] == -100
    hk[13] = None
    assert q("hk", hk, [True] * 13)["long"] is None
    data = [[10, 1, 10], [20, 200, 1000]] + [[10, 1, 10]] * 3 + [[50, 1, 2]] * 20
    assert q("us", data, [True] * 24)["short"] == pytest.approx(100 * 204 / 1040)
    assert q("us", data, [True] * 24)["long"] == 50
    data[6] = None
    assert q("us", data, [True] * 24)["long"] is None
    assert q("cn", [], [])["latest"] is None


def test_factor_uses_only_the_permitted_window_and_does_not_impute_missing():
    s = signals
    prior = {f"2026-01-{k:02d}": f"2026-01-{k - 1:02d}" for k in range(2, 21)}
    days = np.arange(20260101, 20260121)

    def make(hole=False):
        for i, d in enumerate(days):
            if hole and i == 5:
                continue
            yield int(d), str(d), np.array([[10, i + 1], [10, 1 if i != 5 else np.nan]], float)

    full = s.assemble("cn", make(), prior)
    assert full.available(days, 5, "activity") is None
    assert full.available(days, 6, "activity") == 4
    assert full.values(days, 6, "activity")[0] == pytest.approx(1.5)
    assert full.values(days, 11, "delayed")[0] == pytest.approx(1.5)
    assert full.values(days, 6, "opposite")[0] == pytest.approx(-1.5)
    assert np.isnan(full.values(days, 7, "activity")[1])
    assert np.isnan(full.values(days, 9, "older")).all()
    assert full.reference(days, 6, "activity")["day"] == "2026-01-05"
    missing = s.assemble("cn", make(True), prior)
    assert missing.available(days, 7, "activity") is None
    assert missing.available(days, 11, "activity") is None
    assert missing.available(days, 12, "activity") == 9


def test_weekly_lag_age_and_scope_break():
    def table(day):
        for i in range(6):
            yield (
                date_id(day + timedelta(7 * i)),
                "digest",
                np.array([[10 - i, 100], [0, 0]], float),
            )

    dates = np.array([date_id(FIRST + timedelta(i)) for i in range(55)])
    t = signals.assemble("hk", table(FIRST), {})
    assert t.available(dates, 33, "activity") is None
    assert t.values(dates, 34, "activity")[0] == pytest.approx(4 / 16)
    assert np.isnan(t.values(dates, 34, "activity")[1])
    assert t.available(dates, 52, "activity") is None
    before = signals.assemble("hk", table(date(2017, 3, 1)), {})
    assert not before.first.any()


def test_us_change_weights_share_counts_and_uses_disjoint_windows():
    data = np.array([[[1, 2]]] * 20 + [[[3, 10]]] * 4 + [[[900, 1000]]], float)
    assert signals._period("us", data)[0] == pytest.approx(0.5 - 912 / 1040)
    data[0, 0, 1] = np.nan
    assert np.isnan(signals._period("us", data)[0])


def test_reordered_positions_are_restricted_and_require_coverage():
    order = np.arange(100)
    x = np.arange(100, dtype=float)
    x[:70] = np.nan
    out, n = signals.reorder(order, x)
    assert n == 30 and np.array_equal(order[:70], out[:70])
    assert np.array_equal(np.sort(out), order)
    x[70] = np.nan
    assert np.array_equal(signals.reorder(order, x)[0], order)
    # A wide rank jump may reverse neighboring choices while missing slots stay fixed.
    y = np.zeros(100)
    y[1] = np.nan
    y[2] = 10
    out, _ = signals.reorder(order, y)
    assert list(out[:3]) == [2, 1, 0]
    assert np.array_equal(signals.reorder(order, y * 0)[0], order)
    assert not signals.sufficient(19, 40)
    assert not signals.sufficient(20, 67)
    assert signals.sufficient(20, 66)
