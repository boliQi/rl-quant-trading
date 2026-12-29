"""Delayed observations, timing leakage, forecast parity and fixed-size accounts."""

from dataclasses import replace
from datetime import date, timedelta
import json

import numpy as np
import pytest

from fixtures_market import histories
from rl_quant_trading.studio import (
    activity_signal as signal,
    activity_trial,
    economic_weight as macro,
    economic_replay,
    external_trial as study,
    rate_archive,
    session_trial as trial,
)
from rl_quant_trading.studio.factors import panel, factors
from rl_quant_trading.studio.markets import MARKETS, HORIZONS, date_id, iso


def prices(n=32, sessions=835):
    m = MARKETS["us"]
    rows = histories(m.code, n, sessions=sessions)
    return panel(m, rows[m.benchmark], rows)


def rates(p):
    days = [date.fromisoformat(iso(p.dates[0])) - timedelta(days=600)]
    while days[-1] < date.fromisoformat(iso(p.dates[-1])):
        days.append(days[-1] + timedelta(days=1))
    points = {}
    for i, k in enumerate(("fed", "us10", "slope", "euro")):
        points[k] = [
            [date_id(d), float(i + 1 + 0.62 * np.cos(j / (10 + i * 7)))] for j, d in enumerate(days)
        ]
    return dict(points=points, through=str(days[-1]))


def test_lagged_regime_uses_no_future_observations_or_revisions_across_cutoff():
    p = prices(sessions=440)
    data = rates(p)
    frames, meta = macro.macro_table(p, data)
    for name, (policy, other) in macro.LAGS.items():
        assert frames[name].shape == (len(p.dates), 4)
        assert np.isin(frames[name], [0, 1, 2]).all()
        for col, q in meta[name].items():
            now = date.fromisoformat(data["through"])
            newest = date.fromisoformat(q["day"])
            assert (now - newest).days == q["lag"] == (policy if col == "fed" else other)
            if col == "slope":
                assert not q["previous"]
            else:
                assert newest - date.fromisoformat(q["previous"]) == timedelta(days=90)
    for name, rows in data["points"].items():
        after = int(meta["macro"][name]["day"].replace("-", ""))
        for observation in rows:
            if observation[0] > after:
                observation[1] += 500
    changed, latest = macro.macro_table(p, data)
    assert meta == latest
    for name in frames:
        np.testing.assert_array_equal(changed[name], frames[name])
    data["points"]["fed"] = data["points"]["fed"][:-55]
    x, y = macro.macro_table(p, data)
    assert x["macro"][-1, 0] == -1 and y["macro"]["fed"]["day"] is None
    assert x["delayed"][-1, 0] != -1
    with pytest.raises(ValueError):
        macro.macro_table(p, None)
    data["points"]["euro"].append(data["points"]["euro"][-1])
    with pytest.raises(ValueError):
        macro.macro_table(p, data)


def test_unknown_variables_have_unit_weight_and_multipliers_are_bounded():
    a = np.array([0, 0, 0, 0])
    old = np.array([a, np.ones(4), -np.ones(4), [1, -1, -1, 0], [1, 0, 0, 0]])
    out = macro.likeness(old, a)
    np.testing.assert_allclose(out, [2, 0.5, 1, 1, 2**0.5])
    np.testing.assert_array_equal(macro.likeness(old, -np.ones(4)), np.ones(len(old)))
    with pytest.raises(ValueError):
        macro.likeness(old[:, :3], a)


@pytest.mark.parametrize("h", HORIZONS)
def test_forecast_parity_no_unsettled_labels_and_repeated_dated_weights(h):
    p = prices()
    f = factors(p)
    goal, end = macro.labels(p, f, h)
    states, _ = macro.macro_table(p, rates(p))
    rows = np.arange(len(f.days) - 22, len(f.days) - 15)
    forecast, diag = macro.scores(p, f, goal, end, h, rows, states, wide=True, offset=0)
    was, _ = trial.rolling_scores(p, f, goal, end, h, rows)
    np.testing.assert_array_equal(forecast["rolling"], was)
    random = np.random.default_rng(16)
    contaminated = goal.copy()
    unready = end >= f.days[rows[0]]
    contaminated[unready] = random.normal(size=contaminated[unready].shape)
    again, _ = macro.scores(p, f, contaminated, end, h, rows[:1], states, wide=True, offset=0)
    for name, ranks in forecast.items():
        np.testing.assert_array_equal(ranks[0], again[name][0])
        stats = diag[name]
        assert np.all(stats[:, 2] < p.dates[f.days[rows]])
        assert np.all((stats[:, 1] > 0) & (stats[:, 1] <= stats[:, 0] + 1e-10))
    with pytest.raises(ValueError):
        macro.scores(p, f, goal, end + 1, h, rows, states, wide=True, offset=0)
    with pytest.raises(ValueError):
        macro.scores(p, f, goal, end, h, rows, states, wide=True, offset=3)


def test_current_pool_experiment_keeps_both_controls_and_drops_no_unobserved_rank():
    p = prices(sessions=1230)
    baseline = trial.collect(p, price_only=True)
    record = rates(p)
    result = macro.collect(p, record)
    for h, models in result.boards.items():
        assert set(baseline[h]) == {"rolling", "blend"}
        for key in baseline[h]:
            reference = baseline[h][key]
            assert reference.keys() == models[key].keys()
            for t, x in reference.items():
                np.testing.assert_array_equal(x, models[key][t])
        curves, counts = economic_replay.observations(p, h, models)
        indices = np.flatnonzero(counts[:, 0])
        stats = economic_replay.segment(p, h, result, indices[0], curves, counts)
        assert stats["methods"]["macro"]["allKnown"] == 1
        assert stats["methods"]["rolling"]["overlap"] == [5, 10]
        assert stats["sessions"] == len(indices)
    valid = np.flatnonzero(factors(p).valid[-1])
    sample = [p.symbols[i] for i in valid]
    first = macro.research(p, record, sample)["orders"]
    narrowed = macro.research(p, record, sample[:5])["orders"]
    for h, groups in first.items():
        for k, order in groups.items():
            assert order["last"] < iso(p.dates[-1])
            assert narrowed[h][k]["places"] == {s: order["places"][s] for s in sample[:5]}
    with pytest.raises(ValueError):
        macro.research(p, record, [sample[0]] * 2)


def test_only_delayed_inputs_change_covered_names_and_corrupt_controls_fail():
    p = prices(sessions=440)
    n, c = p.closes.shape
    basis = np.arange(c, dtype=int)
    frame = np.broadcast_to(basis, (n, c)).astype(float)
    frame[:, 3] = np.nan
    t = n - 100
    frame[t - 1, :14] = np.nan
    tape = signal.Tape("us", p.dates, p.dates, frame, ["a"] * n)
    refs = {"blend": {t: basis, t + 1: basis}, "rolling": {t: basis[::-1], t + 1: basis[::-1]}}
    boards, values, counts = activity_trial.histories(p, 5, refs, tape, True)
    assert counts[t, 2] == c - 14 and counts[t + 1, 2] == c - 1
    np.testing.assert_array_equal(boards["activity"][t], basis[:10])
    assert boards["activity"][t + 1][3] == 3
    stats = activity_trial.segment(5, values, counts, t)
    assert stats["methods"]["activity"]["enabled"] == 1
    assert stats["methods"]["activity"]["vsBlend"]["n"] == 1
    assert stats["methods"]["delayed"]["enabled"] == 2
    assert np.isnan(values[t, 2, 4])
    assert np.isnan(activity_trial._factor_ic(np.ones(c), basis))
    with pytest.raises(ValueError):
        activity_trial.run(p, {5: refs}, replace(tape, market="hk"), True)
    refs["rolling"][t] = np.zeros(c, dtype=int)
    with pytest.raises(ValueError):
        activity_trial.histories(p, 5, refs, tape, True)


def test_report_inputs_and_output_guards(tmp_path, monkeypatch, store):
    p = prices(sessions=440)
    identity = study._identity(p, None)
    members = np.ones(p.closes.shape, bool)
    a = study._identity(p, members)
    members[0, 0] = False
    assert a != identity and study._identity(p, members) != a
    with pytest.raises(ValueError):
        study.evaluate(store, p, None, "none")
    with pytest.raises(ValueError):
        study.evaluate(store, p, None, "macro")
    store.put(rate_archive.KEY, "global", rates(p))
    monkeypatch.setattr(study.trial.rt, "inputs", lambda *a: (p, None))
    outfile = tmp_path / "safe.json"
    monkeypatch.setattr(study, "evaluate", lambda *a, **kw: dict(market="us", wide=True))
    args = [
        "--root",
        str(store.root),
        "--market",
        "us",
        "--kind",
        "both",
        "--wide",
        "--output",
        str(outfile),
    ]
    study.main(args)
    before = outfile.read_bytes()
    assert json.loads(before) == dict(market="us", wide=True)
    with pytest.raises(SystemExit):
        study.main(args)
    assert outfile.read_bytes() == before


@pytest.mark.parametrize("m", MARKETS)
def test_filtered_input_read_matches_all_clocks_with_missing_dates(m):
    start = date(2020, 1, 1)
    sessions = [start + timedelta(days=i) for i in range(870)]
    sessions = [str(d) for d in sessions if d.weekday() < 5]
    rows = [dict(day=s) for s in sessions if m != "hk" or date.fromisoformat(s).weekday() == 4]
    rows.pop(-80)
    days = np.array([int(d.replace("-", "")) for d in sessions])
    prior = dict(zip(sessions[1:], sessions[:-1], strict=True))
    first, last = 320, len(days) - 70
    clipped = signal.relevant(m, rows, days, first, last)
    assert 0 < len(clipped) < len(rows)

    def make(heads):
        data = [
            (int(row["day"].replace("-", "")), row["day"], np.array([[50.0, float(j) + 100]]))
            for j, row in enumerate(rows)
            if row in heads
        ]
        return signal.assemble(m, data, prior)

    full, reduced = make(rows), make(clipped)
    for t in range(first, last + 1):
        for method in (*signal.CLOCKS, "opposite"):
            assert full.reference(days, t, method) == reduced.reference(days, t, method)
            np.testing.assert_array_equal(
                full.values(days, t, method), reduced.values(days, t, method)
            )
    with pytest.raises(ValueError):
        signal.relevant(m, rows[::-1], days, first, last)


def test_all_shared_offsets_checked():
    def record():
        row = {
            "start": "2025-01-02",
            "arms": {"base": {"five": {"blend": [0.11], "rolling": [0.12]}}},
        }
        stats = {"ic": {}, "spread": {}}
        pool = dict(sessions=1, eligible=20, seen=20, methods={"blend": stats, "rolling": stats})
        return {"windows": {"5": {"wide": {"offsets": [row], "pool": pool}}}}

    result = {k: record() for k in ["macro", "activity"]}
    study._check_baselines(result)
    result["macro"]["windows"]["5"]["wide"]["offsets"][0]["arms"]["base"]["five"]["blend"][0] = 0.1
    with pytest.raises(ValueError):
        study._check_baselines(result)
