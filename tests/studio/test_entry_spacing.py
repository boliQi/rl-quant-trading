"""Same picks and capital, different entry calendars. Only synthetic prices are used."""

import json
from datetime import date, timedelta
from types import SimpleNamespace

import numpy as np
import pytest

from fixtures_market import histories
from rl_quant_trading.studio import (
    entry_spacing as es,
    long_range as lr,
    session_trial,
)
from rl_quant_trading.studio.factors import panel
from rl_quant_trading.studio.markets import MARKETS, date_id, iso


def example():
    mk = MARKETS["us"]
    raw = histories("us", 10, sessions=500)
    p = panel(mk, raw[mk.benchmark], raw)
    ranks = {i: np.roll(np.arange(10), i) for i in range(5, len(p.dates)) if i % 11}
    return p, ranks


def days(n):
    return np.array([date_id(date(2001, 1, 1) + timedelta(days=i)) for i in range(n)])


def test_rotation_wraps_without_changing_total_capital_or_double_counting_groups():
    for h, total, delay in [(5, 5, 2), (63, 21, 21)]:
        groups = es.schedules(h)
        assert groups["spaced"][0].tolist() == ([0, 2] if h == 5 else [0, 21, 42])
        assert delay - 1 in groups["spaced"][-1]
        assert len(np.unique(groups["spaced"], axis=0)) == total
        for ids in groups.values():
            assert np.unique(np.bincount(ids.ravel())).size == 1
            assert all(len(set(row)) == len(row) for row in ids)
    with pytest.raises(ValueError):
        es.schedules(10)


@pytest.mark.parametrize("h", [5, 63])
def test_original_paths_and_terminal_values_match_existing_five_name_accounts(h, monkeypatch):
    p, ranks = example()
    monkeypatch.setattr(es.rank_timing, "cuts", lambda wide: {"a": 0, "b": int(p.dates[5])})
    seen = []
    r = es.study(p, h, ranks, False, observe=lambda *args: seen.append(args))
    assert r["windows"]["b"] == {"sameAs": "a"} and len(seen) == 1
    data = r["windows"]["a"]
    assert len(data["offsets"]) == h
    _, dates, curves, cash = seen[0]
    assert data["middle"]["start"] == iso(dates[h - 1])
    assert data["middle"]["end"] == iso(dates[-h])
    bands = lr.TradingBands(p)
    for offset in (0, 1, h - 1):
        start = 5 + offset
        sequence = range(start, len(p.dates) - h, h)
        raw = session_trial.path(p, h, bands, sequence, ranks, "five", None, None)
        last = sequence[-1] + h
        duration = lr.calendar_days(p.dates[start], p.dates[last])
        values = [lr.annual(v, duration) if duration >= 365 else v - 1 for v in raw[:3]]
        assert data["offsets"][offset]["values"] == pytest.approx([*values, *raw[3:]])
        assert np.all(curves[offset, :, : offset + 1] == 1)
        assert curves[offset, :, last - 5] == pytest.approx(raw[:2])
        assert cash[offset] == pytest.approx(curves[offset, :, -1])
        for j, cost in enumerate(es.COSTS):
            rows = data["whole"]["arms"]["spaced"][cost]["rows"]
            group = r["schedules"]["spaced"][offset]
            assert rows[offset]["terminal"] == pytest.approx(curves[group, j, -1].mean())
    assert json.loads(json.dumps(r, allow_nan=False)) == r


def test_portfolios_drift_after_initial_allocation_and_rebase_at_common_boundary():
    prices = np.ones((5, 2, 403))
    prices[0, :, 2:] = 2
    prices[2, :, 2:] = 0.5
    prices[0, :, 7:] = 1
    prices[2, :, 7:] = 1
    prices[0, :, -1] = 3
    cash = prices[:, :, -1].copy()
    cash[0] = 1
    tested = es.compare(days(403), prices, cash, es.schedules(5))
    subset = tested["middle"]["arms"]["spaced"]["net"]["rows"][0]
    # Both accounts finish the middle at 1. Rebasing each at day 4 would give 1.25.
    assert subset["terminal"] == pytest.approx(1 / 1.25)
    assert subset["drawdown"] == pytest.approx(-0.2)
    assert subset["tail"] == pytest.approx(-0.2 / 20)
    assert subset["cash"] is None
    whole = tested["whole"]["arms"]["spaced"]["net"]["rows"][0]
    assert whole["terminal"] == 2 and whole["cash"] == 1
    assert whole["annual"] == pytest.approx(2 ** (365.2425 / 402) - 1)
    assert tested["whole"]["arms"]["all"]["net"]["summary"]["annual"]["width"] == 0


def test_pending_exit_can_be_sold_in_tail_but_no_new_trade_is_opened():
    p, order = example()
    last = len(p.dates) - 1
    start = last - 7
    order[start] = np.arange(5)
    p.closes[last - 2, 0] = np.nan
    p.opens[last - 1, 1] = p.opens[last - 1, 1] * 10
    args = (p, 5, start, start, order, lr.TradingBands(p))
    path, cash, orig = es._account(*args, None)
    assert orig["values"][4:] == [1, 5, 0]
    assert cash == pytest.approx(path[:, -1])
    assert np.array_equal(path[:, -1], path[:, -2])
    assert path[1, -1] < path[0, -1]
    assert orig["values"][2] < cash[1] - 1
    p.closes[last - 1 :, 0] = np.nan
    held, free, _ = es._account(*args, None)
    assert (held[:, -1] > free).all()
    receipt = SimpleNamespace(
        column=0, day=last, adjusted=float(p.opens[start + 1, 0]), stock_part=0
    )
    paid, available, die = es._account(*args, {0: receipt})
    assert die == orig
    assert available == pytest.approx(paid[:, -1])
    assert available[1] == pytest.approx(
        free[1] + 0.2 / (1 + (p.market.cost_bps / 10000 + lr.STRESS) / 2)
    )


def test_gaps_leave_cash_and_incomplete_year_is_not_annualized(monkeypatch):
    p, _ = example()
    t = len(p.dates) - 63
    monkeypatch.setattr(es.rank_timing, "cuts", lambda wide: {"wide": 0})
    data = es.study(p, 5, {t: np.arange(5)}, True)["windows"]["wide"]
    assert data["passed"] is None
    assert data["offsets"][1]["signals"] == 0
    assert data["whole"]["arms"]["single"]["net"]["rows"][1] == {
        "annual": None,
        "terminal": 1.0,
        "drawdown": 0.0,
        "tail": 0.0,
        "cash": 1.0,
    }
    with pytest.raises(ValueError, match="完整起点"):
        es.study(p, 63, {t: np.arange(5)}, True)
    for bad in (
        [0, 1, 2, 3],
        [2, 2, 3, 4, 5],
        [-1, 0, 1, 2, 3],
        [0, 1, 2, 3, 10],
        [1, 2, 3, 4, 0.1],
    ):
        with pytest.raises(ValueError, match="五个不同"):
            es.study(p, 5, {t: bad}, True)


def test_invalid_combined_inputs_rejected_before_reporting():
    values = np.ones((5, 2, 32))
    cash = np.ones((5, 2))
    groups = es.schedules(5)
    with pytest.raises(ValueError, match="现金"):
        es.compare(days(32), values, cash * 2, groups)
    with pytest.raises(ValueError, match="日期"):
        es.compare(days(32)[::-1], values, cash, groups)
    values[0, 0, 6] = 0.0
    with pytest.raises(ValueError, match="净值"):
        es.compare(days(32), values, cash, groups)
    groups["spaced"][0, 0] = 1
    values[0, 0, 6] = 1.5
    with pytest.raises(ValueError, match="不相等"):
        es.compare(days(32), values, cash, groups)


def test_cli_never_overwrites_files_or_uses_merger_terms_for_the_wrong_pool(tmp_path, monkeypatch):
    path = tmp_path / "original.json"
    argv = ["spacing", "--output", str(path), "--market", "cn"]
    monkeypatch.setattr("sys.argv", argv + ["--settlements"])
    with pytest.raises(SystemExit):
        es.main()
    assert not path.exists()
    path.write_bytes(b"keep")
    monkeypatch.setattr("sys.argv", argv)
    with pytest.raises(SystemExit):
        es.main()
    assert path.read_bytes() == b"keep"


@pytest.mark.parametrize("h", [5, 63])
def test_first_trade_same_for_all_policies_and_later_starts_are_real_cash_accounts(h, monkeypatch):
    p, ranks = example()
    monkeypatch.setattr(es.rank_timing, "cuts", lambda wide: {"only": 0})
    normal = es.study(p, h, ranks, True)["windows"]["only"]
    extra = es.study(p, h, ranks, True, same_start=True)["windows"]["only"]
    result = extra.pop("sameStart")
    assert normal == extra
    shifts = (0, 2) if h == 5 else (0, 21, 42)
    assert result["offsets"]["spaced"] == list(shifts)
    bands = lr.TradingBands(p)
    for i in (0, h - 1):
        t = min(ranks) + i
        opening = result["whole"]["starts"][i]["scheduled"]
        assert opening["single"][0] == opening["spaced"][0] == opening["adjacent"][0]
        assert opening["spaced"] == [iso(p.dates[t + j + 1]) for j in shifts]
        paths = [es._account(p, h, t, t + j, ranks, bands, None) for j in shifts]
        values = np.mean([r[0][1] for r in paths], axis=0)
        terminal = np.mean([r[1][1] for r in paths])
        row = result["whole"]["stress"]["spaced"][i]
        assert row["terminal"] == pytest.approx(values[-1])
        assert row["cash"] == pytest.approx(terminal)
        assert row["drawdown"] == pytest.approx(lr.drawdown(values))
        assert result["middle"]["stress"]["spaced"][i]["terminal"] == pytest.approx(
            values[-h] / values[h - 1]
        )
    assert json.loads(json.dumps(result, allow_nan=False)) == result


def test_same_start_has_no_result_when_late_accounts_cannot_complete(monkeypatch):
    p, _ = example()
    monkeypatch.setattr(es.rank_timing, "cuts", lambda wide: {"only": 0})
    ranks = {len(p.dates) - 145: np.arange(5)}
    result = es.study(p, 63, ranks, True, same_start=True)["windows"]["only"]
    assert result["sameStart"] == {"reason": "short", "passed": None}
    assert len(result["offsets"]) == 63
    ranks = {len(p.dates) - 60: np.arange(5)}
    short = es.study(p, 5, ranks, True, same_start=True)["windows"]["only"]["sameStart"]
    assert short["passed"] is None and "annual" not in short["middle"]["summary"]["spaced"]
    assert short["whole"]["checks"] == {"single": None, "adjacent": None}
