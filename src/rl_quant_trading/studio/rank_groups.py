"""Point-in-time diagnostics on all rated securities, independent of plan sizing."""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, datetime, time
import math

import numpy as np

from . import opening_review
from .freshness import DELAY
from .markets import CALENDAR_YEARS, HORIZONS, MARKETS, UTC, date_id
from .prices import opening_price
from .store import pack, unpack

KEY = "rated_groups_v1"
QUOTES = "rated_references_v1"
VIEWS = ("gap", "session", "holding")
GROUPS = 10
MIN_PEERS = 5
MIN_COVER = 0.90


def freeze(state, rankings):
    """Keep one common sample for both rankings, with no account or article data."""
    if state.get("coverage", {}).get("provisional") or state.get("mode") == "inspect":
        return []
    batches = []
    for batch in rankings:
        key = str(batch["horizon"])
        ratings = state.get("ratings", {}).get(key, {})
        if len(ratings) < 2 * GROUPS:
            continue
        method = batch["method"]
        raw = {}
        for symbol, rating in ratings.items():
            row = state["rows"][symbol]
            q = row.get("quote") or {}
            comp = rating.get("comparison") or {}
            price_rank = comp.get("places", {}).get(method)
            if (
                comp.get("method") != method
                or not price_rank
                or price_rank < 1
                or not rating.get("rank")
                or q.get("date") != state["asOf"]
                or not q.get("price")
                or not math.isfinite(q["price"])
                or q["price"] <= 0
            ):
                break
            raw[symbol] = (q["price"], row["sector"], rating["rank"], price_rank)
        if len(raw) != len(ratings):
            continue
        if sorted(v[2] for v in raw.values()) != list(range(1, 1 + len(raw))):
            continue
        if len(set(v[3] for v in raw.values())) != len(raw):
            continue
        batches.append(
            {
                **{
                    k: batch[k]
                    for k in ("market", "horizon", "day", "entry", "expires", "opening", "method")
                },
                "stocks": raw,
            }
        )
    return batches


def references(state):
    """Keep one set of dated checks for the next cohort's entry and exit sessions."""
    rows = {}
    day = state["asOf"]
    for sym, row in state["rows"].items():
        q = row.get("quote") or {}
        value, issue = opening_review.from_quote(q, day, q.get("prev"))
        if not issue:
            rows[sym] = [q["prev"], value, q["price"]]
    return rows


def prepare(state, rankings):
    """Compress outside the publication transaction."""
    groups = freeze(state, rankings)
    if not groups:
        return None
    if any(g["market"] != state["market"] or g["day"] != state["asOf"] for g in groups):
        raise ValueError("全池名单归属不一致")
    return (
        [(g["horizon"], pack({**g, "revision": state["revision"]})) for g in groups],
        pack(references(state)),
    )


def save(con, market, day, when, prepared):
    if not prepared:
        return
    groups, quotes = prepared
    session = date.fromisoformat(day)
    mk = MARKETS[market]
    created = datetime.fromisoformat(when)
    if created < mk.close(session) + DELAY or mk.completed(created) != session:
        return
    rows = [(QUOTES, market, day, when, quotes)]
    for h, raw in groups:
        if _window(mk, h, session, created):
            rows.append((KEY, market, f"{h}|{day}", when, raw))
    con.executemany("INSERT OR IGNORE INTO records VALUES (?,?,?,?,?)", rows)


def buckets(ranks):
    """Assign before observing prices. Ranks need not be consecutive in the rated pool."""
    if len(ranks) < GROUPS or len(set(ranks.values())) != len(ranks):
        raise ValueError("冻结名次不足或有重复")
    return {s: i * GROUPS // len(ranks) for i, s in enumerate(sorted(ranks, key=ranks.get))}


def _average_rank(x):
    _, inverse, counts = np.unique(x, return_inverse=True, return_counts=True)
    return (counts.cumsum() - (counts - 1) * 0.5)[inverse]


def _correlation(ranks, values):
    if len(values) < MIN_COVER * len(ranks):
        return None
    y = _average_rank(np.round(list(values.values()), 12))
    if np.ptp(y) == 0:
        return None
    x = _average_rank([-ranks[s] for s in values])
    return float(np.corrcoef(x, y)[0, 1])


def industry_adjusted(outcomes, sectors):
    peers = defaultdict(list)
    for s, v in outcomes.items():
        sector = sectors[s]
        if sector and sector != "未分类":
            peers[sector].append(v)
    means = {k: math.fsum(v) / len(v) for k, v in peers.items() if len(v) >= MIN_PEERS}
    return {s: v - means[sectors[s]] for s, v in outcomes.items() if sectors[s] in means}


def measure(ranks, outcomes, sectors):
    """Raw diagnostics and within-industry residuals. Missing names keep their places."""
    allocation = buckets(ranks)
    if not outcomes.keys() <= ranks.keys() or not all(map(math.isfinite, outcomes.values())):
        raise ValueError("观察值必须有效且属于原始名单")
    adjusted = industry_adjusted(outcomes, sectors)
    rows = []
    for i in range(GROUPS):
        members = [s for s, j in allocation.items() if j == i]
        xs = [outcomes[s] for s in members if s in outcomes]
        z = [adjusted[s] for s in members if s in adjusted]
        rows.append(
            {
                "group": i + 1,
                "size": len(members),
                "observed": len(xs),
                "mean": math.fsum(xs) / len(xs) if xs else None,
                "median": float(np.median(xs)) if xs else None,
                "positive": sum(v > 0 for v in xs) / len(xs) if xs else None,
                "adjusted": len(z),
                "residual": math.fsum(z) / len(z) if z else None,
            }
        )

    def spread(field, coverage):
        top, bottom = rows[0], rows[-1]
        if any(r[coverage] < MIN_COVER * r["size"] for r in (top, bottom)):
            return None
        return top[field] - bottom[field]

    return {
        "groups": rows,
        "spread": spread("mean", "observed"),
        "relative": spread("residual", "adjusted"),
        "correlation": _correlation(ranks, outcomes),
        "neutralCorrelation": _correlation(ranks, adjusted),
    }


def _window(market, h, day, recorded):
    if h not in HORIZONS or not recorded.tzinfo or not market.session(day):
        return None
    entry, expires = market.shift(day, 1), market.shift(day, h)
    opening = datetime.combine(entry, time(9, 30), market.tz)
    if day.year not in CALENDAR_YEARS or expires.year not in CALENDAR_YEARS:
        return None
    if not market.close(day) + DELAY <= recorded < opening:
        return None
    return {
        "day": str(day),
        "entry": str(entry),
        "opening": opening.isoformat(),
        "expires": str(expires),
    }


def _select(db, market, h, now, through, selected, *, latest=False):
    valid = []
    with db.db() as con:
        rows = con.execute(
            """SELECT item,updated FROM records
               WHERE kind=? AND market=? AND item LIKE ? AND item<=?
               ORDER BY item DESC LIMIT 260""",
            (KEY, market.code, f"{h}|%", f"{h}|{through}"),
        )
        for item, updated in rows:
            day = date.fromisoformat(item.split("|", 1)[1])
            created = datetime.fromisoformat(updated)
            w = _window(market, h, day, created)
            if w and created <= now:
                valid.append({**w, "created": updated})
        if not valid:
            return None, []
        if selected:
            current = next((x for x in valid if x["day"] == selected), None)
        elif latest:
            current = valid[0]
        else:
            current = next((x for x in valid if x["entry"] <= through), valid[0])
        if not current:
            raise ValueError("找不到这期全池名次")
        row = con.execute(
            "SELECT payload FROM records WHERE kind=? AND market=? AND item=? AND updated=?",
            (KEY, market.code, f"{h}|{current['day']}", current["created"]),
        ).fetchone()
    if not row:
        raise ValueError("排名记录有变化，请重试")
    batch = unpack(row[0])
    expected = {**current, "market": market.code, "horizon": h}
    if any(batch[k] != v for k, v in expected.items() if k != "created"):
        raise ValueError("全池名次和交易日不一致")
    return {**batch, **current}, [w["day"] for w in valid]


def _observe(market, bars, row, ref, dates, first_day, matured, entry, exit_quote):
    if (row.get("listed") or "") > first_day:
        return {}, "listing"
    value, issue = opening_review.from_daily(bars, dates[0], dates[1], ref)
    if issue:
        return {}, issue
    start = int(np.searchsorted(bars[:, 0], dates[1]))
    first = bars[start]
    if not first[3] <= first[4] <= first[2]:
        return {}, "bad"
    # A float32 daily bar can otherwise make an unchanged quote count as a gain.
    value = opening_price(value, market)
    first_close = opening_price(first[4], market)
    gap = value / opening_price(ref, market) - 1
    if entry:
        prev, compare, close = entry
        if abs(prev / ref - 1) > 0.003:
            return {}, "adjusted"
        if not math.isclose(value, compare, rel_tol=1e-6):
            return {}, "conflict"
        if not math.isclose(first[4], close, rel_tol=1e-6):
            return {"gap": gap}, "closeConflict"
    values = {"gap": gap, "session": first_close / value - 1}
    if not matured:
        return values, None
    path = bars[start : start + len(dates) - 1]
    if not np.array_equal(path[:, 0], dates[1:]):
        return values, "incomplete"
    if not np.isfinite(path[:, 1:]).all() or not (path[:, 1:] > 0).all():
        return values, "invalid"
    if (path[:, 3] > np.minimum(path[:, 1], path[:, 4])).any() or (
        np.maximum(path[:, 1], path[:, 4]) > path[:, 2]
    ).any():
        return values, "invalid"
    if exit_quote and not math.isclose(path[-1, 4], exit_quote[2], rel_tol=1e-6):
        return values, "exitConflict"
    values["holding"] = float(path[-1, 6] / first[6] * (first_close / value) - 1)
    return values, None


def evaluate(db, state, batch, matured):
    """Gross price moves, never a fill assumption. Only complete paths count at expiry."""
    m = state["market"]
    market = MARKETS[m]
    stocks = batch["stocks"]
    sector = {s: v[1] for s, v in stocks.items()}
    order = {
        "combined": {s: v[2] for s, v in stocks.items()},
        "price": {s: v[3] for s, v in stocks.items()},
    }
    day = date.fromisoformat(batch["day"])
    steps = batch["horizon"] if matured else 1
    dates = np.asarray([date_id(market.shift(day, i)) for i in range(steps + 1)])
    observed = {kind: {} for kind in (VIEWS if matured else VIEWS[:2])}
    issues = Counter()
    entry = db.get(QUOTES, m, batch["entry"], {})
    exit_quotes = db.get(QUOTES, m, batch["expires"], {}) if matured else {}
    names = list(stocks)
    for offset in range(0, len(names), 128):
        part = names[offset : offset + 128]
        bars = db.read_market(m, set(part))
        for sym in part:
            values, reason = _observe(
                m,
                bars.get(sym),
                state["rows"].get(sym, {}),
                stocks[sym][0],
                dates,
                batch["day"],
                matured,
                entry.get(sym),
                exit_quotes.get(sym),
            )
            if reason:
                issues[reason] += 1
            for field, value in values.items():
                observed[field][sym] = value
    results = {}
    for key, values in observed.items():
        results[key] = {
            "count": len(values),
            "mean": math.fsum(values.values()) / len(values) if values else None,
            **{name: measure(ranks, values, sector) for name, ranks in order.items()},
        }
    return {
        "issues": dict(issues),
        "values": results,
        "entryQuotes": len(stocks.keys() & entry.keys()),
        "exitQuotes": len(stocks.keys() & exit_quotes.keys()) if matured else None,
    }


def track(db, state, h, selected="", now=None):
    if type(h) is not int or h not in HORIZONS:
        raise ValueError("请选择有效的持有周期")
    market = MARKETS[state["market"]]
    now = now or datetime.now(UTC)
    end = min(market.completed(now - DELAY), date.fromisoformat(state["asOf"]))
    if state["coverage"].get("provisional") and str(end) == state["asOf"]:
        end = market.shift(end, -1)
    through = str(end)
    batch, days = _select(db, market, h, now, through, selected)
    if not batch:
        return None
    result = {
        k: batch[k]
        for k in ("market", "day", "created", "entry", "expires", "horizon", "method", "revision")
    }
    result.update(
        through=through,
        days=days,
        size=len(batch["stocks"]),
        issues={},
        values={},
        entryQuotes=None,
        exitQuotes=None,
    )
    if batch["entry"] <= through:
        result.update(evaluate(db, state, batch, batch["expires"] <= through))
    if state["id"] != db.latest(market.code, version_only=True):
        raise ValueError("研究版本有变化，请重新打开")
    return result
