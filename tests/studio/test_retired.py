"""Inactive listings have their own provenance and nominal trading value."""

from datetime import date

import numpy as np
import pandas as pd
import pytest

from rl_quant_trading.studio import retired
from rl_quant_trading.studio.cn_archive import RESTRICTED
from rl_quant_trading.studio.factors import panel
from rl_quant_trading.studio.markets import MARKETS
from rl_quant_trading.studio.net import FeedError
from rl_quant_trading.studio.store import Store

CODE = "sh.600001"
SYM = "600001.SH"
FIRST = date(1995, 1, 3)
END = date(1995, 1, 6)


def prices(code=CODE):
    return pd.DataFrame(
        [
            [f"1995-01-0{i}", code, 40, 44, 38, 42 + i % 2, 1000, 3910 + i, 1, int(i != 4), flag]
            for i, flag in enumerate(["0", "1", "1", ""], 3)
        ],
        columns=retired.COLUMNS,
    )


def test_reference_chain_observes_confirmed_preclose_suspensions_and_quantity():
    frame = prices().assign(adjustflag=3, preclose=[40, 43, 43, 35], pctChg=[7.5, 0, 0, 20])
    frame.loc[1, ["amount", "volume"]] = 0
    calendar = [19950103, 19950104, 19950105, 19950106]
    quote = dict(
        date=str(END), open=40, low=38, high=44, price=42, shares=1000, amount=3916, prev=35
    )

    def read(table):
        return retired.reference_bars(table, CODE, END, quote, calendar)

    got = read(frame)
    assert got[:, 0].tolist() == [19950103, 19950105, 19950106]
    np.testing.assert_allclose(got[:, 4], [43, 43, 42])
    np.testing.assert_allclose(got[:, 6], [35, 35, 42])
    for bad in [
        frame.drop(index=1),
        frame.assign(pctChg=0),
        frame.assign(adjustflag=1),
        frame.assign(volume=4100),
    ]:
        with pytest.raises(ValueError):
            read(bad)
    quote["prev"] = 43
    with pytest.raises(ValueError):
        read(frame)


def archive(path, codes):
    pd.DataFrame(
        [[c, "0", "1", FIRST, END] for c in codes],
        columns="code status type ipoDate outDate".split(),
    ).to_csv(path / "retired.csv", index=False)
    for c in codes:
        prices(c).to_csv(path / (c + ".csv.gz"), index=False)


def test_missing_and_st_records_and_nominal_amount(tmp_path):
    archive(tmp_path, [CODE, "sz.000002", "sh.600003"])
    (tmp_path / "sh.600003.csv.gz").unlink()
    tape = Store(tmp_path / "tape")
    result = retired.ingest(tape, tmp_path, END)
    assert result["directory"] == 3 and result["symbols"] == 2 and result["bars"] == 6
    data = {}
    meta = retired.extend(tape, data, 19950106, {"000002.SZ"})
    assert set(data) == {SYM}
    assert meta["added"] == meta["overlap"] == meta["rejected"] == 1
    dates = pd.bdate_range(FIRST, periods=150).strftime("%Y%m%d").astype(np.int64)
    idx = np.column_stack([dates, *([np.ones(150)] * 6)])
    p = panel(MARKETS["cn"], idx, data)
    restrictions = retired.apply(tape, p, meta["codes"])
    assert restrictions == {"st": 2}
    np.testing.assert_array_equal(p.constraints[:4, 0], [0, 0, RESTRICTED, RESTRICTED])
    assert p.turnover[0, 0] == 3913
    assert p.turnover[0, 0] != p.raw[0, 0] * p.volume[0, 0]
    assert np.isnan(p.turnover[1, 0]) and np.isnan(p.closes[4, 0])
    assert p.at(slice(0, 3)).turnover[2, 0] == 3915
    with pytest.raises(FeedError):
        retired.extend(tape, {}, 19950105, set())
    with pytest.raises(FeedError):
        retired.ingest(tape, tmp_path, FIRST)
    tape.put(retired.FLAGS, "cn", {"st": [], "turnover": [1]}, SYM)
    with pytest.raises(ValueError):
        retired.apply(tape, p, meta["codes"])


def test_reject_mismatched_date_identity_action_and_extremes(tmp_path):
    df = prices()
    for broken in [
        df.assign(code="sz.000003"),
        df.assign(adjustflag=2),
        df.iloc[::-1],
        df.assign(high=41),
        df.assign(close=-1),
        df.assign(low=0),
        df.assign(tradestatus=2),
        df.assign(amount=0),
        df.assign(close=[42, 43, 222, 43], high=[44, 45, 223, 45]),
        df.assign(date=["1995-01-03", "1995-01-04", "1995-01-05", "1995-01-05"]),
    ]:
        with pytest.raises(ValueError):
            retired.parse(broken, CODE, FIRST, END)
    with pytest.raises(ValueError):
        retired.parse(df, CODE, FIRST, date(1995, 7, 1))
    with pytest.raises(ValueError):
        retired.symbol("sh.000001")
    with pytest.raises(ValueError):
        retired.symbol("../600003")
    archive(tmp_path, [CODE, CODE])
    with pytest.raises(ValueError):
        retired.load_directory(tmp_path)
