from datetime import date, timedelta
import numpy as np
import pytest

from rl_quant_trading.studio import indices as ix
from rl_quant_trading.studio.net import Cancelled, Client, FeedError
from rl_quant_trading.studio.store import Store

END = date(2026, 1, 12)


def tape(count=330):
    days = [(END - timedelta(days=t)) for t in range(count * 2)]
    days = [ix.date_id(d) for d in days if d.weekday() < 5][:count][::-1]
    p = np.arange(count, dtype=float) + 100
    return np.column_stack([days, p, p + 2, p - 1, p + 1, np.zeros(count), p + 1])


def test_series_stay_separate_and_clipped_to_published_session(tmp_path):
    db = Store(tmp_path)
    a = tape()
    db.write_bars("cn", "000001.SZ", "tencent", a * 1)
    db.write_bars("index_cn", "000001.SH", "tencent", a)
    db.write_bars("cn", "000300.SH", "csi", a[:-1])
    state = {"market": "cn", "asOf": "2026-01-09", "id": 123}
    result = ix.quotes(db, state)
    assert [r["code"] for r in result["items"]] == ["000300.SH", "000001.SH"]
    assert len(result["missing"]) == len(ix.BOOK["cn"]) - 2
    assert "chart" not in result and result["items"][0]["primary"]
    assert db.series("cn", "000001.SH") is None
    data = ix.quotes(db, state, "000001.SH")
    (row,) = data["items"]
    assert data["chart"][-1] == ["2026-01-09", *a[-2, 1:5], 0, None]
    assert row["date"] == state["asOf"] and row["count"] == len(a) - 1
    assert row["r252"] == pytest.approx(a[-2, 4] / a[-254, 4] - 1)
    assert row["ytd"] == pytest.approx(a[-2, 4] / a[a[:, 0] < 20260101][-1, 4] - 1)
    assert len(row["series"]) == 280
    with pytest.raises(ValueError):
        ix.quotes(db, state, "000001.SZ")
    with pytest.raises(ValueError):
        ix.quotes(db, state, "^GSPC")


def test_gaps_in_history_require_agreement_on_both_sides(monkeypatch):
    a = tape()
    raw = np.vstack([a[:122], a[205:]])

    def fill():
        return ix.fill_cn_sessions(None, ix.BOOK["cn"][-1], raw, END, a)

    alt = a[102:225].copy()
    monkeypatch.setattr(ix, "read_cn_hk", lambda *a, **kw: alt)
    np.testing.assert_array_equal(fill(), a)
    for k in (0, -1):
        alt[k, 4] += 4
        np.testing.assert_array_equal(fill(), raw)
        alt[k, 4] -= 4
    alt = np.delete(alt, 38, axis=0)
    np.testing.assert_array_equal(fill(), raw)

    def stop(*args, **kwargs):
        raise Cancelled()

    monkeypatch.setattr(ix, "read_cn_hk", stop)
    with pytest.raises(Cancelled):
        fill()


def test_join_rejects_short_revised_or_noncontiguous_overlap():
    a = tape()
    np.testing.assert_array_equal(ix.concatenate(a[:220], a[200:]), a)
    for seg in (a[206:], np.delete(a[200:], 8, axis=0), a[220:]):
        with pytest.raises(FeedError):
            ix.concatenate(a[:220], seg)
    bad = a[200:].copy()
    bad[4, 2] += 3
    with pytest.raises(FeedError):
        ix.concatenate(a[:220], bad)


def test_hk_typhoon_and_future_values_are_removed():
    spec = ix.BOOK["hk"][1]

    class Provider:
        def json(self, *a, **kw):
            return {
                "data": {
                    spec.vendor: {
                        "day": [
                            [d, 11, 12, 14, 10, 0]
                            for d in ("2023-07-14", "2023-07-17", "2023-07-18", "2023-07-19")
                        ]
                    }
                }
            }

    values = ix.read_cn_hk(Provider(), spec, date(2023, 7, 18), date(2023, 7, 21))
    assert list(values[:, 0]) == [20230714, 20230718]
    assert list(values[-1, 1:5]) == [11, 14, 10, 12]


def test_failed_refresh_retains_older_series(monkeypatch, tmp_path):
    db = Store(tmp_path)
    client = Client()
    a = tape()
    spec = ix.BOOK["us"][0]
    monkeypatch.setitem(ix.BOOK, "us", (spec,))
    db.write_bars("us", spec.key, "yahoo", a)
    db.write_bars("index_us", spec.key, "yahoo", a[:-1])
    bad = a.copy()
    bad[-1, 4] += 10
    monkeypatch.setattr(ix, "_yahoo", lambda *args, **kw: bad)
    status = ix.refresh(db, client, "us", END)
    assert spec.key in status["issues"] and not status["updated"]
    np.testing.assert_array_equal(db.series("index_us", spec.key), a[:-1])
    monkeypatch.setattr(ix, "_yahoo", lambda *args, **kw: a[14:])
    assert ix.refresh(db, client, "us", END) == {"updated": 1, "issues": {}}
    assert ix.refresh(db, client, "us", END) == {"updated": 0, "issues": {}}
    assert ix.collect(db, None, "us", END, offline=True)[0]["state"] == "cached"
    np.testing.assert_array_equal(db.series("index_us", spec.key), a)


def test_shenzhen_series_validates_issuer_schema_and_omits_close_only_base_day():
    spec = next(r for r in ix.BOOK["cn"] if r.key == "399006.SZ")
    data = {
        "indexCode": "399006",
        "item": ["timestamp", "current", "high", "open", "low", "close"],
        "data": [
            ["2010-06-03", 11, 13, 11, 10, 11],
            ["2010-06-02", 10, 11, 9, 8, 10],
            ["2010-06-01", 9, 10, 8, 7, 9],
            ["2010-05-31", 10, None, None, None, 10],
        ],
    }

    class Provider:
        def json(self, url, **kw):
            assert url == ix.CNI and kw["params"]["indexCode"] == "399006"
            return {"data": data}

    bars = ix.read_cni(Provider(), spec, date(2010, 6, 2), full=True)
    assert list(bars[:, 0]) == [20100601, 20100602]
    assert list(bars[-1, 1:5]) == [9, 11, 8, 10]
    data["indexCode"] = "399001"
    with pytest.raises(FeedError):
        ix.read_cni(Provider(), spec, END, full=True)
