"""Batch comparisons must agree with single-notice prices without implying tradeability."""

from datetime import date, datetime

import numpy as np
import pytest

from rl_quant_trading.studio import (
    notice_history as nh,
    notice_path as path,
    notice_study as study,
    library,
)
from rl_quant_trading.studio.markets import MARKETS, date_id, iso, UTC
from rl_quant_trading.studio.net import Cancelled, Client, FeedError
from rl_quant_trading.studio.store import Store


NOW = datetime(2026, 12, 27, 0, tzinfo=UTC)


def tape(m="cn"):
    mk = MARKETS[m]
    days = [date_id(mk.shift(date(2026, 12, 24), j)) for j in range(-99, 1)]
    result = np.column_stack([days, np.tile([10, 11, 9, 10, 1000, 10], (len(days), 1))]).astype(
        float
    )
    return mk, result


def filing(
    i=1, when="2026-11-20T15:35:00+08:00", s="600001.SH", remote="15", title="年度报告", seen=NOW
):
    return {
        "title": title,
        "symbol": s,
        "kind": "filing",
        "published": when,
        "observed": seen.isoformat(),
        "securityId": remote,
        "url": f"https://data.eastmoney.com/notices/detail/{s.split('.')[0]}/AN{i}.html",
    }


def sheet(db, items, day="2026-11-20", partial=False, market="cn", seen=NOW):
    nh.save_day(
        db,
        market,
        day,
        dict(
            raw=len(items),
            total=len(items),
            data=items,
            truncated=partial,
            fetched=seen.isoformat(),
        ),
    )


def seed(store):
    mk, idx = tape()
    s = "600001.SH"
    last = iso(idx[-1, 0])
    bars = idx.copy()
    bars[:, 6] = np.linspace(6, 10, len(bars))
    store.write_bars("cn", mk.benchmark, "index", idx)
    store.write_bars("cn", s, "test", bars)
    store.publish(
        dict(
            market="cn",
            asOf=last,
            rows={
                s: dict(
                    name="测试", listed="2020-01-01", quote=dict(date=last, amount=10, price=10)
                ),
                "600002.SH": dict(name="待核代码", quote={}),
                "600003.SH": dict(name="新上市", listed="2026-11-23", quote={}),
            },
            bars={s: {"source": "test"}},
            windows={s: dict(historyDays=len(bars), historyStart=idx[0, 0], historyEnd=idx[-1, 0])},
        ),
        [],
    )
    return store.latest("cn"), idx, bars


def test_same_window_merged_even_across_weekend_and_categories(store):
    state, idx, bars = seed(store)
    sheet(
        store,
        [
            filing(),
            filing(2, title="公司处罚"),
            filing(3, s="600002.SH"),
            filing(4, s="600003.SH"),
            filing(5, s="600004.SH"),
            filing(6, remote=""),
        ],
    )
    sheet(store, [filing(7, when="2026-11-21T10:03:00+08:00")], "2026-11-21")
    sheet(store, [filing(8, when="2026-11-23T15:00:00+08:00")], "2026-11-23")
    sheet(store, [filing(9, when="2026-11-24T15:00:00+08:00")], "2026-11-24", True)
    report = study.compute(store, Store(store.root / "history"), "cn", now=NOW)
    st = report["stats"]
    assert (st["days"], st["missing"], st["incomplete"]) == (4, 1, 1)
    assert (st["windows"], st["multiple"], st["kept"], st["headers"]) == (3, 1, 5, 9)
    assert (st["identity"], st["partial"], st["unlisted"], st["unsupported"]) == (1, 1, 1, 1)
    assert st["available"] == st["late"] == 5
    for h in (1, 5, 20):
        result = report["results"][str(h)]
        all_days = result["全部分类"]["all"]
        assert all_days["counts"] == dict(ok=2, pending=0, base=1, missing=0, jump=0)
        assert all_days["summary"]["count"] == 2
        assert "median" not in all_days["summary"]
        assert result["业绩与财报"]["single"]["counts"]["ok"] == 1
        assert result["监管与纠纷"]["all"]["counts"]["ok"] == 1
        assert result["有提示的标题"]["single"]["counts"]["ok"] == 0
        row = all_days["daily"][0]
        assert row[:2] == ["2026-11-20", 1]
        sample = path.trace(
            MARKETS["cn"], idx, bars, datetime.fromisoformat(filing()["published"]), NOW
        )
        assert row[2] == pytest.approx(sample["path"][h]["change"], abs=1e-7)
    assert report["results"]["63"]["全部分类"]["all"]["counts"]["pending"] == 3
    assert study.read(store, state, now=NOW)["stale"] is False
    assert library.inventory(store, state)["reports"]["filing_study"]["asOf"] == state["asOf"]
    sheet(store, [], "2026-11-22")
    assert study.read(store, state, now=NOW)["stale"] is True


def test_multiple_ids_for_one_code_and_after_range_omitted(store):
    state, idx, _ = seed(store)
    sheet(
        store,
        [
            filing(),
            filing(2, remote="19"),
            filing(3, s="600002.SH", when="2026-12-25T16:01:00+08:00"),
        ],
    )
    groups, counts = study.observations(store, state, idx, study.inventory(store, "cn", NOW), NOW)
    assert not groups
    assert counts["identity"] == 2 and counts["outside"] == 1
    with pytest.raises(FeedError):
        study.compute(store, Store(store.root / "history"), "cn", now=NOW)


@pytest.mark.parametrize(
    "m,at,day",
    [
        ("hk", "2026-12-24T12:09:59+08:00", "2026-12-23"),
        ("hk", "2026-12-24T12:10:00+08:00", "2026-12-24"),
        ("us", "2026-11-28T01:59:59+08:00", "2026-11-25"),
        ("us", "2026-11-28T02:00:00+08:00", "2026-11-27"),
        ("cn", "2026-11-20T14:59:00+08:00", "2026-11-19"),
    ],
)
def test_batched_calendar_equals_individual_boundary(store, m, at, day):
    mk, idx = tape(m)
    s = {"cn": "600001.SH", "hk": "00001.HK", "us": "AA"}[m]
    sheet(store, [filing(1, at, s=s)], at[:10], market=m)
    state = {"market": m, "rows": {s: {"name": "test"}}, "asOf": iso(idx[-1, 0])}
    g, counts = study.observations(store, state, idx, study.inventory(store, m, NOW), NOW)
    pos = next(iter(g[s]))
    assert iso(idx[pos, 0]) == day
    assert pos == path.boundary(mk, idx[:, 0], datetime.fromisoformat(at))
    assert counts["available"] == int(pos + 1 < len(idx))


def test_batch_matches_individual_path_for_splits_halts_skips_and_jumps():
    mk, idx = tape()
    bars = idx.copy()
    bars[:, 6] = np.linspace(5, 10, len(idx))
    bars[16:, 4] *= 0.5
    bars[7, 5] = 0
    bars[32:35, 5] = 0
    bars[35:, 6] *= 4.5
    bars = np.delete(bars, [40, 41, 42, 52], axis=0)
    positions = np.arange(len(idx))
    batch = {h: (reasons, values) for h, reasons, values in study.outcomes(idx, bars, positions)}
    for i, day in enumerate(idx[:, 0]):
        when = mk.close(date.fromisoformat(iso(day)))
        one = path.trace(mk, idx, bars, when, NOW)
        for h, row in zip(study.STEPS, one["periods"]):
            status, move = batch[h]
            assert study.STATES[status[i]] == row["state"]
            if row["state"] == "ok":
                assert move[i] == pytest.approx(row["change"], abs=1e-7)
            else:
                assert np.isnan(move[i])


def test_daily_votes_are_balanced_even_if_one_day_has_many_names():
    _, idx = tape()
    bases = np.r_[np.arange(10), np.full(80, 10)]
    entries = np.r_[np.full(10, -0.05), np.full(80, 0.5)]
    one = study.summarize(
        bases,
        idx,
        5,
        np.ones(len(entries)),
        np.zeros(len(entries), int),
        entries,
        np.ones(len(entries), bool),
    )
    assert one["summary"]["count"] == 90 and one["summary"]["days"] == 11
    assert one["summary"]["excess"] == pytest.approx(-0.05)
    assert one["summary"]["beat"] == pytest.approx(1 / 11)


def test_recheck_wont_publish_mixed_snapshots_or_replace_results_on_cancel(store, monkeypatch):
    class FixedTime(datetime):
        @classmethod
        def now(cls, tz=None):
            return NOW.astimezone(tz)

    monkeypatch.setattr(study, "datetime", FixedTime)
    state, _, _ = seed(store)
    sheet(store, [filing()])
    tape_db = Store(store.root / "history")
    library.run(store, state, "filing_study", 0, Client(), lambda *args: None)
    current = store.get(study.KEY, "cn")

    def stop():
        raise Cancelled()

    with pytest.raises(Cancelled):
        study.compute(store, tape_db, "cn", now=NOW, check=stop)
    with pytest.raises(FeedError, match="更新"):
        study.compute(
            store, tape_db, "cn", now=NOW, notify=lambda *args: sheet(store, [], "2026-11-22")
        )
    assert store.get(study.KEY, "cn") == current
    assert study.read(store, dict(state, asOf="2026-11-23"))["report"] is None


def test_capture_stamped_before_first_close_counted_separately(store):
    state, idx, _ = seed(store)
    at = datetime.fromisoformat("2026-11-23T09:21:00+08:00")
    sheet(store, [filing(seen=at), filing(2, seen=NOW)])
    _, stats = study.observations(store, state, idx, study.inventory(store, "cn", NOW), NOW)
    assert stats["available"] == 2 and stats["late"] == 1
