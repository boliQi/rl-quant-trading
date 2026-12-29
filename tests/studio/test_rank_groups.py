"""The rating population is fixed before the next open. Outcomes are date-exact."""

from datetime import date, datetime, time, timedelta

import numpy as np
import pytest

from rl_quant_trading.studio import rank_groups as groups, store as storage
from rl_quant_trading.studio.markets import MARKETS, date_id

MARKET = MARKETS["cn"]
DAY = date(2026, 12, 25)
ENTRY = MARKET.shift(DAY, 1)
EXPIRES = MARKET.shift(DAY, 5)
READY = MARKET.close(DAY) + timedelta(minutes=45)
OPEN = datetime.combine(ENTRY, time(9, 30), MARKET.tz)


def sample(day=DAY, h=5):
    symbols = [f"{i:06}.SZ" for i in range(1, 101)]
    ratings = {
        sym: {
            "rank": i,
            "comparison": {"method": "blend", "places": {"blend": (101 - i) * 2}},
            "blockers": ["example"] if i % 2 else [],
        }
        for i, sym in enumerate(symbols, 1)
    }
    state = {
        "asOf": str(day),
        "market": "cn",
        "mode": "daily",
        "coverage": {},
        "revision": "sample",
        "ratings": {str(h): ratings},
        "rows": {
            sym: {
                "sector": "sector",
                "quote": {
                    "date": str(day),
                    "price": 10,
                    "prev": 10,
                    "open": 10,
                    "low": 8,
                    "high": 12,
                    "shares": 100,
                    "amount": 1000,
                },
            }
            for sym in symbols
        },
        "private": "budget",
    }
    entry = MARKET.shift(day, 1)
    ranking = {
        "horizon": h,
        "market": "cn",
        "method": "blend",
        "day": str(day),
        "opening": datetime.combine(entry, time(9, 30), MARKET.tz).isoformat(),
        "entry": str(entry),
        "expires": str(MARKET.shift(day, h)),
    }
    return state, ranking


def publish(store, monkeypatch, when=READY, day=DAY, *, h=5, change=None):
    state, ranking = sample(day, h)
    if change:
        change(state)
    monkeypatch.setattr(storage, "stamp", lambda: when.isoformat())
    state["id"] = store.publish(state, [], rankings=[ranking])
    return state


def sample_bars(n=5):
    return np.asarray(
        [[date_id(MARKET.shift(DAY, i)), 10, 12, 8, 10, 100, 10] for i in range(n + 1)], float
    )


def test_fixed_deciles_ties_and_industry_residuals():
    ranks = {i: i * 3 + 1 for i in range(101)}
    sectors = {i: "same" if i < 97 else "thin" for i in ranks}
    out = {i: 1.0 if i < 50 else -1.0 for i in ranks}
    r = groups.measure(ranks, out, sectors)
    assert r["groups"][0]["size"] == 11
    assert r["groups"][0]["positive"] == 1
    assert r["groups"][9]["median"] == -1
    assert r["groups"][9]["adjusted"] == 6
    assert r["spread"] == 2 and r["relative"] is None
    actual = np.corrcoef(list(ranks), [-x for x in out.values()])[0, 1]
    assert r["correlation"] == pytest.approx(actual)
    assert r["neutralCorrelation"] > 0
    out.pop(0)
    out.pop(1)
    r = groups.measure(ranks, out, sectors)
    assert r["groups"][0]["observed"] == 9 and r["groups"][1]["observed"] == 10
    assert r["spread"] is None and r["correlation"] is not None


def test_industry_moves_are_removed_and_too_few_results_stay_unknown():
    ranks = {i: i for i in range(100)}
    sectors = {i: "A" if i < 50 else "B" for i in ranks}
    outcomes = {i: 0.1 if i < 50 else -0.2 for i in ranks}
    r = groups.measure(ranks, outcomes, sectors)
    assert r["spread"] == pytest.approx(0.3)
    assert r["relative"] == pytest.approx(0)
    assert r["neutralCorrelation"] is None
    vals = {i: -i / 1000 for i in ranks if i % 10}
    assert groups.measure(ranks, vals, sectors)["correlation"] == pytest.approx(1)
    vals.pop(3)
    assert groups.measure(ranks, vals, sectors)["correlation"] is None
    assert groups.measure(ranks, {}, sectors)["groups"][0]["mean"] is None
    assert groups.industry_adjusted(outcomes, dict.fromkeys(ranks, "未分类")) == {}


@pytest.mark.parametrize("outcomes", [{5: np.nan}, {9: float("inf")}, {40: 1}])
def test_bad_inputs_never_influence_groups(outcomes):
    ranks = {i: i for i in range(20)}
    with pytest.raises(ValueError):
        groups.measure(ranks, outcomes, dict.fromkeys(ranks, "A"))
    with pytest.raises(ValueError):
        groups.buckets(dict.fromkeys(ranks, 1))


def test_no_subset_when_rank_is_missing_or_duplicated():
    for k in ["comparison", "rank"]:
        state, ranking = sample()
        del state["ratings"]["5"]["000002.SZ"][k]
        assert not groups.freeze(state, [ranking])
    state, ranking = sample()
    state["ratings"]["5"]["000002.SZ"]["comparison"]["places"]["blend"] = 200
    assert groups.prepare(state, [ranking]) is None


def test_first_seal_is_immutable_and_contains_no_account(store, monkeypatch):
    s = publish(store, monkeypatch)
    original = store.get(groups.KEY, "cn", "5|" + str(DAY))
    assert len(original["stocks"]) == 100
    assert "budget" not in str(original) and "blockers" not in str(original)
    assert original["stocks"]["000001.SZ"] == [10, "sector", 1, 200]
    assert groups.track(store, s, 5, now=READY)["values"] == {}

    def revise(s):
        rows = s["ratings"]["5"]
        for row in rows.values():
            row["rank"] = 101 - row["rank"]
        s["rows"]["000001.SZ"]["quote"]["open"] = 11

    newer = publish(store, monkeypatch, READY + timedelta(minutes=1), change=revise)
    assert original == store.get(groups.KEY, "cn", "5|" + str(DAY))
    assert store.get(groups.QUOTES, "cn", str(DAY))["000001.SZ"] == [10, 10, 10]
    with pytest.raises(ValueError, match="研究版本"):
        groups.track(store, s, 5, now=READY)
    with pytest.raises(ValueError, match="找不到"):
        groups.track(store, newer, 5, selected="2026-12-22", now=OPEN)
    assert groups.track(store, newer, 63, now=OPEN) is None


@pytest.mark.parametrize(
    "when,change",
    [
        (READY - timedelta(seconds=1), None),
        (OPEN, None),
        (OPEN + timedelta(hours=1), None),
        (READY, lambda s: s["coverage"].update(provisional=True)),
        (READY, lambda s: s.update(mode="inspect")),
    ],
)
def test_skip_premature_late_or_nonfinal_publication(store, monkeypatch, when, change):
    s = publish(store, monkeypatch, when, change=change)
    assert groups.track(store, s, 5, now=OPEN + timedelta(hours=3)) is None
    assert not store.get(groups.KEY, "cn", "5|" + str(DAY))


def test_nothing_from_future_bars_unsettled_close_or_missing_session(store, monkeypatch):
    initial = publish(store, monkeypatch)
    prices = sample_bars()
    prices[1, 1] = 9.5
    prices[-1, 4] = 11
    prices[-1, 6] = 11.5
    store.write_bars("cn", "000001.SZ", "test", prices)
    store.write_bars("cn", "000002.SZ", "test", np.delete(prices, 2, axis=0))
    store.write_bars("cn", "000003.SZ", "test", np.delete(prices, 1, axis=0))
    assert not groups.track(store, initial, 5, now=MARKET.close(EXPIRES))["values"]

    def amend(s):
        for sym in ["000001.SZ", "000002.SZ"]:
            s["rows"][sym]["quote"]["open"] = 9.5

    first_ready = MARKET.close(ENTRY) + timedelta(minutes=45)
    s = publish(store, monkeypatch, first_ready, ENTRY, change=amend)

    def read(t):
        return groups.track(store, s, 5, selected=str(DAY), now=t)

    assert read(first_ready - timedelta(seconds=1))["values"] == {}
    today = read(first_ready)
    assert today["values"]["gap"]["mean"] == pytest.approx(-0.05)
    assert today["values"]["session"]["mean"] == pytest.approx(10 / 9.5 - 1)
    assert today["values"]["session"]["count"] == 2 and today["entryQuotes"] == 100
    assert "holding" not in today["values"]
    s["coverage"]["provisional"] = True
    assert not read(first_ready)["values"]

    def adjust(s):
        s["rows"]["000001.SZ"]["quote"]["price"] = 11

    time_due = MARKET.close(EXPIRES) + timedelta(minutes=45)
    s = publish(store, monkeypatch, time_due, EXPIRES, change=adjust)
    result = read(time_due)
    assert result["issues"] == {"absent": 98, "incomplete": 1}
    outcome = result["values"]["holding"]
    assert outcome["mean"] == pytest.approx(11.5 / 9.5 - 1)
    assert outcome["combined"]["groups"][0]["observed"] == 1
    assert outcome["price"]["groups"][-1]["observed"] == 1
    assert outcome["combined"]["spread"] is None
    assert result["days"] == [str(EXPIRES), str(ENTRY), str(DAY)]


def test_conflicts_quarantine_the_affected_metrics():
    bars = sample_bars()

    def read(entry=None, exit_quote=None, row=None):
        return groups._observe(
            "cn", bars, row or {}, 10, bars[:, 0], str(DAY), True, entry, exit_quote
        )

    assert read([9, 10, 10]) == ({}, "adjusted")
    assert read([10, 9, 10]) == ({}, "conflict")
    assert read([10, 10, 9]) == ({"gap": 0}, "closeConflict")
    assert read(exit_quote=[10, 10, 9]) == ({"gap": 0, "session": 0}, "exitConflict")
    assert read(row={"listed": str(ENTRY)}) == ({}, "listing")
    bars[3, 5] = 0
    assert read() == ({"gap": 0, "session": 0}, "invalid")


@pytest.mark.parametrize("m,price", [("cn", 10.38), ("hk", 10.313), ("us", 10.1835)])
def test_flat_days_survive_float32_storage(m, price):
    bars = sample_bars()
    bars[:, 1] = np.float32(price)
    bars[:, 4] = bars[:, 6] = price
    result, issue = groups._observe(m, bars, {}, price, bars[:, 0], str(DAY), True, None, None)
    assert not issue and result == {"gap": 0, "session": 0, "holding": 0}


def test_long_period_waits_for_its_final_close_and_uses_frozen_industries(store, monkeypatch):
    publish(store, monkeypatch, h=63)
    day = MARKET.shift(DAY, 63)
    ready = MARKET.close(day) + timedelta(minutes=45)
    state = publish(store, monkeypatch, ready, day, h=63)
    prices = sample_bars(63)
    prices[-1, 6] = 10.2
    for i in range(1, 101):
        sym = f"{i:06}.SZ"
        state["rows"][sym]["sector"] = "未分类"
        store.write_bars("cn", sym, "test", prices)
    early = groups.track(store, state, 63, str(DAY), now=ready - timedelta(seconds=1))
    assert "holding" not in early["values"]
    observed = groups.track(store, state, 63, now=ready)
    assert observed["day"] == str(DAY)
    holding = observed["values"]["holding"]
    assert holding["mean"] == pytest.approx(0.02) and holding["count"] == 100
    assert holding["combined"]["relative"] == pytest.approx(0)
    assert holding["combined"]["correlation"] is None
