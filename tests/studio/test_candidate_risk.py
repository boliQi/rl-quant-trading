"""Candidate comparisons require the same dates and contain no personal data."""

import json
from types import SimpleNamespace

import pytest
from rl_quant_trading.studio import candidate_risk as cr
from rl_quant_trading.studio.net import FeedError


def frame():
    return {
        "id": 12,
        "market": "us",
        "index": {"name": "市场指数"},
        "asOf": "2026-12-29",
        "stats": {
            "A": {"vol20": 0.2},
            "B": {"vol20": 0.4},
            "C": {"vol20": 0.2},
            "D": {"vol20": 0.5},
            "E": {"vol20": 0.1},
        },
        "ratings": {"5": {k: {} for k in "ABCDE"}},
        "rows": {k: {"name": k} for k in "ABCDE"},
        "dailyDifferences": {"D": [{"field": "price"}]},
    }


def span(when, net=0.03, index=0.01):
    return {
        "day": f"2026-12-{when:02d}",
        "open": f"2026-12-{when + 1:02d}",
        "end": f"2026-12-{when + 5:02d}",
        "state": "ok",
        "net": net,
        "stress": net - 0.002,
        "benchmark": index,
    }


def fixture(monkeypatch):
    def data(db, snapshot, symbol, h, years, band, similar):
        assert h == 5 and years == 3 and not band and not similar
        rows = {
            "A": [span(22), span(14), span(3)],
            "B": [span(22, -0.05), dict(span(14), state="locked"), span(5)],
        }
        if symbol == "E":
            raise FeedError("private local path not for display")
        return {
            "first": "2024-01-03",
            "last": snapshot["asOf"],
            "cutoff": snapshot["asOf"],
            "items": rows[symbol],
        }

    monkeypatch.setattr(cr.holding_windows, "read", data)
    return SimpleNamespace(latest=lambda *a, **kw: 12)


def test_only_exact_dates_match_and_a_blocked_exit_is_not_a_loss(monkeypatch):
    d = cr.read(fixture(monkeypatch), frame(), ["B", "A"], 5, 3, 12)
    assert [s["symbol"] for s in d["items"]] == ["B", "A"]
    assert len(d["dates"]) == 4 and d["common"] == [3]
    assert [s["planned"] for s in d["items"]] == [3, 3]
    assert d["items"][0]["series"][2] is None
    assert d["items"][0]["series"][3][0] == -0.05
    assert d["items"][0]["percentile"] == 1
    assert d["items"][1]["percentile"] == 0.5
    assert d["medianVol"] == 0.2 and d["rated"] == 4
    assert d["cost"] == 15 and d["extra"] == 20
    assert "shares" not in json.dumps(d, allow_nan=False)


def test_conflicts_cannot_leave_a_silent_four_way_comparison(monkeypatch):
    d = cr.read(fixture(monkeypatch), frame(), ["A", "D", "E"], 5, 3, 12)
    assert not d["common"] and len(d["dates"]) == 3
    assert d["items"][1]["vol"] is None and d["items"][1]["reason"]
    assert d["items"][2]["reason"] and "private" not in json.dumps(d)
    assert d["items"][1]["series"] == [None] * 3


def test_partial_or_stale_work_is_never_returned(monkeypatch):
    db = fixture(monkeypatch)
    for args in (
        (["A", "A"], 5, 3, 12),
        (["Q"], 5, 3, 12),
        (["A"], 1, 3, 12),
        (["A"], 5, 0, 12),
        (["A"], 5, 3, 13),
        ([], 5, 3, 12),
    ):
        with pytest.raises(ValueError):
            cr.read(db, frame(), *args)
    with pytest.raises(FeedError):
        cr.read(db, {**frame(), "coverage": {"provisional": True}}, ["A"], 5, 3, 12)
    db.latest = lambda *a, **kw: 13
    with pytest.raises(ValueError, match="已更新"):
        cr.read(db, frame(), ["A"], 5, 3, 12)


def test_invalid_overlaps_and_benchmark_discrepancy_are_rejected():
    for values in ([span(1), span(1)], [span(1), span(3)], [span(1, float("nan"))]):
        with pytest.raises(ValueError):
            cr._sample(values)
    with pytest.raises(ValueError):
        cr.pair([cr._sample([span(1)]), cr._sample([span(1, index=0.07)])])
