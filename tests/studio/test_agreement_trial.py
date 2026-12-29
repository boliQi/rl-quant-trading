"""Cross-horizon experiments must use the same day and the same stock universe."""

from __future__ import annotations

from copy import deepcopy
import json

import numpy as np
import pytest

from fixtures_market import histories
from rl_quant_trading.studio import agreement_trial as study, rank_agreement as ranks, views
from rl_quant_trading.studio.factors import panel
from rl_quant_trading.studio.markets import MARKETS, iso


def test_two_independent_complete_orders_required_for_the_screen():
    syms = ["AAA", "BBB", "CCC", "DDD", "EEE"]

    def entry(i, price):
        return {"rank": i, "comparison": {"places": {"blend": price}}}

    state = dict(
        coverage={"rated": len(syms)},
        asOf="2026-09-23",
        rows={s: dict(quote={"date": "2026-09-23"}) for s in syms},
        ratings={
            "5": {s: entry(i, 10 - i) for i, s in enumerate(syms, 1)},
            "63": {s: entry(6 - i, i * 4) for i, s in enumerate(syms, 1)},
        },
    )
    saved = deepcopy(state)
    assert views.paired_ranks(state) == {s: [i, 6 - i, 6 - i, i] for i, s in enumerate(syms, 1)}
    assert state == saved
    for bad in [0, True, -1, 4, 1.5, None]:
        broken = deepcopy(state)
        broken["ratings"]["63"]["BBB"]["comparison"]["places"]["blend"] = bad
        assert views.paired_ranks(broken) == {s: [i, 6 - i] for i, s in enumerate(syms, 1)}
    for bad in [0, True, -1, 1, 2.5, 8, None]:
        broken = deepcopy(state)
        broken["ratings"]["5"]["BBB"]["rank"] = bad
        assert not views.paired_ranks(broken)
    assert not views.paired_ranks(dict(state, coverage={"rated": 5, "provisional": True}))
    assert not views.paired_ranks(dict(state, coverage={"rated": 4}))
    state["rows"]["AAA"]["quote"]["date"] = "2026-09-22"
    assert not views.paired_ranks(state)
    saved["ratings"]["63"].pop("DDD")
    assert not views.paired_ranks(saved)


def test_intersection_keeps_rank_numbers_out_of_prices_and_breaks_ties_stably():
    x = np.arange(22)
    a, b = ranks.match(x, np.arange(22, 0, -1))
    assert np.array_equal(a, x[1:]) and np.array_equal(b, x[:0:-1])
    sample, correlation = ranks.combine(a, b)
    assert correlation == pytest.approx(-1)
    assert set(sample) == set(ranks.METHODS)
    for key in ("blend", "agreement", "opposite"):
        np.testing.assert_array_equal(sample[key], a)
    np.testing.assert_array_equal(sample["other"], b)
    np.testing.assert_array_equal(sample["upper"], np.r_[a[10:], a[:10]])
    np.testing.assert_array_equal(sample["lower"], a)
    rng = np.random.default_rng(13)
    for n in (20, 21, 39, 343):
        a, b = [rng.permutation(n) * 2 for _ in range(2)]
        trials, rho = ranks.combine(a, b)
        assert rho == pytest.approx(np.corrcoef(np.argsort(a), np.argsort(b))[0, 1])
        place = {s: i for i, s in enumerate(b)}
        expected = sorted(range(n), key=lambda i: i + place[a[i]])
        assert list(trials["agreement"]) == list(a[expected])
        for order in trials.values():
            assert sorted(order) == sorted(a)
    for invalid in [x[:, None], x.astype(float), x - 1, np.zeros_like(x)]:
        with pytest.raises(ValueError):
            ranks.match(invalid, x)
    for invalid in [x[:-1], np.zeros_like(x), x + 1]:
        with pytest.raises(ValueError):
            ranks.combine(x, invalid)
    with pytest.raises(ValueError):
        ranks.combine(x[:19], x[:19])


def sample():
    m = MARKETS["us"]
    data = histories("us", 32, sessions=408)
    p = panel(m, data[m.benchmark], data)
    t = 216
    values = {
        5: {"blend": {i: np.arange(28) for i in range(t, t + 122)}},
        63: {"blend": {i: np.arange(31, 1, -1) for i in range(t + 1, t + 90)}},
    }
    return p, values, t


def test_missing_prices_never_change_intersection_or_earlier_rank():
    p, values, t = sample()
    values[63]["blend"][t + 2] = np.arange(19)
    values[63]["blend"].pop(t + 3)
    result = study.histories(p, values)
    books, _, counts, priced, rho, first, last = result
    assert (first, last) == (t + 1, t + 89)
    assert list(counts[first]) == [28, 30, 26]
    assert not np.isfinite(rho[[t, t + 2, t + 3, last + 1]]).any()
    assert np.isfinite(rho).sum() == 87
    for h in (5, 63):
        assert t not in books[h]["blend"] and t + 2 not in books[h]["blend"]
        assert t + 3 not in books[h]["blend"] and last + 1 not in books[h]["blend"]
    p.opens[t + 2, :] = np.nan
    after = study.histories(p, values)
    assert priced[first].min() > 0 and after[3][first].max() == 0
    for h, methods in books.items():
        for name, table in methods.items():
            for i, cols in table.items():
                np.testing.assert_array_equal(cols, after[0][h][name][i])
    assert not np.isfinite(after[1][first, :, :, :2]).any()
    for idx in (-1, len(p.dates) - 63):
        with pytest.raises(ValueError):
            study.histories(p, {**values, 63: {"blend": {idx: np.arange(25), t: np.arange(25)}}})
    with pytest.raises(ValueError):
        study.histories(p, {**values, 63: {"blend": {t: np.arange(45)}}})
    with pytest.raises(ValueError):
        study.histories(p, {**values, 63: {"blend": {t - 1: np.arange(25)}}})


def test_same_signal_cutoff_all_offsets_separate_exit_dates_and_create_only(tmp_path, monkeypatch):
    p, values, t = sample()
    monkeypatch.setattr(study.trial.rt, "cuts", lambda wide: {"wide": 0})

    def stub(panel, member, *, price_only, **kw):
        assert panel is p and member is None and price_only
        return values

    monkeypatch.setattr(study.trial, "collect", stub)
    monkeypatch.setattr(study.trial.rt, "inputs", lambda *a: (p, None))
    dest = tmp_path / "x" / "paired.json"
    args = ["--root", str(tmp_path), "--market", "us", "--wide", "--output", str(dest)]
    study.main(args)
    data = json.loads(dest.read_bytes())
    assert data["beginning"] == iso(p.dates[t + 1]) and data["finish"] == iso(p.dates[t + 89])
    assert data["ranked"]["5"]["leftOut"] == 33
    assert data["ranked"]["63"]["leftOut"] == 0
    for h in (5, 63):
        rec = data["windows"][str(h)]["wide"]
        assert rec["pool"]["eligible"] == 89 * 26
        assert rec["pool"]["methods"]["blend"]["overlap"] == [5, 10]
        assert rec["pool"]["methods"]["other"]["overlap"] == [0, 0]
        assert len(rec["offsets"]) == h
        for i, row in enumerate(rec["offsets"]):
            start = t + 1 + i
            assert row["start"] == iso(p.dates[start])
            assert row["end"] == iso(p.dates[start + h * row["cycles"]])
            assert row["end"] <= iso(p.dates[t + 89 + h])
            assert row["signals"] == row["cycles"]
            for v in row["arms"]["base"].values():
                assert v["agreement"] == v["blend"]
    with pytest.raises(SystemExit):
        study.main(args)
    assert json.loads(dest.read_bytes()) == data
