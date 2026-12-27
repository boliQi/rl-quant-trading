"""Close-to-close tests do not reconstruct historical opens or assume early exits."""

from datetime import date, timedelta
import json

import numpy as np
import pytest

from rl_quant_trading.studio import close_archive as archive
from rl_quant_trading.studio.markets import date_id, iso


def timeline(n=265):
    # The supplied session grid is authoritative even across irregular gaps.
    return np.array([date_id(date(1989, 8, 1) + timedelta(days=i * 2)) for i in range(n)])


def test_import_can_follow_new_provider_release_but_rejects_partial_manifest(tmp_path):
    assert archive.local_manifest(tmp_path) == archive.FILES
    path = tmp_path / "sha256.json"
    revised = {**archive.FILES, "prices.parquet": "b" * 64}
    path.write_text(json.dumps(revised))
    assert archive.local_manifest(tmp_path) == revised
    for bad in ({}, {**revised, "prices.parquet": 1}, {**revised, "extra": "a" * 64}):
        path.write_text(json.dumps(bad))
        with pytest.raises(ValueError):
            archive.local_manifest(tmp_path)


def test_spans_do_not_overlap_and_exclude_removal_day():
    dates = timeline(6)
    active = archive.membership(
        dates, ["OLD", "NEW"], [("OLD", dates[0], dates[2]), ("NEW", dates[2], 99991231)]
    )
    assert active[:, 0].tolist() == [True, True, False, False, False, False]
    assert np.all(active.sum(axis=1) == 1)
    with pytest.raises(ValueError, match="重复"):
        archive.membership(
            dates, ["OLD"], [("OLD", dates[0], dates[2]), ("OLD", dates[1], dates[3])]
        )


def test_selection_has_no_future_price_or_membership_dependence():
    rng = np.random.default_rng(42)
    prices = (1 + rng.normal(0, 0.012, size=(265, 25))).cumprod(axis=0)
    mask = np.ones_like(prices, bool)
    mask[:, 0] = False
    prices[79, 1] = np.nan
    ix, eligible, picks = archive.select(prices, mask, minimum=15)
    assert ix[0] == archive.WINDOW
    assert not eligible[:, 0].any()
    assert not eligible[79:143, 1].any()
    assert eligible[143, 1]
    original = prices.copy()
    prices[160:] *= 2
    mask[165:] = False
    j, _, after = archive.select(prices, mask, minimum=15)
    assert not np.any(j >= 165)
    for name in after:
        np.testing.assert_array_equal(picks[name][ix < 160], after[name][j < 160])
        assert (picks[name] != 0).all()
    expected = np.argsort(original[101] / original[96] - 1)
    expected = expected[eligible[101, expected]]
    assert picks["reversal"][np.searchsorted(ix, 101)].tolist() == expected[:10].tolist()


def test_unfilled_entries_and_missing_exits_are_distinct():
    price = np.array([10, np.nan, 10])
    exit_price = np.array([12, 20, np.nan])
    mark = np.array([12, 20, 8])
    base, stress, skipped, locked = archive.outcomes(price, exit_price, mark, 0.01)
    assert skipped.tolist() == [False, True, False] and locked.tolist() == [False, False, True]
    assert base[0] == pytest.approx(1.2 * 0.995 / 1.005 - 1)
    assert base[1] == stress[1] == 0
    assert base[2] == pytest.approx(0.8 / 1.005 - 1)
    assert stress[2] == -1
    assert stress[0] < base[0]


@pytest.mark.parametrize("h", [5, 63])
def test_last_partial_batch_and_overlapping_outcomes(h):
    dates = timeline()
    prices = np.tile(np.arange(10, 10 + len(dates))[:, None].astype(float), (1, 12))
    eligible = np.ones_like(prices, bool)
    ix = np.arange(63, len(dates))
    picks = {m: np.tile(np.arange(10), (len(ix), 1)) for m in archive.METHODS[1:]}
    v = archive.compare(dates, prices, ix, eligible, picks, h, 0.0)
    eligible_days = ix[ix + 1 + h < len(dates)]
    assert v["n"] == len(eligible_days) and v["last"] == iso(dates[-1])
    assert v["lastSignal"] == iso(dates[-h - 2])
    assert sum(r["methods"]["equal"]["n"] for r in v["years"]) == v["n"]
    for k, summary in v["methods"].items():
        assert summary["mean"] == pytest.approx(np.mean(h / (10 + eligible_days + 1)))
        assert summary["attempts"] == (12 if k == "equal" else 10) * v["n"]
        assert summary["missing"] == summary["locked"] == 0
        assert summary["end"] == iso(dates[-1])
        assert summary["win"] == 1
        assert summary["beat"] is None if k == "equal" else summary["beat"] == 0


def test_release_sources_are_exact_and_individually_hashed():
    names = list(archive.FILES)
    rows = [
        {
            "name": s,
            "size": 30,
            "browser_download_url": f"{archive.SOURCE}/releases/download/data/{s}",
            "digest": "sha256:" + archive.FILES[s],
        }
        for s in names
    ]

    class Source:
        @staticmethod
        def json(url, **kwargs):
            assert url.startswith("https://api.github.com/")
            return {"assets": rows}

    files = archive.release_files(Source())
    assert set(files) == set(names)
    for broken in (
        {"browser_download_url": "http://example.com/"},
        {"digest": None},
        {"size": 2**44},
    ):
        old = rows[0]
        rows[0] = {**old, **broken}
        with pytest.raises(ValueError):
            archive.release_files(Source())
        rows[0] = old
    rows.pop()
    with pytest.raises(ValueError):
        archive.release_files(Source())
