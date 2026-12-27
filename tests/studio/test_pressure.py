"""Fixed current book stress tests, independent of the historical ranking engine."""

from datetime import date, timedelta

import numpy as np
import pytest

from rl_quant_trading.studio import pressure
from rl_quant_trading.studio.markets import date_id, iso
from rl_quant_trading.studio.store import Store
from rl_quant_trading.studio.views import Workspace


def path(close, start=date(2020, 1, 1)):
    c = np.array(close, dtype=float)
    dates = [date_id(start + timedelta(days=i)) for i in range(len(c))]
    return np.column_stack((dates, c, c, c, c, c, c))


def stake(code, amount=100, kind="held"):
    return {"symbol": code, "kind": kind, "amount": amount}


def evaluate(a, h=5):
    result = pressure.evaluate(path([100] * len(a)), {"A": path(a)}, [stake("A")], 200, h, 0, "cn")
    assert result["total"] == sum(
        result[k] for k in ("count", "early", "missing", "calendar", "jumps")
    )
    return result


def test_short_ledger_becomes_cash_after_five_closes_for_stocks_and_reference():
    idx = path(range(100, 164))
    positions = [stake("S", 100, "5"), stake("L", 200, "63"), stake("H", 300)]
    history = {
        "S": path([10] * 5 + [9] + [12] * 58),
        "L": path([20] * 63 + [25]),
        "H": path([12] * 63 + [10]),
    }
    detail = pressure.evaluate(idx, history, positions, 1000, 63, 0, "us")
    assert detail["count"] == detail["distinct"] == 1
    e = detail["examples"]["latest"]
    assert e["parts"][0]["exit"] == iso(idx[5, 0])
    assert e["parts"][0]["pnl"] == -10
    assert e["parts"][1]["pnl"] == 50 and e["parts"][2]["pnl"] == -50
    assert e["pnl"] == -10 and e["change"] == -0.01 and e["drawdown"] == -0.01
    assert e["path"][6][1] == e["path"][5][1]
    assert e["reference"] == pytest.approx(0.1 * 0.05 + 0.5 * 0.63)
    # No requirement on the already closed sleeve after day five.
    history["S"] = np.delete(history["S"], np.arange(6, 63), axis=0)
    second = pressure.evaluate(idx, history, positions, 1000, 63, 0, "us")
    assert second["windows"] == detail["windows"] and second["picks"][0]["affected"] == 0


def test_drawdown_from_running_peak_is_not_a_terminal_loss():
    result = evaluate([10, 12, 14, 10, 11, 13])
    ep = result["examples"]["draw"]
    assert ep["peak"] == "2020-01-03" and ep["trough"] == "2020-01-04"
    assert ep["change"] == 0.15 and ep["pnl"] == 30
    assert ep["drawdown"] == pytest.approx(200 / 240 - 1) and ep["lossFromPeak"] == -40
    assert ep["parts"][0]["fall"] == -40
    assert result["summary"]["negative"] == 0 and result["summary"]["lowest"] == 0.15


def test_missing_inner_mark_keeps_only_valid_endpoints_without_a_fake_path():
    idx = path([10] * 8)
    bars = np.delete(path([10, 11, 11, 10, 9, 8, 7, 6]), 2, axis=0)
    r = pressure.evaluate(idx, {"S": bars}, [stake("S")], 100, 5, 0, "hk")
    assert r["count"] == 0 and r["missing"] == 3 and r["reason"]
    assert r["endpoints"]["count"] == r["endpoints"]["added"] == 2
    assert r["endpoints"]["lowest"] == pytest.approx(7 / 11 - 1)
    assert r["picks"][0]["affected"] == 3 and r["picks"][0]["endsMissing"] == 1
    gap = r["examples"]["gap"]
    assert gap["start"] == "2020-01-02" and gap["trough"] is gap["peak"] is None
    assert gap["drawdown"] is None and gap["lossFromPeak"] is None
    assert gap["path"][1][1] is None and gap["parts"][0]["absent"] == 1
    assert gap["parts"][0]["fall"] is None
    assert all(row[4] is None for row in r["gaps"])
    # A jump over a missing row is still detected from consecutive actual closes.
    bars[2, 6] = 100
    blocked = pressure.evaluate(idx, {"S": bars}, [stake("S")], 100, 5, 0, "hk")
    assert blocked["endpoints"] is None and blocked["jumps"] == 3


def test_missing_short_exit_does_not_use_the_next_trade():
    idx = path([10] * 64)
    bars = np.delete(idx, 5, axis=0)
    r = pressure.evaluate(idx, {"S": bars}, [stake("S", 100, "5")], 100, 63, 0, "us")
    assert r["count"] == 0 and r["endpoints"] is None and not r["gaps"]
    assert r["picks"][0]["endsMissing"] == 1


def test_shared_calendar_and_disjoint_windows_include_the_exact_boundaries():
    r = evaluate(range(10, 26))
    assert r["count"] == 11 and r["distinct"] == 3
    assert r["separate"]["last"] == "2020-01-16" and r["separate"]["lowest"] == 0.125
    idx = path([10] * 25)
    early = pressure.evaluate(idx, {"A": idx[5:]}, [stake("A")], 200, 5, 0, "cn")
    assert early["early"] == 5 and early["count"] == 15
    assert early["first"] == iso(idx[5, 0])
    # Date present for the stock but absent for the index must invalidate the window.
    conflict = pressure.evaluate(
        np.delete(idx, 3, axis=0), {"A": idx}, [stake("A")], 200, 5, 0, "cn"
    )
    assert conflict["calendar"] == 3 and conflict["count"] == 16
    assert pressure._cutoff(date(2024, 2, 29), 1) == date(2023, 2, 28)


def test_missing_stale_over_budget_duplicate_and_zero_exposure_never_reallocate():
    idx = path([10] * 10)
    for bars in [None, idx[:-1], idx[::-1]]:
        assert pressure.evaluate(idx, {"A": bars}, [stake("A")], 200, 5, 0, "cn")["reason"]
    assert "超过" in pressure.evaluate(idx, {"A": idx}, [stake("A")], 40, 5, 0, "cn")["reason"]
    with pytest.raises(ValueError):
        pressure.evaluate(idx, {"A": idx}, [stake("A")] * 2, 400, 5, 0, "cn")
    for h, span in [(7, 1), (63, -1), (5, 100)]:
        with pytest.raises(ValueError):
            pressure.evaluate(idx, {"A": idx}, [stake("A")], 200, h, span, "hk")
    with pytest.raises(ValueError):
        pressure.evaluate(idx, {"A": idx}, [stake("A", 0)], 200, 5, 0, "cn")


def test_position_filters_ignore_watch_entries_and_count_each_funded_sleeve():
    own = {"missing": 0, "items": [{"symbol": "A", "name": "first", "shares": 12, "price": 10}]}

    def plan(s, n):
        return {"symbol": s, "name": s, "sizing": {"shares": n}, "levels": {"high": 40}}

    groups = {"5": {"items": [plan("B", 0), plan("D", 2)]}, "63": {"items": [plan("C", 3)]}}
    for scope, expected in {"all": 320, "held": 120, "new": 200, "5": 80, "63": 120}.items():
        picks, error = pressure.positions(own, groups, scope)
        assert not error and sum(p["amount"] for p in picks) == expected
        assert "B" not in {p["symbol"] for p in picks}
    own["missing"] = 1
    assert pressure.positions(own, groups, "all")[1]
    with pytest.raises(ValueError):
        pressure.positions(own, groups, "other")


def test_pressure_read_fails_on_changed_user_inputs_or_unknown_scope(tmp_path):
    db = Store(tmp_path)
    db.publish({"market": "cn", "asOf": "2020-02-28", "created": "2020-02-29"}, [])
    view = Workspace(db)
    good = {
        "m": "cn",
        "id": str(view.state("cn")["id"]),
        "revision": "0",
        "scope": "all",
        "h": "63",
        "years": "5",
    }
    for changes in (
        {"id": "12345"},
        {"revision": "4"},
        {"h": "0"},
        {"scope": "all-us"},
        {"years": "6"},
    ):
        with pytest.raises(ValueError):
            view.pressure({**good, **changes})
