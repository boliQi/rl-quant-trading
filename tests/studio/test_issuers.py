"""A shared source organization ID permits research links, never price or position joins."""

from copy import deepcopy
from datetime import datetime
from threading import RLock
from types import SimpleNamespace

import pytest

from rl_quant_trading.studio import issuers, notice_history
from rl_quant_trading.studio.store import Store

NOW = datetime.fromisoformat("2026-12-27T01:45:00+00:00")
KEY = "em:12345678"
SH, HK, ADR = "600001.SH", "00001.HK", "ONE"


def setup(tmp_path):
    states = {}
    for m, s in (("cn", SH), ("hk", HK), ("us", ADR)):
        day = "2026-12-25" if m == "cn" else "2026-12-24"
        states[m] = {
            "market": m,
            "id": 1,
            "created": NOW.isoformat(),
            "asOf": day,
            "rows": {
                s: {
                    "issuerKey": KEY,
                    "symbol": s,
                    "name": "公司",
                    "quote": {"date": day},
                    "listed": "2020-05-01",
                }
            },
            "evidence": {s: {"items": [], "newsChecked": True}},
            "schedule": {},
        }
    db = Store(tmp_path)
    return SimpleNamespace(
        lock=RLock(), db=db, state=lambda m, required=False: states.get(m)
    ), states


def item(symbol, **overrides):
    return {
        "title": "一个可复核的事件",
        "symbol": symbol,
        "kind": "news",
        "source": "模拟来源",
        "url": "https://example.com/x",
        "published": "2026-12-24T14:00:00-05:00",
        "precision": "time",
        "observed": NOW.isoformat(),
        **overrides,
    }


def filing(symbol, number, **fields):
    code = symbol.split(".")[0]
    return item(
        symbol,
        kind="filing",
        securityId="10",
        url=f"https://data.eastmoney.com/notices/detail/{code}/AN20261225{number}.html",
        title="风险提示公告",
        **fields,
    )


def archive(db, m, values):
    notice_history.save_day(
        db,
        m,
        "2026-12-25",
        dict(
            fetched=NOW.isoformat(),
            data=values,
            raw=len(values),
            total=len(values),
            truncated=False,
        ),
    )


def test_strict_match_excludes_name_only_rights_and_lingering_secondary_codes(tmp_path):
    view, states = setup(tmp_path)
    states["cn"]["rows"]["old"] = {
        "name": "转换代码",
        "issuerKey": KEY,
        "symbol": "old",
        "quote": {},
    }
    states["cn"]["evidence"]["old"] = {"items": [item("old")]}
    states["hk"]["rows"]["abc"] = {"name": "XX股權", "issuerKey": KEY, "symbol": "abc", "quote": {}}
    states["us"]["rows"][ADR]["issuerKey"] = "em:99999999"
    groups = issuers.directory(view)["groups"]
    assert len(groups) == 1
    assert [r["symbol"] for r in groups[0]] == [SH, HK, "old"]
    assert groups[0][-1]["secondary"] is True
    assert issuers.timeline(view, "cn", SH, now=NOW)["items"] == []
    with pytest.raises(ValueError, match="跨市场"):
        issuers.timeline(view, "us", ADR, now=NOW)
    with pytest.raises(ValueError, match="名录"):
        issuers.timeline(view, "xx", ADR, now=NOW)
    states["hk"]["rows"][HK]["issuerKey"] = "invalid"
    assert not issuers.directory(view)["groups"]
    states["hk"]["rows"][HK]["issuerKey"] = states["cn"]["rows"][SH]["issuerKey"] = "em:0"
    assert not issuers.directory(view)["groups"]


def test_merge_same_document_keep_other_venue_evidence_and_source_time(tmp_path):
    view, states = setup(tmp_path)
    states["cn"]["evidence"][SH]["items"] = [filing(SH, 11), item(SH)]
    states["us"]["evidence"][ADR]["items"] = [item(ADR)]
    archive(view.db, "cn", [filing(SH, 11, observed="2026-12-26T02:00:00+08:00"), filing(SH, 12)])
    archive(view.db, "hk", [filing(HK, 11)])
    prior = deepcopy(states)
    results = issuers.timeline(view, "us", ADR, now=NOW)
    assert results["close"] == "2026-12-25T02:00:00+08:00"
    assert [v["close"] for v in results["members"]] == [
        "2026-12-25T15:00:00+08:00",
        "2026-12-24T12:10:00+08:00",
        results["close"],
    ]
    assert len(results["items"]) == 3
    (news,) = [g for g in results["items"] if g[0]["kind"] == "news"]
    assert [r["market"] for r in news] == ["us", "cn"]
    assert news[0]["published"] == "2026-12-25T03:00:00+08:00"
    (shared,) = [g for g in results["items"] if g[0]["kind"] == "filing" and len(g) == 2]
    assert {r["market"] for r in shared} == {"cn", "hk"}
    assert next(r for r in shared if r["market"] == "cn")["observed"] == "2026-12-25T18:00:00+00:00"
    assert results["archive"]["cn"]["days"] == 1
    assert states == prior


def test_time_boundaries_calendar_and_untrusted_cross_symbol_rows(tmp_path):
    view, states = setup(tmp_path)
    states["us"]["evidence"][ADR]["items"] = [
        item(ADR, precision="date"),
        item(ADR, kind="wire"),
        item(HK),
        item(ADR, published="2026-12-24"),
        item(ADR, url="javascript:alert(1)"),
        item(ADR, url="https://foo:pw@example.com"),
        item(ADR, observed="2027-01-01T00:00:00Z"),
        item(ADR, published="2025-12-27T03:00:00Z"),
        item(ADR, published="2026-12-28T03:00:00Z"),
        filing(ADR, 22, filingId="wrong"),
    ]
    # In New York it is still Dec 26 while Shanghai has reached Dec 27.
    event = item(ADR, timezone="America/New_York", day="2026-12-26", estimated=True)
    states["us"]["schedule"][ADR] = [
        event,
        dict(event, day="2026-12-25"),
        dict(event, day="2027-05-30"),
        dict(event, symbol=HK),
        dict(event, timezone="Asia/Shanghai"),
        dict(event, timezone="invalid"),
    ]
    data = issuers.timeline(view, "cn", SH, now=NOW)
    assert data["start"] == "2025-12-28"
    (story,) = data["items"]
    assert story[0]["published"] is None and story[0]["day"] == "2026-12-24"
    assert [x["day"] for x in data["agenda"]] == ["2026-12-26"]
    assert data["agenda"][0]["estimated"]


def test_ambiguous_id_or_prelisting_history_never_imported(tmp_path):
    view, states = setup(tmp_path)
    older = filing(SH, 11)
    states["cn"]["evidence"][SH]["items"] = [older]
    archive(view.db, "cn", [older, dict(filing(SH, 12), securityId="other")])
    states["hk"]["rows"][HK]["listed"] = "2026-12-26"
    archive(view.db, "hk", [filing(HK, 13)])
    archive(view.db, "us", [dict(filing(ADR, 14), securityId="")])
    data = issuers.timeline(view, "cn", SH, now=NOW)
    assert not data["items"]
    assert data["members"][0]["ambiguous"] and data["members"][0]["skipped"] == 2
    assert data["members"][1]["skipped"] == data["members"][2]["skipped"] == 1


def test_same_id_correction_keeps_its_own_timestamp_and_snapshot_conflicts_are_rejected(tmp_path):
    view, states = setup(tmp_path)
    original = filing(SH, 15, observed="2026-12-25T12:00:00+08:00")
    archive(view.db, "cn", [original])
    correction = filing(SH, 15)
    correction["title"] = "补充更正公告"
    states["cn"]["evidence"][SH]["items"] = [correction]
    data = issuers.timeline(view, "cn", SH, now=NOW)
    (target,) = data["items"]
    assert target[0]["title"] == correction["title"] and target[0]["observed"] == NOW.isoformat()
    correction["securityId"] = "another"
    amended = issuers.timeline(view, "cn", SH, now=NOW)
    assert amended["items"] == [] and amended["members"][0]["ambiguous"]
