from datetime import date

import numpy as np
import pytest

from fixtures_market import NOW
from rl_quant_trading.studio import actions, plans, prices
from rl_quant_trading.studio.markets import MARKETS
from rl_quant_trading.studio.net import Client, FeedError


class Source:
    def __init__(self, html):
        self.html = html.encode()

    def get(self, url):
        return self.html


def test_implementation_only_and_no_future_notice(monkeypatch):
    base = dict(
        SECUCODE="600000.SH",
        NOTICE_DATE="2026-12-25",
        EX_DIVIDEND_DATE="2026-12-28",
        ASSIGN_PROGRESS="实施分配",
    )
    monkeypatch.setattr(
        actions,
        "rows",
        lambda *a, **kw: [
            base,
            dict(base, SECUCODE="600001.SH", NOTICE_DATE="2026-12-27"),
            dict(base, SECUCODE="600002.SH", ASSIGN_PROGRESS="董事会决议通过"),
            dict(base, SECUCODE="600003.SH", EX_DIVIDEND_DATE="2027-01-01"),
        ],
    )
    events = actions.cn_distributions(None, NOW)
    assert len(events) == 1 and events[0]["symbol"] == "600000.SH"
    assert events[0]["day"] == "2026-12-28" and events[0]["kind"] == "exDate"


def test_unlock_is_an_estimate_and_amounts_require_confirmation(monkeypatch):
    row = {
        "SECUCODE": "600000.SH",
        "FREE_DATE": "2026-12-30",
        "FREE_SHARES_TYPE": "首发限售",
        "CURRENT_FREE_SHARES": 1000,
        "TOTAL_RATIO": 0.1,
        "EUTIME": "2026-12-20 10:00:00",
    }
    monkeypatch.setattr(
        actions,
        "rows",
        lambda *a, **kw: [
            row,
            row.copy(),
            dict(row, EUTIME="2026-12-29 10:00:00", FREE_DATE="2026-12-31"),
            dict(row, FREE_DATE="2026-12-22"),
            dict(row, FREE_DATE="2027-01-02"),
            dict(row, SECUCODE="600000.HK"),
            dict(row, FREE_DATE="2030-01-01"),
        ],
    )
    trade, holiday = actions.cn_unlocks(None, NOW)
    assert trade["kind"] == "unlock" and trade["estimated"]
    assert "非交易日" in holiday["title"]
    checked = actions.confirm_unlock(trade, {"quote": {"price": 10, "cap": 1e9}})
    assert checked["shares"] == 10000000 and "10.00%" in checked["title"]
    for cap in (1e6, 0, None):
        unchecked = actions.confirm_unlock(trade, {"quote": {"price": 10, "cap": cap}})
        assert not {"shares", "fraction"} & unchecked.keys() and "%" not in unchecked["title"]


def test_hk_short_year_anchored_to_record_date():
    html = """Dividends &amp; Other Entitlements Date : 23/12/2026 Ex-Date
    <table><tr><td></td><td>TEST<br/>(388)<td></td><td>CASH DIVIDEND</td>
    <td>30/12</td><td>RECORD DATE:<br/>04/01/2027</td></tr>
    <tr><td></td><td>OTHER (123)</td><td></td><td>ISSUE</td><td>01/02</td><td>TBA</td></tr></table>"""
    data = actions.hk_entitlements(Source(html), NOW, actions.HK_MAIN)
    assert len(data) == 1 and data[0]["day"] == "2026-12-30" and data[0]["symbol"] == "00388.HK"
    with pytest.raises(FeedError):
        actions.hk_entitlements(
            Source(html.replace("23/12/2026", "23/12/2025")), NOW, actions.HK_MAIN
        )
    assert actions._hk_ex_date("02/02", "04/01/2027") is None
    assert actions._hk_ex_date("30/12", "") is None
    assert actions._hk_ex_date("31/02/2027", "") is None


def test_us_source_requires_matching_href_and_dated_table():
    html = """<h1>US dividend calendar</h1>
    <h3>28 Dec 2026 <span>· 2 companies</span></h3>
    <table>
    <tr><td><span data-sym="TST">TC</span><a href="/us/technicals/tst">Test Company</a></td></tr>
    <tr><td><span data-sym="ABC">AB</span><a href="/us/technicals/other">Other</a></td></tr>
    </table>
    <h3>Past events</h3><table><tr><td><span data-sym="OLD">OC</span>
    <a href="/us/technicals/old">Old</a></td></tr></table>"""
    for earnings in [True, False]:
        data = actions.us_calendar(
            Source(html.replace("dividend", "earnings") if earnings else html),
            NOW,
            earnings=earnings,
        )
        assert len(data) == 1 and data[0]["symbol"] == "TST"
        assert data[0]["kind"] == ("earnings" if earnings else "exDate")
        assert data[0]["timezone"] == "America/New_York" and data[0]["estimated"]
    with pytest.raises(FeedError):
        actions.us_calendar(Source(html.replace("2026", "2025")), NOW)


def test_ex_date_blocks_only_first_open_without_false_earnings_warning():
    def make(kind, day):
        return plans.describe(
            MARKETS["cn"],
            dict(
                symbol="600000.SH",
                name="模拟企业",
                sector="能源",
                quote={"price": 10},
                lot=100,
                report={},
            ),
            dict(atr=0.01, r5=0.02, volumePulse=None, currentReport=False, vol20=0.3),
            dict(blockers=[], checked=True, score=90, rank=1, parts={}, deductions={}, topics=[]),
            {},
            {"name": "基准", "r5": 0.01},
            {"factor": 1.0},
            {"newsChecked": True},
            {"scale": 1.0, "notes": []},
            5,
            date(2026, 12, 25),
            [{"kind": kind, "day": day}],
        )

    first = make("exDate", "2026-12-28")
    assert any("除权除息" in x for x in first["blockers"])
    assert not plans.size(first, plans.defaults())["shares"]
    later = make("exDate", "2026-12-29")
    assert not later["blockers"] and later["scale"] == 1
    assert "临近披露" not in " ".join(later["warnings"])
    report = make("earnings", "2026-12-29")
    assert not report["blockers"] and report["scale"] == 0.5
    unlock = make("unlock", "2026-12-28")
    assert not unlock["blockers"] and unlock["scale"] == 1
    assert "解禁" in " ".join(unlock["warnings"]) and "临近披露" not in " ".join(unlock["warnings"])


def test_known_distribution_renews_history_despite_unchanged_reference(store, monkeypatch):
    prior = np.array([[20261223, 10, 11, 9, 10, 150, 10]], dtype=float)
    store.write_bars("cn", "ABC", "fixture", prior)
    q = dict(date="2026-12-24", price=10.5, open=10, high=11, low=9.5, prev=10, shares=100)
    rows = {"ABC": {"quote": q}}
    revised = np.vstack([prior, [20261224, 10, 11, 9.5, 10.5, 100, 10.5]])
    revised[0, -1] = 9.90
    monkeypatch.setattr(prices, "fetch_history", lambda *args: ("renewed", revised))
    result = prices.update_panel(
        Client(), store, MARKETS["cn"], rows, ["ABC"], date(2026, 12, 24), renew=["ABC"]
    )
    assert result == {"renewed": 1}
    np.testing.assert_array_equal(store.series("cn", "ABC"), revised)
