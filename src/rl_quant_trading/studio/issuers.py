"""Read-only cross-listing research, anchored on exact source organization IDs.

Join listings, never price series or trading signals. Treat the local filing
archive as a reading list. Its original display time can predate observation.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, timedelta
import re
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .events import classify
from .markets import MARKETS, SHANGHAI, UTC
from .notice_history import HREF, _key
from .universe import non_equity

DAYS = 365
KEY = re.compile(r"em:[1-9]\d{6,11}")


def _time(value):
    try:
        item = datetime.fromisoformat(value)
        return item if item.tzinfo else None
    except (TypeError, ValueError):
        return None


def _safe(url):
    if not isinstance(url, str) or len(url) > 2400 or any(c in url for c in "\r\n\t\\"):
        return False
    try:
        u = urlsplit(url)
        return (
            u.scheme in ("https", "http") and bool(u.hostname) and not u.username and not u.password
        )
    except ValueError:
        return False


def _states(view):
    with view.lock:
        return {m: s for m in MARKETS if (s := view.state(m, required=False)) is not None}


def _groups(states, only=None):
    groups = defaultdict(list)
    for market, snapshot in states.items():
        for symbol, row in snapshot["rows"].items():
            key = row.get("issuerKey")
            if (
                (only is not None and key != only)
                or not isinstance(key, str)
                or not KEY.fullmatch(key)
                or row.get("symbol") != symbol
                or non_equity(market, row)
            ):
                continue
            quote = row.get("quote", {}).get("date")
            evidence = snapshot.get("evidence", {}).get(symbol, {})
            groups[key].append(
                {
                    "market": market,
                    "symbol": symbol,
                    "name": row["name"],
                    "asOf": snapshot["asOf"],
                    "created": snapshot["created"],
                    "quoteDay": quote,
                    "listed": row.get("listed") or "",
                    "coverage": {
                        "news": bool(evidence.get("newsChecked")),
                        "newsPartial": bool(evidence.get("newsIncomplete")),
                        "filings": bool(evidence.get("filingsChecked")),
                        "indexOnly": bool(evidence.get("indexOnly")),
                        "fallback": bool(evidence.get("filingsFallback")),
                    },
                }
            )
    for members in groups.values():
        represented = {s["market"] for s in members}
        if len(represented) < 2:
            continue
        # A stock conversion or temporary counter sometimes lingers in the
        # directory next to a quoted issue with the same organization ID.
        current = {s["market"] for s in members if s["quoteDay"] == s["asOf"]}
        for s in members:
            s["secondary"] = s["market"] in current and s["quoteDay"] != s["asOf"]
        yield sorted(members, key=lambda s: (s["secondary"], s["market"], s["symbol"]))


def directory(view):
    states = _states(view)
    return {
        "versions": {m: s["id"] for m, s in states.items()},
        "groups": list(_groups(states)),
    }


def _index(con, listing, now, start, current):
    """Skip an ambiguous symbol entirely. A missing identifier never corroborates a listing."""
    m, symbol = listing["market"], listing["symbol"]
    rows = list(
        con.execute(
            """SELECT number,notice_day,displayed,observed,title,category,link,remote_id
             FROM filing_header INDEXED BY filing_symbol_day
             WHERE market=? AND symbol=? AND displayed BETWEEN ? AND ?
               AND observed<=? ORDER BY displayed DESC,number DESC""",
            (
                m,
                symbol,
                start.isoformat(timespec="seconds"),
                now.astimezone(SHANGHAI).isoformat(timespec="seconds"),
                now.astimezone(UTC).isoformat(timespec="seconds"),
            ),
        )
    )
    identifiers = {row[-1] for row in rows if row[-1]}
    for event in current:
        if (
            event.get("kind") == "filing"
            and event.get("symbol") == symbol
            and event.get("securityId")
            and HREF.fullmatch(str(event.get("url", "")))
            and (seen := _time(event.get("observed")))
            and seen <= now
        ):
            identifiers.add(str(event["securityId"]))
    listing["ambiguous"] = len(identifiers) > 1
    listing["skipped"] = 0
    for number, day, displayed, observed, title, category, link, remote in rows:
        location = HREF.fullmatch(link)
        if (
            len(identifiers) != 1
            or not remote
            or day < listing["listed"]
            or not location
            or location.groups() != (_key(m, symbol), number)
        ):
            listing["skipped"] += 1
            continue
        yield {
            "kind": "filing",
            "symbol": symbol,
            "url": link,
            "source": "东方财富 · 公告",
            "title": title,
            "category": category,
            "published": displayed,
            "observed": observed,
            "precision": "time",
            "securityId": remote,
            "day": displayed[:10],
        }


def _story(event, listing, start, now, origin):
    m, symbol = listing["market"], listing["symbol"]
    published = _time(event.get("published"))
    observed = _time(event.get("observed"))
    if (
        event.get("kind") not in ("news", "filing")
        or event.get("symbol") != symbol
        or not published
        or not observed
        or not published <= observed <= now
        or not event.get("source")
        or not event.get("title")
        or not _safe(event.get("url"))
    ):
        return
    precise = event.get("precision") == "time"
    shown = published.astimezone(SHANGHAI)
    day = shown.date() if precise else published.date()
    if (
        not start.date() <= day <= now.astimezone(SHANGHAI).date()
        or str(published.astimezone(MARKETS[m].tz).date() if precise else day) < listing["listed"]
    ):
        return
    tagged = classify(event)
    location = HREF.fullmatch(event["url"])
    if location and (
        location[1] != _key(m, symbol) or location[2] != event.get("filingId", location[2])
    ):
        return
    if location and (listing.get("ambiguous") or not event.get("securityId")):
        return
    return {
        "kind": event["kind"],
        "market": m,
        "symbol": symbol,
        "origin": origin,
        "day": str(day),
        "published": shown.isoformat(timespec="seconds") if precise else None,
        "observed": observed.astimezone(UTC).isoformat(timespec="seconds"),
        "source": event["source"],
        "title": event["title"],
        "url": event["url"],
        "level": tagged["level"],
        "subject": tagged["subject"],
    }


def _identity(value):
    """Preserve distinct filings with identical titles and distinct dated versions."""
    location = HREF.fullmatch(value["url"])
    if location and value["kind"] == "filing":
        return "filing", location[2], value["day"]
    return value["kind"], value["url"], value["day"], " ".join(value["title"].split()).casefold()


def _upcoming(event, listing, now):
    if (
        event.get("symbol") != listing["symbol"]
        or not _safe(event.get("url"))
        or not event.get("title")
        or not event.get("source")
    ):
        return
    try:
        day = date.fromisoformat(event["day"])
        zone = event["timezone"]
        today = now.astimezone(ZoneInfo(zone)).date()
    except (KeyError, ValueError, TypeError, ZoneInfoNotFoundError):
        return
    seen = _time(event.get("observed"))
    if not seen or seen > now or not today <= day <= today + timedelta(days=120):
        return
    return {
        "market": listing["market"],
        "symbol": listing["symbol"],
        "day": str(day),
        "timezone": zone,
        "title": event["title"],
        "url": event["url"],
        "source": event["source"],
        "observed": seen.astimezone(UTC).isoformat(timespec="seconds"),
        "estimated": bool(event.get("estimated")),
    }


def timeline(view, market, symbol, *, now=None):
    now = now or datetime.now(UTC)
    states = _states(view)
    base = states.get(market)
    row = base and base["rows"].get(symbol)
    if not row:
        raise ValueError("请选择当前名录中的证券")
    key = row.get("issuerKey")
    members = next(_groups(states, key), []) if key else []
    if not any(s["market"] == market and s["symbol"] == symbol for s in members):
        raise ValueError("当前没有可核对的跨市场公司记录")
    start = now.astimezone(SHANGHAI).replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(
        days=DAYS - 1
    )
    close = MARKETS[market].close(date.fromisoformat(base["asOf"]))
    articles = defaultdict(dict)
    appointments = []
    archive = {}
    with view.db.db() as con:
        con.execute("BEGIN")
        for listing in members:
            listing["close"] = (
                MARKETS[listing["market"]]
                .close(date.fromisoformat(listing["asOf"]))
                .astimezone(SHANGHAI)
                .isoformat(timespec="seconds")
            )
            if listing["secondary"]:
                continue
            m, s = listing["market"], listing["symbol"]
            state = states[m]
            if m not in archive:
                a = con.execute(
                    """SELECT MIN(notice_day), MAX(notice_day),COUNT(*),SUM(partial)
                    FROM filing_sheet WHERE market=? AND notice_day BETWEEN ? AND ?""",
                    (m, str(start.date()), str(now.astimezone(SHANGHAI).date())),
                ).fetchone()
                archive[m] = {"from": a[0], "to": a[1], "days": a[2], "partial": a[3] or 0}
            for event in state.get("schedule", {}).get(s, []):
                if appointment := _upcoming(event, listing, now):
                    appointments.append(appointment)
            current = state.get("evidence", {}).get(s, {}).get("items", [])
            for origin, entries in (
                ("archive", _index(con, listing, now, start, current)),
                ("snapshot", current),
            ):
                for event in entries:
                    value = _story(event, listing, start, now, origin)
                    if not value:
                        continue
                    group = articles[_identity(value)]
                    previous = group.get((m, s))
                    # Never attach the observation time of an earlier notice to
                    # a revision carrying a new title or publication time.
                    if previous is None:
                        group[m, s] = value
                    elif any(
                        previous[k] != value[k] for k in ("title", "published", "level", "subject")
                    ):
                        if value["observed"] > previous["observed"]:
                            group[m, s] = value
                    elif value["observed"] < previous["observed"]:
                        group[m, s] = value
    items = []
    for group in articles.values():
        refs = sorted(group.values(), key=lambda v: (v["market"] != market, v["symbol"] != symbol))
        items.append(refs)
    items.sort(
        key=lambda group: max((x["day"], x["published"] or "", x["url"]) for x in group),
        reverse=True,
    )
    return {
        "versions": {m: s["id"] for m, s in states.items()},
        "market": market,
        "symbol": symbol,
        "asOf": base["asOf"],
        "close": close.astimezone(SHANGHAI).isoformat(timespec="seconds"),
        "today": str(now.astimezone(SHANGHAI).date()),
        "start": str(start.date()),
        "archive": archive,
        "members": members,
        "items": items,
        "agenda": sorted(appointments, key=lambda x: (x["day"], x["market"], x["symbol"])),
    }
