"""Local cross-market watch groups, with an explicit preview before batch changes."""

from __future__ import annotations

from collections import defaultdict
import re
from unicodedata import normalize
from uuid import uuid4

from .markets import MARKETS, stamp

LIMIT = 200


def summary(db):
    with db.db() as con:
        con.execute("BEGIN")
        members = defaultdict(list)
        for key, m, s in con.execute(
            "SELECT folder,market,symbol FROM watch_member ORDER BY folder"
        ):
            members[m, s].append(key)
        rows = [
            {**dict(r), "groups": members[r["market"], r["symbol"]]}
            for r in con.execute("SELECT * FROM watching ORDER BY created DESC,market,symbol")
        ]
        groups = [dict(r) for r in con.execute("SELECT * FROM watch_group ORDER BY rowid")]
    return rows, groups


def aliases(m, code):
    """No issuer-name guessing. Five digits mean HK, six digits mainland."""
    key = code.upper()
    yield key
    if m == "cn" and (match := re.fullmatch(r"(\d{6})\.(SH|SZ|BJ)", key)):
        n, exchange = match.groups()
        yield n
        yield exchange + n
        yield exchange + "." + n
        if exchange == "SH":
            yield n + ".SS"
    if m == "hk" and (match := re.fullmatch(r"(\d{1,5})\.HK", key)):
        n = int(match[1])
        yield f"{n:05d}"
        for width in (1, 4, 5):
            number = str(n).zfill(width)
            yield number + ".HK"
            yield "HK" + number
            yield "HK." + number
    if m == "us":
        yield "US." + key
        yield key.replace(".", "-")


def preview(workspace, text):
    if not isinstance(text, str) or len(text) > 5000:
        raise ValueError("一次可粘贴最多 5,000 个字符")
    entries = [t for t in re.split(r"[\s,、;]+", normalize("NFKC", text).upper()) if t]
    if not 0 < len(entries) <= LIMIT:
        raise ValueError(f"一次可核对 1 至 {LIMIT} 个代码")
    directory = defaultdict(set)
    data = {}
    for m in MARKETS:
        snap = workspace.state(m, required=False)
        if snap:
            data[m] = snap
            for code in snap["rows"]:
                for name in aliases(m, code):
                    directory[name].add((m, code))
    found, issues, seen = [], [], set()
    for token in entries:
        matches = directory.get(token, ())
        if len(matches) != 1:
            issues.append(
                {"token": token[:40], "reason": "代码不唯一" if matches else "名录未匹配"}
            )
            continue
        m, code = next(iter(matches))
        if (m, code) in seen:
            continue
        seen.add((m, code))
        snap = data[m]
        found.append(
            {
                "market": m,
                "symbol": code,
                "name": snap["rows"][code]["name"],
                "snapshot": snap["id"],
            }
        )
    return {"items": found, "issues": issues, "duplicates": len(entries) - len(issues) - len(found)}


def _target(workspace, raw):
    if not isinstance(raw, list) or not 0 < len(raw) <= LIMIT:
        raise ValueError(f"请选择 1 至 {LIMIT} 只股票")
    current, selected = {}, {}
    for entry in raw:
        if not isinstance(entry, dict):
            raise ValueError("请核对自选代码")
        m, s, version = entry.get("market"), entry.get("symbol"), entry.get("snapshot")
        if not isinstance(m, str) or m not in MARKETS or not isinstance(s, str):
            raise ValueError("请核对自选市场和代码")
        if m not in current:
            current[m] = workspace.state(m)
        if type(version) is not int or version != current[m]["id"] or s not in current[m]["rows"]:
            raise ValueError("名录或代码已变更，请重新核对")
        selected[m, s] = version
    return selected


def _name(con, name, exempt=""):
    if not isinstance(name, str):
        raise ValueError("请输入分组名称")
    value = normalize("NFKC", name).strip()
    if not 0 < len(value) <= 24 or not value.isprintable() or value in {"未分组", "全部分组"}:
        raise ValueError("请输入 1 至 24 个字的有效分组名")
    if any(
        r[0].casefold() == value.casefold()
        for r in con.execute("SELECT name FROM watch_group WHERE id<>?", (exempt,))
    ):
        raise ValueError("分组已存在，请选择现有分组或更名")
    return value


def change(workspace, data):
    op = data.get("op")
    folder = data.get("id", "")
    if (
        op not in ("add", "detach", "rename", "remove")
        or not isinstance(folder, str)
        or (not folder and op != "add")
    ):
        raise ValueError("请核对自选分组操作")
    selected = _target(workspace, data.get("items")) if op in ("add", "detach") else {}
    now = stamp()
    with workspace.db.db() as con:
        con.execute("BEGIN IMMEDIATE")
        for m, version in {(m, v) for (m, _), v in selected.items()}:
            row = con.execute("SELECT MAX(id) FROM snapshots WHERE market=?", (m,)).fetchone()
            if not row or row[0] != version:
                raise ValueError("行情已更新，请重新核对")
        if folder:
            row = con.execute("SELECT version FROM watch_group WHERE id=?", (folder,)).fetchone()
            if not row or row[0] != data.get("version"):
                raise ValueError("分组已更新，请重新打开后操作")
        if op == "remove":
            con.execute("DELETE FROM watch_member WHERE folder=?", (folder,))
            con.execute("DELETE FROM watch_group WHERE id=?", (folder,))
            return
        if op == "rename":
            con.execute(
                "UPDATE watch_group SET name=?,version=? WHERE id=?",
                (_name(con, data.get("name"), folder), uuid4().hex, folder),
            )
            return
        if "name" in data:
            if folder or op != "add":
                raise ValueError("请只指定一个目标分组")
            folder = uuid4().hex
            con.execute(
                "INSERT INTO watch_group VALUES(?,?,?)",
                (folder, _name(con, data["name"]), uuid4().hex),
            )
        if op == "add":
            con.executemany(
                "INSERT OR IGNORE INTO watching VALUES(?,?,?,?,?)",
                [(m, s, now, now, "") for m, s in selected],
            )
        if folder:
            cmd = (
                "INSERT OR IGNORE INTO watch_member VALUES(?,?,?)"
                if op == "add"
                else "DELETE FROM watch_member WHERE folder=? AND market=? AND symbol=?"
            )
            con.executemany(cmd, [(folder, m, s) for m, s in selected])
            con.execute("UPDATE watch_group SET version=? WHERE id=?", (uuid4().hex, folder))
