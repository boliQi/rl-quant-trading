"""Optional source-specific evidence used in paired tests and the F10 reader.

Only normalized public fields reach the local research archive. Reading a stock,
updating current prices or generating a plan never imports a Parquet dependency.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date
import hashlib
import json
from pathlib import Path
import re

from .markets import stamp
from .store import Store, pack, unpack

BOOK = "published_samples_v1"
OWNERSHIP = "form4_public_v1"
CN_ZIP = "50d6fbb35634eb858f0e665e4811cbcbdcaccfba1d1e0084e8b7227deae17757"
HK_TABLE = "b743e0dd5313b6e5afa97afb870c13ce7d853c23fda1cf9aed2de695cc03a76d"
SEC_LOCK = "26b2090ee7f99ffd533bbf28fd584ed760afa398b44cde849fcd8f8763450fe8"
SEC_REVISION = "10990903244941e14a354db9882057f32968a2a7"
SEC_MIRROR = "syncster-data/economic-data"
SEC_FOLDERS = (
    "sec/financial_statements/sub",
    "sec/financial_statements/num",
    "sec/insider_transactions/submission",
    "sec/insider_transactions/nonderiv_trans",
    "sec/submissions/companies",
)
SOURCES = {
    "cn": ("Qlib · 带披露日的 A 股指标", "https://huggingface.co/datasets/joshuaxql/qlib_data"),
    "hk": (
        "AlphaDojo · 港股指标与业绩公告",
        "https://huggingface.co/datasets/AlphaDojo/dojo_fin_indicators",
    ),
    "us": (
        "SEC · 10-Q / 10-K / 20-F / 40-F",
        "https://www.sec.gov/data-research/sec-markets-data/financial-statement-data-sets",
    ),
}
DOCUMENT = "https://www.sec.gov/Archives/edgar/data/"


def check_file(path: Path, digest: str):
    if not path.is_file():
        raise ValueError(f"缺少档案 {path.name}")
    with path.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != digest:
            raise ValueError(f"档案版本或内容不一致 {path.name}")
    return path


def sec_manifest(files):
    """Only accept the pinned list of source paths, expected sizes and SHA-256 hashes."""
    trimmed = {k: [v["size"], v["sha256"]] for k, v in files.items()}
    raw = json.dumps(trimmed, sort_keys=True, separators=(",", ":")).encode()
    if hashlib.sha256(raw).hexdigest() != SEC_LOCK:
        raise ValueError("申报档案清单校验失败")
    return trimmed


def filing_url(cik, number):
    if not re.fullmatch(r"\d{1,10}", str(cik)) or not re.fullmatch(r"\d{10}-\d{2}-\d{6}", number):
        raise ValueError("申报编号格式无效")
    return f"{DOCUMENT}{int(cik)}/{number.replace('-', '')}/{number}-index.html"


def eligible(day, record, listed=""):
    """Validate dates without assigning a release to the last day of a quarter."""
    try:
        period = date.fromisoformat(record["period"])
        public = date.fromisoformat(record["published"])
        visible = max(public, date.fromisoformat(record.get("effective") or record["published"]))
        if listed and period < date.fromisoformat(listed):
            return False
    except (ValueError, TypeError, KeyError):
        return False
    return (public - period).days >= 2 and (visible - period).days < 180 and visible <= day


def save(db: Store, m, rows, *, kind=BOOK, source=None):
    """Atomically replace one independent source. Preserve a wider previously loaded set."""
    today = stamp()
    pending = []
    dates = Counter()
    for symbol, items in rows.items():
        if not items:
            continue
        ordered = sorted(items, key=lambda x: (x["period"], x["published"]))
        dates.update(v["published"] for v in ordered)
        pending.append((kind, m, symbol, today, pack(ordered)))
    total = sum(dates.values())
    if not total:
        raise ValueError("没有有效申报数据")
    summary = {
        "source": source or SOURCES[m][0],
        "records": total,
        "symbols": len(pending),
        "from": min(dates),
        "to": max(dates),
        "built": today,
    }
    pending.append((kind, m, "", today, pack(summary)))
    with db.db() as con:
        con.execute("BEGIN IMMEDIATE")
        old = con.execute(
            "SELECT payload FROM records WHERE kind=? AND market=? AND item=''", (kind, m)
        ).fetchone()
        if old and total < unpack(old[0])["records"] * 0.95:
            raise ValueError("本次有效申报数明显减少，保留前次档案")
        con.execute("DELETE FROM records WHERE kind=? AND market=?", (kind, m))
        con.executemany("INSERT INTO records VALUES(?,?,?,?,?)", pending)
    return summary


def collection(db: Store, m, symbols, *, kind=BOOK):
    wanted = set(symbols)
    with db.db() as con:
        for code, data in con.execute(
            "SELECT item,payload FROM records WHERE kind=? AND market=? AND item<>''", (kind, m)
        ):
            if code in wanted:
                yield code, unpack(data)


def records(db: Store, m, rows, symbols, through):
    for s, items in collection(db, m, symbols):
        issuer = rows.get(s, {})
        for entry in items:
            if not eligible(through, entry, issuer.get("listed")):
                continue
            if m == "us" and issuer.get("cik") and issuer["cik"] != entry["cik"]:
                continue
            yield s, entry


def first_versions(observations):
    """Choose the earliest complete version. Discard conflicting equal-time filings."""
    pending = defaultdict(dict)
    for code, item in observations:
        period = item["period"]
        prior = pending[code].get(period)
        key = item.get("effective") or item["published"]
        if prior is None or key < prior[0]:
            pending[code][period] = (key, item)
        elif key == prior[0] and prior[1] != item:
            pending[code][period] = (key, None)
    return {code: [item for _, item in data.values() if item] for code, data in pending.items()}
