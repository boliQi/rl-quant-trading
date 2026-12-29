"""Once-per-market refresh eligibility for an open, visible desktop.

No background scheduler. A client asks while displaying the workspace. The
service rechecks the persisted local-market date under the job lock.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from .markets import MARKETS, UTC, Market, stamp

DELAY = timedelta(minutes=45)
USER_KEY = "opening_updates"
SCOPE_KEY = "opening_news_scope"
SCOPES = ("focus", "batch", "active", "directory")
ATTEMPT = "opening_attempt"
ONLINE = frozenset({"daily", "research", "expand", "rebuild"})


def provisional(market, day, observed):
    """A same-day quote collected before the settlement buffer still needs verification."""
    if not observed:
        return False
    try:
        dt = datetime.fromisoformat(observed)
    except (TypeError, ValueError):
        return False
    if not dt.tzinfo:
        return False
    local = dt.astimezone(market.tz)
    return local.date() == day and local < market.close(day) + DELAY


def interval(market: Market, now: datetime):
    """Use actual trading closes (including half days), local nominal closes on weekends."""
    local = now.astimezone(market.tz)
    day = local.date()
    ready = market.close(day) + DELAY
    if local < ready:
        day -= timedelta(days=1)
    return market.close(day) + DELAY, market.close(day + timedelta(days=1)) + DELAY


def describe(market, now, state, last):
    start, next_time = interval(market, now)
    key = start.date().isoformat()
    current = (state or {}).get("asOf")
    pending_close = bool((state or {}).get("coverage", {}).get("provisional"))
    refreshed = (state or {}).get("refreshedAt")
    if not refreshed and (state or {}).get("mode") in ONLINE:
        refreshed = state.get("created")
    status = "pending"
    if not current:
        status = "empty"
    elif market.completed(now) > market.completed(start):
        # Do not hit a new closing auction while end-of-day files are still settling.
        status = "settling"
    elif (
        refreshed
        and not pending_close
        and start <= datetime.fromisoformat(refreshed) <= now
        and current == str(market.completed(now))
    ):
        status = "updated"
    elif last.get("cycle") == key:
        status = last["status"]
    return {
        "cycle": key,
        "next": next_time.isoformat(timespec="minutes"),
        "lastSuccess": refreshed,
        "lastAttempt": last.get("time"),
        "state": status,
        "mode": "research"
        if not pending_close and current == str(market.completed(now))
        else "daily",
    }


def summary(workspace, now=None):
    now = now or datetime.now(UTC)
    db = workspace.db
    enabled = db.get(USER_KEY, "all", default=False) is True
    scope = db.get(SCOPE_KEY, "all", default="focus")
    return {
        "enabled": enabled,
        "scope": scope if scope in SCOPES else "focus",
        "markets": {
            m: describe(
                market, now, workspace.state(m, required=False), db.get(ATTEMPT, m, default={})
            )
            for m, market in MARKETS.items()
        },
    }


def mark(db, market, cycle, status):
    db.put(ATTEMPT, market, {"cycle": cycle, "status": status, "time": stamp()})
