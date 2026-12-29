import json

import numpy as np
import pytest

from fixtures_market import NOW, seed
from rl_quant_trading.studio import daily_audit as audit
from rl_quant_trading.studio.markets import MARKETS

DAY = str(MARKETS["cn"].completed(NOW))


def snapshot(store):
    stocks = seed(store, count=4, sessions=40)
    a, b, c, d = stocks
    quotes = store.get("quotes", "cn")
    quotes[a]["open"] *= 1.04
    quotes[a]["shares"] *= 0.8
    quotes[b]["price"] = None
    quotes[b]["low"] *= 0.5
    quotes[c]["date"] = "1900-01-01"
    quotes[d]["shares"] += 100
    index = store.bar_info("cn")
    state = {
        "market": "cn",
        "asOf": DAY,
        "ratings": {"5": {a: {}}},
        "bars": {s: index[s] for s in stocks},
        "rows": {s: {"name": stocks[s]["name"], "quote": q} for s, q in quotes.items()},
    }
    state["id"] = store.publish(state, [])
    return state, a, b, c, d


def test_counts_use_union_of_securities_but_export_shows_every_field(store):
    state, a, b, c, d = snapshot(store)
    result = audit.read(store, state)
    assert result["day"] == DAY and result["id"] == state["id"]
    assert result["count"] == 4 and result["matched"] == 1
    assert result["changed"] == result["incomplete"] == 2 and result["rated"] == 1
    assert result["fields"]["open"] == {"different": 1, "missing": 1}
    assert result["fields"]["price"] == {"different": 0, "missing": 2}
    cells = result["items"]
    assert len(cells) == 9 and cells[0]["symbol"] == b
    assert all((r["symbol"] == a) == r["rated"] for r in cells)
    assert not any(r["symbol"] == d for r in cells)
    assert all(r["quote"] is None and r["delta"] is None for r in cells if r["symbol"] == c)
    assert store.latest("cn", version_only=True) == state["id"]
    json.dumps(result, allow_nan=False)


def test_no_audit_on_mixed_versions(store, monkeypatch):
    state, a, *_ = snapshot(store)
    read = store.read_market

    def swap(m, ss):
        result = read(m, ss)
        store.write_bars(m, a, "replacement", result[a])
        return result

    monkeypatch.setattr(store, "read_market", swap)
    with pytest.raises(ValueError, match="版本"):
        audit.read(store, state)
    with pytest.raises(ValueError, match="版本"):
        audit.read(store, state)


def test_mismatched_date_or_invalid_fields_are_never_conflated_with_a_match(store):
    state, a, *_ = snapshot(store)
    x = store.series("cn", a)
    q = store.get("quotes", "cn")[a]
    for bars in [x[:-1], None, x[:0]]:
        with pytest.raises(ValueError, match="日期"):
            audit.differences("cn", bars, q, DAY)
    for n in [None, -1, 0, float("nan"), float("inf"), True, "13"]:
        diff = audit.differences("cn", x, dict(q, open=n), DAY)
        assert len(diff) == 1 and diff[0]["delta"] is None and diff[0]["quote"] is None
    assert audit.agrees("us", "price", 0.00304, 0.003)
    assert not audit.agrees("us", "price", 0.00306, 0.003)
    assert audit.agrees("cn", "shares", 50, 150)
    assert not audit.agrees("us", "shares", 50, 150)


def test_corroborated_raw_bar_only_replaces_last_ohl_and_size(store):
    _, a, *_ = snapshot(store)
    x = store.series("cn", a)
    q = store.get("quotes", "cn")[a]
    y = x.copy()
    y[-1, 1:4] *= 1.02
    y[-1, 5] += 200000
    y[:, 6] *= 1.2
    saved = y.copy()
    fixed = audit.verified_cn_close(y, q, x[-1], DAY)
    np.testing.assert_array_equal(y, saved)
    np.testing.assert_array_equal(fixed[:-1], y[:-1])
    np.testing.assert_array_equal(fixed[:, [0, 4, 6]], y[:, [0, 4, 6]])
    np.testing.assert_array_equal(fixed[-1, :6], x[-1, :6])
    assert not audit.differences("cn", fixed, q, DAY)
    for invalid in [
        dict(q, open=None),
        dict(q, shares=q["shares"] * 1.01),
        dict(q, amount=0),
        dict(q, date="2020-01-01"),
    ]:
        with pytest.raises(ValueError):
            audit.verified_cn_close(y, invalid, x[-1], DAY)
    for offset in range(7):
        evidence = x[-1].copy()
        evidence[offset] *= 1.05
        with pytest.raises(ValueError):
            audit.verified_cn_close(y, q, evidence, DAY)
    broken = x[-1].copy()
    broken[2] = broken[3]
    with pytest.raises(ValueError):
        audit.verified_cn_close(y, dict(q, high=broken[2]), broken, DAY)


def test_frozen_review_avoids_decoding_entire_history_twice(store, monkeypatch):
    state, *_ = snapshot(store)
    expected = audit.read(store, state)
    series = store.read_market("cn", set(state["bars"]))
    state["dailyDifferences"] = audit.capture("cn", DAY, state["rows"], series)
    monkeypatch.setattr(store, "read_market", lambda *a: pytest.fail("unnecessary price read"))
    assert audit.read(store, state) == expected
    store.publish(state, [])
    with pytest.raises(ValueError, match="版本"):
        audit.read(store, state)


def test_export_is_date_code_and_price_guarded_and_idempotent(store):
    symbol = "000001.SZ"
    original = np.array([[float(DAY.replace("-", "")), 10.5, 11, 9, 10, 4000, 13]])
    quote = dict(date=DAY, open=10, high=11, low=9, price=10, shares=3100, amount=31000, prev=10)
    info = {symbol: {"quote": quote}}
    store.write_bars("cn", symbol, "yahoo", original)
    file = audit.reference_file(store, DAY)
    file.parent.mkdir(parents=True, exist_ok=True)

    def confirm():
        return audit.confirm_export(store, DAY, info, store.bar_info("cn"))

    assert not confirm()
    head = "date,code,open,high,low,close,volume,amount,adjustflag,tradestatus,preclose,pctChg\n"
    valid = f"{DAY},sz.000001,10,11,9,10,3100,31000,3,1,10,0\n"
    for invalid in [
        valid.replace("sz.", "sh."),
        valid.replace(DAY, "2001-01-01"),
        valid + valid,
        valid.replace("3,1,10", "1,1,10"),
        valid.replace("3,1,10", "3,0,10"),
        valid.replace("31000", "33000"),
        valid.replace("31000", "nan"),
        valid.replace(",10,0\n", ",10,1\n"),
        valid.replace(",10,0\n", ",8,25\n"),
        valid.replace(",3100,", ",3100.5,"),
        valid.replace(",3100,", ",0,"),
        valid.replace(",11,9,", ",13,9,"),
        valid.replace(",11,9,", ",9,11,"),
        valid.replace(",11,9,10,", ",11,9,10.01,"),
        valid.replace("10,11", "10,NaN"),
    ]:
        file.write_text(head + invalid, encoding="utf-8-sig")
        assert not confirm()
        np.testing.assert_array_equal(store.series("cn", symbol), original)
    file.write_text(head + valid, encoding="utf-8-sig")
    assert confirm() == 1 and confirm() == 0
    np.testing.assert_array_equal(store.series("cn", symbol)[-1, 1:], [10, 11, 9, 10, 3100, 13])
    assert store.bar_info("cn")[symbol]["source"] == "yahoo+baostock"
