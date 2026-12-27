"""Session-local close-only charts must not substitute missing, stale or mismatched data."""

from datetime import datetime, time, timedelta
from types import SimpleNamespace

import pytest

from rl_quant_trading.studio import intraday as it
from rl_quant_trading.studio.markets import MARKETS, date_id
from rl_quant_trading.studio.net import FeedError

from fixtures_market import NOW

CODES = {"cn": "600000.SH", "hk": "00700.HK", "us": "SIM0"}


def feed(m="cn", count=1):
    mk = MARKETS[m]
    day = mk.completed(NOW)
    sym = CODES[m]
    sessions = it.sessions(mk, day, count)
    step = it.MINUTES[count]
    ts, history = [], {}
    for d in sessions:
        history[date_id(d)] = [0, 0, 0, 0, 20]
        midnight = datetime.combine(d, time.min, mk.tz)
        for minute in range(540, 990, step):
            ts.append(int((midnight + timedelta(minutes=minute)).timestamp()))
    history[date_id(mk.shift(sessions[0], -1))] = [0, 0, 0, 0, 18]
    meta = dict(symbol=it.yahoo_symbol(m, sym), currency=mk.currency, dataGranularity=f"{step}m")
    values = dict(close=[20.0] * len(ts), volume=[20] * len(ts))
    entry = dict(timestamp=ts, meta=meta, indicators={"quote": [values]})
    quote = dict(price=20, prev=19, amount=10_000, date=str(day))
    return {"chart": {"result": [entry]}}, mk, sym, day, count, quote, history


@pytest.mark.parametrize(
    ("market", "end", "missing"),
    [("cn", "15:00", "11:35"), ("hk", "12:10", "13:00"), ("us", "13:00", "13:01")],
)
def test_session_times_and_real_gaps(market, end, missing):
    args = feed(market)
    values = args[0]["chart"]["result"][0]["indicators"]["quote"][0]
    values["volume"][30] = -1
    values["close"][31] = None
    report = it.parse(*args)
    assert report["base"] == 19 and report["complete"]
    points = report["days"][0]["points"]
    assert points[0] == ["09:30", 20, None] and points[1] == ["09:31", None, None]
    assert points[-1] == [end, 20, 20]
    assert missing not in {row[0] for row in points}
    assert report["days"][0]["samples"] == len(points) - 1


def test_five_sessions_crosscheck_each_day():
    args = feed("hk", 5)
    history = args[-1]
    del history[20261222]
    history[20261221][4] = 19  # wrong price for one day
    report = it.parse(*args)
    assert report["base"] == 18 and not report["complete"]
    assert report["baseLabel"] == "首日前收"
    assert [r["samples"] > 0 for r in report["days"]] == [True, False, False, True, True]
    assert report["days"][0]["points"][-1][0] == "16:10"
    assert report["days"][-1]["points"][-1][0] == "12:10"
    assert all(row[1:] == [None, None] for row in report["days"][1]["points"])
    del history[20261223]
    with pytest.raises(ValueError, match="交易日太少"):
        it.parse(*args)


@pytest.mark.parametrize(
    "field,value", [("symbol", "TEST"), ("currency", "USD"), ("dataGranularity", "1h")]
)
def test_mismatch_and_duplicate_samples_fail_closed(field, value):
    args = feed()
    leaf = args[0]["chart"]["result"][0]
    leaf["meta"][field] = value
    with pytest.raises(ValueError, match="不一致"):
        it.parse(*args)
    args = feed()
    ts = args[0]["chart"]["result"][0]["timestamp"]
    ts[31] = ts[30]
    with pytest.raises(ValueError, match="时间"):
        it.parse(*args)
    args = feed()
    args[-2]["price"] = 20.2
    with pytest.raises(ValueError, match="收盘价"):
        it.parse(*args)


def reader(store, monkeypatch):
    raw, _, s, d, _, q, _ = feed()
    state = {"id": 7, "asOf": str(d), "rows": {s: {"quote": q}}}
    obj = it.Reader(SimpleNamespace(db=store, state=lambda m: state))
    monkeypatch.setattr(store, "latest", lambda m, version_only=False: state["id"])
    reads = []

    def get(url, **kwargs):
        reads.append((url, kwargs))
        return raw

    monkeypatch.setattr(obj.client, "json", get)
    return obj, reads, s, state


def test_cache_and_version_guard(store, monkeypatch):
    obj, requests, s, state = reader(store, monkeypatch)
    for sym, n, v in ((s, 1, 6), ("000999.SH", 1, 7), (s, True, 7), (s, 2, 7)):
        with pytest.raises(ValueError):
            obj.read("cn", sym, n, v, now=NOW)
    with pytest.raises(ValueError, match="正在更新"):
        obj.read("cn", s, 1, 7, busy=True, now=NOW)
    with pytest.raises(ValueError, match="快照较早"):
        obj.read("cn", s, 1, 7, now=NOW + timedelta(days=10))
    assert not requests
    assert not obj.read("cn", s, 1, 7, now=NOW)["cached"]
    assert requests[0][0].endswith("600000.SS")
    assert requests[0][1]["params"]["includePrePost"] == "false"
    state["id"] = 8
    assert obj.read("cn", s, 1, 8, busy=True, now=NOW)["cached"]
    assert len(requests) == 1
    state["rows"][s]["quote"]["amount"] = 0
    with pytest.raises(ValueError, match="暂无"):
        obj.read("cn", s, 1, 8, now=NOW)


def test_no_publication_after_refresh_or_on_backoff(store, monkeypatch):
    obj, _, s, state = reader(store, monkeypatch)
    monkeypatch.setattr(store, "latest", lambda m, version_only=False: 8)
    with pytest.raises(ValueError, match="行情已变更"):
        obj.read("cn", s, 1, 7, now=NOW)
    assert not store.get(it.KEY, "cn", s + ":1")

    def offline(*a, **kw):
        obj.client.blocked.add("example")
        raise FeedError("unavailable")

    monkeypatch.setattr(obj.client, "json", offline)
    with pytest.raises(ValueError, match="来源"):
        obj.read("cn", s, 1, state["id"], now=NOW)
    assert obj.blocked_until > NOW and not obj.lock.locked()
    with pytest.raises(ValueError, match="稍后再试"):
        obj.read("cn", s, 1, 7, now=NOW)
