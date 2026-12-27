import numpy as np
import pytest

from rl_quant_trading.studio import us_tape as u
from rl_quant_trading.studio.markets import MARKETS
from rl_quant_trading.studio.store import Store
from rl_quant_trading.studio.net import FeedError


def series(n=700):
    dates = np.busday_offset("2000-01-03", np.arange(n))
    days = np.char.replace(dates.astype(str), "-", "").astype(int)
    close = 100 * np.exp(np.cumsum(np.random.default_rng(211).normal(0, 0.015, n)))
    bars = np.column_stack([days, close, close + 1, close - 1, close, np.full(n, 5000), close])
    return days, bars


def test_membership_gates_and_recycled_codes_use_separate_security_ids():
    d, x = series()
    m = (d >= d[277]) & (d <= d[-145])
    ref = x[:, 6] * 0.6
    clip, n = u.verified(d, ref, m, x)
    assert n == len(d) - 277 - 144 - 1
    assert clip[0, 0] == d[25] and clip[-1, 0] == d[-19]
    assert u.verified(d, np.roll(ref, 10), m, x) is None
    assert u.verified(d, ref, m, x[::2]) is None
    bad = x.copy()
    bad[333:, 6] *= 1.5
    assert u.verified(d, ref, m, bad) is None
    assert u.root_symbol("G-199006") == "G" and u.root_symbol("BRK-B") == "BRK.B"
    assert u.spans(d, m) == [(d[277], d[-145])]
    chosen, map_, report = u.improve(
        d,
        np.column_stack([ref, np.roll(ref, 16)]),
        np.column_stack([m, m]),
        ["G-200202", "G"],
        {"G-200202": x[300:470]},
        [("FINSABER", {"G": x})],
    )
    assert set(chosen) == {"G-200202"} and map_["G-200202"][0] == "FINSABER"
    assert report["added"] == m.sum() - 170 and report["expected"] == m.sum() * 2


def test_removed_days_stay_out_and_overlapping_archives_never_duplicate_prices():
    d, x = series()
    ref = x[:, 6].copy()
    ref[250] = np.nan
    selected, mapping, report = u.improve(
        d, ref[:, None], np.ones((len(d), 1), bool), ["G"], {"G": x}, [("WIKI", {"G": x})]
    )
    assert mapping["G"][0] == "sp500-data" and d[250] not in selected["G"][1][:, 0]
    assert report["observations"] == len(d) - 1
    assert [r[0] for r in u.spans(d, np.arange(len(d)) % 3 == 0)][:2] == [d[0], d[3]]


def test_reader_never_replaces_missing_expected_members(tmp_path):
    d, x = series()
    store, tape = Store(tmp_path), Store(tmp_path / "history")
    data = {"market": "us", "asOf": "2002-01-11"}
    store.publish(data, [])
    key = MARKETS["us"].benchmark
    tape.write_bars("bench_us", key, "mock", x)
    tape.write_bars(u.KEY, "G", "mock", x)
    info = {
        "through": "2002-07-01",
        "mapping": {"G": []},
        "meta": {},
        "ranges": {s: [[int(d[0]), int(d[-1])]] for s in ["G", *map(str, range(499))]},
    }
    tape.put(u.KEY, "us", info)
    p, mask, expected, meta = u.read(store, tape)
    assert (
        mask.all() and p.dates[-1] == 20020111 and meta["symbols"] == 1 and meta["desired"] == 500
    )
    assert np.all(expected == 500)
    info["mapping"]["missing"] = []
    tape.put(u.KEY, "us", info)
    with pytest.raises(FeedError):
        u.read(store, tape)
