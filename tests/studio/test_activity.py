from datetime import date, timedelta

import pytest

from fixtures_market import NOW
from rl_quant_trading.studio import activity as a
from rl_quant_trading.studio.net import Client, FeedError

DAY = date(2026, 12, 24)
CODE = "600000.SH"
STOCK = {"name": "模拟", "sector": "工业", "quote": {"date": str(DAY), "price": 10}}
URL = "https://example.com/finance"


def test_margin_requires_correct_issuer_date_price_and_arithmetic():
    row = dict(
        SECUCODE=CODE,
        DATE=str(DAY),
        RZYE=1500,
        RZMRE=130,
        RZCHE=30,
        RZJME=100,
        RQYL=30,
        RQYE=300,
        RZRQYE=1800,
        SPJ=10,
        SZ=10000,
        RZYEZB=15,
    )
    stocks = {CODE: STOCK}
    assert a.parse_cn([row], stocks, DAY)[CODE] == [1500, 130, 30, 100, 15, 30, 300]
    assert a.parse_cn([dict(row, RZYEZB=1.5)], stocks, DAY)[CODE][4] is None
    for field in ("SPJ", "RZCHE", "RZRQYE", "RQYE"):
        assert not a.parse_cn([{**row, field: 11}], stocks, DAY)
    assert not a.parse_cn([row], {}, DAY)
    with pytest.raises(FeedError):
        a.parse_cn([row], stocks, DAY - timedelta(days=1))
    with pytest.raises(FeedError):
        a.parse_cn([row, row], stocks, DAY)


def test_weekly_positions_keep_explicit_zero_but_never_invent_one():
    header = ",".join(a.SFC_HEADER) + "\r\n"
    records = header + "24/12/2026,1,ONE,0,0\n24/12/2026,5,FIVE,42000,508200\n"
    stocks = {s: STOCK for s in ["00001.HK", "00005.HK", "00008.HK"]}
    positions = a.parse_hk(records.encode(), stocks, DAY)
    assert positions == {"00001.HK": [0, 0], "00005.HK": [42000, 508200]}
    with pytest.raises(FeedError):
        a.parse_hk(records.encode(), stocks, DAY - timedelta(days=1))
    target = "https://www.sfc.hk/-/media/EN/pdf/spr/2026/12/24/Short_Position_Reporting_Aggregated_Data_20261224.csv"
    body = "".join(
        f'<a href="{href}">CSV</a>'
        for href in [
            target,
            target.replace("sfc.hk", "example.org"),
            target.replace("https", "http"),
            target.replace("20261224", "20261225"),
        ]
    )
    assert a.sfc_links(body.encode(), DAY) == {DAY: target}
    with pytest.raises(FeedError):
        a.sfc_links(body.encode(), DAY - timedelta(days=1))


def test_short_sale_turnover_is_not_doubled_and_includes_fractional_volume():
    rows = [
        a.FINRA_HEADER,
        "20261224|BRK/B|35.25|6|100|B,Q,N",
        "20261224|A|8|19|10|Q",
        "20261224|B|40|10|10|Q",
        "20261224|C|7|0|20|Q",
        "4",
    ]
    stocks = {"BRK.B": STOCK, "A": STOCK, "B": STOCK, "C": dict(STOCK, listed="2026-12-25")}
    data = "\r\n".join(rows).encode()
    assert a.parse_us(data, stocks, DAY) == {"BRK.B": [35.25, 6, 100, 35.25]}
    for bad in [data[:-1], data.replace(b"20261224", b"20261225"), data.replace(b"Total", b"Bad")]:
        with pytest.raises(FeedError):
            a.parse_us(bad, stocks, DAY)


def test_partial_margin_sheet_never_blends_dates(store):
    syms = [CODE, "000001.SZ", "920000.BJ"]
    stocks = {s: STOCK for s in syms}
    rows = {s: [1000, 100, 30, 70, 10, 15, 300] for s in stocks}
    old = a.save(store, "cn", DAY, URL, rows)
    assert old == a.save(store, "cn", DAY, URL, rows)
    tomorrow = DAY + timedelta(days=1)
    a.save(store, "cn", tomorrow, URL, {CODE: [1200, 230, 30, 200, 12, 13, 260]})
    ss = {"market": "cn", "id": 9, "rows": stocks, "activity": a.catalog(store, "cn", tomorrow)}
    result = a.read(store, ss)
    assert (
        result["day"] == str(DAY)
        and len(result["items"]) == 3
        and not result["sheets"][0]["complete"]
    )
    custom = a.read(store, ss, day=str(tomorrow))
    assert a.read(store, ss, symbol=CODE)["items"][0]["day"] == str(tomorrow)
    assert len(a.read(store, ss, symbol=CODE, day=str(DAY))["sheets"]) == 1
    assert len(custom["items"]) == 1 and custom["items"][0]["delta"] == 200
    a.save(store, "cn", tomorrow, URL, rows)
    # A later release cannot silently alter a previously published reference.
    assert a.read(store, ss, day=str(tomorrow)) == custom
    assert a.default_day("cn", a.catalog(store, "cn", tomorrow)) == str(tomorrow)
    with pytest.raises(FeedError):
        a.save(store, "cn", DAY, URL, {CODE: rows[CODE]})
    with pytest.raises(ValueError):
        a.read(store, ss, day="2026-10-12")
    with pytest.raises(ValueError):
        a.read(store, ss, symbol="Unknown")
    assert len(a.catalog(store, "cn", DAY)) == 1


def test_stock_series_requires_adjacent_dates_and_never_crosses_markets(store):
    for code, day in (("A", DAY), ("B", DAY - timedelta(days=1)), ("A", DAY - timedelta(days=2))):
        a.save(store, "us", day, URL, {code: [31, 5, 100, 31]})
    a.save(store, "hk", DAY, URL, {"00001.HK": [80, 400]})
    headers, meta = a.collect(store, Client(), "us", {"A": STOCK}, DAY, NOW, offline=True)
    assert meta["count"] == 1 and meta["state"] == "cached" and len(headers) == 3
    assert a.collect(store, Client(), "cn", {}, DAY, NOW, offline=True) == ([], None)
    ss = {"market": "us", "id": 7, "rows": {"A": STOCK}, "activity": headers}
    data = a.read(store, ss, symbol="A")
    assert all("delta" not in v for v in data["items"])
    assert len(data["items"]) == 2 and data["items"][0]["volumeRatio"] == 31
    assert a.adjacent("hk", "2026-12-24", "2026-12-18")
    assert not a.adjacent("hk", "2026-12-24", "2026-12-11")


def test_published_cross_section_and_live_archive_are_labeled_and_separate(store):
    shares = {"00001.HK": STOCK}

    def put(day, n):
        a.save(store, "hk", day, URL, {"00001.HK": [n, 500]})

    put(DAY, 10)
    frozen = a.catalog(store, "hk", DAY)
    ss = {"market": "hk", "id": 9, "rows": shares, "asOf": str(DAY), "activity": frozen}
    put(DAY, 12)
    put(DAY - timedelta(days=7), 8)
    put(DAY + timedelta(days=7), 111)
    snap = a.read(store, ss)
    current = a.read(store, ss, archived=True)
    assert not snap["archive"] and not snap["different"]
    assert snap["items"][0]["shortShares"] == 10
    assert current["archive"] and current["different"] and current["breaks"] == 0
    assert current["items"][0]["shortShares"] == 12
    assert current["items"][0]["delta"] == 4
    assert len(current["sheets"]) == 2 and current["day"] == ss["asOf"]
    assert a.catalog(store, "hk", DAY)[0]["id"] != frozen[0]["id"]


def test_three_year_calendar_and_hong_kong_reporting_scope():
    assert a.wanted("us", date(2025, 1, 10), 2)[1] == date(2025, 1, 8)
    assert a.wanted("cn", date(2024, 2, 19), 2)[1] == date(2024, 2, 8)
    assert a.wanted("cn", date(2025, 2, 5), 2)[1] == date(2025, 1, 27)
    assert a.wanted("cn", date(2026, 12, 25), 750)[-1] == date(2023, 11, 23)
    assert a.wanted("us", date(2026, 12, 24), 750)[-1] == date(2023, 12, 29)
    assert not a.adjacent("hk", "2017-03-17", "2017-03-10")
    assert a.adjacent("hk", "2017-03-24", "2017-03-17")
    assert not a.gaps("hk", [{"day": "2017-03-17"}, {"day": "2017-03-10"}])
    assert a.gaps("us", [{"day": "2025-01-10"}, {"day": "2025-01-07"}]) == 1


def test_period_import_keeps_committed_files_after_cancel(store, monkeypatch):
    from rl_quant_trading.studio.net import Cancelled

    client = Client()
    seen = []

    def fetch(_, m, stocks, d, links):
        seen.append(d)
        if len(seen) == 2:
            client.stop.set()
        return {"A": [31, 5, 100, 31]}, URL

    monkeypatch.setattr(a, "load_day", fetch)
    with pytest.raises(Cancelled):
        a.refresh_files(store, client, "us", {"A": STOCK}, DAY, count=5)
    assert len(a.catalog(store, "us", DAY)) == 1
    assert a.refresh_files(store, Client(), "us", {"A": STOCK}, DAY, count=5) == (4, [])
    assert len(a.catalog(store, "us", DAY)) == 5 and seen.count(DAY) == 1


def test_large_batch_saves_checked_dates_before_cancel_and_has_no_network_write_lock(
    store, monkeypatch
):
    from rl_quant_trading.studio.net import Cancelled

    client = Client()
    dates = []

    def fetch(_, m, stocks, d, links):
        with store.db() as con:
            con.execute("PRAGMA busy_timeout=10")
            con.execute("BEGIN IMMEDIATE")
        dates.append(d)
        if len(dates) == 16:
            client.stop.set()
        return {"A": [1, 2, 3, 4]}, URL

    monkeypatch.setattr(a, "load_day", fetch)
    with pytest.raises(Cancelled):
        a.refresh_files(store, client, "us", {"A": STOCK}, DAY, count=24)
    assert len(a.catalog(store, "us", DAY)) == 15
    assert a.refresh_files(store, Client(), "us", {"A": STOCK}, DAY, count=24) == (9, [])
    assert len(a.catalog(store, "us", DAY)) == 24


def test_period_batches_keep_fetched_times_and_reject_a_single_corrupt_date(store, monkeypatch):
    dates = a.wanted("us", DAY, 3)
    stamp = "2026-07-01T00:00:00+00:00"
    packets = [(d, URL, {"A": [4, 3, 2, 1]}, stamp) for d in dates]
    save = a.save_sheet

    def broken(con, m, day, *args, **kwargs):
        key = save(con, m, day, *args, **kwargs)
        if day == dates[1]:
            raise ValueError("bad rows")
        return key

    monkeypatch.setattr(a, "save_sheet", broken)
    misses = []
    with store.db() as con:
        assert a._write_batch(con, "us", packets, misses) == 2
    rows = a.catalog(store, "us", DAY)
    assert [(x["day"], x["fetched"]) for x in rows] == [(str(d), stamp) for d in dates[::2]]
    assert misses == [(str(dates[1]), "bad rows")]


def test_extended_series_retains_the_early_hk_scope_and_suppresses_zeroes(store, monkeypatch):
    links = {date(2012, 8, 31): URL, date(2017, 3, 17): URL}
    stocks = {str(i): STOCK for i in range(2200)}
    monkeypatch.setattr(Client, "get", lambda *args, **kw: b"ok")
    monkeypatch.setattr(a, "parse_hk", lambda *_: {str(i): [5, 10] for i in range(86)})
    assert len(a.load_day(Client(), "hk", stocks, date(2012, 8, 31), links)[0]) == 86
    with pytest.raises(FeedError):
        a.load_day(Client(), "hk", stocks, date(2017, 3, 17), links)
