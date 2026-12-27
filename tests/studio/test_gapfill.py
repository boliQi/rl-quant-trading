from __future__ import annotations

import gzip
from datetime import date, timedelta

import numpy as np
import pytest

from rl_quant_trading.studio import gapfill as g
from rl_quant_trading.studio.store import Store
from rl_quant_trading.studio.net import FeedError

S = "00700.HK"


def test_raw_windows_are_strictly_ordered_and_fit_request_size():
    assert len(g.SEGMENTS) == len({tag for tag, *_ in g.SEGMENTS})
    last = date.max
    for _, lo, hi in g.SEGMENTS:
        begin, end = date.fromisoformat(lo), date.fromisoformat(hi)
        assert begin < end < last
        # Even at 250 trading days / year no long window can be silently truncated.
        assert (end - begin).days <= 916
        last = begin
    assert g.DEFAULT_SEGMENTS.issubset({tag for tag, *_ in g.SEGMENTS})


def series(length=15):
    days = np.array(
        [int((date(2024, 1, 4) + timedelta(days=n)).strftime("%Y%m%d")) for n in range(length)]
    )
    x = np.arange(length, dtype=float)
    return np.column_stack(
        [days, 20 + x / 5, 22 + x / 5, 19 + x / 5, 21 + x / 5, 1000 + x * 13, 21 + x / 5]
    )


def test_repair_revalidated_basis_and_restored_primary_wins():
    raw = series()
    p = np.delete(raw, [4, 5, 10], axis=0)
    p[:, 1:5] /= 2
    p[:, 5] *= 2
    p[:, 6] *= 0.39
    updated, check = g.reconcile(p, raw, raw[:, 0])
    assert check["dates"] == [20240108, 20240109, 20240114]
    np.testing.assert_array_equal(np.delete(updated, [4, 5, 10], axis=0), p)
    np.testing.assert_allclose(updated[:, 5], raw[:, 5] * 2)
    np.testing.assert_allclose(updated[:, 6], raw[:, 6] * 0.39)
    p[:, 6] *= 0.95
    next_report = g.recheck(p, check)
    np.testing.assert_allclose(next_report[:, 6], raw[:, 6] * 0.39 * 0.95)
    next_report[4, 4] += 0.01
    assert g.recheck(next_report, check) is next_report


@pytest.mark.parametrize(
    "field,idx,factor",
    [
        (1, 5, 1.04),
        (5, 3, 1.01),
        (6, 7, 0.99),
        (2, 6, 0.5),
        (5, 6, 0),
        (6, 6, 4),
        (4, 6, float("nan")),
    ],
)
def test_reject_corrupt_or_changed_bases(field, idx, factor):
    raw = series()
    p = np.delete(raw, 6, axis=0)
    raw[idx, field] *= factor
    assert g.reconcile(p, raw, raw[:, 0])[1] is None


def test_interior_only_require_all_days_legitimate():
    raw = series()
    p = np.delete(raw, [0, 1, 4, 5, 6, 7, 11, 12, 13, 14], axis=0)
    assert not g.reconcile(p, raw, raw[:, 0])[1]
    p = np.delete(raw, [5, 6], axis=0)
    assert not g.reconcile(p, raw, np.delete(raw[:, 0], 6))[1]
    raw[10] = raw[9]
    with pytest.raises(ValueError):
        g.reconcile(p, raw, raw[:, 0])


def test_checked_transaction_and_install(tmp_path):
    db, tape = Store(tmp_path), Store(tmp_path / "history")
    raw = series()
    p = np.delete(raw, 5, axis=0)
    for origin in db, tape:
        origin.write_bars("hk", S, "yahoo", p)
    data, proof = g.reconcile(p, raw, raw[:, 0])
    book = {"items": {S: proof["dates"]}, "through": "2024-01-18", "source": "腾讯证券"}
    before = tape.bar_info("hk")[S]["fetched"]
    g.persist(tape, "hk", [(S, proof)], [(S, "yahoo", data)], book=book)
    assert g.summary(tape, "hk")["bars"] == 1
    assert before == tape.bar_info("hk")[S]["fetched"]
    assert g.install(db, tape, "hk") == {"daily": 1, "stocks": 1}
    assert not g.install(db, tape, "hk")["stocks"]
    assert len(g.on_refresh(db, "hk", S, "yahoo", p)) == len(data)
    assert g.on_refresh(db, "hk", S, "tencent", p) is p
    assert len(db.series("hk", S)) == len(raw)
    with pytest.raises(FeedError):
        g.persist(tape, "hk", [(S, {"bad": True})], [(S, "yahoo", data)], book={})
    assert tape.get(g.KEY, "hk", S) == proof and tape.get(g.BOOK, "hk") == book


def test_preserve_concurrent_correction(tmp_path):
    db = Store(tmp_path)
    raw = series()
    p = np.delete(raw, 5, axis=0)
    data, proof = g.reconcile(p, raw, raw[:, 0])
    p[3, 4] += 0.01
    db.write_bars("hk", S, "yahoo", p)
    with pytest.raises(FeedError):
        g.persist(db, "hk", [(S, proof)], [(S, "yahoo", data)])
    assert db.get(g.KEY, "hk", S) is None
    np.testing.assert_array_equal(db.series("hk", S), p)


def test_read_valid_segment_only(tmp_path):
    part = tmp_path / "post"
    part.mkdir()
    bad = tmp_path / "mid"
    bad.mkdir()
    (bad / (S + ".csv.gz")).write_bytes(b"bad")
    header = g.FIELDS + "\n"
    y = "2024-02-02,1,1.3,.98,1.1,0\n2024-02-08,1,1.3,.98,1.1,2325\n"
    (part / (S + ".csv.gz")).write_bytes(gzip.compress((header + y).encode()))
    assert g.read_segments(tmp_path, S)[0, 0] == 20240208
    with pytest.raises(ValueError):
        g.read_segments(tmp_path, "../../other")
    with pytest.raises(ValueError):
        g.read_hk(header + y, "2024-02-03", "2024-02-08")
