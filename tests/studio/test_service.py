from contextlib import contextmanager
from threading import Event, Thread

import pytest
import requests

from fixtures_market import NOW, seed
from rl_quant_trading.studio import engine
from rl_quant_trading.studio.jobs import Jobs
from rl_quant_trading.studio.net import Client
from rl_quant_trading.studio.server import Service
from rl_quant_trading.studio.views import Workspace


@contextmanager
def serving(store, folder):
    folder.mkdir()
    (folder / "index.html").write_text("<html>Test</html>", encoding="utf8")
    (folder.parent / "private.js").write_text("never share", encoding="utf8")
    with Service(store, folder) as app:
        worker = Thread(target=app.serve_forever, daemon=True)
        worker.start()
        session = requests.Session()
        session.trust_env = False
        session.headers["X-Zhiheng"] = "1"
        try:
            yield app, session
        finally:
            session.close()
            app.shutdown()
            worker.join(timeout=2)


def test_report_shelf_never_serves_the_local_html_and_actions_require_a_session(
    store, tmp_path, monkeypatch
):
    from rl_quant_trading.studio import report_shelf

    calls = []
    monkeypatch.setattr(
        report_shelf,
        "action",
        lambda root, request: calls.append((root, request)) or {"opened": True},
    )
    payload = {"id": "a" * 64, "operation": "open"}
    with serving(store, tmp_path / "ui") as (app, session):
        info = session.get(app.url + "/api/report_shelf", timeout=5)
        assert info.status_code == 200 and info.json()["reports"] == []
        assert session.get(app.url + "/output/test.html", timeout=5).status_code == 404
        route = app.url + "/api/local_report"
        assert session.post(route, json=payload, timeout=5).status_code == 403
        session.headers.update({"X-Session": app.secret, "Origin": "https://example.org"})
        assert session.post(route, json=payload, timeout=5).status_code == 403
        assert not calls
        session.headers.update({"Origin": app.url})
        assert session.post(route, json=payload, timeout=5).json() == {"opened": True}
    assert calls == [(store.root, payload)]


def test_loopback_origin_and_session_guards(store, tmp_path):
    with serving(store, tmp_path / "ui") as (app, session):
        assert app.server_address[0] == "127.0.0.1"
        assert session.get(app.url, timeout=5).status_code == 200
        get = app.url + "/api/session"
        assert session.get(get, headers={"X-Zhiheng": ""}, timeout=5).status_code == 403
        assert session.get(get, headers={"Host": "not-local.example"}, timeout=5).status_code == 403
        assert (
            session.get(get, headers={"Origin": "https://example.org"}, timeout=5).status_code
            == 403
        )
        token = session.get(get, timeout=5).json()["token"]
        url = app.url + "/api/settings"
        assert session.post(url, json={}, timeout=5).status_code == 403
        session.headers.update({"Origin": app.url, "X-Session": token})
        assert session.post(url, json={"maxPct": 17}, timeout=5).status_code == 200
        assert session.get(app.url + "/api/home", timeout=5).json()["prefs"]["maxPct"] == 17
        assert session.post(url, json={"maxPct": 108}, timeout=5).status_code == 400
        assert session.post(url, json={"x": "q" * 26000}, timeout=5).status_code == 413
        for path in (
            "/%2e%2e%2Fprivate.js",
            "/%2e%2e%5Cprivate.js",
            "/workspace.db",
            "/private.js",
        ):
            assert session.get(app.url + path, timeout=5).status_code == 404
        assert not session.get(get, timeout=5).headers.get("Access-Control-Allow-Origin")


def test_repeated_rejections_deliver_status_without_changing_settings(store, tmp_path):
    with serving(store, tmp_path / "ui") as (app, session):
        url = app.url + "/api/settings"
        token = session.get(app.url + "/api/session", timeout=5).json()["token"]
        before = session.get(app.url + "/api/home", timeout=5).json()["prefs"]
        for _ in range(8):
            forbidden = session.post(url, json={"maxPct": 9}, timeout=5)
            assert forbidden.status_code == 403
            assert forbidden.headers.get("Connection") == "close"
            rejected = session.post(
                url,
                headers={"X-Session": token, "Origin": app.url},
                json={"maxPct": 9, "extra": "x" * 26_000},
                timeout=5,
            )
            assert rejected.status_code == 413
        assert session.get(app.url + "/api/home", timeout=5).json()["prefs"] == before


def test_snapshot_reads_and_watch_and_saved_changes(store, tmp_path):
    seed(store, "cn", count=15, sessions=500)
    state = engine.calculate(store, Client(), "cn", now=NOW, mode="cached", publish=False)
    version = store.publish(state, [])
    with serving(store, tmp_path / "ui") as (app, session):
        url = app.url + "/api/"
        token = session.get(url + "session", timeout=5).json()["token"]
        session.headers.update({"Origin": app.url, "X-Session": token})
        assert session.get(url + "status", timeout=5).json()["versions"]["cn"] == version
        item = session.get(url + "search?m=cn&q=mnqy00", timeout=5).json()[0]
        symbol = item["symbol"]
        assert item["name"] == "模拟企业00"
        r = session.get(url + "stocks?m=cn", timeout=5)
        assert len(r.json()["items"]) == 15 and r.headers["Content-Encoding"] == "gzip"
        result = session.get(url + "stock?m=cn&symbol=" + symbol, timeout=5).json()
        assert result["id"] == version and len(result["chart"]) == 500
        payload = dict(market="cn", symbol=symbol)
        session.post(
            url + "watch", json=dict(payload, enabled=True, note="Only local"), timeout=5
        ).raise_for_status()
        assert store.watches()[0]["note"] == "Only local"
        assert (
            session.post(
                url + "save", json=dict(payload, horizon=5, id=version - 1), timeout=5
            ).status_code
            == 400
        )
        for _ in range(2):
            session.post(
                url + "save", json=dict(payload, horizon=5, id=version), timeout=5
            ).raise_for_status()
        journal = session.get(url + "journal", timeout=5).json()
        assert len(journal) == 1 and journal[0]["payload"]["symbol"] == symbol
        assert session.get(url + "stock?m=us&symbol=NA", timeout=5).status_code == 400
        assert session.get(url + "feed?m=cn", timeout=5).json()["id"] == version
        assert session.get(url + "study?m=cn", timeout=5).json()["63"]["horizon"] == 63


def test_only_one_job_and_cancellation_preserve_previous_result(store, monkeypatch):
    release = Event()

    def block(db, client, m, **kw):
        release.set()
        client.stop.wait(4)
        client.check()
        pytest.fail("cancel should reach worker")

    monkeypatch.setattr(engine, "calculate", block)
    version = store.publish({"market": "cn", "asOf": "2026-12-25", "test": "published"}, [])
    job = Jobs(Workspace(store))
    assert job.start("cn", "daily")["running"]
    assert release.wait(2)
    with pytest.raises(ValueError):
        job.start("hk", "daily")
    job.cancel()
    job.thread.join(timeout=4)
    assert not job.status()["running"] and job.status()["cancelled"]
    assert (
        store.latest("cn", version_only=True) == version
        and store.latest("cn")["test"] == "published"
    )


def test_damaged_market_does_not_prevent_other_markets_from_updating(store, monkeypatch):
    from rl_quant_trading.studio.net import FeedError

    def mixed(db, client, m, **kw):
        if m == "hk":
            raise FeedError("没有当天行情")
        return {"id": 1}

    monkeypatch.setattr(engine, "calculate", mixed)
    job = Jobs(Workspace(store))
    job.start("all", "daily")
    job.thread.join(timeout=5)
    state = job.status()
    assert state["errors"] == {"hk": "没有当天行情"}
    assert {r["market"] for r in state["done"]} == {"us", "cn"}


def test_feed_preserves_older_sources_and_invalidates_compressed_payload(store, tmp_path):
    """During reporting season a single market can exceed ten thousand distinct headlines."""
    symbol = "600000.SH"
    filing = {
        "kind": "filing",
        "day": "2026-12-24",
        "symbol": symbol,
        "published": "2026-12-24T13:45:00+08:00",
    }
    policy = {
        "kind": "policy",
        "title": "会议预告",
        "day": "2026-12-23",
        "published": "2026-12-23T10:00:00+08:00",
    }
    stories = [{**filing, "title": f"模拟公告{i}"} for i in range(10001)]
    state = {
        "market": "cn",
        "asOf": "2026-12-24",
        "context": {"policy": [policy]},
        "rows": {symbol: {"name": "模拟企业", "sector": "模拟行业"}},
        "evidence": {symbol: {"items": [*stories, stories[0]]}},
    }
    first = store.publish(state, [])
    with serving(store, tmp_path / "ui") as (app, session):
        url = app.url + "/api/feed?m=cn"
        response = session.get(url, timeout=10)
        assert response.headers["Content-Encoding"] == "gzip"
        feed = response.json()
        assert feed["id"] == first and len(feed["items"]) == 10002
        assert feed["items"][-1] == policy
        assert session.get(url, timeout=10).content == response.content
        state["evidence"] = {}
        second = store.publish(state, [])
        assert session.get(url, timeout=5).json() == {"id": second, "items": [policy]}
