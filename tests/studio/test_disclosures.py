from datetime import date

import pytest

from rl_quant_trading.studio import disclosures as reports, evidence_archive as sec
from rl_quant_trading.studio.net import FeedError
from rl_quant_trading.studio.store import Store

NOW = date(2026, 12, 24)
HK = "00700.HK"


def south(**kwargs):
    return {
        "TRADE_DATE": str(NOW),
        "SECUCODE": HK,
        "MUTUAL_TYPE": "002",
        "INTERVAL_TYPE": "1",
        "SECURITY_NAME": "发行人",
        "HOLD_DATE": str(NOW),
        "HOLD_SHARES": 100,
        "HOLD_SHARES_RATIO": 10.5,
        "HOLD_SHARES_CHANGE": -20,
        **kwargs,
    }


def test_consolidated_holdings_are_never_summed():
    data = reports.grouped("hk", [south(), south(MUTUAL_TYPE="004")])
    assert len(data[str(NOW)][HK]) == 1
    assert data[str(NOW)][HK][0] == dict(shares=100, ratio=0.105, delta=-20, name="发行人")
    data = reports.grouped("hk", [south(), south(MUTUAL_TYPE="004", HOLD_SHARES=175)])
    assert HK not in data[str(NOW)]
    assert not reports.grouped(
        "hk", [south(MUTUAL_TYPE="001"), south(INTERVAL_TYPE="5"), south(HOLD_DATE="2026-12-25")]
    )
    with pytest.raises(FeedError):
        reports.grouped("hk", [south(), south()])


def test_listed_equity_excludes_bonds_and_future_columns():
    row = dict(
        TRADE_DATE="2026-12-24",
        SECURITY_TYPE_CODE="058001001",
        SECUCODE="600000.SH",
        TRADE_ID=321,
        BILLBOARD_BUY_AMT=2000,
        BILLBOARD_SELL_AMT=1750,
        BILLBOARD_NET_AMT=250,
        EXPLANATION="单日",
        D5_CLOSE_ADJCHRATE=944,
    )
    data = reports.grouped(
        "cn",
        [
            row,
            {**row, "TRADE_ID": 322, "EXPLANATION": "多日", "BILLBOARD_SELL_AMT": None},
            {**row, "SECUCODE": "118011.SH", "TRADE_ID": 323},
            {**row, "TRADE_ID": 324, "SECURITY_TYPE_CODE": "060"},
        ],
    )
    day = data[str(NOW)]
    assert list(day) == ["600000.SH"]
    a, b = day["600000.SH"]
    assert a["net"] == 250 and b["net"] is None
    assert not any("D5" in k for k in a)
    assert reports.china({**row, "BILLBOARD_NET_AMT": 33000})["net"] is None


def test_snapshots_pin_prior_versions_and_never_return_pre_listing_history(tmp_path):
    db = Store(tmp_path)
    assert reports.describe(db, "hk", NOW) is None
    rows = {HK: {"name": "发行人", "listed": "2026-08-01"}}
    data = reports.grouped("hk", [south()])
    reports.write(db, "hk", data)
    old = reports.describe(db, "hk", NOW)
    state = {"id": 1, "market": "hk", "asOf": str(NOW), "rows": rows, "disclosures": old}
    reports.write(db, "hk", {"2026-07-01": data[str(NOW)], "2026-12-25": data[str(NOW)]})
    reports.write(db, "hk", reports.grouped("hk", [south(HOLD_SHARES=110)]))
    assert reports.read(db, state)["items"][0]["shares"] == 100
    assert reports.read(db, state)["dates"] == [str(NOW)]
    state["disclosures"] = reports.describe(db, "hk", NOW)
    assert reports.read(db, state)["items"][0]["shares"] == 110
    assert len(reports.read(db, state, symbol=HK)["items"]) == 1
    assert not reports.read(db, state, day="2026-07-01")["items"][0]["lookup"]
    with pytest.raises(ValueError):
        reports.read(db, state, day="2026-12-25")
    with pytest.raises(ValueError):
        reports.read(db, state, symbol="XXX")
    assert not reports.read(db, {**state, "disclosures": None})["items"]


def test_us_index_uses_filing_day_accepts_same_day_but_rechecks_identity(tmp_path):
    db = Store(tmp_path)
    stamp = "2026-12-22"
    doc = "0000012345-26-001234"
    row = dict(symbol="XY", issuerKey="em:1234567", listed="2022-01-01", name="XY issuer")
    cik = "0000012345"
    entry = dict(
        period=stamp, published=stamp, side="P", shares=42, cik=cik, url=sec.filing_url(cik, doc)
    )
    db.put(sec.OWNERSHIP, "us", {"built": "test"})
    db.put(
        sec.OWNERSHIP,
        "us",
        [
            entry,
            {**entry, "published": "2026-12-25"},
            {**entry, "period": "2021-01-01"},
            {**entry, "url": "https://otherinvalid.com"},
        ],
        "XY",
    )
    assert reports.index_filings(db, db, {"XY": row}, NOW) == 1
    state = dict(
        market="us",
        id=1,
        asOf=str(NOW),
        disclosures=reports.describe(db, "us", NOW),
        rows={"XY": row},
    )
    result = reports.read(db, state)
    assert result["day"] == stamp
    assert len(result["items"]) == 1
    assert result["items"][0]["url"] == entry["url"]
    row["issuerKey"] = "em:8888888"
    assert not reports.read(db, state)["items"]
    row["cik"] = cik
    assert len(reports.read(db, state)["items"]) == 1
    row["cik"] = "0000000999"
    assert not reports.read(db, state)["items"]


def test_incomplete_pages_and_future_holdings_are_not_imported():
    class API:
        def __init__(self, count, rows):
            self.count, self.rows = count, rows

        def check(self):
            pass

        def json(self, *a, **kw):
            return {"success": True, "result": {"pages": 1, "count": self.count, "data": self.rows}}

    assert reports.fetch(API(1, [south()]), "hk", NOW, NOW) == [south()]
    for api in [
        API(2, [south()]),
        API(2, [south(), south()]),
        API(1, [south(TRADE_DATE="2026-12-25")]),
    ]:
        with pytest.raises(FeedError):
            reports.fetch(api, "hk", NOW, NOW)
