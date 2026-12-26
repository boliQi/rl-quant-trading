"""Review frozen first publications with separate tests for candidates and paper capital."""

from __future__ import annotations

from collections import Counter
from datetime import date, datetime, time
from statistics import mean

from .journal import observe, paper_result
from .markets import HORIZONS, MARKETS, UTC, CALENDAR_YEARS
from .ranking import rounded
from .store import Store
from .timing import STRESS

MAX_EDITIONS = 260


def freeze(data, allocation):
    """Only full-market publications establish a first plan, never a single-symbol inspection."""
    market = MARKETS[data["market"]]
    signal = date.fromisoformat(data["asOf"])
    entry = market.shift(signal, 1)
    if data.get("mode") == "inspect" or signal.year not in CALENDAR_YEARS:
        return []
    batches = []
    for h in HORIZONS:
        end = market.shift(signal, h)
        if end.year not in CALENDAR_YEARS:
            continue
        key = str(h)
        block = allocation[key]
        batches.append(
            {
                "market": market.code,
                "day": str(signal),
                "horizon": h,
                "entry": str(entry),
                "opening": datetime.combine(entry, time(9, 30), market.tz).isoformat(),
                "expires": str(end),
                "revision": data["revision"],
                "method": data["studies"][key]["selected"],
                "diagnostic": block["diagnostic"],
                "budget": block["budget"],
                "items": block["items"],
                "risk": data["risk"]["state"],
                "rated": data["coverage"]["rated"],
            }
        )
    return batches


def _candidate_period(items, due):
    """A gap in any endpoint invalidates the whole comparison, even for out-of-band names."""
    signals = [item["observation"] for item in items]
    matched = [
        s
        for s in signals
        if s["state"] == "complete"
        and s.get("index") is not None
        and s.get("return") is not None
        and s.get("stressed") is not None
    ]
    ready = bool(due and signals and len(matched) == len(signals))

    def average(key, conditional=False):
        if not ready:
            return None
        return rounded(mean(v[key] if not conditional or v["inside"] else 0.0 for v in matched), 8)

    return {
        "total": len(items),
        "watch": sum(1 for item in items if not item["shares"]),
        "entered": sum(s.get("inside") is True for s in signals),
        "missed": sum(s.get("inside") is False for s in signals),
        "missing": len(signals) - len(matched) if due else 0,
        "ready": ready,
        "all": average("return"),
        "allStressed": average("stressed"),
        "index": average("index"),
        "band": average("return", True),
        "bandStressed": average("stressed", True),
        "bandIndex": average("index", True),
    }


def _candidate_summary(rows):
    """Equal weight within a period, then equal weight across non-overlapping mature cohorts."""
    periods = [r["signals"] for r in rows]
    sample = [r["signals"] for r in rows if r["independent"] and r["due"] and r["items"]]
    gaps = sum(not p["ready"] for p in sample)
    ready = bool(sample) and not gaps
    return {
        "total": sum(p["total"] for p in periods),
        "watch": sum(p["watch"] for p in periods),
        "entered": sum(p["entered"] for p in periods),
        "missed": sum(p["missed"] for p in periods),
        "matured": len(sample),
        "comparable": len(sample) - gaps,
        "gaps": gaps,
        "sampleSize": sum(p["total"] for p in sample),
        "inRange": sum(p["entered"] for p in sample),
        "stressBps": round(STRESS * 10000),
        **{
            key: rounded(mean(p[key] for p in sample), 7) if ready else None
            for key in ("all", "allStressed", "index", "band", "bandStressed", "bandIndex")
        },
    }


def assess(record, prices, now):
    market = MARKETS[record["market"]]
    today = market.completed(now)
    opened = now >= datetime.fromisoformat(record["opening"])
    due = str(today) >= record["expires"]
    entries = []
    states = Counter()
    impact = benchmark = capital = 0.0
    for plan in record["items"]:
        observation = observe(
            plan, record["created"], prices.get(plan["symbol"]), now, prices.get(market.benchmark)
        )
        part = paper_result(plan, observation)
        observation.pop("_unitGain", None)
        entries.append(
            {
                "symbol": plan["symbol"],
                "name": plan["name"],
                "shares": plan["sizing"]["shares"],
                "why": plan["sizing"]["reason"],
                "low": plan["levels"]["low"],
                "high": plan["levels"]["high"],
                "review": part,
                "observation": observation,
                "costBps": plan["costBps"],
                "score": plan.get("score"),
            }
        )
        states[part["state"]] += 1
        if part["state"] in ("complete", "active"):
            filled = part["opening"] * plan["sizing"]["shares"]
            capital += filled
            impact += part["gain"]
            if part["index"] is None:
                benchmark = None
            elif benchmark is not None:
                benchmark += part["index"] * filled
    funded = sum(r["shares"] > 0 for r in entries)
    triggered = states["complete"] + states["active"]
    missing = funded - triggered - states["missed"] - states["pending"]
    budget = record["budget"]
    if not budget:
        state, label = "disabled", "预算为零"
    elif not funded:
        state, label = "cash", "全部观察"
    elif missing > 0:
        state, label = "gap", "行情待核对"
    elif states["pending"] or not opened:
        state, label = "pending", "等待开盘或收盘数据"
    elif states["missed"] == funded:
        state, label = "missed", "均未触发"
    elif due:
        state, label = "complete", "已到期"
    else:
        state, label = "active", "跟踪中"
    known = state in ("cash", "missed", "active", "complete")
    net = rounded(impact / budget, 7) if known else None
    matched = rounded(benchmark / budget, 7) if known and benchmark is not None else None
    return {
        **record,
        "items": entries,
        "signals": _candidate_period(entries, due),
        "state": state,
        "label": label,
        "net": net,
        "index": matched,
        "deployed": round(capital, 2) if known else None,
        "gain": round(impact, 2) if known else None,
        "due": due,
        "funded": funded,
        "triggered": triggered,
        "missed": states["missed"],
        "missing": max(0, missing),
    }


def track(db: Store, market, horizon, now=None):
    """Each observation retains its original budget. Daily overlaps never compound together."""
    if market not in MARKETS or horizon not in HORIZONS:
        raise ValueError("请选择有效市场和周期")
    now = now or datetime.now(UTC)
    # Anchor the grid at the first-ever publication, even as the visible window rolls forward.
    history = db.editions(market, horizon, -1)
    prior_end = ""
    for batch in history:
        batch["independent"] = batch["entry"] > prior_end
        if batch["independent"]:
            prior_end = batch["expires"]
    records = history[-MAX_EDITIONS:]
    del history
    required = {v["symbol"] for r in records for v in r["items"]}
    prices = db.read_market(market, required | {MARKETS[market].benchmark}) if required else {}
    rows = [assess(r, prices, now) for r in records]
    matured = [v for v in rows if v["independent"] and v["due"]]
    matched = [v for v in matured if v["net"] is not None and v["index"] is not None]
    open_count = sum(v["funded"] for v in rows)
    triggered = sum(v["triggered"] for v in rows)
    missed = sum(v["missed"] for v in rows)
    gaps = sum(v["state"] == "gap" for v in matured)
    # Suppress averages while unresolved matured periods could bias the comparison.
    enough = bool(
        matched
        and not gaps
        and all(r["index"] is not None for r in matured if r["net"] is not None)
    )
    return {
        "market": market,
        "horizon": horizon,
        "currency": MARKETS[market].currency,
        "benchmark": MARKETS[market].index_name,
        "limit": MAX_EDITIONS,
        "count": len(rows),
        "matured": len(matured),
        "matched": len(matched),
        "gaps": gaps,
        "funded": open_count,
        "triggered": triggered,
        "missed": missed,
        "cash": sum(v["state"] in ("cash", "missed") for v in matched),
        "mean": rounded(mean(v["net"] for v in matched), 7) if enough else None,
        "index": rounded(mean(v["index"] for v in matched), 7) if enough else None,
        "signals": _candidate_summary(rows),
        "rows": list(reversed(rows)),
    }
