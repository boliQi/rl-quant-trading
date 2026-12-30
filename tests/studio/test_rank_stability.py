"""Sensitivity is a local observation on one version. It cannot select a model."""

from copy import deepcopy
import numpy as np
import pytest

from fixtures_market import NOW, seed
from rl_quant_trading.studio import engine, library, ranking, rank_stability as st, validation
from rl_quant_trading.studio.net import Client, FeedError, Cancelled
from rl_quant_trading.studio.store import dump


def fixed(method="blend"):
    symbols = ["A", "B", "C", "D"]
    valid = np.array([True, True, True, False])
    ratings = {}
    for i, s in enumerate(symbols[:2], 1):
        ratings[s] = dict(
            rank=i,
            score=37.2,
            parts={"price": 60.0},
            deductions={},
            comparison=dict(method=method, total=3, places=dict(blend=i + 1)),
        )
    state = dict(
        ratings={"5": ratings},
        studies={"5": {"selected": method}},
        rows={k: dict(name=k, sector="示例") for k in symbols},
    )
    rule = np.array([60.0, 60.0, 100.0, 50.0])
    trees = np.array(
        [
            [60.0, 60.0, 100.0, np.nan],
            [40.0, 80.0, 100.0, np.nan],
            [60.0, 60.0, 100.0, np.nan],
            [58.0, 62.0, 100.0, np.nan],
            [60.0, 60.0, 100.0, np.nan],
        ]
    )
    return state, 5, symbols, valid, rule, trees


def test_rated_only_order_reproduces_original_ties_and_uses_only_the_selected_method():
    x = fixed()
    original = deepcopy(x[0])
    a, b = st.project(*x)["rows"]
    assert a["blend"] == a["overall"] == [1, 2, 1, 2, 1]
    assert b["pooled"] == 1 and a["pooled"] == 2
    assert x[0] == original and a["scores"][1] == 32.9
    r = st.project(*fixed("rolling"))
    a, b = r["rows"]
    assert r["method"] == "rolling" and r["universe"] == 3
    assert a["overall"] == [1] * 5 and b["scores"] == [37.2] * 5
    assert b["blend"] == [2, 1, 2, 1, 2]


def test_post_rounding_review_is_applied_once_and_never_below_zero():
    for price in (0, 3, 4.75, 52.5, 92.11):
        parts = {"price": price}
        before = round(max(0, price * 62 / 100 - 1), 1)
        assert ranking.combined_score(parts, {"其他": 1}, 5) == before
        assert ranking.combined_score(parts, {"其他": 1, "近期公告待复核": 3}, 5) == round(
            max(0, before - 3), 1
        )


def test_refuse_a_different_reference_universe_corrupt_value_or_score():
    state, h, names, valid, rule, runs = fixed()
    orig = state["ratings"]["5"]["A"]
    for field, value in (
        ("score", 0),
        ("rank", 2),
        ("parts", dict(price=63)),
        ("comparison", None),
    ):
        bad = deepcopy(state)
        bad["ratings"]["5"]["A"][field] = value
        with pytest.raises(FeedError):
            st.project(bad, h, names, valid, rule, runs)
    assert orig["rank"] == 1
    with pytest.raises(FeedError):
        st.project(state, h, names, valid, rule, runs[:-1])
    runs[3, 0] = np.nan
    with pytest.raises(FeedError):
        st.project(state, h, names, valid, rule, runs)


def test_local_build_is_reproducible_and_can_be_reopened_only_for_matching_data(store, monkeypatch):
    pytest.importorskip("lightgbm")
    seed(store, "cn", count=32, sessions=1240)
    s = engine.calculate(store, Client(), "cn", mode="cached", publish=False, now=NOW)
    s["id"] = store.publish(s, [])
    prior = dump(s)
    assert st.read(store, s) is None
    ticks = []
    library.run(store, s, "rank_stability", 0, Client(), lambda *x: ticks.append(x[-1]))
    assert ticks == sorted(ticks) and ticks[-1] == 98 and prior == dump(s)
    report = st.read(store, s)
    for h in ("5", "63"):
        group = report["periods"][h]
        assert group["seeds"] == list(range(104 + int(h), 109 + int(h)))
        assert group["training"]["lastLabel"] < group["training"]["split"]
        names = s["ratings"][h]
        assert {v["symbol"] for v in group["rows"]} == set(names)
        for item in group["rows"]:
            saved = names[item["symbol"]]
            assert item["scores"][0] == saved["score"] and item["overall"][0] == saved["rank"]
        for field in ("blend", "overall"):
            for i in range(st.RUNS):
                assert sorted(x[field][i] for x in group["rows"]) == list(range(1, len(names) + 1))
    assert st.read(store, dict(s, id=s["id"] + 1)) is None
    assert st.read(store, dict(s, priceKey="changed")) is None
    assert st.read(store, dict(s, coverage=dict(provisional=True))) is None
    again = st.build(store, s, Client(), lambda *_: None)
    assert again["periods"] == report["periods"]

    def cancel(*args):
        if args[1] >= 2:
            raise Cancelled()

    with pytest.raises(Cancelled):
        st.build(store, s, Client(), cancel)
    monkeypatch.setattr(validation, "_training_window", lambda *args: (None, {}))
    with pytest.raises(FeedError, match="LightGBM"):
        st.build(store, s, Client(), lambda *_: None)
    assert st.read(store, s) == again and dump(s) == prior


def test_change_while_running_does_not_replace_existing_report(store, monkeypatch):
    s = {"market": "cn", "id": 8}
    store.put(st.KEY, "cn", {"original": 1})
    monkeypatch.setattr("rl_quant_trading.studio.experiments.current_panel", lambda *_: None)
    monkeypatch.setattr(st, "calculate", lambda *_: {"original": 2})
    with pytest.raises(FeedError, match="版本"):
        st.build(store, s, Client(), lambda *_: None)
    assert store.get(st.KEY, "cn") == {"original": 1}
    monkeypatch.undo()
    with pytest.raises(FeedError, match="完整收盘"):
        st.calculate(dict(s, coverage=dict(provisional=True)), None, Client(), lambda *_: None)
