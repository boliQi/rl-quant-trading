"""A shared brief contains only the public, version-matched projection."""

from copy import deepcopy
from datetime import date, timedelta

import pytest

from rl_quant_trading.studio import pocket_checks as checks
from rl_quant_trading.studio import pocket, rank_stability
from rl_quant_trading.studio.store import dump


def financial(market="hk", **values):
    state = {
        "market": market,
        "asOf": "2026-12-29",
        "created": "2026-12-29T09:00:00+00:00",
    }
    report = {
        "period": "2026-06-30",
        "published": "",
        "observed": "2026-12-29T08:57:00+00:00",
        "kind": "累计",
        "source": "东方财富 · 财务指标",
        "profitYoY": -4.5,
        "salesYoY": 0,
        "roe": 1.3,
        "private": "never-send",
        **values,
    }
    return checks.financial(state, "00001.HK", {"report": report, "recent": True})


def notice(**overrides):
    return {
        "symbol": "00001.HK",
        "kind": "filing",
        "published": "2026-08-20T22:13:00+00:00",
        "observed": "2026-08-21T01:59:00+00:00",
        "private": "never-send",
        **overrides,
    }


def test_report_clock_and_announcement_clock_stay_distinct():
    item = financial(resultsNotice=notice())
    assert item["basis"] == "notice" and item["published"] is None
    assert item["noticeDay"] == "2026-08-21" and item["observed"] == "2026-12-29"
    assert item["age"] == 182 and item["recent"] and item["limit"] == 245
    assert item["salesYoY"] == 0 and item["profitYoY"] == -4.5
    assert b"never-send" not in dump(item)
    assert financial(published="2026-08-12")["basis"] == "published"
    q = financial(kind="never-send", source="never-send", profitYoY=True, salesYoY=float("nan"))
    assert q["kind"] is None and q["profitYoY"] is q["salesYoY"] is None
    assert b"never-send" not in dump(q)
    assert financial(observed="")["basis"] == "unknown"


@pytest.mark.parametrize(
    "values",
    [
        {"symbol": "00002.HK"},
        {"published": "2026-06-29T15:58:00+08:00"},
        {"observed": "2026-12-29T09:00:01+00:00"},
        {"published": "2026-12-29T20:00:00+08:00"},
        {"precision": "date"},
        {"observed": "2026-08-20"},
        {"published": "not-a-date"},
        {"kind": "news"},
    ],
)
def test_bad_or_late_notice_cannot_supply_the_release_date(values):
    r = financial(resultsNotice=notice(**values))
    assert r["basis"] == "observed" and r["published"] is r["noticeDay"] is None


@pytest.mark.parametrize("market,limit", [("cn", 180), ("hk", 245), ("us", 180)])
def test_live_report_age_is_measured_at_session_not_receipt(market, limit):
    for age in (limit, limit + 1):
        end = (date(2026, 12, 29) - timedelta(days=age)).isoformat()
        v = financial(market, period=end, published="2026-12-25")
        assert v["recent"] == (age == limit)
        assert v["age"] == age and v["limit"] == limit
    assert financial(market, period="2026-12-30") is None
    assert financial(market, observed="2026-12-30T14:00:00+00:00") is None
    assert financial(market, published="2026-12-31") is None


def sample():
    state = {
        "id": 7,
        "market": "us",
        "priceKey": "current",
        "asOf": "2026-12-29",
        "coverage": {"rated": 2},
        "rows": {code: {"quote": {"date": "2026-12-29"}} for code in "AB"},
        "studies": {"5": {"selected": "rolling"}, "63": {"selected": "blend"}},
        "ratings": {
            h: {
                code: {"rank": i if h == "5" else 3 - i, "comparison": {"places": {"blend": 3 - i}}}
                for i, code in enumerate("AB", 1)
            }
            for h in ("5", "63")
        },
    }
    trial = {
        "market": "us",
        "snapshot": 7,
        "priceKey": "current",
        "asOf": "2026-12-29",
        "periods": {},
        "private": "never-send",
    }
    for h in ("5", "63"):
        trial["periods"][h] = {
            "method": state["studies"][h]["selected"],
            "rows": [
                {
                    "symbol": k,
                    "overall": [i] * 5 if h == "5" else [3 - i, i, i, 3 - i, i],
                    "blend": [3 - i, i, 3 - i, 3 - i, 3 - i],
                    "private": "never-send",
                }
                for i, k in enumerate("AB", 1)
            ],
        }
    return state, trial, {h: {"items": [{"symbol": "A"}]} for h in ("5", "63")}


def test_reference_only_and_actual_recalculation_do_not_mix(store):
    state, trial, baskets = sample()
    old = deepcopy(trial)
    assert checks.positions(store, state, baskets)["63"]["A"]["trials"] is None
    store.put(rank_stability.KEY, "us", trial)
    data = checks.positions(store, state, baskets)
    assert set(data["5"]) == {"A"} and data["5"]["A"]["ranks"] == [1, 2]
    assert data["5"]["A"]["trials"] == {"live": False, "places": [2, 1, 2, 2, 2]}
    assert data["63"]["A"]["trials"] == {"live": True, "places": [2, 1, 1, 2, 1]}
    assert trial == old and b"never-send" not in dump(data)
    for change in ({"priceKey": "other"}, {"id": 8}, {"asOf": "2026-12-30"}):
        q = checks.positions(store, {**state, **change}, baskets)
        assert not q["63"] or q["63"]["A"]["trials"] is None
    state["coverage"]["provisional"] = True
    assert checks.positions(store, state, baskets) == {"5": {}, "63": {}}


@pytest.mark.parametrize("places", [[2, 1, 0, 2, 1], [2, True, 2, 2, 1], [2], [1] * 5])
def test_unmatched_or_malformed_series_are_omitted(store, places):
    state, trial, baskets = sample()
    trial["periods"]["63"]["rows"][0]["overall"] = places
    store.put(rank_stability.KEY, "us", trial)
    assert checks.positions(store, state, baskets)["63"]["A"]["trials"] is None


@pytest.mark.parametrize("problem", ["duplicate", "bad_symbol", "pool", "period", "header"])
def test_invalid_full_pool_does_not_pass_on_a_plausible_first_card(store, problem):
    state, trial, baskets = sample()
    rows = trial["periods"]["63"]["rows"]
    if problem == "duplicate":
        rows[1]["overall"][2] = rows[0]["overall"][2]
    elif problem == "bad_symbol":
        rows[1]["symbol"] = ["B"]
    elif problem == "pool":
        rows[1] = None
    elif problem == "period":
        trial["periods"]["63"] = "missing"
    else:
        del trial["priceKey"]
    store.put(rank_stability.KEY, "us", trial)
    result = checks.positions(store, state, baskets)
    assert result["63"]["A"] == {"ranks": [1, 2], "trials": None}
    assert bool(result["5"]["A"]["trials"]) == (problem != "header")


def test_links_keep_the_same_public_domain_rules():
    assert pocket._link("https://data.eastmoney.com/notices/detail/00001/A1.html")
    assert not pocket._link("https://data.eastmoney.com/notices/detail/00001/A1.html?secret")
