"""Manually acquire or import fixed, verifiable public research snapshots.

The normal application and daily refresh never download these multi-GB files.
A local import does not perform any network I/O. Keep downloaded data private.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import time

from . import cn_archive, hk_archive, sec_archive
from .evidence_archive import (
    CN_ZIP,
    HK_TABLE,
    SEC_FOLDERS,
    SEC_MIRROR,
    SEC_REVISION,
    check_file,
    sec_manifest,
)
from .net import Client, FeedError, _research_session
from .store import Store

ARCHIVES = {
    "cn": (
        "joshuaxql/qlib_data",
        "ee0fa6b2299cb5e927d2df491888c84f6c9c027a",
        "cn_data.zip",
        883089271,
        CN_ZIP,
    ),
    "hk": (
        "AlphaDojo/dojo_fin_indicators",
        "b03d4c71b74f3a96414edbf8d571a7ab8314a8eb",
        "data.parquet",
        118487542,
        HK_TABLE,
    ),
}
CATALOG = "files-economic-data.json"


def sec_index(base: Path, *, fetch: bool):
    """Obtain the file list once. An unverified path can never reach the downloader."""
    path = base / CATALOG
    if path.is_file():
        files = json.loads(path.read_text("utf-8"))["files"]
        sec_manifest(files)
        return files
    if not fetch:
        raise ValueError(f"缺少 {path}，请先获取固定版本清单")
    client = Client()
    files = {}
    for folder in SEC_FOLDERS:
        url = f"https://huggingface.co/api/datasets/{SEC_MIRROR}/tree/{SEC_REVISION}/{folder}"
        for row in client.json(url, gap=2, timeout=30):
            if row["type"] == "file":
                files[row["path"]] = {"size": row["size"], "sha256": row["lfs"]["oid"]}
    sec_manifest(files)
    base.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as out:
        json.dump({"project": SEC_MIRROR, "revision": SEC_REVISION, "files": files}, out)
    return files


def download(session, path, project, revision, name, size, digest):
    url = f"https://huggingface.co/datasets/{project}/resolve/{revision}/{name}"
    return stream_file(session, path, url, size, digest)


def stream_file(session, path, url, size, digest):
    """Resume a partial file and verify before replacing it. A rerun retries missing files."""
    if path.exists():
        return check_file(path, digest)
    path.parent.mkdir(exist_ok=True, parents=True)
    partial = path.with_suffix(path.suffix + ".part")
    if partial.is_symlink():
        raise ValueError("不支持链接形式的临时文件")
    offset = partial.stat().st_size if partial.exists() else 0
    if offset > size:
        raise ValueError(f"临时文件长度异常 {partial}")
    if offset < size:
        if shutil.disk_usage(path.parent).free < size - offset + 2_000_000_000:
            raise ValueError("可用空间不足，保留已有档案")
        headers = {"Range": f"bytes={offset}-"} if offset else {}
        with session.get(url, stream=True, timeout=(10, 70), headers=headers) as response:
            if response.status_code not in (200, 206):
                raise FeedError(f"档案请求失败 HTTP {response.status_code}，本轮已停止")
            if response.status_code == 206:
                if not response.headers.get("Content-Range", "").startswith(f"bytes {offset}-"):
                    raise FeedError("无法核对续传位置")
            else:
                offset = 0
            with partial.open("ab" if offset else "wb") as out:
                for buf in response.iter_content(512 * 1024):
                    if out.tell() + len(buf) > size:
                        raise FeedError("档案分段超出预期")
                    out.write(buf)
    if partial.stat().st_size != size:
        raise FeedError("档案暂未下载完整，可稍后继续")
    check_file(partial, digest)
    partial.replace(path)
    return path


def acquire(base, sources, log=print):
    """Download only the requested datasets, using the pinned SEC index for US."""
    with _research_session() as session:
        last = None

        def fetch(project, revision, name, size, sha):
            nonlocal last
            path = base / project.split("/")[1] / name
            if path.is_file():
                if path.stat().st_size != size:
                    raise ValueError(f"档案大小异常 {path.name}")
                # Each file is hashed again by its importer before use.
                return
            if last is not None:
                time.sleep(max(0, last + 2.6 - time.monotonic()))
            log(name, size)
            download(session, path, project, revision, name, size, sha)
            last = time.monotonic()

        for market in ARCHIVES:
            if market in sources:
                fetch(*ARCHIVES[market])
        if sources & {"us", "form4"}:
            files = sec_index(base, fetch=True)
            for name, (size, sha) in sorted(sec_manifest(files).items()):
                if (
                    name.startswith("sec/submissions/")
                    or ("us" in sources and name.startswith("sec/financial_statements/"))
                    or ("form4" in sources and name.startswith("sec/insider_transactions/"))
                ):
                    fetch(SEC_MIRROR, SEC_REVISION, name, size, sha)


def import_source(workspace, tape, base, source, log=print):
    market = "us" if source == "form4" else source
    state = workspace.latest(market)
    if not state:
        raise ValueError(f"请先更新 {market} 的行情库")
    if source in ARCHIVES:
        project, _, name, _, _ = ARCHIVES[source]
        path = base / project.split("/")[1] / name
        if source == "cn":
            return cn_archive.import_data(tape, path, state, progress=log)
        return hk_archive.import_data(workspace, tape, path, state)
    files = sec_index(base, fetch=False)
    stats = sec_archive.Archive(base / "economic-data", files).import_data(
        tape, state, form4=source == "form4", progress=log
    )
    if source == "form4":
        from datetime import date

        from .disclosures import index_filings

        count = index_filings(workspace, tape, state["rows"], date.fromisoformat(state["asOf"]))
        log("Form 4 披露日索引", count)
    return stats


def main():
    cli = argparse.ArgumentParser(description="导入固定版本的历史披露数据，默认离线")
    cli.add_argument("--root", type=Path, default=Path("data/studio"))
    cli.add_argument("--folder", type=Path, help="档案目录，默认位于本机工作区 archives 下")
    cli.add_argument("--sources", nargs="+", choices=("cn", "hk", "us", "form4"), required=True)
    cli.add_argument("--fetch", action="store_true", help="先联网下载缺失档案，全部约 4.4 GB")
    args = cli.parse_args()

    def log(*args):
        print(*args, flush=True)

    workspace = Store(args.root)
    tape = Store(args.root / "history")
    base = args.folder or args.root / "archives"
    sources = list(dict.fromkeys(args.sources))
    for source in sources:
        market = "us" if source == "form4" else source
        if not workspace.latest(market, version_only=True):
            cli.error(f"请先更新 {market} 的行情库")
    if args.fetch:
        acquire(base, set(sources), log)
    for source in sources:
        log(source, import_source(workspace, tape, base, source, log))


if __name__ == "__main__":
    main()
