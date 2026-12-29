"""Snapshot alignment, independent adjusted files, and read-only coverage."""

import numpy as np
import pytest

from rl_quant_trading.studio import price_archive
from rl_quant_trading.studio.store import Store


def bars():
    # last stored close and adjusted close have different scales
    return np.array(
        [
            [20250226, 10, 11, 9, 10, 1, 5],
            [20250227, 12, 13, 11, 12, 2, 6],
            [20250228, 6, 7, 5, 6, 3, 6],
            [20250303, 9, 10, 8, 9, 4, 9],
        ],
        dtype=float,
    )


def publish(db, listed=None, current=True):
    if current:
        db.write_bars("us", "A", "yahoo", bars()[:3])
    state = {
        "market": "us",
        "asOf": "2025-02-28",
        "rows": {"A": {"listed": listed, "quote": {"date": "2025-02-28", "price": 6}}},
        "bars": db.bar_info("us"),
    }
    state["id"] = db.publish(state, [])
    return state


def read(db, state):
    return price_archive.read(db, state, "A", state["id"])


def test_daily_and_archive_are_clipped_and_adjusted_separately(store):
    hist = Store(store.root / "history")
    hist.write_bars("us", "A", "yahoo+qt", bars()[[0, 1, 3]])
    state = publish(store, "2025-02-27")
    view = read(store, state)
    assert view["archive"]["bars"] == [["2025-02-27", 12, 13, 11, 12, 2, None]]
    assert view["archive"]["source"] != view["daily"]["source"]
    assert view["daily"]["bars"] == [
        ["2025-02-27", 6, 6.5, 5.5, 6, 2, None],
        ["2025-02-28", 6, 7, 5, 6, 3, None],
    ]
    np.testing.assert_array_equal(store.series("us", "A"), bars()[:3])
    np.testing.assert_array_equal(hist.series("us", "A"), bars()[[0, 1, 3]])
    assert not store.signals("us")


def test_old_symbol_inactive_archive_not_merged_with_a_new_listing(store):
    hist = Store(store.root / "history")
    hist.write_bars("idle_us", "A", "yahoo", bars()[:2])
    state = publish(store, "2025-02-28", False)
    view = read(store, state)
    assert view["archive"]["reason"] == "outside"
    assert view["daily"]["reason"] == "absent"
    hist.write_bars("idle_us", "A", "yahoo", bars())
    assert len(read(store, state)["archive"]["bars"]) == 1
    hist.write_bars("us", "A", "yahoo", bars()[:1])
    assert read(store, state)["archive"]["reason"] == "outside"


@pytest.mark.parametrize("field", ["source", "last_day", "count", "fetched", "price", "date"])
def test_concurrent_price_changes_hide_unpublished_series(store, field):
    state = publish(store)
    if field in ("price", "date"):
        state["rows"]["A"]["quote"][field] = 35
    else:
        state["bars"]["A"][field] = "stale"
    data = read(store, state)
    assert data["daily"] == {"bars": [], "source": None, "reason": "pending"}
    assert data["archive"]["reason"] == "absent"
    assert not (store.root / "history").exists()


def test_no_cross_version_or_unlisted_lookup(store, monkeypatch):
    state = publish(store)
    for symbol, version in [("B", state["id"]), ("A", 0), ("A", True)]:
        with pytest.raises(ValueError):
            price_archive.read(store, state, symbol, version)
    original = store.archive_series

    def rewrite(m, k):
        store.publish(state, [])
        return original(m, k)

    monkeypatch.setattr(store, "archive_series", rewrite)
    with pytest.raises(ValueError, match="行情版本"):
        read(store, state)


@pytest.mark.parametrize(
    "pos,value",
    [
        (0, 20250229),
        (0, 20250227),
        (0, 20250227.5),
        (1, 20),
        (2, 0),
        (3, 16),
        (4, 0),
        (5, 0),
        (6, 0),
        (6, float("nan")),
    ],
)
def test_bad_bar_does_not_turn_into_a_missing_trading_day(pos, value):
    data = bars()
    data[2, pos] = value
    result = price_archive._encode(data, "yahoo", 20250303, 19000101)
    assert result == {"bars": [], "reason": "invalid", "source": None}


def test_corrupt_local_archive_does_not_block_a_verified_daily_tape(store):
    hist = Store(store.root / "history")
    hist.write_bars("us", "A", "yahoo", bars())
    with hist.db() as con:
        con.execute("UPDATE bars SET payload=?", (b"bad",))
    state = publish(store)
    data = read(store, state)
    assert data["archive"]["reason"] == "invalid"
    assert len(data["daily"]["bars"]) == 3
