"""Local exchange dates, agenda windows and immutable comparison baselines."""

from copy import deepcopy
from datetime import datetime, timedelta, timezone

import pytest

from fixtures_market import NOW
from rl_quant_trading.studio.events import evidence
from rl_quant_trading.studio.forward import freeze
from rl_quant_trading.studio.markets import SHANGHAI
from rl_quant_trading.studio.preopen import checklist
from test_forward import origin, slate


def example(market="cn", day="2026-12-25"):
    groups = slate()
    symbol = groups["5"]["items"][0]["symbol"]
    data = {**origin(day=day), "market": market, "rows": {symbol: {"name": "模拟企业"}}}
    view = {"stale": False, "plans": groups, "watch": [], "holdings": {"items": []}, "context": {}}
    return data, view, symbol


@pytest.mark.parametrize(
    "day,time",
    [
        ("2026-06-12", "2026-06-15 21:30"),
        ("2026-12-24", "2026-12-28 22:30"),
    ],
)
def test_new_york_opening_in_beijing_and_cutoff(store, day, time):
    data, view, _ = example("us", day)
    start = datetime.fromisoformat(day).replace(tzinfo=timezone.utc)
    result = checklist(store, data, view, start)
    instant = datetime.fromisoformat(result["opening"])
    assert instant.astimezone(SHANGHAI).strftime("%Y-%m-%d %H:%M") == time
    assert checklist(store, data, view, instant - timedelta(seconds=1))["status"] == "ready"
    assert checklist(store, data, view, instant)["status"] == "closed"
    view["stale"] = True
    assert checklist(store, data, view, instant)["status"] == "stale"


def test_unverified_close_does_not_open_a_review_window(store):
    data, view, _ = example()
    data.setdefault("coverage", {})["provisional"] = True
    result = checklist(store, data, view, NOW)
    assert result["status"] == "provisional" and not result["changes"]


def test_compare_last_date_and_current_first_edition_without_look_ahead(store, monkeypatch):
    data, view, symbol = example()
    prior = {**data, "asOf": "2026-12-24"}
    old = deepcopy(view["plans"])
    old["5"]["items"][0]["symbol"] = "OLD"
    monkeypatch.setattr("rl_quant_trading.studio.store.stamp", lambda: "2026-12-24T12:10:00+00:00")
    store.publish(prior, [], editions=freeze(prior, old))
    before = NOW - timedelta(minutes=1)
    monkeypatch.setattr("rl_quant_trading.studio.store.stamp", lambda: NOW.isoformat())
    store.publish(data, [], editions=freeze(data, view["plans"]))
    # A zero-sized observation remains distinct from a name outside the list.
    view["plans"]["5"]["items"][0]["sizing"] = {"shares": 0, "reason": "模拟额度不足"}
    view["plans"]["5"]["budget"] = 10
    result = checklist(store, data, view, NOW)
    changes = [v for v in result["changes"] if v["horizon"] == "5"]
    assert [v["sameDay"] for v in changes] == [True, False]
    assert changes[0]["budgetChanged"] and changes[0]["rows"][0]["before"] == 100
    assert changes[0]["rows"][0]["after"] == 0 and changes[0]["rows"][0]["kind"] == "resized"
    a, b = changes[1]["rows"]
    assert a["symbol"] == symbol and a["kind"] == "added" and a["before"] is None
    assert b["kind"] == "removed" and b["after"] is None and not b["available"]
    assert not any(v["sameDay"] for v in checklist(store, data, view, before)["changes"])
    assert checklist(store, data, view, NOW + timedelta(days=2))["changes"] == []
    assert store.editions("cn", 5)[-1]["items"][0]["sizing"]["shares"] == 100


def test_existing_holdings_watches_and_filing_age_are_counted_once(store):
    data, view, s = example()
    flag = evidence(
        "公司立案调查", "https://example.com/filing", NOW, "示例", "filing", NOW, code=s
    )
    stale = {**flag, "title": "过期材料", "published": (NOW - timedelta(days=9)).isoformat()}
    data["evidence"] = {
        s: {
            "items": [flag, stale, {**flag, "kind": "wire", "title": "相关报道"}],
            "filingsChecked": True,
            "filingsFallback": True,
        }
    }
    view["holdings"]["items"] = [{"symbol": s}]
    view["watch"] = [{"symbol": s}]
    # Midnight is later in New York. Include each calendar day in its own source zone.
    view["context"]["agenda"] = [
        {"day": "2026-12-26", "timezone": "Asia/Shanghai"},
        {"day": "2026-12-26", "timezone": "America/New_York"},
        {"day": "2027-01-01", "timezone": "America/New_York"},
        {"day": "2027-01-02", "timezone": "America/New_York"},
    ]
    check = checklist(store, data, view, NOW + timedelta(hours=10))
    assert check["monitored"] == 1 and len(check["missing"]) == 1
    assert len(check["filings"]) == 1 and len(check["filings"][0]["roles"]) == 3
    assert [v["day"] for v in check["upcoming"]] == ["2026-12-26", "2027-01-01"]
