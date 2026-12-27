import csv
from datetime import date, timedelta

import numpy as np
import pytest

from rl_quant_trading.studio import rate_suite as suite, indices, rate_archive
from rl_quant_trading.studio.markets import date_id
from rl_quant_trading.studio.store import Store


def test_batch_skips_volatility_and_missing_indices_retains_short_series(tmp_path):
    db = Store(tmp_path)
    with pytest.raises(ValueError, match="利率"):
        suite.batch(db, ["us"])
    through = date(2026, 12, 24)
    stamps = [date_id(through - timedelta(days=n)) for n in range(1399, -1, -1)]
    values = {tag: dict.fromkeys(stamps, 3.0) for tag in rate_archive.METRICS}
    db.put(rate_archive.KEY, "global", rate_archive.build(values, through))
    bars = np.column_stack([stamps, np.ones((len(stamps), 6))])
    db.write_bars(indices.key("us"), "^VIX", "mock", bars)
    db.write_bars(indices.key("us"), "^GSPC", "mock", bars[:700])
    snap = {"market": "us", "id": 3, "asOf": str(through)}

    def mock(m, *, version_only=False):
        return snap["id"] if version_only else snap

    db.latest = mock
    results = suite.batch(db, ["us"])
    assert len(results) == 24
    assert all(
        r["指数代码"] == "^GSPC" and r["样本状态"] == "样本不足" and r["历史频率误差"] is None
        for r in results
    )
    assert {r["周期交易日"] for r in results} == {5, 63}

    def updated(m, *, version_only=False):
        return snap["id"] + 1 if version_only else snap

    db.latest = updated
    with pytest.raises(ValueError, match="版本"):
        suite.batch(db, ["us"])


def test_partial_phase_never_counted_as_a_win_and_export_refuses_overwrite(tmp_path):
    rep = dict(
        phases=[dict(plus=0.05)],
        scores=[dict(brier=x, change=0.24 - x) for x in [0.23, 0.24, 0.2, 0.21]],
        first="2022-01-01",
        end="2022-04-01",
        years=[dict(plus=0.1)],
        tested=9,
        delay=30,
        yearsBack=10,
        minYears=5,
        minTrain=1000,
    )
    key = "两种延迟均优于价格及历史频率"
    assert suite._summary(rep, 5)[key] is None
    rep["phases"] *= 5
    summary = suite._summary(rep, 5)
    assert summary[key] == 1
    out = tmp_path / "test.csv"
    suite.write(out, [{**summary, "来源": "=1"}])
    with pytest.raises(FileExistsError):
        suite.write(out, [summary])
    with out.open(encoding="utf-8-sig", newline="") as f:
        entry = next(csv.DictReader(f))
        assert entry["来源"] == "'=1" and int(entry[key]) == 1
