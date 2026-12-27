"""Normalize US financial statements and Form 4 records from a pinned public archive.

Only original 10-Q/10-K/20-F/40-F filings, not amendments or comparative facts copied from
a later filing. Timing is deliberately limited to the day, never intraday.
"""

from __future__ import annotations

from calendar import monthrange
from collections import defaultdict
from datetime import date, datetime
import json
import math
from pathlib import Path
import re

from .evidence_archive import (
    OWNERSHIP,
    check_file,
    eligible,
    filing_url,
    first_versions,
    save,
    sec_manifest,
)

SALES = (
    "Revenues",
    "RevenueFromContractWithCustomerExcludingAssessedTax",
    "RevenueFromContractWithCustomerIncludingAssessedTax",
    "SalesRevenueNet",
)
PROFIT = "NetIncomeLoss"
EQUITY = "StockholdersEquity"
IFRS = {
    "Revenue": SALES[0],
    "ProfitLossAttributableToOwnersOfParent": PROFIT,
    "EquityAttributableToOwnersOfParent": EQUITY,
}
TAGS = (*SALES, PROFIT, EQUITY, *IFRS)
ANNUAL = ("10-K", "20-F", "40-F")
MONEY = re.compile("[A-Z]{3}")
IDENTIFIER = re.compile(r"[0-9]{1,10}")
SYMBOL = re.compile(r"[A-Z]{1,5}(?:\.[AB])?")


def _tables():
    import pyarrow.parquet as pq

    return pq


def issuer_map(rows, companies):
    """Unambiguous exchange tickers only. Reject disagreement with a known index CIK."""
    keys = defaultdict(set)
    for cik, kind, tickers in companies:
        if not IDENTIFIER.fullmatch(cik or "") or not cik.strip("0"):
            continue
        for ticker in tickers:
            s = ticker.replace("-", ".")
            if s not in rows or not SYMBOL.fullmatch(s):
                continue
            keys[s].add(cik.zfill(10) if kind in {"operating", "other"} else None)
    out = {}
    for s, values in keys.items():
        known = rows[s].get("cik")
        if len(values) == 1 and None not in values and (not known or known in values):
            out[s] = next(iter(values))
    return out


def read_companies(path):
    table = _tables().read_table(path, columns=["cik", "entityType", "tickers"])
    for row in table.to_pylist():
        if not row["tickers"] or row["tickers"] == "[]":
            continue
        data = json.loads(row["tickers"])
        if isinstance(data, list) and data:
            yield row["cik"], row["entityType"], data


def _decimal(value):
    try:
        x = float(value)
        return x if math.isfinite(x) else None
    except (TypeError, ValueError, OverflowError):
        return None


def _monthend(end, n):
    # SEC NUM dates are rounded to the nearest month end. Fiscal weeks may
    # cross into the next calendar month, e.g. 2022-01-01 belongs to December.
    if 2 * end.day < monthrange(end.year, end.month)[1]:
        n += 1
    year, month = divmod(end.year * 12 + end.month - 1 - n, 12)
    return date(year, month + 1, monthrange(year, month + 1)[1]).strftime("%Y%m%d")


def _growth(current, prior):
    if current is None or not prior:
        return None
    return round((current - prior) / abs(prior) * 100, 6)


def statement(item, observations, through, *, currency="USD", taxonomy="us-gaap"):
    """Keep a matching duration, currency, taxonomy and accession number."""
    form, fp = item["form"], item["fp"]
    duration = {"Q1": 1, "Q2": 2, "Q3": 3, "FY": 4}.get(fp)
    if not duration or form not in (ANNUAL if duration == 4 else ("10-Q",)):
        return
    if taxonomy not in ("us-gaap", "ifrs") or not MONEY.fullmatch(currency or ""):
        return
    if not IDENTIFIER.fullmatch(item.get("cik") or "") or not item["cik"].strip("0"):
        return
    try:
        period = datetime.strptime(item["period"], "%Y%m%d").date()
        filed = datetime.strptime(item["filed"], "%Y%m%d").date()
        accepted = date.fromisoformat(item["accepted"][:10])
    except (TypeError, ValueError, KeyError):
        return
    value = {
        "cik": item["cik"].zfill(10),
        "accession": item["adsh"],
        "form": form,
        "period": str(period),
        "published": str(filed),
        "effective": str(max(filed, accepted)),
        "kind": "年报" if duration == 4 else "累计",
        "quarters": duration,
        "ccy": currency,
        "taxonomy": "IFRS" if taxonomy == "ifrs" else "US GAAP",
    }
    if not eligible(through, value):
        return
    facts = {}
    for tag, ddate, qtrs, raw in observations:
        if taxonomy == "ifrs":
            if tag not in IFRS:
                continue
            tag = IFRS[tag]
        x = _decimal(raw)
        if x is None:
            continue
        key = tag, ddate, str(qtrs)
        if key in facts and facts[key] != x:
            facts[key] = None
        else:
            facts[key] = x
    end = _monthend(period, 0)
    prior = _monthend(period, 12)
    key = str(duration)
    a = facts.get((PROFIT, end, key))
    b = facts.get((PROFIT, prior, key))
    income = _growth(a, b)
    sales = sales_yoy = None
    for tag in SALES:
        revenue = facts.get((tag, end, key))
        former = facts.get((tag, prior, key))
        if revenue is None or revenue < 0 or former is None or former <= 0:
            continue
        sales, sales_yoy = revenue, _growth(revenue, former)
        break
    begin_equity = facts.get((EQUITY, _monthend(period, duration * 3), "0"))
    end_equity = facts.get((EQUITY, end, "0"))
    roe = None
    if a is not None and (begin_equity or 0) > 0 and (end_equity or 0) > 0:
        roe = round(200 * a / (begin_equity + end_equity), 6)
    if sum(x is not None for x in (roe, sales_yoy, income)) < 2:
        return
    return {
        **value,
        "roe": roe,
        "sales": sales,
        "salesYoY": sales_yoy,
        "profit": a,
        "profitYoY": income,
        "url": filing_url(item["cik"], item["adsh"]),
    }


def read_statements(sub, numbers, companies, through):
    pq = _tables()
    filings = pq.read_table(
        sub,
        columns=["adsh", "cik", "form", "period", "fp", "filed", "accepted"],
        filters=[("form", "in", [*ANNUAL, "10-Q"])],
    ).to_pylist()
    rows = {r["adsh"]: r for r in filings if r["cik"] and r["cik"].zfill(10) in companies}
    if not rows:
        return
    table = pq.ParquetFile(numbers)
    keys = ["adsh", "tag", "ddate", "qtrs", "value", "version", "coreg", "uom"]
    if "segments" in table.schema.names:
        keys.append("segments")
    if "dimh" in table.schema.names:
        keys.append("dimh")
    facts = defaultdict(lambda: defaultdict(list))
    import pyarrow.compute as pc

    for group in table.iter_batches(batch_size=130_000, columns=keys, use_threads=False):
        chosen = pc.is_in(group.column("tag"), value_set=_tags_array())
        for r in group.filter(chosen).to_pylist():
            if (
                r["adsh"] not in rows
                or not MONEY.fullmatch(r["uom"] or "")
                or r.get("segments")
                or r.get("coreg")
                or not (r["version"] or "").startswith(("us-gaap/", "ifrs/"))
                or (r.get("dimh") or "").strip("0")
            ):
                continue
            facts[r["adsh"]][r["version"], r["uom"]].append(
                (r["tag"], r["ddate"], r["qtrs"], r["value"])
            )
    for accession, groups in facts.items():
        entry = unique_statement(rows[accession], groups, through)
        if entry:
            for code in companies[entry["cik"]]:
                yield code, entry


def unique_statement(item, groups, through):
    """Drop ambiguous currency conversions or multiple complete taxonomies."""
    candidate = None
    for (version, unit), points in groups.items():
        entry = statement(item, points, through, currency=unit, taxonomy=version.partition("/")[0])
        if entry:
            if candidate:
                return None
            candidate = entry
    return candidate


def _tags_array():
    import pyarrow as pa

    return pa.array(TAGS)


_MONTHS = {
    name: i for i, name in enumerate("JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split(), 1)
}
_COMMON = re.compile(r"\b(?:common|ordinary)\b", re.I)
_OTHER = re.compile(
    r"option|bond|warrant|preferred|derivative|restricted|units?|debenture|rights?", re.I
)


def _form4_day(raw):
    try:
        d, m, y = raw.upper().split("-")
        return date(int(y), _MONTHS[m], int(d))
    except (AttributeError, TypeError, KeyError, ValueError):
        return None


def trades(filings, transactions, ids, through):
    """Summarize non-derivative common stock purchase/sale codes by document and day.

    Do not collect personal owner details. P/S covers private transactions as well
    as market trades. The counts are filings and may cover shared holdings.
    """
    mapped = {}
    for item in filings:
        cik = (item["ISSUERCIK"] or "").zfill(10)
        s = (item["ISSUERTRADINGSYMBOL"] or "").upper().replace("-", ".")
        filed = _form4_day(item["FILING_DATE"])
        if ids.get(s) == cik and item["DOCUMENT_TYPE"] == "4" and filed and filed <= through:
            mapped[item["ACCESSION_NUMBER"]] = s, cik, filed
    seen = set()
    grouped = defaultdict(float)
    for row in transactions:
        doc = row["ACCESSION_NUMBER"]
        if doc not in mapped:
            continue
        s, cik, filed = mapped[doc]
        when = _form4_day(row["TRANS_DATE"])
        title = row["SECURITY_TITLE"] or ""
        side = row["TRANS_CODE"]
        key = doc, row["NONDERIV_TRANS_SK"]
        if (
            not when
            or when > filed
            or side not in {"P", "S"}
            or key in seen
            or row["TRANS_ACQUIRED_DISP_CD"] != ("A" if side == "P" else "D")
            or row["EQUITY_SWAP_INVOLVED"] not in ("0", "N", "false")
            or not _COMMON.search(title)
            or _OTHER.search(title)
        ):
            continue
        volume = _decimal(row["TRANS_SHARES"])
        if volume is None or volume <= 0:
            continue
        seen.add(key)
        grouped[(s, cik, doc, when, filed, side)] += volume
    for (s, cik, doc, when, filed, side), qty in grouped.items():
        yield (
            s,
            {
                "cik": cik,
                "period": str(when),
                "published": str(filed),
                "side": side,
                "shares": round(qty, 4),
                "url": filing_url(cik, doc),
            },
        )


def read_form4(sub, trans, ids, through):
    pq = _tables()
    header = [
        "ACCESSION_NUMBER",
        "ISSUERCIK",
        "ISSUERTRADINGSYMBOL",
        "FILING_DATE",
        "DOCUMENT_TYPE",
    ]
    fields = [
        "ACCESSION_NUMBER",
        "NONDERIV_TRANS_SK",
        "TRANS_DATE",
        "SECURITY_TITLE",
        "TRANS_CODE",
        "TRANS_ACQUIRED_DISP_CD",
        "EQUITY_SWAP_INVOLVED",
        "TRANS_SHARES",
    ]
    filings = pq.read_table(sub, columns=header, filters=[("DOCUMENT_TYPE", "=", "4")])
    orders = pq.read_table(trans, columns=fields, filters=[("TRANS_CODE", "in", ["P", "S"])])
    yield from trades(filings.to_pylist(), orders.to_pylist(), ids, through)


class Archive:
    """Validate independent partitions before passing files to the Parquet reader."""

    def __init__(self, base: Path, files):
        self.base = base
        self.files = sec_manifest(files)

    def paths(self, folder):
        return sorted(k for k in self.files if k.startswith("sec/" + folder + "/"))

    def verified(self, key):
        size, sha = self.files[key]
        p = self.base / key
        if not p.is_file() or p.stat().st_size != size:
            raise ValueError(f"缺少完整档案 {key}")
        return check_file(p, sha)

    def mappings(self, rows):
        def companies():
            for key in self.paths("submissions/companies"):
                yield from read_companies(self.verified(key))

        return issuer_map(rows, companies())

    def statements(self, ids, through, progress):
        tickers = defaultdict(list)
        for s, cik in ids.items():
            tickers[cik].append(s)
        for key in self.paths("financial_statements/sub"):
            path = self.verified(key)
            numbers = self.verified(key.replace("/sub/", "/num/"))
            items = list(read_statements(path, numbers, tickers, through))
            progress("SEC 财报", path.stem, len(items))
            yield from items

    def form4(self, ids, through, progress):
        for key in self.paths("insider_transactions/submission"):
            path = self.verified(key)
            trans = self.verified(key.replace("/submission/", "/nonderiv_trans/"))
            items = list(read_form4(path, trans, ids, through))
            progress("Form 4", path.stem, len(items))
            yield from items

    def import_data(self, tape, snapshot, *, form4=False, progress=print):
        ids = self.mappings(snapshot["rows"])
        if not ids:
            raise ValueError("无可核对的美国上市公司")
        through = date.fromisoformat(snapshot["asOf"])
        if not form4:
            rows = first_versions(self.statements(ids, through, progress))
            return save(tape, "us", rows)
        grouped = defaultdict(list)
        for s, entry in self.form4(ids, through, progress):
            grouped[s].append(entry)
        return save(tape, "us", grouped, kind=OWNERSHIP, source="SEC · Form 4")
