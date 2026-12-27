"""Check disclosure dates separately from the denomination used by the HK quote."""

from __future__ import annotations

from collections import defaultdict
from datetime import date
import math
import re

from . import hk_results
from .evidence_archive import check_file, eligible, first_versions, HK_TABLE, save
from .store import pack, stamp, unpack

CCY = "hk_report_amounts_v1"
RATIOS = {
    "salesYoY": "total_operating_rev_yoy",
    "profitYoY": "net_profit_attr_parent_yoy",
    "roe": "roe_weighted",
}


def amounts_match(r, amounts):
    """Both independent amount fields must match before a currency is attached."""
    if not amounts or len(amounts) != 2:
        return False
    for k, x in zip(("sales", "profit"), amounts):
        if (
            not r.get(k)
            or not x
            or not math.isfinite(x)
            or not math.isclose(r[k], x, rel_tol=1e-7, abs_tol=0.01)
        ):
            return False
    return True


def normalized(r, checked):
    if not r:
        return r
    return {**r, "ccy": "CNY" if amounts_match(r, checked.get(r["period"])) else ""}


def update_display(db, rows):
    matched = db.get(CCY, "hk", default={})
    for s, row in rows.items():
        if row.get("report"):
            row["report"] = normalized(row["report"], matched.get(s, {}))


def corroborate(r, observed, notice, through, listed):
    if not (
        notice
        and notice.get("kind") == "filing"
        and notice.get("symbol") == observed["symbol"]
        and hk_results.standard_report(r)
        and r["period"] == observed["period"]
        and observed["currency"] == "CNY"
        and amounts_match(r, observed["amounts"])
    ):
        return None
    try:
        d = date.fromisoformat(notice["day"])
        second = date.fromisoformat(observed["published"])
    except (ValueError, KeyError, TypeError):
        return None
    if d > through or abs((d - second).days) > 1:
        return None
    fields = {}
    for key in RATIOS:
        x = observed.get(key)
        y = r.get(key)
        if (
            x is not None
            and y is not None
            and math.isfinite(x)
            and math.isclose(x, y, abs_tol=0.02, rel_tol=0.001)
        ):
            fields[key] = x
    if len(fields) < 2:
        return None
    value = {
        "period": r["period"],
        "published": str(d),
        "effective": str(max(d, second)),
        "kind": r["kind"],
        "quarters": int(r["period"][5:7]) // 3,
        "ccy": "CNY",
        "sales": r["sales"],
        "profit": r["profit"],
        "url": notice["url"],
        **fields,
    }
    return value if eligible(through, value, listed) else None


def import_data(db, tape, path, snapshot):
    import pyarrow.parquet as pq

    cols = [
        "symbol",
        "report_date",
        "report_type",
        "currency",
        "public_date",
        "total_operating_revenue",
        "net_profit_attr_parent",
        *RATIOS.values(),
    ]
    table = pq.read_table(
        check_file(path, HK_TABLE),
        columns=cols,
        filters=[("report_type", "=", "accumulate"), ("currency", "=", "CNY")],
    )
    through = date.fromisoformat(snapshot["asOf"])
    independently_dated = defaultdict(list)
    for row in table.to_pylist():
        if not re.fullmatch(r"\d{4,5}\.HK", row["symbol"] or "") or not row["public_date"]:
            continue
        symbol = row["symbol"].zfill(8)
        day = row["public_date"][:10]
        period = (row.get("report_date") or "")[:10]
        if not period < day <= str(through):
            continue
        independently_dated[symbol, period].append(
            {
                "symbol": symbol,
                "period": period,
                "published": day,
                "currency": row["currency"],
                "amounts": [row["total_operating_revenue"], row["net_profit_attr_parent"]],
                **{k: row[col] for k, col in RATIOS.items()},
            }
        )
    with db.db() as con:
        notices = {
            k: unpack(p)["item"]
            for k, p in con.execute(
                "SELECT item,payload FROM records WHERE market='hk' AND kind=?", (hk_results.KEY,)
            )
        }
    checked = defaultdict(dict)
    selected = []
    for year in range(2023, min(2026, through.year) + 1):
        book = db.get("financial_books", "hk", str(year), default={"data": {}})
        for code, reports in book["data"].items():
            issuer = snapshot["rows"].get(code)
            if not issuer or not issuer.get("listed"):
                continue
            for r in reports:
                period = r["period"]
                if period < issuer["listed"]:
                    continue
                for item in independently_dated.get((code, period), []):
                    if not amounts_match(r, item["amounts"]):
                        continue
                    checked[code][period] = item["amounts"]
                    entry = corroborate(
                        r, item, notices.get(code + ":" + period), through, issuer["listed"]
                    )
                    if entry:
                        selected.append((code, entry))
    matched = first_versions(selected)
    summary = save(tape, "hk", matched)
    # Timeline reads one ticker, a full refresh reads the whole lookup once.
    when = stamp()
    entries = [(CCY, "hk", code, when, pack(records)) for code, records in checked.items()]
    entries.append((CCY, "hk", "", when, pack(checked)))
    with db.db() as con:
        con.execute("BEGIN IMMEDIATE")
        con.execute("DELETE FROM records WHERE kind=? AND market='hk'", (CCY,))
        con.executemany("INSERT INTO records VALUES(?,?,?,?,?)", entries)
    return {**summary, "currencyMatches": sum(map(len, checked.values()))}
