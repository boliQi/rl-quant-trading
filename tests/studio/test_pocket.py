"""The phone recipient receives a frozen, non-personal projection, never a live desktop API."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from http.client import HTTPConnection
import time

import pytest

from fixtures_market import seed, NOW
from rl_quant_trading.studio import handoff, pocket
from rl_quant_trading.studio.engine import calculate
from rl_quant_trading.studio.net import Client
from rl_quant_trading.studio.store import dump
from rl_quant_trading.studio.views import Workspace


def test_public_projection_and_expiration(store, monkeypatch):
    with pytest.raises(ValueError, match="先更新"):
        pocket.snapshot(Workspace(store), NOW)
    seed(store, "cn", count=24, sessions=600)
    data = calculate(store, Client(), "cn", mode="cached", publish=False, now=NOW)
    secret = "not-for-mobile"
    for seq in data["candidates"].values():
        for p in seq:
            p["note"] = secret
            p["levels"]["note"] = secret
            data["ratings"][str(p["horizon"])][p["symbol"]]["comparison"] = {
                "total": 24,
                "method": "blend",
                "places": {"rule": 1, "momentum": 23, "blend": 5, "rolling": 8, "comment": secret},
                "tracking": secret,
            }
    data.update(note=secret, watches=[secret], portfolio={"note": secret})
    store.publish(data, [])
    view = Workspace(store)

    def private(*args, **kwargs):
        pytest.fail("personal data requested")

    for name in ["holdings", "watches", "saved"]:
        monkeypatch.setattr(store, name, private)
    monkeypatch.setattr(view, "prefs", private)
    report = pocket.snapshot(view, NOW)
    raw = dump(report).decode()
    for field in [
        secret,
        "sizing",
        "shares",
        "budget",
        "holdings",
        "portfolio",
        "watches",
        "lossPerShare",
        "note",
    ]:
        assert f'"{field}"' not in raw
    market = report["markets"][0]
    assert len(report["markets"]) == 1 and not market["stale"]
    cards = [p for group in market["groups"].values() for p in group["items"]]
    assert 1 <= len(cards) <= 10 and all(len(p["spark"]) == 40 for p in cards)
    assert secret not in raw
    assert all(len(p["closes"]) == 121 and p["closes"][-1][0] == data["asOf"] for p in cards)
    assert all(p["comparison"]["places"]["blend"] == 5 for p in cards)
    assert market["index"]["series"][-1][0] == data["asOf"]
    stale = pocket.snapshot(view, NOW + timedelta(days=7))["markets"][0]
    assert stale["stale"] and all(
        p["blockers"] for g in stale["groups"].values() for p in g["items"]
    )
    assert stale["checkpoints"] == []
    assert market["checkpoints"][0]["at"] == "2026-12-28T01:30:00+00:00"
    data["coverage"]["provisional"] = True
    store.publish(data, [])
    pending = pocket.snapshot(Workspace(store), NOW)["markets"][0]
    assert pending["provisional"] and pending["stale"] and pending["checkpoints"] == []
    assert all(
        "尚未核定" in p["blockers"][0] for g in pending["groups"].values() for p in g["items"]
    )


def test_calendar_uses_real_sessions_and_groups_overlapping_openings():
    item = {"opening": "2026-12-28T09:30:00-05:00", "entry": "2026-12-28"}
    groups = {
        "5": {"items": [{**item, "midReview": "2026-12-30", "expires": "2027-01-04"}]},
        "63": {"items": [{**item, "secondReview": "2027-02-26", "expires": "2027-03-31"}]},
    }
    moments = pocket.checkpoints(pocket.MARKETS["us"], groups, NOW)
    assert len(moments[0]["steps"]) == 2
    assert [m["at"] for m in moments] == [
        "2026-12-28T14:30:00+00:00",
        "2026-12-30T21:45:00+00:00",
        "2027-01-04T21:45:00+00:00",
        "2027-02-26T21:45:00+00:00",
        "2027-03-31T20:45:00+00:00",
    ]
    assert (
        pocket.checkpoints(pocket.MARKETS["us"], groups, datetime.fromisoformat(item["opening"]))
        == moments[1:]
    )


@pytest.mark.parametrize(("m", "hour"), [("us", "18:45"), ("hk", "04:55")])
def test_calendar_respects_short_days_and_skips_unsupported_dates(m, hour):
    report = pocket.checkpoints(
        pocket.MARKETS[m],
        {
            "5": {
                "items": [
                    {
                        "midReview": "2026-12-24",
                        "secondReview": "2026-12-25",
                        "expires": "2028-03-23",
                    }
                ]
            }
        },
        NOW - timedelta(days=4),
    )
    assert report == [
        {
            "day": "2026-12-24",
            "at": "2026-12-24T" + hour + ":00+00:00",
            "steps": [{"h": "5", "key": "midReview"}],
        }
    ]


@pytest.mark.parametrize(
    "host,expected",
    [
        ("127.0.0.1", False),
        ("169.254.1.1", False),
        ("0.0.0.0", False),
        ("192.168.1.10", True),
        ("10.1.2.3", True),
        ("172.16.0.16", True),
        ("172.32.0.16", False),
        ("192.0.2.2", False),
    ],
)
def test_addresses(host, expected):
    assert handoff.private(host) == expected


def test_external_links():
    valid = "https://www.sec.gov/Archives/report.html"
    assert pocket._link(valid) == valid
    for target in [
        valid + "?session=1",
        valid + "#a",
        "file:///target",
        "http://www.sec.gov/",
        "https://www.sec.gov.evil.example",
        "https://user@www.sec.gov/",
        "https://localhost/",
        "javascript:void(0)",
        "https://www.sec.gov:12345/",
        "https://www.sec.gov/a\\b",
    ]:
        assert not pocket._link(target)


@pytest.fixture
def reader(tmp_path, monkeypatch):
    dist = tmp_path / "client"
    (dist / "assets").mkdir(parents=True)
    (dist / "pocket.html").write_text(
        '<script src="/assets/pocket-1.js"></script>', encoding="utf8"
    )
    (dist / "assets" / "pocket-1.js").write_bytes(b"app")
    (dist / "assets" / "private.js").write_bytes(b"forbidden")
    (dist / "index.html").write_bytes(b"desktop")
    monkeypatch.setattr(handoff, "interfaces", lambda: ["127.0.0.1"])
    monkeypatch.setattr(handoff, "private", lambda ip: ip == "127.0.0.1")
    monkeypatch.setattr(handoff, "snapshot", lambda view: {"test": "public"})
    service = handoff.Delivery()
    try:
        yield service, dist
    finally:
        service.close()


def request(server, method="GET", path="/", body=None, **headers):
    http = HTTPConnection(*server.server_address, timeout=3)
    try:
        http.request(method, path, body, headers)
        result = http.getresponse()
        return result.status, result.read(), dict(result.headers)
    finally:
        http.close()


def test_single_use_never_serves_desktop(reader):
    delivery, dist = reader
    with pytest.raises(ValueError, match="局域网"):
        delivery.start("0.0.0.0", None, dist)
    assert delivery.server is None
    state = delivery.start("127.0.0.1", None, dist)
    with pytest.raises(ValueError, match="待领取"):
        delivery.start("127.0.0.1", None, dist)
    srv = delivery.server
    key = state["url"].split("#")[-1].encode()
    assert state["state"] == "active" and 0 < state["remaining"] <= handoff.LIFETIME
    status, raw, headers = request(srv)
    assert status == 200 and key not in raw and b"public" not in raw
    assert headers["Cache-Control"] == "no-store"
    assert "Access-Control-Allow-Origin" not in headers
    assert request(srv, path="/assets/pocket-1.js")[1] == b"app"
    for path in ["/api/home", "/api/watch", "/index.html", "/assets/private.js", "/receive", "/?x"]:
        assert request(srv, path=path)[0] == 404
    assert request(srv, Host="another")[:2] == (403, b"")
    hdr = {"Origin": srv.origin, "Content-Type": "application/octet-stream"}
    for body, fields in [
        (key, {**hdr, "Origin": "https://example.org"}),
        (key, {}),
        (b"x" * 32, hdr),
        (b"x", hdr),
    ]:
        assert request(srv, "POST", "/receive", body, **fields)[0] == 403
    assert request(srv, "POST", "/api/refresh", key, **hdr)[0] == 403
    assert request(srv, "POST", "/receive", key, **hdr)[:2] == (200, b'{"test":"public"}')
    delivery.thread.join(2)
    assert not delivery.thread.is_alive() and not srv.payload and not srv.key
    assert delivery.status()["state"] == "claimed"
    assert srv.claim(key) is None


def test_expiry_cancel_and_parallel_claims(reader):
    delivery, dist = reader
    for action in ("cancel", "timeout", "duplicate"):
        delivery.start("127.0.0.1", None, dist)
        instance = delivery.server
        ticket = instance.key.encode()
        if action == "timeout":
            instance.expiry = time.monotonic() - 1
            assert delivery.status()["state"] == "expired"
        elif action == "cancel":
            delivery.close()
            assert delivery.status()["state"] == "idle"
        else:
            with ThreadPoolExecutor(max_workers=4) as executor:
                results = list(executor.map(instance.claim, [ticket] * 8))
            assert sum(r is not None for r in results) == 1
        assert not instance.payload and instance.claim(ticket) is None
