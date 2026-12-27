"""Stock alerts stay local and refer only to the quote rendered in the UI."""

import math

import pytest

from rl_quant_trading.studio import watch_rules as rules
from rl_quant_trading.studio.store import Store
from rl_quant_trading.studio.views import Workspace


def snapshot(day="2026-03-11", *, amount=1000, change=-3, quoted=None, empty=False):
    quote = {"date": quoted or day, "amount": amount, "price": 12.25, "change": change}
    rows = {} if empty else {"DEMO": {"name": "模拟企业", "quote": quote}}
    return {"market": "us", "asOf": day, "rows": rows}


def test_rules_evaluate_fresh_close_and_acknowledge_only_this_quote(tmp_path):
    db = Store(tmp_path)
    w = Workspace(db)

    def get():
        return rules.items(db, w.state("us"), False)["triggers"][0]

    mid = db.publish(snapshot(), [])
    base = {
        "op": "save",
        "market": "us",
        "symbol": "DEMO",
        "id": mid,
        "levels": {"below": 12.25, "loss": 3, "above": 18, "gain": 1},
    }
    w.mutate("watch_close", base)
    alert = get()
    assert alert["unread"] and alert["matches"] == ["below", "loss"]
    assert not rules.items(db, w.state("us"), True)["triggers"][0]["unread"]
    assert not db.watches()
    with pytest.raises(ValueError):
        w.mutate("watch_close", base)
    w.mutate("watch_close", {**base, "op": "seen", "version": alert["version"]})
    seen = get()
    assert seen["seen"] and not seen["unread"]
    db.publish(snapshot(), [])
    assert get()["seen"]
    db.publish(snapshot(change=1), [])
    assert get()["unread"] and get()["matches"] == ["below", "gain"]
    with pytest.raises(ValueError):
        w.mutate("watch_close", {**base, "version": seen["version"]})
    db.publish(snapshot("2026-03-12"), [])
    assert get()["unread"]
    db.publish(snapshot("2026-03-12", amount=0), [])
    assert not get()["unread"] and get()["price"] is None
    db.publish(snapshot("2026-03-12", quoted="2026-03-11"), [])
    assert not get()["unread"] and get()["incomplete"]
    db.publish(snapshot("2026-03-12", empty=True), [])
    assert not get()["available"] and not get()["matches"]
    w.mutate("watch_close", {**base, "op": "remove", "version": seen["version"]})
    assert not rules.items(db, w.state("us"), False)["triggers"]


@pytest.mark.parametrize(
    "bad",
    [
        {"above": math.inf},
        {"gain": math.nan},
        {"above": True},
        {"loss": 101},
        {"gain": 0},
        {"above": 12, "below": 12},
        {"above": 11, "below": 12},
        {"below": -1},
        {"other": 10},
        {"loss": 0.00001},
        {},
        None,
    ],
)
def test_validates_limits_and_order(bad):
    with pytest.raises(ValueError):
        rules.thresholds(bad)


def test_filters_are_typed_local_records_separate_by_market(tmp_path):
    db = Store(tmp_path)
    db.publish(snapshot(), [])
    db.publish({**snapshot(), "market": "cn"}, [])
    w = Workspace(db)
    params = {k: v[0] for k, v in rules.CHOICES.items()}
    params.update(dict.fromkeys(rules.TOGGLES, True))
    params.update(dict.fromkeys(rules.TEXT | rules.NUMBERS.keys(), ""))
    params.update({"minScore": 80.5, "industry": "银行"})
    payload = {"market": "us", "name": "重点关注", "op": "save", "criteria": params}
    w.mutate("filter_preset", payload)
    row = rules.items(db, w.state("us"), False)["filters"][0]
    assert row["criteria"] == params
    assert not rules.items(db, w.state("cn"), False)["filters"]
    with pytest.raises(ValueError):
        w.mutate("filter_preset", payload)
    for key, value in [
        ("maxPE", -1),
        ("minScore", 101),
        ("wireOnly", "yes"),
        ("sort", "w"),
        ("query", "x" * 121),
        ("schedule", "unlockDate"),
        ("unexpected", 1),
    ]:
        with pytest.raises(ValueError):
            rules.criteria({**params, key: value}, "us")
    w.mutate("filter_preset", {**payload, "version": row["version"], "op": "remove"})
    assert not rules.items(db, w.state("us"), False)["filters"]
