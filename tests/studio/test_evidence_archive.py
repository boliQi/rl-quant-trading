"""Offline source and timing checks for the optional large research archive."""

from datetime import date
import hashlib
import struct

import numpy as np
import pytest

from rl_quant_trading.studio import (
    archive_import,
    cn_archive as cn,
    evidence_archive as data,
    financial_history,
    hk_archive as hk,
    report_archive,
    sec_archive as sec,
)
from rl_quant_trading.studio.long_range import TradingBands
from rl_quant_trading.studio.net import Client, FeedError
from rl_quant_trading.studio.store import Store


DAY = date(2025, 6, 1)
CIK = "0000000321"
DOC = "0000000321-25-123456"
TICKER = "ABC"


def test_archive_safety_and_earliest_release(store, tmp_path):
    p = tmp_path / "source"
    p.write_bytes(b"ok")
    assert data.check_file(p, hashlib.sha256(b"ok").hexdigest()) == p
    with pytest.raises(ValueError):
        data.check_file(p, "invalid")
    with pytest.raises(ValueError):
        data.sec_manifest({"../not-allowed": {"size": 2, "sha256": "bad"}})
    with pytest.raises(ValueError):
        archive_import.sec_index(tmp_path, fetch=False)
    r = {"period": "2024-12-31", "published": "2025-03-01", "effective": "2025-03-05", "roe": 12}
    assert not data.eligible(date(2025, 3, 4), r)
    assert data.eligible(date(2025, 3, 5), r)
    assert not data.eligible(DAY, r, listed="2025-01-01")
    assert not data.eligible(DAY, {**r, "published": "2024-12-31"})
    assert not data.eligible(DAY, {**r, "published": "not-a-date"})
    assert not data.eligible(date(2026, 1, 1), {**r, "effective": "2025-08-31"})
    revised = {**r, "effective": "2025-05-01", "roe": 15}
    first = data.first_versions(
        [("a", revised), ("a", r), ("a", r), ("b", r), ("b", {**r, "roe": -5}), ("b", revised)]
    )
    assert first["a"] == [r] and not first["b"]
    status = data.save(store, "cn", {"a": [r], "b": [r]})
    assert status["records"] == 2
    with pytest.raises(ValueError, match="保留前次档案"):
        data.save(store, "cn", {"a": [revised]})
    assert list(data.collection(store, "cn", ["a"])) == [("a", [r])]
    assert list(data.records(store, "cn", {}, ["b"], DAY)) == [("b", r)]


def test_download_resume_integrity_and_no_replace(tmp_path):
    path = tmp_path / "in.bin"
    partial = tmp_path / "in.bin.part"
    partial.write_bytes(b"first ")
    digest = hashlib.sha256(b"first half").hexdigest()

    class Source:
        status_code = 206
        headers = {"Content-Range": "bytes 6-9/10"}

        def get(self, url, **kwargs):
            assert kwargs["headers"]["Range"] == "bytes=6-"
            return self

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def iter_content(self, n):
            yield b"half"

    def download():
        archive_import.download(Source(), path, "test/data", "abc", "in.bin", 10, digest)

    download()
    assert path.read_bytes() == b"first half" and not partial.exists()
    path.write_bytes(b"previous")
    with pytest.raises(ValueError):
        download()
    assert path.read_bytes() == b"previous"
    path.unlink()
    partial.write_bytes(b"wrong ")
    with pytest.raises(ValueError):
        download()
    assert not path.exists()
    partial.write_bytes(b"first ")
    Source.headers = {}
    with pytest.raises(FeedError):
        download()


def test_pit_format_earliest_complete_and_dates():
    rows = np.array(
        [
            (71, 20250201, 202404, 4, 0),
            (71, 20250301, 202404, 5, 0),
            (143, 20250301, 202404, 6, 0),
            (159, 20250301, 202404, 7, 0),
            (71, 20250401, 202404, 9, 0),
            (143, 20250401, 202404, 10, 0),
            (71, 20250425, 202501, 2, 0),
            (71, 20250425, 202501, 3, 0),
            (143, 20250425, 202501, 4, 0),
        ],
        dtype=cn.LAYOUT,
    )
    head = bytearray(72)
    struct.pack_into("<8sII", head, 0, b"QLPITD2\0", 2, cn.LAYOUT.itemsize)
    struct.pack_into("<Q", head, 32, len(rows))
    content = bytes(head) + rows.tobytes()
    [record] = list(cn.decode(content))
    assert (record["period"], record["published"]) == ("2024-12-31", "2025-03-01")
    assert (record["profitYoY"], record["roe"], record["salesYoY"]) == (5, 6, 7)
    assert not list(cn.decode(content, "2025-01-01"))
    for corrupt in [b"nothing", content[:-1], b"XXX" + content[3:]]:
        with pytest.raises(ValueError):
            list(cn.decode(corrupt))


def test_trade_bands_restrictions_and_monthly_membership(store):
    dates = np.array([20250102, 20250103, 20250106, 20250107, 20250108], dtype=np.int32)
    code = "600111.SH"
    src = {
        "open": [10, 10.5, 10, 10, 9.5],
        "close": [10, 10, 9.5, 10, 10],
        "low": [9.5] * 5,
        "high": [10.5] * 5,
        "factor": [1] * 5,
        "volume": [100] * 5,
        "up_limit": [11, 10.5, 10.5, 11, 11],
        "down_limit": [9, 9.5, 9.5, 9, 9.5],
    }

    def values(path):
        key = path.split("/")[-1].split(".")[0]
        return np.array([0, *src[key]], dtype="<f4").tobytes()

    bars, rules = cn.daily(values, code, dates)
    assert rules["up"] == [20250103] and rules["down"] == [20250106]
    assert rules["downAtOpen"] == [20250108]
    assert np.all(bars[:, 5] == 10000)
    session = cn.intervals(b"600111.SH\t2025-01-02\t2025-01-07\n")
    extra = bars[[4] * 128].copy()
    extra[:, 0] = [
        int(str(v).replace("-", "")) for v in np.busday_offset("2025-01-08", np.arange(1, 129))
    ]
    store.write_bars("bench_cn", "000905.SH", "mock", np.vstack([bars, extra]))
    store.write_bars(cn.QUOTED, code, "mock", bars)
    store.put(cn.MEMBERS, "cn", {"csi500": session})
    store.put(cn.RULES, "cn", {**rules, "st": [[20250107, 20250107]]}, code)
    p, member, expected, meta = cn.read_subset(store, "csi500", int(extra[-1, 0]))
    assert expected[:5].tolist() == [0, 1, 1, 1, 0] and not expected[5:].any()
    assert member[:5, 0].tolist() == [False, True, True, True, False]
    bands = TradingBands(p)
    assert not bands.entry(p, 1, 0)
    assert not bands.exit(p, 2, 0)
    assert not bands.entry(p, 3, 0)
    assert bands.exit(p, 3, 0) and bands.entry(p, 4, 0)
    assert not bands.sell_open(p, 4, 0) and bands.sell_open(p, 2, 0)
    assert meta["constraints"] == {"dates": 5, "st": 1}
    with pytest.raises(ValueError):
        cn.intervals(b"x\t2012-01-01\t2021-12-31")
    with pytest.raises(ValueError):
        cn.aligned(np.array([1, 4, 5], dtype="<f4").tobytes(), 2)


def test_two_values_and_independent_hk_release():
    r = {
        "period": "2024-12-31",
        "periodType": "2024年年报",
        "kind": "年报",
        "fiscalEnd": "12-31",
        "start": "2024-01-01",
        "sales": 100,
        "profit": -12,
        "profitYoY": -15,
        "roe": -10,
        "ccy": "HKD",
    }
    observed = {
        "symbol": "00001.HK",
        "period": r["period"],
        "published": "2025-03-04",
        "currency": "CNY",
        "amounts": [100, -12],
        "profitYoY": -15.01,
        "roe": -10,
    }
    notice = {
        "kind": "filing",
        "symbol": "00001.HK",
        "day": "2025-03-03",
        "url": "https://example.com/1",
    }

    def checked(o=observed, n=notice, today=DAY):
        return hk.corroborate(r, o, n, today, "2020-12-31")

    assert checked()["effective"] == "2025-03-04"
    assert checked(today=date(2025, 3, 3)) is None
    assert checked(n={**notice, "symbol": "00002.HK"}) is None
    for change in (
        {"currency": "HKD"},
        {"amounts": [100, 12]},
        {"period": "2024-06-30"},
        {"roe": 1},
        {"published": "2025-03-05"},
    ):
        assert not checked({**observed, **change})
    assert hk.normalized(r, {})["ccy"] == ""
    assert hk.normalized(r, {r["period"]: [100, -12]})["ccy"] == "CNY"
    assert r["ccy"] == "HKD"


def test_unique_company_match_and_links():
    rows = {"A": {}, "B": {"cik": "0000000001"}, "C": {}, "D": {}, "BRK.B": {}}
    companies = [("123", "operating", ["A", "B", "C", "BRK-B"]), ("456", "other", ["C", "D"])]
    assert sec.issuer_map(rows, companies) == {
        "A": "0000000123",
        "BRK.B": "0000000123",
        "D": "0000000456",
    }
    assert data.filing_url(CIK, DOC) == f"{data.DOCUMENT}321/000000032125123456/{DOC}-index.html"
    for cik, adsh in [("../", DOC), (CIK, "../index"), (CIK, DOC + "#")]:
        with pytest.raises(ValueError):
            data.filing_url(cik, adsh)


def test_same_accession_currency_and_quarter():
    item = {
        "form": "10-Q",
        "fp": "Q2",
        "period": "20250331",
        "filed": "20250424",
        "accepted": "2025-04-25 09:00",
        "adsh": DOC,
        "cik": "321",
    }
    facts = [
        (sec.SALES[0], "20250331", "2", 240),
        (sec.SALES[0], "20240331", "2", 200),
        (sec.PROFIT, "20250331", "2", 24),
        (sec.PROFIT, "20240331", "2", -12),
        (sec.PROFIT, "20250331", "1", 11),
        (sec.EQUITY, "20240930", "0", 50),
        (sec.EQUITY, "20250331", "0", 70),
    ]
    r = sec.statement(item, facts, DAY)
    assert r["profit"] == 24 and r["roe"] == 40 and r["salesYoY"] == 20 and r["profitYoY"] == 300
    assert r["published"] == "2025-04-24" and r["effective"] == "2025-04-25"
    assert not sec.statement(item, facts, date(2025, 4, 24))
    assert not sec.statement({**item, "form": "10-Q/A"}, facts, DAY)
    assert not sec.statement(item, [*facts, (sec.PROFIT, "20250331", "2", 9)], DAY)
    assert not sec.statement(item, facts[4:], DAY)
    assert sec.statement(item, facts, DAY)["cik"] == CIK
    assert not sec.unique_statement(
        item, {("us-gaap/2025", "USD"): facts[:2], ("us-gaap/2025", "CNY"): facts[2:4]}, DAY
    )
    assert not sec.unique_statement(
        item, {("us-gaap/2025", "USD"): facts, ("us-gaap/2025", "CNY"): facts}, DAY
    )
    assert not sec.unique_statement(item, {("ifrs/2025", "USD"): facts}, DAY)
    assert sec._monthend(date(2022, 1, 1), 0) == "20211231"
    assert sec._monthend(date(2024, 3, 2), 12) == "20230228"


def test_ifrs_scope_and_foreign_document():
    item = {
        "form": "20-F",
        "fp": "FY",
        "period": "20241231",
        "filed": "20250411",
        "accepted": "2025-04-11 09:00",
        "adsh": DOC,
        "cik": "321",
    }
    facts = [
        ("Revenue", "20241231", "4", 110),
        ("Revenue", "20231231", "4", 100),
        ("ProfitLossAttributableToOwnersOfParent", "20241231", "4", 6),
        ("ProfitLossAttributableToOwnersOfParent", "20231231", "4", 5),
        ("EquityAttributableToOwnersOfParent", "20241231", "0", 60),
        ("EquityAttributableToOwnersOfParent", "20231231", "0", 40),
    ]
    value = sec.unique_statement(item, {("ifrs/2024", "JPY"): facts}, DAY)
    assert value["taxonomy"] == "IFRS" and value["ccy"] == "JPY"
    assert value["roe"] == 12 and value["profitYoY"] == 20 and value["salesYoY"] == 10
    assert not sec.statement({**item, "form": "6-K"}, facts, DAY, currency="JPY", taxonomy="ifrs")
    assert not sec.statement(item, facts, DAY, currency="JPY", taxonomy="us-gaap")


def test_form4_distinct_acquisitions_dedup_and_exclusions():
    filing = {
        "ISSUERCIK": "321",
        "ISSUERTRADINGSYMBOL": "aBc",
        "FILING_DATE": "12-MAY-2025",
        "DOCUMENT_TYPE": "4",
        "ACCESSION_NUMBER": DOC,
    }
    row = {
        "ACCESSION_NUMBER": DOC,
        "TRANS_DATE": "10-MAY-2025",
        "SECURITY_TITLE": "Class A Common Stock",
        "TRANS_CODE": "P",
        "NONDERIV_TRANS_SK": "1",
        "TRANS_ACQUIRED_DISP_CD": "A",
        "EQUITY_SWAP_INVOLVED": "0",
        "TRANS_SHARES": "45.5",
    }
    transactions = [row, row, {**row, "NONDERIV_TRANS_SK": "2", "TRANS_SHARES": "1.5"}]
    for i, change in enumerate(
        [
            {"TRANS_SHARES": "nan"},
            {"TRANS_CODE": "S"},
            {"EQUITY_SWAP_INVOLVED": "1"},
            {"SECURITY_TITLE": "common stock units"},
            {"TRANS_DATE": "15-MAY-2025"},
            {"TRANS_ACQUIRED_DISP_CD": "D"},
        ]
    ):
        transactions.append({**row, **change, "NONDERIV_TRANS_SK": str(i + 3)})
    [(code, trade)] = list(sec.trades([filing], transactions, {TICKER: CIK}, DAY))
    assert code == TICKER and trade["shares"] == 47 and trade["period"] == "2025-05-10"
    assert trade["published"] == "2025-05-12"
    assert not list(sec.trades([filing], transactions, {TICKER: CIK}, date(2025, 5, 11)))
    assert not list(
        sec.trades([{**filing, "DOCUMENT_TYPE": "4/A"}], transactions, {TICKER: CIK}, DAY)
    )
    assert not list(sec.trades([filing], transactions, {TICKER: "0000000123"}, DAY))


def test_timeline_does_not_mix_companies_or_future_documents(store):
    state = {"market": "us", "id": 1, "rows": {TICKER: {"cik": CIK, "listed": "2020-01-01"}}}
    assert not store.archive_items("us", TICKER, [data.BOOK])
    assert not (store.root / "history").exists()
    tape = Store(store.root / "history")
    r = {"period": "2024-09-30", "published": "2024-10-30", "cik": CIK}
    data.save(tape, "us", {TICKER: [r, {**r, "cik": "9"}, {**r, "effective": "2025-07-01"}]})
    trade = {"period": "2025-04-01", "published": "2025-04-03", "cik": CIK}
    data.save(
        tape,
        "us",
        {TICKER: [trade, {**trade, "published": "2025-07-01"}, {**trade, "period": "2010-01-01"}]},
        kind=data.OWNERSHIP,
    )
    archive = financial_history.timeline(store, state, TICKER, today=DAY)["archive"]
    assert archive["ownership"] == [trade] and archive["matched"] == [r]
    assert archive["info"]["records"] == 3
    assert list(data.records(tape, "us", state["rows"], [TICKER], DAY)) == [(TICKER, r)]


def test_skip_sparse_historical_periods_only_on_request(store, monkeypatch):
    monkeypatch.setattr(report_archive, "batch", lambda *args: [])

    def run(**opts):
        return report_archive.capture(store, Client(), "cn", DAY, since=date(1991, 1, 1), **opts)

    with pytest.raises(FeedError):
        next(run())
    assert next(run(skip_sparse=True)) == ("1991-03-31", 0)
    assert store.get("dated_reports", "cn", "1991-03-31") is None
    store.put("dated_reports", "cn", {"data": {str(i): {} for i in range(120)}}, "1991-03-31")
    with pytest.raises(FeedError):
        next(run(force=True, skip_sparse=True))
