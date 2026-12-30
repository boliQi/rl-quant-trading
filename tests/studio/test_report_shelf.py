from __future__ import annotations

import json
from pathlib import Path

import pytest

from rl_quant_trading.studio import report_shelf as reports

CN = {
    "day": "2026-01-05",
    "title": "日线比对",
    "topic": "data",
    "markets": ["cn"],
    "periods": ["5", "63"],
    "stage": "interim",
    "question": "开盘价格是否一致？",
    "finding": "有一笔冲突。",
    "limit": "仅比较演示数据。",
}


@pytest.fixture
def library(store, tmp_path, monkeypatch):
    folder = tmp_path / "output"
    folder.mkdir()
    monkeypatch.setattr(reports, "OUTPUT", folder)
    opened = []
    monkeypatch.setattr(reports.os, "startfile", opened.append, raising=False)
    report = folder / "知衡投研-日线比对-20260105.html"
    report.write_bytes(b"<p>demo</p>")
    return store.root, report, opened


def request(root, operation, index=0):
    item = reports.shelf(root)["reports"][index]
    return {"id": item["id"], "operation": operation}


def test_list_is_opt_in_and_does_not_read_pages_on_navigation(library, monkeypatch):
    root, path, opened = library
    assert reports.shelf(root)["reports"] == []
    more = dict(CN, topic="overview", title="总览")
    old = dict(more, day="2025-12-31")
    for date in ("20260105", "20251231"):
        (path.parent / f"知衡投研-总览-{date}.html").write_bytes(b"review")
    path.with_suffix(".zip").write_bytes(b"example bundle")
    assert reports.register(root, [old, CN, more]) == 3
    monkeypatch.setattr(reports, "_fingerprint", lambda p: pytest.fail("unnecessary read"))
    data = reports.shelf(root)
    assert data["canOpen"]
    items = data["reports"]
    assert [r["topic"] for r in items] == ["overview", "data", "overview"]
    assert items[1]["page"] == {"state": "present", "size": path.stat().st_size}
    assert items[0]["bundle"] is None and items[1]["bundle"]["state"] == "present"
    assert str(root) not in str(data) and "demo" not in str(data) and not opened


def test_switch_of_bytes_or_description_requires_new_selection(library):
    root, path, opened = library
    reports.register(root, [CN])
    original = request(root, "open")
    assert reports.action(root, original) == {"opened": True}
    assert opened == [str(path)]
    path.write_bytes(b"<p>xxxx</p>")  # same length as the reviewed report
    with pytest.raises(ValueError, match="内容已变化"):
        reports.action(root, original)
    check = reports.action(root, request(root, "verify"))
    assert check["page"]["state"] == "changed" and check["bundle"] is None
    reports.register(root, [CN])
    with pytest.raises(ValueError, match="已更新"):
        reports.action(root, original)
    key = request(root, "open")
    reports.register(root, [dict(CN, finding="补充结果")])
    with pytest.raises(ValueError, match="已更新"):
        reports.action(root, key)
    assert opened == [str(path)]


def test_zip_and_page_are_checked_separately_and_folder_is_fixed(library):
    root, path, opened = library
    bundle = path.with_suffix(".zip")
    bundle.write_bytes(b"example")
    reports.register(root, [CN])
    assert reports.action(root, request(root, "verify"))["bundle"]["state"] == "verified"
    bundle.write_bytes(b"other")
    checked = reports.action(root, request(root, "verify"))
    assert checked["page"]["state"] == "verified" and checked["bundle"]["state"] == "changed"
    assert not opened
    bundle.unlink()
    path.unlink()
    row = reports.shelf(root)["reports"][0]
    assert row["page"]["state"] == row["bundle"]["state"] == "missing"
    with pytest.raises(ValueError):
        reports.action(root, request(root, "open"))
    reports.action(root, request(root, "folder"))
    assert opened == [str(path.parent)]


@pytest.mark.parametrize(
    "changes",
    [
        {"title": "../not-allowed"},
        {"title": "file.html"},
        {"title": r"data\file"},
        {"title": "test:one"},
        {"day": "2026-02-29"},
        {"markets": ["cn", "cn"]},
        {"periods": []},
        {"topic": "other"},
        {"question": "bad\ntext"},
        {"finding": "a" * 281},
        {"file": "unused.html"},
        {"stage": "unknown"},
    ],
)
def test_invalid_description_never_replaces_previous_index(library, changes):
    root, _, opened = library
    reports.register(root, [CN])
    before = (root / reports.INDEX).read_bytes()
    with pytest.raises(ValueError):
        reports.register(root, [CN, {**CN, **changes}])
    assert before == (root / reports.INDEX).read_bytes() and not opened


def test_duplicate_and_damaged_index(library):
    root, _, opened = library
    with pytest.raises(ValueError):
        reports.register(root, [CN, CN])
    reports.register(root, [CN])
    old = request(root, "open")
    index = root / reports.INDEX
    rows = json.loads(index.read_bytes())
    rows[0]["info"]["title"] = "/abs"
    for value in [rows, [{"info": CN}], False, None, {"page": "private"}]:
        index.write_text(json.dumps(value), encoding="utf-8")
        with pytest.raises(ValueError):
            reports.action(root, old)
    index.write_bytes(b"bad")
    with pytest.raises(ValueError):
        reports.shelf(root)
    assert not opened


def test_no_path_or_arbitrary_operation_from_desktop(library):
    root, _, opened = library
    reports.register(root, [CN])
    ok = request(root, "open")
    for bad in [
        {"operation": "download"},
        {"id": []},
        {"file": "other.html"},
        {"operation": "zip"},
        {"id": "../output"},
        {"operation": False},
    ]:
        with pytest.raises(ValueError):
            reports.action(root, {**ok, **bad})
    assert not opened


def test_cannot_follow_file_links(library):
    root, path, opened = library
    reports.register(root, [CN])
    trusted = request(root, "open")
    other = path.with_name("different.html")
    path.replace(other)
    try:
        path.symlink_to(other)
    except OSError:
        try:
            path.hardlink_to(other)
        except OSError:
            pytest.skip("No local links available")
    assert reports.shelf(root)["reports"][0]["page"]["state"] == "unavailable"
    with pytest.raises(ValueError):
        reports.action(root, trusted)
    assert not opened


def test_local_only_open_and_size_bounds(library, monkeypatch):
    root, path, opened = library
    reports.register(root, [CN])
    monkeypatch.delattr(reports.os, "startfile")
    assert not reports.shelf(root)["canOpen"]
    with pytest.raises(ValueError, match="手动查看"):
        reports.action(root, request(root, "open"))
    monkeypatch.setattr(reports, "MAX_FILE", 4)
    with pytest.raises(ValueError):
        reports.register(root, [CN])
    assert not opened and path.exists()


def test_register_from_utf8_metadata(library, monkeypatch):
    root, _, _ = library
    source = Path(root).parent / "description.json"
    source.write_text(json.dumps([CN], ensure_ascii=False), encoding="utf-8-sig")
    monkeypatch.setattr("sys.argv", ["report_shelf", str(source), "--data", str(root)])
    reports.main()
    assert reports.shelf(root)["reports"][0]["question"] == CN["question"]
