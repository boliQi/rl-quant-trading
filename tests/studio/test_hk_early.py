from __future__ import annotations

import numpy as np
import pytest

from rl_quant_trading.studio import hk_early as series
from rl_quant_trading.studio.net import FeedError


def roster():
    # Only identifiers affected by historical changes are needed here.
    anchor = set(series.RETIRED)
    for year in range(2001, 2012):
        added, removed = series.CHANGES[year]
        anchor.update(added)
        anchor.difference_update(removed)
    anchor.update({330, 2600, 1898})
    anchor.update(range(6000, 6000 + 48 - len(anchor)))
    october = anchor.difference(series.RETIRED)
    for year in range(2012, 2015):
        added, removed = series.CHANGES[year]
        october.update(added)
        october.difference_update(removed)
    return anchor, october


def test_change_reconstruction_requires_second_independent_anchor():
    archive, pit = roster()
    dates = series.reconstruct(archive, pit)
    assert len(dates) == 14 and len(dates["2000"]) == 33 and len(dates["2013"]) == 50
    assert "00700.HK" not in dates["2007"] and "00700.HK" in dates["2008"]
    assert "01880.HK" not in dates["2009"] and "01880.HK" in dates["2010"]
    with pytest.raises(FeedError):
        series.reconstruct(archive, pit - {27} | {5000})
    with pytest.raises(FeedError):
        series.reconstruct(archive - {13}, pit)


def test_only_prior_years_end_applies_and_unpriced_names_stay_in_denominator():
    dates = series.reconstruct(*roster())
    mask, expected = series.mask(
        np.array([20000104, 20081231, 20090102, 20141231, 20150102]), ["00700.HK"], dates
    )
    assert mask[:, 0].tolist() == [False, False, True, True, False]
    assert expected.tolist() == [0, 43, 42, 50, 0]


def test_archive_retains_real_quotes_only_and_adjusts_known_split():
    calendar = np.array([20110517, 20110518, 20110519, 20110601, 20110602])
    data = b"20110517 20 21 19 20 100\n20110518 20 21 19 20 0\n20110520 5 5 5 5 5\n20110601 10 9 9 10 120\n20110602 10 11 10 10 200"
    b, dropped = series.historical_prices(data, 494, calendar)
    assert dropped == 3
    assert b[:, 0].tolist() == [20110517, 20110602]
    assert b[:, 4].tolist() == [10, 10]
    assert b[:, 5].tolist() == [200, 200]
    with pytest.raises(FeedError):
        series.historical_prices(data, 11, calendar)


def test_listing_boundary_and_bad_archive_do_not_leak_across_issuers(tmp_path):
    data = b"20060523 9 10 9 9 500\n20070523 10 11 10 10 200"
    bars, lost = series.historical_prices(data, 1880, np.array([20060523, 20070523]))
    assert lost == 1 and bars[:, 0].tolist() == [20070523]
    with pytest.raises(ValueError):
        series.historical_prices(data, 123, np.array([20070523]))
    bad = tmp_path / "invalid.zip"
    bad.write_bytes(data)
    with pytest.raises(FeedError):
        series.load(None, bad)
