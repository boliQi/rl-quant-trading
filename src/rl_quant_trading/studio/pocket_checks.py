"""Public facts for a frozen phone brief. No price fetching, re-training or user state."""

from __future__ import annotations

from datetime import date, datetime
import math

from . import rank_stability
from .markets import MARKETS
from .ranking import report_age_limit
from .views import paired_ranks


def _day(value):
    try:
        return date.fromisoformat(value) if isinstance(value, str) and len(value) == 10 else None
    except ValueError:
        return None


def _known_day(value, cutoff, tz):
    """A timestamp must have its own offset and precede snapshot creation."""
    try:
        at = datetime.fromisoformat(value)
        if at.utcoffset() is not None and at <= cutoff:
            return at.astimezone(tz).date()
    except (TypeError, ValueError, OverflowError):
        pass
    return None


def _number(value):
    return value if type(value) in (int, float) and math.isfinite(value) else None


def financial(data, symbol, reference):
    """Distinguish the report date, the issuer's separate notice and the local receipt."""
    market = data["market"]
    zone = MARKETS[market].tz
    cutoff = datetime.fromisoformat(data["created"])
    day = date.fromisoformat(data["asOf"])
    report = reference["report"]
    period = _day(report["period"])
    if not period or period > day:
        return None
    observed = _known_day(report["observed"], cutoff, zone)
    if report["observed"] and not observed:
        return None
    public = _day(report["published"])
    if report["published"] and not (public and period <= public <= cutoff.astimezone(zone).date()):
        return None
    notice = report.get("resultsNotice") or {}
    notice_day = None
    if (
        market == "hk"
        and notice.get("kind") == "filing"
        and notice.get("symbol") == symbol
        and notice.get("precision") != "date"
        and _known_day(notice.get("observed"), cutoff, zone)
    ):
        notice_day = _known_day(notice.get("published"), cutoff, zone)
        if notice_day and not 0 < (notice_day - period).days <= 120:
            notice_day = None
    basis = (
        "published" if public else "notice" if notice_day else "observed" if observed else "unknown"
    )
    age = (day - period).days
    limit = report_age_limit(market)
    return {
        "period": period.isoformat(),
        "age": age,
        "limit": limit,
        "recent": bool(reference["recent"] and age <= limit),
        "basis": basis,
        "published": public.isoformat() if public else None,
        "noticeDay": notice_day.isoformat() if notice_day else None,
        "observed": observed.isoformat() if observed else None,
        "kind": report["kind"] if report["kind"] in ("单季", "累计", "年报") else None,
        "source": "东方财富" if report["source"] == "东方财富 · 财务指标" else "财务资料",
        "salesYoY": _number(report["salesYoY"]),
        "profitYoY": _number(report["profitYoY"]),
    }


def _trials(data, period, h, ranks, wanted):
    """Compare only matched, dated ranks. Do not report a constant non-tree score as stable."""
    total = len(ranks)
    method = data.get("studies", {}).get(h, {}).get("selected")
    if not isinstance(period, dict):
        return {}
    records = period.get("rows")
    if (
        not total
        or not isinstance(records, list)
        or len(records) != total
        or method not in ("rule", "momentum", "blend", "rolling")
        or period.get("method") != method
    ):
        return {}
    output = {}
    offset = 0 if h == "5" else 1
    live = method == "blend"
    source = offset if live else offset + 2
    seen = set()
    columns = [set() for _ in range(rank_stability.RUNS)]
    for row in records:
        code = row.get("symbol") if isinstance(row, dict) else None
        if not isinstance(code, str) or code not in ranks or code in seen:
            return {}
        seen.add(code)
        series = row.get("overall" if live else "blend")
        if (
            not isinstance(series, list)
            or len(series) != rank_stability.RUNS
            or any(type(v) is not int or not 1 <= v <= total for v in series)
            or source >= len(ranks[code])
            or series[0] != ranks[code][source]
        ):
            return {}
        # Each run must rank the entire same pool exactly once, even outside the five cards.
        for column, place in zip(columns, series, strict=True):
            if place in column:
                return {}
            column.add(place)
        if code in wanted:
            output[code] = {"live": live, "places": list(series)}
    return output


def positions(db, data, baskets):
    """Read the matched version once per market and project at most ten cards."""
    ranks = paired_ranks(data)
    trial = rank_stability.read(db, data) if ranks and data.get("priceKey") else None
    periods = (trial or {}).get("periods")
    summary = {}
    for h in ("5", "63"):
        wanted = {p["symbol"] for p in baskets[h]["items"][:5]}
        window = periods.get(h) if isinstance(periods, dict) else None
        runs = _trials(data, window, h, ranks, wanted)
        runs = _trials(data, window, h, ranks, wanted)
        summary[h] = {
            code: {"ranks": ranks[code][:2], "trials": runs.get(code)}
            for code in wanted
            if code in ranks
        }
    return summary
