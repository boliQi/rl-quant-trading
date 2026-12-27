"""Reproduce historical signal studies on lagged monthly index constituents.

Inputs are cached separately from model selection. These controls never change plans.
"""

from __future__ import annotations

import argparse
from datetime import date
import json
from pathlib import Path

import numpy as np

from . import evidence_archive
from .factors import panel, factors
from .long_reports import eligible_records
from .markets import HORIZONS, MARKETS, iso
from .monthly import capture, mask, summary
from .net import Client, FeedError
from .report_check import compare
from .store import Store
from .universe import research_histories
from .validation import study

START = date(2023, 8, 1)


def financial_sources(db, m, keys, rows, through):
    """Never splice two archives with different visibility assumptions."""
    sources = []
    if m != "hk":
        original = list(eligible_records(db, m, keys))
        if original:
            sources.append(("东方财富 · 历季披露", original))
    archive = db.root / "history"
    if (archive / "workspace.db").is_file():
        tape = Store(archive)
        if header := tape.get(evidence_archive.BOOK, m):
            records = list(evidence_archive.records(tape, m, rows, keys, through))
            if records:
                sources.append((header["source"], records))
    return sources


def check(db: Store, client: Client, m: str, *, offline=False):
    mk = MARKETS[m]
    index = db.series(m, mk.benchmark)
    if index is None:
        raise FeedError("缺少基准行情")
    through = date.fromisoformat(iso(index[-1, 0]))
    dated = dict(capture(db, client, m, START, through, offline=offline))
    if not dated:
        raise FeedError("缺少历史月度名单")
    keys = set(sym for batch in dated.values() for sym in batch)
    prices = db.read_market(m, keys)
    rows = (db.latest(m) or {}).get("rows", {})
    p = panel(mk, index, research_histories(m, rows, prices))
    member, expected = mask(p, dated)
    overview = summary(p, member, expected)
    if overview["coverage"] < 0.9:
        raise FeedError("月度成分的历史报价覆盖不充分")
    # Filter only *signal* dates using same-close coverage. A later missing buy
    # stays in cash and a missing exit remains a stale mark in both comparisons.
    observed = (member & np.isfinite(p.closes)).sum(axis=1)
    gap = (expected > 0) & (observed < 0.7 * expected)
    overview["gaps"] = [iso(t) for t in p.dates[gap]]
    last = np.broadcast_to(member[-1], member.shape) & (expected[:, None] > 0)
    archives = financial_sources(db, m, keys, rows, through)
    studies = {str(h): {} for h in HORIZONS}
    done = 0
    for label, selector in (("lagged", member), ("fixed", last)):
        client.check()
        f = factors(p, membership=selector & ~gap[:, None])
        for h in HORIZONS:
            client.check()
            client.report(m, "replicate", done, 2 * len(HORIZONS))
            s = study(p, f, h).summary
            test = s["test"]
            if not test["periods"]:
                raise FeedError("历史成分没有足够的持有期")
            result = studies[str(h)]
            dates = [r["signal"] for r in test["cycles"]]
            if label == "lagged":
                result.update(
                    dates=dates,
                    start=test["start"],
                    end=test["end"],
                    periods=test["periods"],
                    index=test["index"],
                )
                for target, (source, archive) in zip(("finance", "alternative"), archives):
                    result[target] = {"source": source, **compare(p, f, h, archive)}
            elif dates != result.pop("dates"):
                raise FeedError("月度成分对照期间不一致")
            result[label] = {
                "low": min(r["count"] for r in test["cycles"]),
                "high": max(r["count"] for r in test["cycles"]),
                "metrics": test["metrics"],
                "timing": s["timing"],
            }
            done += 1
    data = {
        **overview,
        "series": len(p.symbols),
        "unique": len(keys),
        "months": len(dated),
        "fixedAt": iso(max(dated)),
        "studies": studies,
    }
    client.check()
    db.put("monthly_check", m, data)
    client.report(m, "replicate", done, done)
    return data


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--market", choices=["all", *MARKETS], default="all")
    parser.add_argument("--data", type=Path, default=Path("data/studio"))
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args()
    db, client = Store(args.data), Client()
    for m in list(MARKETS) if args.market == "all" else [args.market]:
        print(json.dumps(check(db, client, m, offline=args.offline), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
