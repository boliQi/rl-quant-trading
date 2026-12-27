"""Collect broad daily and issuer data without relaxing eligibility or stalling the desktop."""

from datetime import date, datetime, timedelta, timezone
from threading import Event

import pytest

from fixtures_market import NOW, seed
from rl_quant_trading.studio import context, engine, events, freshness, prices, ranking, sync
from rl_quant_trading.studio.jobs import Jobs
from rl_quant_trading.studio.markets import MARKETS
from rl_quant_trading.studio.net import Client, FeedError
from rl_quant_trading.studio.views import Workspace


def test_expand_includes_non_investable_and_suspended_names_stay_out(store, monkeypatch):
    listing = seed(store, count=20)
    a, b, c, d = tuple(listing)[:4]
    quotes = store.get("quotes", "cn")
    quotes[a]["price"] = 0.91
    quotes[b]["cap"] = 8000
    quotes[c]["amount"] = 0
    listing[d]["name"] = quotes[d]["name"] = "*ST示例"
    rows = sync.join_listings(
        MARKETS["cn"], listing, quotes, {}, store.get("reports", "cn"), MARKETS["cn"].completed(NOW)
    )
    monkeypatch.setattr(sync, "_supply", lambda *args: (rows, []))
    monkeypatch.setattr(sync, "choose", lambda *args: [])
    with store.db() as con:
        con.executemany("DELETE FROM bars WHERE symbol=?", [(s,) for s in (a, b, c, d)])
    seen = []

    def capture(client, db, market, rows, symbols, day, **kw):
        seen.extend(symbols)
        return {}

    monkeypatch.setattr(sync, "update_panel", capture)
    _, _, meta, coverage = sync.supply(store, Client(), MARKETS["cn"], NOW, mode="expand")
    assert set(seen) == set(listing) - {c}
    assert coverage["target"] == 19 and coverage["missingHistories"] == 3
    assert len(meta) == coverage["historyDepth"]["252"] == 16
    day = MARKETS["cn"].completed(NOW)
    for s in (a, b, d):
        assert ranking._missing(MARKETS["cn"], rows[s], day, True)


def test_all_issuer_scan_covers_unrated_shares_and_resumes_without_promoting_them(
    store, monkeypatch
):
    stocks = ["601111.SH", "601112.SH", "601113.SH", "601114.SH"]
    rows = {
        s: dict(
            symbol=s,
            name="模拟公司" + str(i),
            sector="交通",
            issuerKey="same",
            quote={"amount": i + 1},
        )
        for i, s in enumerate(stocks)
    }
    order = {5: stocks[:2], 63: list(reversed(stocks[:2]))}
    called = []

    def market_news(client, market, row, now):
        called.append(row["symbol"])
        return [
            events.evidence(
                row["name"] + " 年度报告",
                "https://example.org/doc",
                now,
                "测试",
                "news",
                now,
                code=row["symbol"],
            )
        ]

    monkeypatch.setattr(events, "market_news", market_news)
    monkeypatch.setattr(events, "search_news", lambda *a: pytest.fail("no mass web searches"))
    monkeypatch.setattr(context, "stamp", lambda: NOW.isoformat())
    args = (store, Client(), MARKETS["cn"], rows, [], NOW, {})
    options = dict(order=order, active=set(stocks[:3]))
    broad, _ = context.company_context(*args, **options, broaden=True, full=True)
    assert sorted(called) == stocks[:3] and set(broad) == set(called)
    assert all(
        x["newsChecked"] and x["expandedNews"] and not x["filingsChecked"] for x in broad.values()
    )
    again, _ = context.company_context(*args, **options, broaden=True, full=True)
    cached, _ = context.company_context(*args, **options, offline=True)
    assert len(called) == 3 and cached == again == broad
    context.company_context(*args, order=order, active=stocks, broaden=True, full=True)
    assert called[-1] == stocks[-1] and len(called) == len(stocks)
    later, _ = context.company_context(*args, **options, offline=True)
    assert set(later) == set(stocks) and not later[stocks[-1]]["filingsChecked"]


def test_clean_search_names_without_changing_security_identity():
    assert events.company_term("五 粮 液", "cn") == "五粮液"
    assert events.company_term("万  科Ａ", "cn") == "万科A"
    assert events.company_term("*ST海运", "cn") == "海运"
    assert events.company_term("美团-W", "hk") == "美团"
    assert events.company_term("ABC Bank", "hk") == "ABC Bank"


def test_pre_epoch_daily_timestamp_and_full_archive():
    start = date(1927, 12, 30)
    epoch = datetime(1970, 1, 1, tzinfo=timezone.utc)
    ts = [
        int(
            (
                datetime(1927, 12, 30, 21, tzinfo=timezone.utc) + timedelta(days=i) - epoch
            ).total_seconds()
        )
        for i in range(1600)
    ]

    class Archive:
        def json(self, url, params, **kwargs):
            assert params["period1"] < 0 and params["interval"] == "1d" and "range" not in params
            values = [10] * len(ts)
            return {
                "chart": {
                    "result": [
                        {
                            "meta": {"symbol": "^GSPC", "currency": "USD", "dataGranularity": "1d"},
                            "timestamp": ts,
                            "indicators": {
                                "quote": [
                                    {k: values for k in ["open", "high", "low", "close", "volume"]}
                                ],
                                "adjclose": [{"adjclose": values}],
                            },
                        }
                    ]
                }
            }

    data = prices._yahoo(Archive(), MARKETS["us"], "^GSPC", {}, date(1935, 1, 1), since=start)
    assert len(data) == 1600 and data[0, 0] == 19271230
    with pytest.raises(FeedError):
        prices.clean_bars(data, date(1935, 1, 1))


def test_close_grace_including_early_close_and_dst():
    us = MARKETS["us"]
    for instant, expected in [
        ("2026-07-08T20:45:00+00:00", "2026-07-08"),
        ("2026-12-24T18:45:00+00:00", "2026-12-24"),
        ("2026-12-28T21:45:00+00:00", "2026-12-28"),
    ]:
        when = datetime.fromisoformat(instant)
        start, nxt = freshness.interval(us, when)
        assert start == when and start.date().isoformat() == expected and nxt > start
        earlier = when - timedelta(seconds=1)
        view = freshness.describe(us, earlier, {"asOf": str(us.shift(start.date(), -1))}, {})
        assert view["state"] == "settling" and datetime.fromisoformat(view["next"]) == when
    hk = MARKETS["hk"]
    assert freshness.interval(hk, datetime.fromisoformat("2026-12-24T04:56:00+00:00"))[0].hour == 12


def test_visible_client_refresh_once_per_exchange_even_after_restart(store, monkeypatch):
    for m, day in [("cn", "2026-12-25"), ("hk", "2026-12-23")]:
        store.publish({"market": m, "asOf": day, "mode": "cached", "created": NOW.isoformat()}, [])
    workspace = Workspace(store)
    job = Jobs(workspace)
    calls = []

    def refresh(db, client, m, mode, **kwargs):
        calls.append((m, mode))
        if m == "hk":
            raise FeedError("行情尚未就绪")
        return {"id": 1}

    monkeypatch.setattr(engine, "calculate", refresh)
    assert not job.check_open(NOW)["running"]
    with pytest.raises(ValueError):
        workspace.mutate("opening_updates", {"enabled": 1})
    workspace.mutate("opening_updates", {"enabled": True})
    job.check_open(NOW)
    job.thread.join(3)
    assert not job.status()["running"] and calls == [("cn", "research"), ("hk", "daily")]
    again = Jobs(Workspace(store))
    assert not again.check_open(NOW)["running"] and not again.thread
    status = freshness.summary(workspace, NOW)
    assert status["markets"]["hk"]["state"] == "failed"
    assert status["markets"]["us"]["state"] == "empty"
    assert status["markets"]["cn"]["state"] == "updated"
    assert (
        freshness.summary(workspace, NOW + timedelta(days=1))["markets"]["cn"]["state"] == "pending"
    )


def test_cancelled_open_refresh_does_not_loop(store, monkeypatch):
    store.publish({"market": "us", "asOf": "2026-12-24", "mode": "cached"}, [])
    w = Workspace(store)
    w.mutate("opening_updates", {"enabled": True})
    job = Jobs(w)
    started = Event()

    def refresh(db, client, m, **kw):
        started.set()
        client.stop.wait(3)
        client.check()

    monkeypatch.setattr(engine, "calculate", refresh)
    first = job.check_open(NOW)
    assert started.wait(2)
    assert job.check_open(NOW)["id"] == first["id"]
    job.cancel()
    job.thread.join(3)
    assert not job.check_open(NOW)["running"]
    assert freshness.summary(w, NOW)["markets"]["us"]["state"] == "cancelled"


@pytest.mark.parametrize("scope", ["active", "directory"])
def test_full_news_after_first_pass_keeps_success_if_cancelled(store, monkeypatch, scope):
    calls = []
    for m, day in [("cn", "2026-12-25"), ("hk", "2026-12-23")]:
        store.publish({"market": m, "asOf": day, "mode": "cached"}, [])
    workspace = Workspace(store)
    with pytest.raises(ValueError):
        workspace.mutate("opening_updates", {"enabled": True, "scope": "other"})
    workspace.mutate("opening_updates", {"enabled": True, "scope": scope})
    task = Jobs(workspace)

    def refresh(db, client, m, mode, **kwargs):
        calls.append((m, mode))
        if mode == "scan":
            assert kwargs["daily_scan"]
            assert kwargs["scan_directory"] == (scope == "directory")
            assert len(task.status()["done"]) == 2
            task.cancel()
            client.check()
        return {"id": 2}

    monkeypatch.setattr(engine, "calculate", refresh)
    task.check_open(NOW)
    task.thread.join(3)
    assert calls == [("cn", "research"), ("hk", "daily"), ("cn", "scan")]
    assert task.status()["cancelled"]
    assert len(task.status()["done"]) == 2
    assert not Jobs(workspace).check_open(NOW)["running"]


def test_older_news_is_read_only_and_deduplicated(store):
    code = "600000.SH"
    row = {"symbol": code, "name": "浦发银行"}

    def story(age):
        d = NOW - timedelta(days=age)
        return events.evidence(
            "浦发银行投资者公告" + str(age),
            "https://example.com/" + str(age),
            d,
            "示例",
            "news",
            NOW,
            code=code,
        )

    articles = [story(70), story(100), story(70), story(5)]
    context.retain_news(store, "cn", code, "market_news", articles, NOW)
    assert context.older_news(store, "cn", row, [story(5)], NOW) == [articles[0]]
    assert not context._recent_articles(store, "cn", NOW, {code})
    assert context.older_news(store, "cn", row, [], NOW + timedelta(days=86)) == []
