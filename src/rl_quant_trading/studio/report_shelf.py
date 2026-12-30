"""Opt-in index of reviewed local research. Never serve HTML through the desktop API."""

from __future__ import annotations

import argparse
from datetime import date
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import tempfile

ROOT = Path(__file__).resolve().parents[3]
OUTPUT = ROOT / "output"
INDEX = "research-shelf.json"
MAX_INDEX = 1_048_576
MAX_FILE = 128 * 1024**2
TOPICS = ("overview", "signal", "risk", "data")
FIELDS = {"day", "title", "question", "finding", "limit", "topic", "markets", "periods", "stage"}
INVALID = "报告目录格式有误，请重新登记本机报告"


def _text(value, length):
    return (
        isinstance(value, str)
        and 0 < len(value) <= length
        and value.strip() == value
        and value.isprintable()
    )


def _selection(values, allowed):
    return (
        isinstance(values, list)
        and 0 < len(values) <= len(allowed)
        and all(value in allowed for value in values)
        and len(set(values)) == len(values)
    )


def _name(row):
    if not (
        isinstance(row, dict)
        and row.keys() == FIELDS
        and _text(row["title"], 32)
        and re.fullmatch(r"[0-9A-Za-z\u4e00-\u9fff]+", row["title"])
        and _text(row["day"], 10)
        and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", row["day"])
        and _text(row["question"], 80)
        and _text(row["finding"], 280)
        and _text(row["limit"], 200)
        and row["topic"] in TOPICS
        and row["stage"] in ("snapshot", "interim")
        and _selection(row["markets"], ("cn", "hk", "us"))
        and _selection(row["periods"], ("5", "63"))
    ):
        raise ValueError(INVALID)
    try:
        day = date.fromisoformat(row["day"])
    except ValueError:
        raise ValueError(INVALID) from None
    return f"知衡投研-{row['title']}-{day:%Y%m%d}"


def _regular(path, max_bytes):
    """Exclude links, junctions, special files and unexpectedly large data."""
    info = path.lstat()
    if (
        not stat.S_ISREG(info.st_mode)
        or info.st_nlink != 1
        or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
        or not 0 < info.st_size <= max_bytes
    ):
        raise ValueError("报告文件不可用或超过大小限制")
    return info


def _check_folder():
    if str(OUTPUT).startswith(("\\\\", "//")):
        raise ValueError("仅支持项目本机的报告目录")
    info = OUTPUT.lstat()
    if not stat.S_ISDIR(info.st_mode) or (
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    ):
        raise ValueError("本机报告目录不可用")


def _fingerprint(path):
    _check_folder()
    before = _regular(path, MAX_FILE)
    with path.open("rb") as stream:
        if not os.path.samestat(before, os.fstat(stream.fileno())):
            raise ValueError("报告文件已变化，请重新核对")
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    after = _regular(path, MAX_FILE)
    if (
        not os.path.samestat(before, after)
        or before.st_size != after.st_size
        or before.st_mtime_ns != after.st_mtime_ns
    ):
        raise ValueError("报告文件已变化，请重新核对")
    return {"bytes": before.st_size, "sha256": digest}


def _encoded(data):
    return json.dumps(
        data, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    ).encode()


def _valid_stamp(value):
    return (
        isinstance(value, dict)
        and value.keys() == {"bytes", "sha256"}
        and type(value["bytes"]) is int
        and 0 < value["bytes"] <= MAX_FILE
        and _text(value["sha256"], 64)
        and re.fullmatch(r"[a-f0-9]{64}", value["sha256"])
    )


def _entries(values):
    if not isinstance(values, list) or len(values) > 200:
        raise ValueError(INVALID)
    items = {}
    names = set()
    for row in values:
        if not (
            isinstance(row, dict)
            and row.keys() == {"info", "page", "bundle"}
            and _valid_stamp(row["page"])
            and (row["bundle"] is None or _valid_stamp(row["bundle"]))
        ):
            raise ValueError(INVALID)
        stem = _name(row["info"])
        key = stem.casefold()
        if key in names:
            raise ValueError("报告的日期和名称重复")
        names.add(key)
        identifier = hashlib.sha256(_encoded(row)).hexdigest()
        items[identifier] = (stem, row)
    return items


def register(data: Path, descriptions):
    """Command-line operation only. Replace the index after checking every supplied file."""
    if not isinstance(descriptions, list) or not 1 <= len(descriptions) <= 200:
        raise ValueError(INVALID)
    entries = []
    for info in descriptions:
        stem = _name(info)
        page = _fingerprint(OUTPUT / (stem + ".html"))
        try:
            bundle = _fingerprint(OUTPUT / (stem + ".zip"))
        except FileNotFoundError:
            bundle = None
        entries.append({"info": info, "page": page, "bundle": bundle})
    _entries(entries)
    encoded = _encoded(entries)
    if len(encoded) > MAX_INDEX:
        raise ValueError(INVALID)
    data.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=data, delete=False) as handle:
        target = Path(handle.name)
        handle.write(encoded)
        handle.flush()
        os.fsync(handle.fileno())
    try:
        target.replace(data / INDEX)
    finally:
        target.unlink(missing_ok=True)
    return len(entries)


def _load(data):
    path = data / INDEX
    try:
        _regular(path, MAX_INDEX)
        return _entries(json.loads(path.read_bytes()))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, RecursionError):
        raise ValueError(INVALID) from None


def _state(stem, ext, reference, *, verify=False):
    if not reference:
        return None
    try:
        _check_folder()
        path = OUTPUT / (stem + ext)
        if _regular(path, MAX_FILE).st_size != reference["bytes"]:
            status = "changed"
        elif verify:
            status = "verified" if _fingerprint(path) == reference else "changed"
        else:
            status = "present"
    except FileNotFoundError:
        status = "missing"
    except (ValueError, OSError):
        status = "unavailable"
    return {"size": reference["bytes"], "state": status}


def shelf(data):
    reports = []
    for key, (stem, row) in _load(data).items():
        reports.append(
            {
                **row["info"],
                "id": key,
                "file": stem + ".html",
                "page": _state(stem, ".html", row["page"]),
                "bundle": _state(stem, ".zip", row["bundle"]),
            }
        )
    reports.sort(key=lambda r: (TOPICS.index(r["topic"]), r["title"]))
    reports.sort(key=lambda r: r["day"], reverse=True)
    return {"reports": reports, "canOpen": hasattr(os, "startfile")}


def action(data, request):
    if not (
        isinstance(request, dict)
        and request.keys() == {"id", "operation"}
        and _text(request["id"], 64)
        and request["operation"] in ("verify", "open", "folder")
    ):
        raise ValueError("报告操作无效")
    entry = _load(data).get(request["id"])
    if entry is None:
        raise ValueError("报告目录已更新，请刷新后重试")
    stem, row = entry
    operation = request["operation"]
    if operation == "verify":
        return {
            "page": _state(stem, ".html", row["page"], verify=True),
            "bundle": _state(stem, ".zip", row["bundle"], verify=True),
        }
    if not hasattr(os, "startfile"):
        raise ValueError("请在项目的 output 目录手动查看报告")
    try:
        _check_folder()
        target = OUTPUT
        if operation == "open":
            target = OUTPUT / (stem + ".html")
            if _fingerprint(target) != row["page"]:
                raise ValueError("报告内容已变化，未打开。请核对文件并重新登记")
        os.startfile(str(target))
    except (OSError, NotImplementedError):
        raise ValueError("无法打开本机报告或目录，请刷新后重试") from None
    return {"opened": True}


def main():
    parser = argparse.ArgumentParser(description="从已审阅的本机报告重新生成目录")
    parser.add_argument("descriptions", type=Path, help="UTF-8 格式的报告说明清单")
    parser.add_argument("--data", type=Path, default=ROOT / "data" / "studio")
    args = parser.parse_args()
    try:
        _regular(args.descriptions, MAX_INDEX)
        descriptions = json.loads(args.descriptions.read_text(encoding="utf-8-sig"))
        count = register(args.data, descriptions)
    except (OSError, ValueError, RecursionError) as exc:
        parser.error(str(exc))
    print(f"已登记 {count} 份本机报告")


if __name__ == "__main__":
    main()
