"""Paired assessment of dated reports using the same price panel and investment dates."""

from __future__ import annotations

from datetime import date

import numpy as np

from .factors import ranks
from .markets import date_id, iso
from .ranking import WEIGHTS
from .store import Store
from .validation import TEST_START, _window, labels, simulate

FIELDS = ("roe", "salesYoY", "profitYoY")
REQUIRED = 0.70
MAX_AGE = 180


def reports(db: Store, market: str, symbols: set[str]):
    # Exclude periods with unknown public dates. A later update supersedes a release date.
    with db.db() as con:
        keys = con.execute(
            "SELECT item FROM records WHERE market=? AND kind='dated_reports' ORDER BY item",
            (market,),
        ).fetchall()
    for (key,) in keys:
        records = db.get("dated_reports", market, key)["data"]
        for code in symbols.intersection(records):
            yield code, records[code]


def dated_panel(dates, symbols, archive):
    """Latest known period for each date, never the most recently refreshed old record."""
    shape = (len(dates), len(symbols))
    fields = {k: np.full(shape, np.nan, dtype=np.float32) for k in FIELDS}
    periods = np.zeros(shape, dtype=np.int32)
    bins = np.zeros(shape, dtype=np.int32)
    origin = {sym: i for i, sym in enumerate(symbols)}
    today = np.array([date.fromisoformat(iso(d)).toordinal() for d in dates])
    for sym, record in archive:
        if sym not in origin or not record.get("published"):
            continue
        j = origin[sym]
        end = date.fromisoformat(record["period"])
        release = date.fromisoformat(record["published"])
        visible = max(
            release,
            date.fromisoformat(record.get("updated") or str(release)),
            date.fromisoformat(record.get("effective") or str(release)),
        )
        if end > release:
            continue
        use = (
            (dates > date_id(visible))
            & (today - end.toordinal() <= MAX_AGE)
            & (periods[:, j] < date_id(end))
        )
        if not use.any():
            continue
        periods[use, j] = date_id(end)
        category = {"累计": 1, "年报": 2, "单季": 3}.get(record["kind"], 0)
        bins[use, j] = (date_id(end) // 100) * 100 + category * 10 + (record.get("quarters") or 0)
        for k in FIELDS:
            fields[k][use, j] = record.get(k)
    fields["period"] = periods
    fields["bin"] = bins
    return fields


def cross_section(tab, valid):
    usable = valid & (sum(np.isfinite(tab[k]).astype(int) for k in FIELDS) >= 2)
    growth = 0.55 * ranks(tab["salesYoY"].clip(-50, 100), usable) + 0.45 * ranks(
        tab["profitYoY"].clip(-80, 120), usable
    )
    # Compare ROE amongst reports of the same kind and reporting month only.
    quality = np.full(valid.shape, 50.0, dtype=np.float32)
    for i in range(len(quality)):
        groups = tab["bin"][i]
        pick = usable[i] & np.isfinite(tab["roe"][i])
        for code in np.unique(groups[pick]):
            members = pick & (groups == code)
            if members.sum() >= 10:
                quality[i, members] = ranks(tab["roe"][i, members].clip(-30, 60))
    return usable, quality, growth


def compare(p, f, horizon, archive):
    rows = _window(p, f, horizon, TEST_START, 99991231)
    dates = p.dates[f.days[rows]]
    eligible = f.valid[rows]
    tab = dated_panel(dates, p.symbols, archive)
    usable, quality, growth = cross_section(tab, eligible)
    available = usable.sum(axis=1) / np.maximum(1, eligible.sum(axis=1))
    selected = (available >= REQUIRED) & (eligible.sum(axis=1) >= 10)
    chosen = rows[selected]
    out = {
        "n": len(rows),
        "periods": len(chosen),
        "required": REQUIRED,
        "skipped": int((~selected).sum()),
        "minPeriods": 4 if horizon == 5 else 2,
        "coverage": round(float(available.mean()), 5) if len(rows) else 0,
        "includedCoverage": round(float(available[selected].mean()), 5) if selected.any() else None,
        "dates": [
            {"day": iso(d), "coverage": round(float(r), 5), "included": bool(ok)}
            for d, r, ok in zip(dates, available, selected)
        ],
    }
    if len(chosen) < out["minPeriods"]:
        return out
    y, _ = labels(p, f, horizon)
    baseline = ranks(f.rule[horizon][chosen], f.valid[chosen])
    weights = WEIGHTS[horizon]
    q, g = weights["quality"] / 100, weights["growth"] / 100
    overlay = (1 - q - g) * baseline + q * quality[selected] + g * growth[selected]
    sim = simulate(p, f, chosen, y, horizon, {"rule": baseline, "overlay": overlay})
    if sim["periods"] != len(chosen):
        raise ValueError("财报对照期间不一致")
    impact = [r["overlay"] - r["rule"] for r in sim["cycles"]]
    out.update(
        start=sim["start"],
        end=sim["end"],
        base=sim["metrics"]["rule"],
        overlay=sim["metrics"]["overlay"],
        index=sim["index"],
        positive=int(np.sum(np.array(impact) > 0)),
        difference=round(float(np.mean(impact)), 6),
        qualityWeight=weights["quality"],
        growthWeight=weights["growth"],
    )
    return out
