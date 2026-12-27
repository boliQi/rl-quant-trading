"""Macro history is descriptive, with explicit data gaps and no portfolio input."""

import csv
from datetime import date, datetime, timedelta, timezone
from io import BytesIO, StringIO
from types import SimpleNamespace
from zipfile import ZipFile

import numpy as np
import pytest

from rl_quant_trading.studio import indices, library, rate_archive as ar, rate_study as study
from rl_quant_trading.studio.markets import date_id, iso
from rl_quant_trading.studio.net import Cancelled, FeedError
from rl_quant_trading.studio.store import Store

LAST = date(2026, 12, 25)
NOW = datetime(2026, 12, 25, 10, tzinfo=timezone.utc)


def sheet(filename, rows):
    raw = BytesIO()
    content = StringIO()
    csv.writer(content).writerows(rows)
    with ZipFile(raw, "w") as z:
        z.writestr(filename, content.getvalue().encode())
    return raw.getvalue()


def test_daily_policy_series_validate_identity_missing_values_and_dates():
    header = (
        ["FREQ", "Frequency", "REF_AREA"]
        + ["-"] * 9
        + ["Series", "2026-12", "2026-12-21", "2026-12-22", "2026-12-26"]
    )
    rows = [
        ["D", "Daily", s] + [""] * 9 + ["D:" + s, "", str(i), "NaN", "3"]
        for i, s in enumerate(ar.AREAS)
    ]

    def parse(records):
        return ar.policy_rates(sheet("WS_CBPOL_csv_col.csv", [header, *records]), LAST)

    assert parse(rows) == {
        "china": {20261221: 0.0},
        "hongkong": {20261221: 1.0},
        "fed": {20261221: 2.0},
    }
    for wrong in (rows[:-1], rows + rows[:1], rows[:-1] + [rows[-1][:-1]]):
        with pytest.raises(FeedError):
            parse(wrong)
    rows[0][12] = "D:HK"
    with pytest.raises(FeedError):
        parse(rows)
    with pytest.raises(FeedError):
        ar.policy_rates(sheet("../data.csv", [header]), LAST)


def test_reference_crosses_require_both_currencies_on_the_same_day():
    header = ["Date", "USD", "CNY", "JPY", "HKD", ""]
    rows = [
        ["2026-12-21", "2", "14", "250", "15.4", ""],
        ["2026-12-22", "1.1", "N/A", "156", "8.8", ""],
        ["2026-12-23", "", "7.4", "152", "7.4", ""],
    ]

    def read(records):
        return ar.exchange_rates(sheet("eurofxref-hist.csv", [header, *records]), LAST)

    data = read(rows)
    assert data["dollar"] == {20261221: 7}
    assert data["peg"] == {20261221: 7.7, 20261222: 8}
    assert data["yuan"] == {20261221: 1.1, 20261223: 1}
    assert data["yen"][20261221] == 125
    assert 20261223 not in data["euro"]
    with pytest.raises(FeedError):
        read(rows + [["2026-12-22", "0", "6", "140", "8", ""]])
    with pytest.raises(FeedError):
        read(rows + [["2026-12-21", "1", "6", "140", "8", ""]])


def test_yields_parse_history_and_annual_xml_without_guessing_maturities():
    out = ar.curve_history(b"Date,2 Yr,10 Yr\n2/2/90,5.25,5.1\n12/31/24,,4.15\n", LAST)
    assert out["us2"] == {19900202: 5.25}
    assert out["us10"] == {19900202: 5.1, 20241231: 4.15}
    xml = b"""<feed><properties><NEW_DATE>2025-02-17T00:00:00</NEW_DATE>
        <BC_10YEAR>4.15</BC_10YEAR><BC_2YEAR>4.5</BC_2YEAR></properties></feed>"""
    ar.append_curve(out, xml, 2025, LAST)
    assert out["us2"][20250217] == 4.5 and out["us10"][20250217] == 4.15
    with pytest.raises(FeedError):
        ar.append_curve(out, xml, 2026, LAST)
    with pytest.raises(FeedError):
        ar.append_curve(out, b"<!ENTITY x> " + xml, 2025, LAST)
    with pytest.raises(FeedError, match="重复"):
        ar.append_curve(
            out, xml.replace(b"</properties>", b"<BC_2YEAR>4</BC_2YEAR></properties>"), 2025, LAST
        )
    assert ar.curve_history(b"Date,10 YR\n1/2/03,-1.23\n", LAST, real=True) == {
        "real10": {20030102: -1.23}
    }


def test_missing_archived_year_and_corrupted_zip_are_feed_failures(monkeypatch):
    values = {key: {year * 10000 + 102: 1 for year in range(1954, 2027)} for key in ar.METRICS}
    ar._verify_span(values, date(2027, 1, 6))
    del values["us2"][20250102]
    with pytest.raises(FeedError, match="整年"):
        ar._verify_span(values, LAST)

    def fail(*args):
        raise ar.CompressionError("truncated")

    monkeypatch.setattr(ar, "ZipFile", fail)
    with pytest.raises(FeedError, match="压缩包"):
        ar.policy_rates(b"?", LAST)


def records(n=1200):
    days = np.array([date_id(LAST - timedelta(days=i)) for i in reversed(range(n))])
    price = 100 + np.arange(n) * 0.1
    bars = np.column_stack((days, price, price, price, price, np.ones(n), np.ones(n)))
    return bars, [[int(d), float(v)] for d, v in zip(days, np.arange(n) * 0.005)]


def test_refresh_is_shared_atomic_optional_and_retains_complete_history(monkeypatch, tmp_path):
    db = Store(tmp_path)
    _, points = records()
    values = {k: dict(points) for k in ar.METRICS}
    calls = []
    monkeypatch.setattr(ar, "_collect", lambda *args: calls.append(1) or values)
    client = SimpleNamespace(check=lambda: None)
    assert ar.refresh(db, client, now=NOW, manual=False) is None and not calls
    assert ar.refresh(db, client, now=NOW)
    prior = db.get(ar.KEY, "global")
    assert prior["through"] == str(LAST)
    assert ar.refresh(db, client, now=NOW, manual=False) is None and len(calls) == 1
    values["fed"].pop(points[53][0])
    tomorrow = NOW + timedelta(days=1)
    assert ar.refresh(db, client, now=tomorrow, manual=False) is False
    assert db.get(ar.STATUS, "global")["failure"] is True
    assert db.get(ar.KEY, "global") == prior and len(calls) == 2
    with pytest.raises(FeedError):
        ar.refresh(db, client, now=tomorrow)

    def stop(*a):
        raise Cancelled("stop")

    monkeypatch.setattr(ar, "_collect", stop)
    with pytest.raises(Cancelled):
        ar.refresh(db, client, now=tomorrow, manual=True)
    assert db.get(ar.KEY, "global") == prior
    library.validate("cn", "rates", 0)


def test_lookback_boundaries_method_breaks_and_stale_information():
    measure = ar.METRICS["china"]
    x = date(2019, 8, 20).toordinal()
    source = np.arange(x - 200, x + 200)
    data = np.full(len(source), 4.0)
    data[source >= x] = 3.8
    signal = np.array([x + 2, x + 3, x + 92, x + 93, x + 212, x + 213])
    valid, recent, prior, change, group = study._calendar(signal, source, data, measure)
    assert valid.tolist() == [True, False, False, True, True, False]
    assert source[recent[0]] == x - 1 and source[prior[3]] == x
    assert np.all(group[valid] == 1) and np.all(change[valid] == 0)
    # A missing observation may be replaced only by a recent earlier one.
    valid, j, k, *_ = study._calendar(
        np.array([x + 3]), np.array([x - 91, x - 1, x + 1]), np.array([1.0, 1.0, 1.0]), measure
    )
    assert valid.tolist() == [True] and j[0] == 1 and k[0] == 0
    days = np.array([101, 102, 103])
    assert study._calendar(days + 3, days, np.array([-1.0, 0.0, 100.0]), ar.METRICS["slope"])[
        -1
    ].tolist() == [0, 1, 2]
    assert study._calendar(
        np.array([193]), np.array([100, 190]), np.array([7.0, 7.07]), ar.METRICS["dollar"]
    )[-1].tolist() == [2]


@pytest.mark.parametrize("h", [5, 63])
def test_offsets_use_next_close_and_one_observation_per_full_horizon(h):
    bars, points = records()
    spec = ar.METRICS["us10"]
    report = study.evaluate(bars, points, spec, h, detail=True)
    first = report["details"][0]
    assert first[0] == int(bars[93, 0]) and first[1] == points[90][0] and first[3] == points[0][0]
    assert first[5:8] == [45.0, 2, 0]
    assert first[8] == int(bars[94, 0]) and first[10] == int(bars[94 + h, 0])
    assert first[-1] == pytest.approx(bars[94 + h, 4] / bars[94, 4] - 1, abs=1e-8)
    assert report["pending"] == h + 1 and report["uncovered"] == 93
    assert report["rows"][0]["windows"] == len(report["details"]) == len(bars) - h - 94
    assert report["rows"][1]["offsets"] == 0 and "median" not in report["rows"][1]
    assert report["rows"][3]["relative"] == 0 and report["rows"][0]["positive"] == 1
    for phase in range(h):
        bucket = [r for r in report["details"] if r[7] == phase]
        assert all(p[10] == n[8] for p, n in zip(bucket, bucket[1:]))
    latest = study.evaluate(bars, points, spec, h, start=int(bars[-185, 0]), detail=True)
    assert all(r[0] >= bars[-185, 0] for r in latest["details"])
    if h == 63:
        assert latest["rows"][0]["offsets"] == 0
    # Change only future prices and future fixes. Earlier completed results stay put.
    later = bars.copy()
    later[780:, 4] *= 1.5
    revised = [(d, v + 0.5 if d >= bars[780, 0] else v) for d, v in points]
    after = study.evaluate(later, revised, spec, h, detail=True)
    previous = [r for r in report["details"] if r[10] < bars[780, 0]]
    assert previous == after["details"][: len(previous)]


def test_exclusions_never_compress_phase_dates_and_no_fabricated_quotes():
    bars, points = records()
    series = points[:400] + points[440:]
    clipped = np.vstack([bars[:700], bars[731:]])
    results = study.evaluate(clipped, series, ar.METRICS["fed"], 5, detail=True)
    assert results["gaps"] == 6 and results["missing"] > 0
    for row in results["details"]:
        i = int(np.searchsorted(clipped[:, 0], row[0]))
        assert row[7] == (i - 93) % 5
        assert (date.fromisoformat(iso(row[0])) - date.fromisoformat(iso(row[1]))).days <= 13
    assert "details" not in study.evaluate(bars, points, ar.METRICS["fed"], 5)
    assert study.evaluate(bars[:12], points, ar.METRICS["fed"], 63)["rows"] == []
    bars[620, 4] = np.nan
    with pytest.raises(ValueError):
        study.evaluate(bars, points, ar.METRICS["fed"], 5)


def test_load_filters_to_active_price_date_and_never_reads_unlisted_indexes(tmp_path):
    db = Store(tmp_path)
    bars, points = records()
    snap = {"market": "us", "asOf": iso(bars[-24, 0]), "id": 4}
    for query in (
        {"index": "^VIX"},
        {"index": "bad"},
        {"h": "1"},
        {"series": "?"},
        {"since": "2027"},
        {"detail": "true"},
        {"validation": "2"},
    ):
        with pytest.raises(ValueError):
            study.read(db, snap, query)
    assert study.read(db, snap, {})["result"] is None
    db.write_bars(indices.key("us"), "^GSPC", "mock", bars)
    db.put(ar.KEY, "global", ar.build({name: dict(points) for name in ar.METRICS}, LAST))
    response = study.read(db, snap, {"h": "63", "since": "2024"})
    assert response["series"] == "fed" and response["end"] == snap["asOf"]
    assert response["result"]["current"]["day"] == snap["asOf"]
    assert len(response["catalog"]) == len(ar.METRICS)
    assert all(i["key"] != "^VIX" for i in response["indexes"])
