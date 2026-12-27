from datetime import date, datetime, timedelta, timezone

import pytest

from rl_quant_trading.studio import bulletins, notice_history as nh
from rl_quant_trading.studio.store import Store

NOW = datetime(2023, 7, 7, 9, tzinfo=timezone.utc)
STATE = {
    "market": "cn",
    "rows": {
        "600001.SH": {"name": "新名称", "listed": "2019-03-11"},
        "000002.SZ": {"name": "第二"},
    },
}


def part(count=2, *, day="2023-05-01", displayed="2023-05-08", when=NOW):
    items = []
    for index in range(count):
        obj = {
            "codes": [
                {"ann_type": "A", "stock_code": "600001", "short_name": "旧称", "inner_code": "123"}
            ],
            "columns": [{"column_name": "业绩预告"}],
            "title": "立案调查和风险提示" if index == 1 else "季度业绩同比上涨 10%",
            "display_time": displayed + " 16:00:00:100",
            "notice_date": day + " 00:00:00",
            "art_code": "AN20230501" + str(index),
        }
        assert not list(bulletins.parse(obj, "cn", {"600001": "600001.SH"}, NOW))
        item = next(bulletins.parse(obj, "cn", {"600001": "600001.SH"}, NOW, retained_days=180))
        item["observed"] = when.isoformat()
        items.append(item)
    return dict(data=items, total=count, raw=count, truncated=False, fetched=when.isoformat())


def check(db, q=None, now=NOW):
    return nh.search(db, STATE, q or {}, now=now)


def test_filing_history_is_not_a_backdated_signal(tmp_path):
    db = Store(tmp_path)
    db.put(nh.KIND, "cn", part(), "2023-05-01")
    assert nh.sync_index(db, "cn") == 1
    assert nh.sync_index(db, "cn") == 0
    assert check(db, now=NOW - timedelta(seconds=5))["total"] == 0
    assert check(db, {"end": "2023-05-07"})["total"] == 0
    r = check(db, {"start": "2023-05-08", "end": "2023-05-08"})
    assert r["total"] == 2
    item = r["items"][0]
    assert item["displayed"].startswith("2023-05-08") and item["noticeDay"] == "2023-05-01"
    assert item["issuer"] == "旧称" and item["name"] == "新名称"
    assert check(db, {"q": "新名"})["total"] == 2
    assert check(db, {"q": "旧称"})["total"] == 2
    assert check(db, {"q": "%"})["total"] == 1
    assert check(db, {"q": "_"})["total"] == 0
    assert check(db, {"q": "' OR 1=1 --"})["total"] == 0
    assert check(db, {"focus": "watch"})["total"] == 0
    db.watch("cn", "600001.SH", True)
    assert check(db, {"focus": "watch"})["total"] == 2
    assert check(db, {"focus": "hold"})["total"] == 1
    assert check(db, {"section": "业绩与财报"})["total"] == 1
    assert check(db, {"symbol": "000002.SZ"})["total"] == 0
    assert not nh.status(db, "hk")


def test_interrupted_reindex_resumes_without_losing_completed_days(tmp_path):
    db = Store(tmp_path)
    for i in range(3):
        day = f"2023-05-0{i + 1}"
        db.put(nh.KIND, "cn", part(day=day), day)
    remaining = iter([1, 2])
    with pytest.raises(StopIteration):
        nh.sync_index(db, "cn", check=lambda: next(remaining))
    assert nh.status(db, "cn")["days"] == 2
    assert nh.sync_index(db, "cn") == 1
    assert nh.status(db, "cn")["days"] == 3
    assert nh.sync_index(db, "cn") == 0


def test_large_name_set_and_single_pass_keyword_page_keep_same_sort_order(tmp_path):
    db = Store(tmp_path)
    nh.save_day(db, "cn", "2023-05-01", part(nh.PAGE + 5))
    rows = {**STATE["rows"], **{str(i): {"name": "新名称"} for i in range(440)}}
    names = nh.search(db, {"market": "cn", "rows": rows}, {"q": "新名称", "page": 11}, now=NOW)
    assert names == check(db, {"page": 2})
    assert names["total"] == nh.PAGE + 5 and len(names["items"]) == 5
    assert check(db, {"q": "an2023", "page": 2}) == names
    assert check(db, {"q": "600001"}) == check(db, {"symbol": "600001.SH"})
    assert check(db, {"q": "%!_", "page": 12})["page"] == 1
    assert check(db, {"q": "称", "page": 2}) == names


def test_do_not_mix_tickers_ids_or_mismatched_days(tmp_path):
    db = Store(tmp_path)
    sheet = part(6)
    for item, patch in zip(
        sheet["data"],
        [
            {"filingId": "AN2"},
            {"url": "https://example.com"},
            {"symbol": "000002.SZ"},
            {"noticeDay": "2023-05-08"},
            {"observed": "2022-01-01T01:03:45+08:00"},
        ],
    ):
        item.update(patch)
    nh.save_day(db, "cn", "2023-05-01", sheet)
    r = check(db)
    assert r["total"] == 1 and r["archive"]["partial"] == 1
    assert not nh.save_day(db, "cn", "2023-05-01", part(3, when=NOW - timedelta(hours=1)))


def test_chart_only_links_follow_actual_timestamps_and_listing(tmp_path):
    db = Store(tmp_path)
    nh.save_day(db, "cn", "2023-05-01", part())
    row = {"symbol": "600001.SH", "listed": "2019-09-18"}
    assert not nh.chart_links(db, "cn", row, NOW - timedelta(seconds=2))
    marks = nh.chart_links(db, "cn", row, NOW)
    assert len(marks) == 2 and all(v["displayed"].startswith("2023-05-08") for v in marks)
    assert not nh.chart_links(db, "cn", {**row, "listed": "2023-05-03"}, NOW)
    assert not nh.chart_links(db, "cn", row, NOW + timedelta(days=370))


def test_same_day_similar_titles_are_distinct_documents(tmp_path):
    db = Store(tmp_path)
    nh.save_day(db, "cn", "2023-05-01", part(nh.PAGE + 3))
    r = check(db, {"page": 3})
    assert r["page"] == 2 and len(r["items"]) == 3
    assert not set(x["number"] for x in check(db)["items"]) & {x["number"] for x in r["items"]}
    nh.save_day(db, "cn", "2023-05-03", part(0, day="2023-05-03"))
    assert nh.status(db, "cn")["missing"] == 1


@pytest.mark.parametrize(
    "query",
    [
        {"symbol": "bad"},
        {"q": "A" * 81},
        {"focus": "invalid"},
        {"start": "2020-07-01", "end": "2020-01-01"},
        {"start": "2023-02-30"},
        {"page": "foo"},
        {"section": "fake"},
    ],
)
def test_validate_filing_queries(tmp_path, query):
    with pytest.raises(ValueError):
        check(Store(tmp_path), query)


def test_history_capture_resumes_without_repeating_requests(tmp_path, monkeypatch):
    db = Store(tmp_path)
    db.publish(dict(STATE, asOf="2023-07-07", created=NOW.isoformat(), mode="cached"), [])
    calls = []

    def day(*args, **kwargs):
        calls.append(args[4])
        return part(0)

    monkeypatch.setattr(bulletins, "get_day", day)
    for _ in range(2):
        nh.capture(db, db, nh.Client(), ["cn"], date(2023, 5, 8), 2)
    assert calls == [date(2023, 5, 8), date(2023, 5, 7)]


class NoticePages:
    def __init__(self, count, *, mismatch=False, duplicate=False):
        self.count = count
        self.calls = []
        self.mismatch = mismatch
        self.duplicate = duplicate

    def json(self, _, params, **kwargs):
        i = params["page_index"]
        size = params["page_size"]
        self.calls.append(i)
        n = self.count + int(self.mismatch and i > 1)
        start = (i - 1) * size
        rows = [
            {
                "art_code": f"AN{1 if self.duplicate and j == 100 else j}",
                "notice_date": params["begin_time"],
            }
            for j in range(start, min(n, start + size))
        ]
        return {"data": {"total_hits": n, "page_index": i, "list": rows}}


def test_peak_reporting_day_and_bounded_partial_page():
    day = date(2023, 7, 6)
    client = NoticePages(26450)
    all_rows = bulletins.get_day(client, "cn", {}, NOW, day)
    assert all_rows["raw"] == all_rows["total"] == 26450
    assert not all_rows["truncated"]
    assert client.calls == list(range(1, 266))
    subset = bulletins.get_day(NoticePages(26450), "cn", {}, NOW, day, page_limit=120)
    assert subset["truncated"] and subset["raw"] == 12000
    with pytest.raises(nh.FeedError):
        bulletins.check_coverage(all_rows, subset)
    bulletins.check_coverage(subset, all_rows)
    with pytest.raises(ValueError):
        bulletins.get_day(client, "cn", {}, NOW, day, page_limit=0)


def test_total_changed_mid_download_or_duplicate_is_not_complete():
    day = date(2023, 7, 6)
    for client in [NoticePages(107, mismatch=True), NoticePages(107, duplicate=True)]:
        piece = bulletins.get_day(client, "cn", {}, NOW, day)
        assert piece["truncated"]
        with pytest.raises(nh.FeedError):
            bulletins.check_coverage({"raw": piece["raw"], "truncated": False}, piece)
    assert not bulletins.get_day(NoticePages(0), "hk", {}, NOW, day)["truncated"]


def test_recover_partial_even_when_recently_cached(tmp_path, monkeypatch):
    db = Store(tmp_path)
    db.publish(dict(STATE, asOf="2023-07-07", created=NOW.isoformat(), mode="cached"), [])
    day = date(2023, 5, 1)
    db.put(nh.KIND, "cn", {**part(1), "total": 2, "truncated": True}, str(day))
    assert nh.capture(db, db, nh.Client(), ["cn"], day, 1) == {"cached": 1}

    def fetch(*args, **kwargs):
        assert kwargs["page_limit"] >= 265
        return part(2, when=NOW + timedelta(minutes=1))

    monkeypatch.setattr(bulletins, "get_day", fetch)
    result = nh.capture(db, db, nh.Client(), ["cn"], day, 1, retry=True)
    assert result["raw"] == 2 and result["partial"] == 0
    assert nh.sync_index(db, "cn") == 1
    assert db.get(nh.KIND, "cn", str(day))["raw"] == 2


def test_completed_days_flushed_on_malformed_input_and_recheck_is_idempotent(tmp_path):
    db = Store(tmp_path)
    for i in range(1, 5):
        day = f"2023-05-0{i}"
        packet = part(day=day)
        if i == 2:
            packet["fetched"] = "2023-07-07T09:00:00"
        db.put(nh.KIND, "cn", packet, day)
    with pytest.raises(ValueError, match="时区"):
        nh.sync_index(db, "cn")
    assert nh.status(db, "cn")["days"] == 2
    db.put(nh.KIND, "cn", part(day="2023-05-02"), "2023-05-02")
    assert nh.sync_index(db, "cn") == 2
    assert nh.status(db, "cn")["days"] == 4
    assert nh.sync_index(db, "cn") == 0


def test_bounded_commits_and_concurrent_newer_capture_wins(tmp_path, monkeypatch):
    db = Store(tmp_path)
    for i in range(1, 29):
        day = f"2023-05-{i:02d}"
        db.put(nh.KIND, "cn", part(0, day=day), day)
    updates = []
    original = nh._commit

    def record(con, m, pending):
        if pending:
            updates.append(len(pending))
        return original(con, m, pending)

    def publish():
        if not updates:
            nh.save_day(
                db, "cn", "2023-05-28", part(1, day="2023-05-28", when=NOW + timedelta(seconds=1))
            )
            updates.clear()
            updates.append(0)

    monkeypatch.setattr(nh, "_commit", record)
    assert nh.sync_index(db, "cn", check=publish) == 27
    assert updates == [0, 12, 12, 4]
    assert nh.status(db, "cn")["days"] == 28
    assert check(db, now=NOW + timedelta(seconds=2))["total"] == 1


@pytest.mark.parametrize(
    "changed", [None, "published", "title", "category", "issuerName", "securityId", "filingId"]
)
def test_daily_rechecks_preserve_only_the_first_matching_headline_version(tmp_path, changed):
    db = Store(tmp_path)
    later = NOW + timedelta(hours=12)
    day = "2023-05-01"
    original = part()
    newer = part(when=later)
    if changed:
        newer["data"][0][changed] = (
            "2023-05-09T00:20:00+08:00" if changed == "published" else "changed"
        )
    bulletins.prepare_day(original, newer)
    assert newer["fetched"] == later.isoformat()
    assert newer["data"][1]["observed"] == NOW.isoformat()
    assert newer["data"][0]["observed"] == (later if changed else NOW).isoformat()
    if changed not in ("filingId",):
        assert nh.save_day(db, "cn", day, original)
        assert nh.save_day(db, "cn", day, newer)
        assert check(db, now=NOW)["total"] == (1 if changed else 2)
        assert nh.status(db, "cn")["fetched"] == later.isoformat()


@pytest.mark.parametrize(
    "bad", ["1999-05-08T03:09:00+00:00", "zzz", "2023-07-08T23:00:00+00:00", "2023-07-06T00:00:00"]
)
def test_invalid_old_stamp_never_backdates_a_new_headline(bad):
    packet = part()
    packet["data"][0]["observed"] = bad
    new = part(when=NOW + timedelta(days=2))
    bulletins.prepare_day(packet, new)
    assert new["data"][0]["observed"] == new["fetched"]
