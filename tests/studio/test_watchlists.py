"""Multi-market groups must not alter notes, alert thresholds or any simulation budget."""

import pytest

from rl_quant_trading.studio import watchlists
from rl_quant_trading.studio.store import Store
from rl_quant_trading.studio.views import Workspace


def state(m, symbols):
    return {
        "market": m,
        "asOf": "2026-01-09",
        "created": "2026-01-10T00:00:00+00:00",
        "rows": {k: {"name": "测试 " + k} for k in symbols},
    }


@pytest.fixture()
def workspace(tmp_path):
    db = Store(tmp_path)
    for m, syms in [
        ("cn", ["600001.SH", "000001.SZ", "920001.BJ"]),
        ("hk", ["00001.HK"]),
        ("us", ["XYZ", "ABC.B"]),
    ]:
        db.publish(state(m, syms), [])
    return Workspace(db)


def test_preview_requires_unique_codes_and_does_not_change_watchlist(workspace):
    output = watchlists.preview(
        workspace,
        "０００００１、600001.SH; SH600001,920001，hk1 00001 1.HK\nxyz XYZ abc-b ＮＯＮＥ 0001",
    )
    assert [i["symbol"] for i in output["items"]] == [
        "000001.SZ",
        "600001.SH",
        "920001.BJ",
        "00001.HK",
        "XYZ",
        "ABC.B",
    ]
    assert output["duplicates"] == 4
    assert [x["token"] for x in output["issues"]] == ["NONE", "0001"]
    assert not workspace.db.watches()
    for value in ["", "x " * 201, None, {}, 1]:
        with pytest.raises(ValueError):
            watchlists.preview(workspace, value)


def test_batch_is_atomic_and_versioned_and_keeps_notes(workspace):
    w = workspace
    w.db.watch("us", "XYZ", True, "笔记保留")
    rows = watchlists.preview(w, "000001 00001 xyz")["items"]

    def change(**kw):
        w.mutate("watch_group", kw)

    def read():
        return watchlists.summary(w.db)

    change(op="add", items=rows, name="三地观察")
    stocks, groups = read()
    assert len(stocks) == 3 and len(groups) == 1
    assert {s["note"] for s in stocks} == {"", "笔记保留"}
    prev = {"id": groups[0]["id"], "version": groups[0]["version"]}
    change(op="add", items=rows[-1:], name="关注财报")
    assert len(read()[0]) == 3 and len(read()[1]) == 2
    with pytest.raises(ValueError):
        change(op="add", items=rows, name="  三地观察 ")
    change(op="rename", **prev, name="行业跟踪")
    with pytest.raises(ValueError):
        change(op="remove", **prev)
    stocks, groups = read()
    target = groups[0]
    assert target["name"] == "行业跟踪"
    change(op="detach", items=rows[-1:], id=target["id"], version=target["version"])
    w.db.watch("hk", "00001.HK", False)
    stocks, groups = read()
    assert len(stocks) == 2
    assert all(len(s["groups"]) == 1 for s in stocks)
    target = groups[1]
    change(op="remove", id=target["id"], version=target["version"])
    stocks, groups = read()
    assert len(stocks) == 2 and len(groups) == 1
    xyz = next(s for s in stocks if s["symbol"] == "XYZ")
    assert xyz["note"] == "笔记保留" and not xyz["groups"]
    assert set(w.db.watches("us")[0]) == {"market", "symbol", "note", "created", "updated"}


def test_stale_or_invalid_batch_does_not_even_create_a_group(workspace):
    w = workspace
    rows = watchlists.preview(w, "000001 xyz")["items"]
    for changes in [{"symbol": "X"}, {"symbol": []}, {"market": []}, {"snapshot": True}]:
        with pytest.raises(ValueError):
            w.mutate(
                "watch_group",
                {"op": "add", "items": [rows[0], {**rows[1], **changes}], "name": "验证"},
            )
    w.db.publish(state("us", ["XYZ"]), [])
    with pytest.raises(ValueError):
        w.mutate("watch_group", {"op": "add", "items": rows, "name": "验证"})
    assert watchlists.summary(w.db) == ([], [])
