"""Daily attribution must respect calendars, raw quotes and publication versions."""

import json

import numpy as np
import pytest

from rl_quant_trading.studio import session_moves as mv
from rl_quant_trading.studio.markets import MARKETS

DAYS = ["2026-12-23", "2026-12-24", "2026-12-28", "2026-12-29"]


def prices():
    return np.array(
        [
            [20261223, 99, 104, 95, 100, 23, 50],
            [20261224, 55, 70, 50, 60, 123, 60],
            [20261228, 60, 65, 55, 57, 321, 57],
            [20261229, 56, 62, 55, 59, 456, 59],
        ],
        dtype=float,
    )


def seed_move(store):
    x = prices()
    store.write_bars("us", "TEST", "yahoo", x)
    ix = x.copy()
    ix[:, 5] = 0
    ix[:, 6] = ix[:, 4]
    store.write_bars("us", MARKETS["us"].benchmark, "yahoo", ix)
    snapshot = {
        "market": "us",
        "asOf": DAYS[-1],
        "index": {"series": [[d, b[4]] for d, b in zip(DAYS, x, strict=True)]},
        "rows": {
            "TEST": {
                "name": "样本",
                "quote": {"price": 59, "amount": 120, "date": DAYS[-1], "open": 56, "prev": 57},
            }
        },
        "bars": {"TEST": store.bar_info("us")["TEST"]},
    }
    snapshot["id"] = store.publish(snapshot, [])
    return snapshot


def test_total_and_gap_use_same_day_adjustment_but_intraday_is_untouched():
    x = prices()
    r = mv.paired("us", x[0], x[1], ref=[50, 55, 60])
    assert r["adjusted"] and r["verified"]
    assert r["gap"] == pytest.approx(0.10)
    assert r["session"] == pytest.approx(60 / 55 - 1)
    assert r["total"] == pytest.approx(0.20)
    assert (1 + r["gap"]) * (1 + r["session"]) == pytest.approx(1 + r["total"])
    assert mv.paired("us", x[0], x[1], ref=[47, 55, 60]) == {"reason": "base"}
    assert mv.paired("us", x[0], x[1], ref=[100, 54, 60]) == {"reason": "conflict"}
    assert mv.paired("us", x[0], x[1], last=[98, 99, 99]) == {"reason": "conflict"}


@pytest.mark.parametrize(
    "row,field,value,reason",
    [
        (0, 5, 0, "idle"),
        (1, 5, 0, "idle"),
        (0, 4, np.nan, "invalid"),
        (1, 1, 74, "invalid"),
        (0, 6, 0, "invalid"),
        (1, 6, np.inf, "invalid"),
        (1, 3, 0, "invalid"),
        (0, 2, 98, "invalid"),
    ],
)
def test_invalid_days_never_become_zero_returns(row, field, value, reason):
    x = prices()
    x[row, field] = value
    assert mv.paired("hk", x[0], x[1]) == {"reason": reason}


def test_missing_inactive_and_extra_sessions_cannot_bridge_returns():
    x = prices()
    records = mv.series("us", DAYS, x[[0, 2, 3]], {})
    assert len(records) == 3 and records[:2] == [{"reason": "missing"}] * 2
    assert records[2]["total"] == pytest.approx(59 / 57 - 1)
    assert mv.series("us", DAYS[:1] + DAYS[2:], x, {})[0] == {"reason": "calendar"}
    assert mv.series("us", DAYS, x, {}, listed=DAYS[2])[:2] == [{"reason": "listing"}] * 2
    with pytest.raises(ValueError, match="日期"):
        mv.series("us", DAYS, x[::-1], {})
    x[1, 5] = 0
    assert mv.series("us", DAYS, x, {})[:2] == [{"reason": "idle"}] * 2
    x[1, 3] = 55
    r = mv.series("us", DAYS, x, {}, index={d: v for d, v in zip(DAYS, x[:, 4], strict=True)})
    assert r[0]["gap"] == pytest.approx(-0.45) and r[1]["total"] == pytest.approx(-0.05)


def test_missing_index_day_keeps_the_stocks_session_and_a_missing_reference(store):
    s = seed_move(store)
    s["index"]["series"].pop(1)
    assert mv.calendar(s) == DAYS
    r = mv.read(store, s, ["TEST"], s["id"])
    json.dumps(r, allow_nan=False)
    assert r["days"] == DAYS and r["market"] == "us"
    assert r["items"][0]["values"][0]["total"] == pytest.approx(0.20)
    assert r["index"]["values"][:2] == [{"reason": "conflict"}] * 2
    assert r["items"][0]["values"][-1]["verified"]
    assert "quote" not in r["items"][0]


def test_daily_differences_provisional_and_earlier_snapshot_disputes(store):
    state = seed_move(store)

    def vals():
        return mv.read(store, state, ["TEST"], state["id"])["items"][0]["values"]

    state["dailyDifferences"] = {"TEST": [{"field": "shares"}]}
    assert vals()[-1]["total"] == pytest.approx(59 / 57 - 1)
    state["dailyDifferences"]["TEST"].append({"field": "high"})
    assert vals()[-1] == {"reason": "conflict"}
    state["coverage"] = {"provisional": True}
    assert vals()[-1] == {"reason": "pending"}
    del state["coverage"], state["dailyDifferences"]
    store.put(mv.QUOTES, "us", {"TEST": [100, 56, 60]}, DAYS[1])
    assert vals()[0] == {"reason": "conflict"}
    store.put(mv.QUOTES, "us", {"TEST": [57, 56, 58]}, DAYS[-1])
    assert vals()[-1] == {"reason": "conflict"}


def test_session_analysis_rejects_replaced_bars_even_when_last_close_matches(store):
    state = seed_move(store)
    with pytest.raises(ValueError, match="标识"):
        incomplete = {**state, "bars": {"TEST": {"source": "yahoo"}}}
        mv.read(store, incomplete, ["TEST"], state["id"])
    other = prices()
    other[1, 1] += 1
    # Keep the quote, source and count. The fetch identity must still agree.
    store.write_bars("us", "TEST", "yahoo", other)
    with store.db() as con:
        con.execute("UPDATE bars SET fetched='later' WHERE market='us' AND symbol='TEST'")
    with pytest.raises(ValueError, match="未对齐"):
        mv.read(store, state, ["TEST"], state["id"])


def test_read_never_mixes_versions_or_unknown_names(store):
    s = seed_move(store)
    for symbols in ([], ["TEST", "TEST"], ["other"], [None], ["TEST"] * 11):
        with pytest.raises(ValueError, match="证券"):
            mv.read(store, s, symbols, s["id"])
    with pytest.raises(ValueError, match="行情已更新"):
        mv.read(store, s, ["TEST"], s["id"] + 1)
    store.publish(s, [])
    with pytest.raises(ValueError, match="行情已更新"):
        mv.read(store, s, ["TEST"], s["id"])
