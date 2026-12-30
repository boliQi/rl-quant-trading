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


def test_disjoint_new_segment_keeps_old_witnesses_and_rechecks_in_one_pass():
    raw = series(46)
    primary = np.delete(raw, [6, 7, 27], axis=0)
    before, old, inserted = g.extend(primary, raw[:18], raw[:, 0])
    assert inserted == raw[6:8, 0].tolist()
    old_copy = {"dates": list(old["dates"]), "reference": [list(r) for r in old["reference"]]}
    full, merged, new = g.extend(before, raw[19:], raw[:, 0], old)
    assert old == old_copy
    assert new == [raw[27, 0]]
    assert merged["dates"] == [*inserted, *new]
    assert merged["reference"][: len(old["reference"])] == old["reference"]
    np.testing.assert_array_equal(full, raw)
    np.testing.assert_array_equal(g.recheck(primary, merged), raw)
    np.testing.assert_array_equal(g.recheck(before, merged), raw)
    # A rolling daily cache may have lost the first few witnesses.
    recent, check, dates = g.extend(before[5:], raw[19:], raw[:, 0], old)
    assert dates == new and check == merged
    np.testing.assert_array_equal(recent, raw[5:])
    assert g.extend(full, raw, raw[:, 0], merged)[0] is full


def test_certified_days_cannot_become_independent_witnesses():
    raw = series(24)
    # The second check supplies only two primary prints on the left (plus the
    # old supplemental row). Treating all three as independent would add row 8.
    primary = np.delete(raw, [5, 8], axis=0)
    before, old = g.reconcile(primary, np.delete(raw, 8, axis=0), raw[:, 0])
    assert old["dates"] == [raw[5, 0]]
    later = raw[5:]
    unsafe, bad_proof = g.reconcile(before, later, raw[:, 0])
    assert len(unsafe) == len(raw)
    again, proof, new = g.extend(before, later, raw[:, 0], old)
    assert again is before and proof == old and not new
    # A legacy proof without an independent new set of anchors cannot be
    # chained through row 5, even if row 5 has already been persisted.
    legacy = {"dates": [*old["dates"], *bad_proof["dates"]], "reference": later[:7].tolist()}
    assert g.recheck(before, legacy) is before


def test_no_rewriting_shared_witness_and_restored_prices_win():
    raw = series(26)
    primary = np.delete(raw, [6, 11], axis=0)
    before, old = g.reconcile(primary, raw[:11], raw[:, 0])
    assert old["dates"] == [raw[6, 0]]
    edited = raw[7:].copy()
    edited[1, 5] += 1  # Passes amount tolerance, conflicts with frozen evidence.
    assert g.reconcile(primary, edited, raw[:, 0])[1]
    checked, _, more = g.extend(before, edited, raw[:, 0], old)
    assert checked is before and more == []
    full, merged, new = g.extend(before, raw[7:], raw[:, 0], old)
    assert new == [raw[11, 0]]
    partial = before.copy()
    partial[6, 4] -= 0.02
    restored = g.recheck(partial, merged)
    assert len(restored) == len(full)
    np.testing.assert_array_equal(np.delete(restored, 11, axis=0), partial)
    assert g.recheck(restored, merged) is restored


def test_repair_extends_immutable_records_and_stops_on_wrong_inventory(tmp_path, monkeypatch):
    db, tape = Store(tmp_path), Store(tmp_path / "history")
    raw = series(42)
    primary = np.delete(raw, [6, 21], axis=0)
    before, old = g.reconcile(primary, raw[:14], raw[:, 0])
    state = {
        "market": "hk",
        "asOf": g.iso(raw[-1, 0]),
        "rows": {S: {"listed": g.iso(raw[0, 0])}},
        "bars": {S: {}},
    }
    monkeypatch.setattr(db, "latest", lambda _: state)
    tape.write_bars("hk", S, "yahoo", primary)
    tape.write_bars("bench_hk", g.MARKETS["hk"].benchmark, "yahoo", raw)
    g.persist(tape, "hk", [(S, old)], [(S, "yahoo", before)], book={"items": {}})
    monkeypatch.setattr(g, "read_segments", lambda *_: raw[15:])
    with pytest.raises(FeedError, match="档案不一致"):
        g.repair(db, tape, "hk", folder=tmp_path, write=True)
    tape.put(g.BOOK, "hk", {"items": {S: old["dates"]}})
    assert g.repair(db, tape, "hk", folder=tmp_path)["observations"] == 1
    assert tape.get(g.KEY, "hk", S) == old
    assert g.repair(db, tape, "hk", folder=tmp_path, write=True)["observations"] == 1
    assert tape.get(g.BOOK, "hk")["items"][S] == [raw[6, 0], raw[21, 0]]
    np.testing.assert_array_equal(tape.series("hk", S), raw)
    assert g.repair(db, tape, "hk", folder=tmp_path).get("observations", 0) == 0


@pytest.mark.parametrize("condition", ["missing", "prior", "witness", "short", "race"])
def test_install_does_not_replace_verified_rows_or_partly_install(tmp_path, monkeypatch, condition):
    db, tape = Store(tmp_path), Store(tmp_path / "archive")
    codes = [f"{i:05}.HK" for i in range(1, 130)]
    raw = series(46)
    primary = np.delete(raw, [6, 27], axis=0)
    before, old, _ = g.extend(primary, raw[:18], raw[:, 0])
    _, proof, _ = g.extend(before, raw[19:], raw[:, 0], old)
    db.write_bars("hk", codes[0], "yahoo+qt", before)
    book = {"items": {s: proof["dates"] for s in codes}, "through": "2024-11-27"}
    g.persist(tape, "hk", [(s, proof) for s in codes], [], book=book)
    key = codes[-1]
    original = {"items": {key: old["dates"]}, "through": "2024-10-01"}
    if condition == "missing":
        book["items"].pop(key)
        tape.put(g.BOOK, "hk", book)
    if condition == "prior":
        original["items"][key] = []
    if condition == "witness":
        old["reference"][0][2] += 7
    if condition == "short":
        original["through"] = "2025-01-10"
    g.persist(db, "hk", [(key, old)], [], book=original)
    if condition == "race":
        persist = g.persist

        def changed(*args, **kwargs):
            db.put(g.BOOK, "hk", {**original, "edition": 2})
            return persist(*args, **kwargs)

        monkeypatch.setattr(g, "persist", changed)
    with pytest.raises(FeedError):
        g.install(db, tape, "hk")
    np.testing.assert_array_equal(db.series("hk", codes[0]), before)
    assert db.get(g.KEY, "hk", codes[0]) is None
    assert db.get(g.KEY, "hk", key) == old
    assert db.get(g.BOOK, "hk") == ({**original, "edition": 2} if condition == "race" else original)


def test_update_preserves_prior_proofs_and_source_stamp(tmp_path):
    db, tape = Store(tmp_path), Store(tmp_path / "archive")
    raw = series(46)
    primary = np.delete(raw, [6, 27], axis=0)
    before, old, _ = g.extend(primary, raw[:18], raw[:, 0])
    _, proof, _ = g.extend(before, raw[19:], raw[:, 0], old)
    g.persist(db, "hk", [(S, old)], [], book={"items": {S: old["dates"]}, "through": "2024-10-01"})
    g.persist(
        tape, "hk", [(S, proof)], [], book={"items": {S: proof["dates"]}, "through": "2024-11-27"}
    )
    db.write_bars("hk", S, "yahoo+qt", before)
    original = db.bar_info("hk")[S]
    assert g.install(db, tape, "hk") == {"daily": 1, "stocks": 1}
    current = db.bar_info("hk")[S]
    assert (
        original["source"] == current["source"] == "yahoo+qt"
        and original["fetched"] == current["fetched"]
    )
    np.testing.assert_array_equal(db.series("hk", S), raw)
    assert db.get(g.KEY, "hk", S) == proof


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
