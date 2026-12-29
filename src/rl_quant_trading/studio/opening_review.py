"""Read first-session prices against lists published before the open.

This view never appends a bar, revises a first edition or books a fill. An
optional quote request is limited to the selected published lists.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
import math
import re
import threading

import numpy as np

from .markets import CALENDAR_YEARS, HORIZONS, MARKETS, UTC, cn_limit, date_id
from .net import Client
from .prices import opening_price
from .universe import quotes

LATEST = "before_open"
RECENT = 8
COOLDOWN = timedelta(minutes=3)
CODE = {
    "cn": re.compile(r"[0-9]{6}\.(SH|SZ|BJ)"),
    "hk": re.compile(r"[0-9]{5}\.HK"),
    "us": re.compile(r"[A-Z][A-Z0-9.-]{0,13}"),
}


def key(record):
    return f"{record['horizon']}|{record['day']}"


def brief(record, created, version):
    """Keep the comparison reproducible without copying private budgets and quantities."""
    return {
        "version": version,
        "created": created,
        "method": record["method"],
        "items": [
            {
                "symbol": p["symbol"],
                "name": p["name"],
                "price": p["price"],
                "low": p["levels"]["low"],
                "high": p["levels"]["high"],
                "funded": bool(p["sizing"]["shares"] > 0 and not p.get("blockers")),
            }
            for p in record["items"]
        ],
    }


def _valid(market, record, now):
    day = date.fromisoformat(record["day"])
    entry = market.shift(day, 1)
    opening = datetime.combine(entry, time(9, 30), market.tz)
    created = datetime.fromisoformat(record["created"])
    return (
        day.year in CALENDAR_YEARS
        and entry.year in CALENDAR_YEARS
        and market.session(day)
        and str(entry) == record["entry"]
        and opening == datetime.fromisoformat(record["opening"])
        and created < opening
        and created <= now
    )


def _lists(db, record, now):
    first = brief(record, record["created"], record["id"])
    result = {"first": first}
    last = db.get(LATEST, record["market"], key(record))
    if (
        last
        and last["version"] > record["id"]
        and datetime.fromisoformat(first["created"])
        <= datetime.fromisoformat(last["created"])
        < datetime.fromisoformat(record["opening"])
        and datetime.fromisoformat(last["created"]) <= now
    ):
        result["latest"] = last
    return result


def _positive(*nums):
    return all(isinstance(x, (float, int)) and math.isfinite(x) and x > 0 for x in nums)


def from_quote(q, entry, reference):
    """Reject a previous session, empty open or changed ex-date reference."""
    if q.get("date") != entry:
        return None, "absent"
    if not _positive(*(q.get(k) for k in ("open", "high", "low", "price", "shares", "amount"))):
        return None, "inactive"
    if not (q["low"] <= min(q["open"], q["price"]) <= max(q["open"], q["price"]) <= q["high"]):
        return None, "bad"
    if not _positive(q.get("prev"), reference) or abs(q["prev"] / reference - 1) > 0.003:
        return None, "adjusted"
    return q["open"], None


def from_daily(bars, signal, entry, reference):
    if bars is None or not len(bars):
        return None, "absent"
    i, j = np.searchsorted(bars[:, 0], [signal, entry])
    if j >= len(bars) or bars[j, 0] != entry:
        return None, "absent"
    if i + 1 != j or bars[i, 0] != signal:
        return None, "adjusted"
    prior, current = bars[i], bars[j]
    if not _positive(*current[1:7]) or not (current[3] <= current[1] <= current[2]):
        return None, "bad"
    if (
        not _positive(prior[4], prior[6], reference)
        or abs(prior[4] / reference - 1) > 0.003
        or abs((prior[6] / prior[4]) / (current[6] / current[4]) - 1) > 0.003
    ):
        return None, "adjusted"
    return float(current[1]), None


def position(plan, market, opening, issue):
    if issue:
        return {**plan, "result": issue, "open": None, "gap": None, "inside": None}
    opening = opening_price(opening, market)
    gap = opening / opening_price(plan["price"], market) - 1
    inside = plan["low"] <= opening <= plan["high"]
    badge = "inside" if inside else "below" if opening < plan["low"] else "above"
    if market == "cn" and gap >= cn_limit(plan["symbol"]):
        badge = "blocked"
    return {**plan, "result": badge, "open": opening, "gap": gap, "inside": inside}


class Reader:
    def __init__(self, view):
        self.view = view
        self.client = Client()
        self.cache = {}
        self.lock = threading.Lock()
        self.blocked_until = None

    def _prices(self, market, entry, codes, refresh, busy, now):
        """Cache only frozen opening-price inputs, never the rest of the intraday feed."""
        cache_key = (market.code, str(entry), tuple(sorted(codes)))
        cache = self.cache.get(cache_key)
        fresh = cache and now < cache[0] + COOLDOWN
        if not refresh or fresh:
            return cache
        if not codes:
            raise ValueError("这期没有可以核对的股票")
        if busy or not self.lock.acquire(blocking=False):
            raise ValueError("正在读取行情，请稍后重试")
        try:
            cache = self.cache.get(cache_key)
            if cache and now < cache[0] + COOLDOWN:
                return cache
            if self.blocked_until:
                if now < self.blocked_until:
                    raise ValueError("行情源暂不可用，请稍后再试")
                self.client = Client()
                self.blocked_until = None
            data = quotes(self.client, market, list(cache_key[-1]), entry)
            if self.client.blocked:
                self.blocked_until = now + timedelta(hours=1)
            # Cache empty replies too. A partial reply cannot erase a valid opening
            # or turn conflicting readings into a confirmation.
            saved = dict(cache[1]) if cache else {}
            for code in codes:
                quote = data.get(code, {})
                candidate, issue = from_quote(quote, str(entry), quote.get("prev"))
                previous = saved.get(code)
                if previous and previous["issue"] == "conflict":
                    continue
                if previous and previous["open"]:
                    if issue:
                        continue
                    if previous["open"] != candidate or previous["prev"] != quote["prev"]:
                        candidate, issue = None, "conflict"
                saved[code] = {
                    "open": candidate,
                    "prev": quote.get("prev") if candidate else None,
                    "issue": issue,
                }
            self.cache = {k: v for k, v in self.cache.items() if v[0] + timedelta(days=2) > now}
            self.cache[cache_key] = (now, saved)
            return now, saved
        finally:
            self.lock.release()

    def read(self, code, h, version, day="", *, refresh=False, busy=False, now=None):
        if (
            not isinstance(code, str)
            or code not in MARKETS
            or type(h) is not int
            or h not in HORIZONS
            or type(version) is not int
            or not isinstance(day, str)
        ):
            raise ValueError("请选择有效的市场、周期和版本")
        now = now or datetime.now(UTC)
        market = MARKETS[code]
        state = self.view.state(code)
        if state["id"] != version:
            raise ValueError("研究版本有变化，请重新打开核对")
        db = self.view.db
        records = [
            r
            for r in reversed(db.editions(code, h, limit=RECENT))
            if r["day"] <= state["asOf"] and _valid(market, r, now)
        ]
        if not records and not refresh:
            return {"id": version, "dates": []}
        record = (
            next((r for r in records if r["day"] == day), None)
            if day
            else records[0]
            if records
            else None
        )
        if not record:
            raise ValueError("找不到这期盘前首版")
        lists = _lists(db, record, now)
        codes = {p["symbol"] for group in lists.values() for p in group["items"]}
        if len(codes) > 10 or any(not CODE[code].fullmatch(x) for x in codes):
            raise ValueError("盘前名单包含无法核实的证券代码")
        entry = date.fromisoformat(record["entry"])
        opened = now >= datetime.fromisoformat(record["opening"])
        settled = market.completed(now) >= entry and (
            state["asOf"] > str(entry)
            or (state["asOf"] == str(entry) and not state["coverage"].get("provisional"))
        )
        available = opened and not settled and now.astimezone(market.tz).date() == entry
        if refresh and not available:
            raise ValueError("只能在首次开盘当天、收盘数据入库前手动读取")
        cache = self._prices(market, entry, codes, refresh, busy, now) if opened else None
        through = date_id(entry)
        signal = date_id(date.fromisoformat(record["day"]))
        bars = db.read_market(code, codes) if settled else {}

        def inspect(plan):
            symbol = plan["symbol"]
            ref = plan["price"]
            if settled:
                value, issue = from_daily(bars.get(symbol), signal, through, ref)
                q = state.get("rows", {}).get(symbol, {}).get("quote", {})
                if value and q.get("date") == str(entry):
                    other, problem = from_quote(q, str(entry), ref)
                    if other and not math.isclose(value, other, rel_tol=1e-6):
                        return position(plan, code, None, "conflict")
                    if problem == "adjusted":
                        return position(plan, code, None, problem)
                return position(plan, code, value, issue)
            if cache:
                stored = cache[1][symbol]
                if stored["issue"]:
                    return position(plan, code, None, stored["issue"])
                if not _positive(ref) or abs(stored["prev"] / ref - 1) > 0.003:
                    return position(plan, code, None, "adjusted")
                return position(plan, code, stored["open"], None)
            return position(
                plan, code, None, "waiting" if not opened else "unread" if available else "absent"
            )

        result = {
            "id": version,
            "through": state["asOf"],
            "day": record["day"],
            "entry": record["entry"],
            "expires": record["expires"],
            "opening": record["opening"],
            "dates": [r["day"] for r in records],
            "source": "daily"
            if settled
            else "quote"
            if cache
            else "pending"
            if not opened
            else "none",
            "readAt": cache[0].isoformat(timespec="seconds") if cache and not settled else None,
            "retryAt": (cache[0] + COOLDOWN).isoformat(timespec="seconds")
            if cache and available
            else None,
            "online": bool(available and codes),
            "lists": {
                k: {**g, "items": [inspect(p) for p in g["items"]]} for k, g in lists.items()
            },
        }
        if db.latest(code, version_only=True) != version:
            raise ValueError("研究版本有变化，请重新打开核对")
        return result
