"""Build a reproducible, immutable research snapshot before handing it to the desktop."""

from __future__ import annotations

from collections import Counter
from datetime import datetime
import hashlib
import logging
from time import perf_counter

import numpy as np

from . import wires
from .bulletins import collect
from .context import NEWS_BATCH, company_context, environment
from .events import classify
from .factors import panel, factors, LatestFactors
from .forward import freeze
from .holdings import evaluate
from .markets import HORIZONS, MARKETS, UTC, VERSION, stamp
from .net import Client, FeedError
from .plans import allocate, describe, diagnostic, preferences
from .ranking import (
    WEIGHTS,
    analyse,
    apply_context,
    benchmark,
    daily_universe,
    macro_risk,
    shortlist,
)
from .store import Store, dump
from .sync import request_codes, supply
from .validation import Study, study

log = logging.getLogger(__name__)
MODEL_REVISION = "price-2.1"


def _studies(db: Store, client: Client, p, *, force=False):
    # A new report or headline never changes the historical evaluation. Avoid refitting
    # the same LightGBM model when only company context or local filters have changed.
    m = p.market.code
    # Corrections can change an older close without changing the date, length or provider.
    manifest = [MODEL_REVISION, p.market.cost_bps, p.market.min_turnover, p.symbols]
    digest = hashlib.sha256(dump(manifest))
    for x in (p.index, p.opens, p.closes, p.highs, p.lows, p.volume, p.raw):
        digest.update(np.ascontiguousarray(x))
    signature = digest.hexdigest()
    cache = db.get("price_study", m, default={}) if not force else {}
    client.report(m, "factors", 0, 1)
    client.check()
    if signature == cache.get("key"):
        f = LatestFactors.from_cache(cache["latest"])
        results = {
            int(h): Study(v["summary"], np.array(v["score"]), None)
            for h, v in cache["studies"].items()
        }
        client.report(m, "factors", 1, 1)
        client.report(m, "validation", 2, 2)
        return f, results, True
    f = factors(p)
    client.report(m, "factors", 1, 1)
    results = {}
    for i, h in enumerate(HORIZONS):
        client.check()
        client.report(m, "validation", i, len(HORIZONS))
        results[h] = study(p, f, h)
    client.report(m, "validation", 2, 2)
    client.check()
    db.put(
        "price_study",
        m,
        {
            "key": signature,
            "latest": LatestFactors.encode(f),
            "studies": {
                str(h): {"summary": result.summary, "score": result.score.tolist()}
                for h, result in results.items()
            },
        },
    )
    return f, results, False


def calculate(
    db: Store,
    client: Client,
    m: str,
    *,
    mode="daily",
    focus="",
    publish=True,
    now: datetime | None = None,
    force=False,
):
    start = perf_counter()
    market = MARKETS[m]
    supplied_clock = now is not None
    now = now or datetime.now(UTC)
    day = market.completed(now)
    prior = db.latest(m) if publish else None
    previous_count = prior["coverage"]["histories"] if prior else 0
    # A prior dividend notice can require adjusted history even if the reference close
    # did not change. Include affected symbols first in the daily network budget.
    renew = [
        symbol
        for symbol, calendar in (prior or {}).get("schedule", {}).items()
        if any(x.get("kind") == "exDate" and x["day"] == str(day) for x in calendar)
    ]
    del prior
    rows, sources, meta, coverage = supply(
        db, client, market, now, mode=mode, focus=focus, previous_count=previous_count, renew=renew
    )
    if previous_count > 100 and len(meta) < previous_count * 0.60:
        raise FeedError("同日历史覆盖骤降，已保留原研究。请扩充日线后再试")
    client.check()
    client.report(m, "matrix", 0, 1)
    prices = db.read_market(m, set(meta) | {market.benchmark})
    p = panel(market, prices[market.benchmark], prices)
    del prices
    client.report(m, "matrix", 1, 1)
    f, studies, reused = _studies(db, client, p, force=force)
    index = benchmark(p)
    breadth = daily_universe(rows, day)
    stats, reasons, ratings, order = analyse(p, f, studies, rows, day)
    del p, f
    client.check()
    client.report(m, "macro", 0, 1)
    observed = now if supplied_clock else datetime.now(UTC)
    ctx, exchange = environment(
        db, client, market, observed, offline=mode in {"cached", "news"}, refresh=mode == "research"
    )
    if m in ("cn", "us"):
        exchange, notice_feed = collect(
            db,
            client,
            m,
            rows,
            observed,
            offline=mode in {"cached", "news"},
            refresh=mode == "research",
        )
        sources.append(notice_feed)
    exchange = {s: [classify(v) for v in items] for s, items in exchange.items() if s in rows}
    candidates = shortlist(rows, ratings, order, disclosures=exchange)
    monitored = request_codes(db, m, focus)
    extra = [s for s in monitored if s not in candidates and s in rows][:60]
    risk = macro_risk(market, index, breadth, ctx["macro"])
    schedule = {}
    for entry in ctx["agenda"]:
        if entry["symbol"] and entry["symbol"] in rows:
            schedule.setdefault(entry["symbol"], []).append(entry)
    ctx["agenda"] = [record for record in ctx["agenda"] if not record["symbol"]]
    sources += ctx.pop("sources")
    leads, wire_sources = wires.collect(
        db, client, rows, observed, offline=mode in {"cached", "news"}, refresh=mode == "research"
    )
    sources += wire_sources
    client.report(m, "macro", 1, 1)
    comp, issuer_feeds = company_context(
        db,
        client,
        market,
        rows,
        candidates + extra,
        observed,
        exchange,
        offline=mode == "cached",
        refresh=mode == "research",
        focus=focus,
        order=order,
        broaden=mode == "news",
    )
    sources += issuer_feeds
    # Exchange-wide coverage is useful even if this issuer was not shortlisted.
    for code, disclosures in exchange.items():
        if disclosures and code in rows and code not in comp:
            comp[code] = {
                "items": disclosures,
                "filingsChecked": False,
                "newsChecked": False,
                "indexOnly": True,
            }
    apply_context(exchange, comp, rows, ratings, order, observed)
    # Vendor tags are reading leads, never firm-specific diligence or investment signals.
    coverage.update(wires.attach(comp, leads))
    del leads
    coverage.update(
        {
            "listings": len(rows),
            "traded": breadth["count"],
            "histories": len(meta),
            "rated": len(order[5]),
            "reports": sum(bool(v["report"]) for v in rows.values()),
            "extended": sum(rows[s]["quote"]["cap"] < market.min_cap for s in order[5]),
            "recentReports": sum(stats[s]["currentReport"] for s in order[5]),
            "disclosureQueries": sum(r["filingsChecked"] for r in comp.values()),
            "marketNotices": len(set(exchange).intersection(rows)),
            "onHold": sum(
                bool(r.get("alert", {}).get("level") == "hold") for r in ratings[5].values()
            ),
            "newsQueries": sum(r["newsChecked"] for r in comp.values()),
            "ratedNewsChecked": sum(bool(comp.get(s, {}).get("newsChecked")) for s in order[5]),
            "expandedNews": sum(bool(r.get("expandedNews")) for r in comp.values()),
            "newsBatchSize": NEWS_BATCH,
            "ratedNewsIncomplete": sum(
                bool(comp.get(s, {}).get("newsIncomplete")) for s in order[5]
            ),
            "ratedWithNews": sum(
                any(v["kind"] == "news" for v in comp.get(s, {}).get("items", ())) for s in order[5]
            ),
            "withFilings": sum(
                any(v["kind"] == "filing" for v in x["items"]) for x in comp.values()
            ),
            "withNews": sum(any(v["kind"] == "news" for v in x["items"]) for x in comp.values()),
            "filings": sum(v["kind"] == "filing" for r in comp.values() for v in r["items"]),
            "news": sum(v["kind"] == "news" for r in comp.values() for v in r["items"]),
            "excluded": dict(Counter(v for v in reasons.values() if v)),
            "macro": len(ctx["macro"]),
            "policies": len(ctx["policy"]),
            "drivers": len(ctx.get("drivers", [])),
            "historySources": dict(Counter(v["source"] for v in meta.values())),
            "shortlist": len(candidates),
            "studyReused": reused,
            "scheduled": len(schedule),
            "exDates": sum(
                any(e.get("kind") == "exDate" for e in items) for items in schedule.values()
            ),
        }
    )
    client.report(m, "compose", 0, 1)
    summaries = {str(h): study.summary for h, study in studies.items()}
    diags = {k: diagnostic(summary) for k, summary in summaries.items()}
    data = {
        "market": m,
        "name": market.name,
        "currency": market.currency,
        "asOf": str(day),
        "created": now.isoformat(timespec="seconds") if supplied_clock else stamp(),
        "version": VERSION,
        "revision": MODEL_REVISION,
        "mode": mode,
        "index": index,
        "breadth": breadth,
        "risk": risk,
        "context": ctx,
        "sources": sources,
        "evidence": comp,
        "coverage": coverage,
        "bars": meta,
        "weights": {str(k): v for k, v in WEIGHTS.items()},
        "studies": summaries,
        "diagnostics": diags,
        "candidates": {},
        "rows": rows,
        "reasons": reasons,
        "schedule": schedule,
        "stats": stats,
        "ratings": {str(h): ratings[h] for h in HORIZONS},
        "constraints": {
            "minCap": market.min_cap,
            "researchCap": market.research_cap,
            "minTurnover": market.min_turnover,
            "costBps": market.cost_bps,
        },
    }
    for h in HORIZONS:
        checked = [s for s in order[h] if s in candidates and not ratings[h][s]["blockers"]]
        data["candidates"][str(h)] = [make_plan(data, s, h) for s in checked]
    data["elapsed"] = round(perf_counter() - start, 2)
    client.check()
    if publish:
        if market.completed(datetime.now(UTC)) > day:
            raise FeedError("更新期间市场已收盘，请按最新交易日刷新")
        settings = preferences(db.get("settings", "all", default={}))
        positions = evaluate(data, settings, db.holdings(m))
        plans = allocate(data, settings, datetime.now(UTC), inventory=positions)
        signals = [
            p for batch in plans.values() for p in batch["items"] if p["sizing"]["shares"] > 0
        ]
        data["id"] = db.publish(data, signals, editions=freeze(data, plans))
    log.info(
        "%s %s %.1fs | %s histories | %s ranked", m, mode, data["elapsed"], len(meta), len(order[5])
    )
    client.report(m, "compose", 1, 1)
    return data


def make_plan(data: dict, code: str, h: int) -> dict:
    plan = describe(
        MARKETS[data["market"]],
        data["rows"][code],
        data["stats"][code],
        data["ratings"][str(h)][code],
        data["context"],
        data["index"],
        data["risk"],
        data["evidence"].get(code, {}),
        data["diagnostics"][str(h)],
        h,
        datetime.fromisoformat(data["asOf"]).date(),
        data.get("schedule", {}).get(code, []),
    )
    plan["baseline"] = {
        "method": data["studies"][str(h)]["selected"],
        "revision": data.get("revision"),
        "period": data["rows"][code]["report"].get("period"),
        "rated": data["coverage"]["rated"],
    }
    return plan
