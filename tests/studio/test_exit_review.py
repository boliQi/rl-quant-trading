from dataclasses import replace

import numpy as np
import pytest

from rl_quant_trading.studio import exit_review as study, long_range as lr
from rl_quant_trading.studio.cn_archive import (
    DOWN_AT_OPEN,
    OPEN_FLOOR_KNOWN,
    DOWN_AT_CLOSE,
    LIMIT_KNOWN,
)
from rl_quant_trading.studio.markets import MARKETS
from test_experiments import sample
from test_holding_periods import mock_forecast


def run_one(p, review, cost=0.004):
    book = lr.Account(cost)
    curve, stress = book.step(
        p,
        lr.TradingBands(p),
        400,
        5,
        np.array([0]),
        1.0,
        picks=1,
        atr=np.array([0.02]),
        exit_rule=review,
    )
    return curve, stress, book


def setup_series(cn=False):
    p = sample()
    if cn:
        p = replace(p, market=MARKETS["cn"], constraints=np.zeros(p.closes.shape, dtype=np.uint8))
    p.closes[400:406, 0] = [100, 95, 98, 105, 109, 113]
    p.opens[401:406, 0] = [100, 87, 99, 103, 110]
    return p


def test_trigger_close_is_not_an_execution_and_recovered_prices_do_not_change_proceeds():
    p = setup_series()
    log = study.Review()
    curve, stress, book = run_one(p, log)
    gross = 0.87
    assert curve[0] == pytest.approx(0.95 / 1.002)
    np.testing.assert_allclose(curve[1:], gross * 0.998 / 1.002)
    assert stress == pytest.approx(gross * 0.997 / 1.003)
    np.testing.assert_allclose(book.cash, book.nav)
    assert log.broken == log.below == log.recovered == log.paired == log.sold == 1
    assert log.missed == pytest.approx(0.26)
    assert log.avoided == log.blocked == 0
    p.closes[402:406, 0] = [90, 85, 79, 60]
    p.opens[403:406, 0] = [90, 80, 59]
    log2 = study.Review()
    other = run_one(p, log2)
    assert np.array_equal(other[0], curve) and other[1] == stress
    assert log2.avoided == 1 and log2.saved == pytest.approx(0.27)


def test_blocked_or_missing_exit_sells_only_at_a_later_executable_open():
    p = setup_series(True)
    p.constraints[402, 0] = OPEN_FLOOR_KNOWN | DOWN_AT_OPEN
    p.opens[403, 0] = np.nan
    p.closes[403, 0] = np.nan
    # Only the exchange flag can confirm the reopened session after a missing reference.
    p.constraints[404, 0] = OPEN_FLOOR_KNOWN
    p.constraints[405, 0] = LIMIT_KNOWN | DOWN_AT_CLOSE
    log = study.Review()
    curve, stress, book = run_one(p, log, 0)
    np.testing.assert_allclose(curve, [0.95, 0.98, 0.98, 1.03, 1.03])
    assert not book.locked and log.blocked == log.sold == 1 and log.paired == 0
    p.constraints[404, 0] = 0
    conservative, _, _ = run_one(p, study.Review(), 0)
    np.testing.assert_allclose(conservative, [0.95, 0.98, 0.98, 1.09, 1.10])
    p.constraints[402:406, 0] |= OPEN_FLOOR_KNOWN | DOWN_AT_OPEN
    log = study.Review()
    curve, _, book = run_one(p, log, 0)
    assert log.sold == 0 and log.blocked == 1
    assert 0 in book.locked and book.cash[0] == pytest.approx(0)
    assert curve[-1] == pytest.approx(1.13)


def test_intraday_low_final_close_or_no_fill_cannot_trigger_an_earlier_sale():
    p = setup_series()
    p.closes[401:406, 0] = [99, 98, 98, 99, 71]
    p.lows[401:406, 0] = 10
    log = study.Review()
    a = run_one(p, log)
    b = run_one(p, None)
    assert log.entries == 1 and not log.broken
    assert np.array_equal(a[0], b[0]) and a[1] == b[1]
    p.opens[401, 0] = 90
    log = study.Review()
    assert run_one(p, log)[1] == 1.0 and log.entries == 0


@pytest.mark.parametrize("h", [5, 63])
def test_scheduled_account_is_identical_to_original_reference(h):
    p = sample()
    s = mock_forecast(p)
    s.atr = {"blend": np.full_like(s.top["blend"], 0.02, dtype=float)}
    outcomes = study.compare(p, {h: s}, ["full"])["full"][str(h)]
    assert len(outcomes) == study.summarize(outcomes)["n"] == h
    expected = lr.run_phase(
        p, s, h, 400, None, lr.TradingBands(p), arms=("blend",), picks=5, conditional=True
    )
    assert expected["stats"]["blend"] == outcomes[0]["stats"]["blend"]
    assert expected["stats"]["hold"] == outcomes[0]["stats"]["hold"]
    assert "review" not in s.top
