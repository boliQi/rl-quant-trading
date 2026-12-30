"""Read first-session prices against lists published before the open.

This view never appends a bar, revises a first edition or books a fill. An
optional quote request is limited to the selected published lists.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
import math
import re
import threading
from time import monotonic

import numpy as np

from .markets import CALENDAR_YEARS, HORIZONS, MARKETS, UTC, cn_limit, date_id, iso
from .net import Client, FeedError
from .prices import opening_price, same_entry_basis
from .universe import quotes

LATEST = "before_open"
RECENT = 8
COOLDOWN = timedelta(minutes=3)
VERIFY_AFTER = timedelta(minutes=15)
VERIFY_COOLDOWN = timedelta(minutes=10)
CODE = {
    "cn": re.compile(r"[0-9]{6}\.(SH|SZ|BJ)"),
    "hk": re.compile(r"[0-9]{5}\.HK"),
    "us": re.compile(r"[A-Z][A-Z0-9.-]{0,13}"),
}


def key(record):
    return f"{record['horizon']}|{record['day']}"


def _entry_notice(events, symbol, day, created):
    """Show only dated ex-day clues available at publication."""
    for event in events:
        if (
            event.get("kind") != "exDate"
            or event.get("day") != day
            or event.get("symbol", symbol) != symbol
        ):
            continue
        try:
            observed = datetime.fromisoformat(event["observed"])
            if observed.tzinfo is None or observed > datetime.fromisoformat(created):
                continue
        except (TypeError, ValueError, KeyError):
            continue
        return {
            "exDate": {
                "observed": observed.isoformat(timespec="seconds"),
                "source": str(event.get("source") or "公司日程")[:48],
                "estimated": bool(event.get("estimated")),
            }
        }
    return {}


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
                **_entry_notice(p.get("events", []), p["symbol"], record["entry"], created),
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
    if not same_entry_basis(prior, current, reference):
        return None, "adjusted"
    return float(current[1]), None


def position(plan, market, opening, issue):
    if plan.get("exDate") and not issue:
        issue = "adjusted"
    if issue:
        return {**plan, "result": issue, "open": None, "gap": None, "inside": None}
    opening = opening_price(opening, market)
    gap = opening / opening_price(plan["price"], market) - 1
    inside = plan["low"] <= opening <= plan["high"]
    badge = "inside" if inside else "below" if opening < plan["low"] else "above"
    if market == "cn" and gap >= cn_limit(plan["symbol"]):
        badge = "blocked"
    return {**plan, "result": badge, "open": opening, "gap": gap, "inside": inside}


def _outside_range(raw, market, entry):
    """Explain an invalid open even when the daily parser dropped the entire row."""
    if not isinstance(raw, dict) or "chart" not in raw:
        return False
    result = raw["chart"]["result"][0]
    today = [
        i
        for i, stamp in enumerate(result["timestamp"])
        if datetime.fromtimestamp(stamp, market.tz).date() == entry
    ]
    if len(today) != 1:
        return False
    row = result["indicators"]["quote"][0]
    op, hi, lo = (row[key][today[0]] for key in ("open", "high", "low"))
    return _positive(op, hi, lo) and lo <= hi and not lo <= op <= hi


def _second_open(client, market, symbol, entry):
    """Read an independent daily row without repairing it from the quote snapshot."""
    from .prices import parse_chart, yahoo_chart

    signal = market.shift(entry, -1)
    since = signal - timedelta(days=7)
    raw = yahoo_chart(client, market, symbol, entry, since=since)
    bars = parse_chart(raw, market, symbol, {}, entry, since=since)
    j = np.searchsorted(bars[:, 0], date_id(signal))
    prev = float(bars[j, 4]) if j < len(bars) and bars[j, 0] == date_id(signal) else None
    opening, issue = from_daily(bars, date_id(signal), date_id(entry), prev)
    check = {"open": opening, "prev": prev if opening is not None else None, "issue": issue}
    if market.code == "cn" and symbol.endswith((".SH", ".SZ")):
        if issue in ("absent", "bad") and _outside_range(raw, market, entry):
            check["issue"] = "range"
        if opening is not None:
            # Compare raw opens in the same response only. A repeated price is
            # common enough that it cannot overrule corroborating evidence.
            matches = [
                iso(r[0])
                for r in bars
                if date_id(since) <= r[0] < date_id(entry)
                and r[3] <= r[1] <= r[2]
                and math.isclose(r[1], opening, rel_tol=1e-6)
            ]
            if matches:
                check["sameOpenDates"] = matches
    return check


def _merge_check(old, new):
    if old and old["issue"] in ("conflict", "adjusted"):
        return old
    if old and old["open"] and new["issue"] != "adjusted":
        if not new["open"]:
            return old
        if any(not math.isclose(old[k], new[k], rel_tol=1e-6) for k in ("open", "prev")):
            return {"open": None, "prev": None, "issue": "conflict"}
        if old.get("sameOpenDates"):
            dates = set(old["sameOpenDates"]).union(new.get("sameOpenDates", []))
            return {**new, "sameOpenDates": sorted(dates)}
    return new


def _match(stored, ref):
    if not stored:
        return None, "absent"
    if stored["issue"]:
        return None, stored["issue"]
    if not _positive(ref, stored["prev"]) or abs(stored["prev"] / ref - 1) > 0.003:
        return None, "adjusted"
    return stored["open"], None


def _checked(plan, code, quote, daily, *, settled=False, same_open_dates=()):
    """Do not reinterpret an invalid official daily observation as a valid fill."""
    q, qi = quote
    d, di = daily
    repeated = bool(same_open_dates) and code == "cn" and d is not None and not settled
    if "conflict" in (qi, di):
        value, issue = None, "conflict"
    elif "adjusted" in (qi, di):
        value, issue = None, "adjusted"
    elif q is not None and d is not None and not math.isclose(q, d, rel_tol=1e-6):
        value, issue = None, "conflict"
    elif repeated and q is None and not plan.get("exDate"):
        value, issue = None, "repeated"
    elif settled or (q is None and (d is not None or qi == "absent")):
        value, issue = daily
    else:
        value, issue = quote
    row = position(plan, code, value, issue)
    row["evidence"] = {
        "quote": opening_price(q, code) if q is not None else None,
        "daily": opening_price(d, code) if d is not None else None,
        "quoteIssue": qi,
        "dailyIssue": di,
    }
    if repeated:
        row["evidence"]["sameOpenDates"] = list(same_open_dates)
    return row


class Verification:
    """Session-only second reads, limited to the frozen list already checked by the user."""

    def __init__(self):
        self.client = Client()
        self.cache = {}
        self.blocked_until = None

    def get(self, market, entry, codes, now, request, busy, lock):
        key = market.code, str(entry), tuple(sorted(codes))
        cached = self.cache.get(key)
        if not request or (cached and now < cached[0] + VERIFY_COOLDOWN):
            return cached
        if busy or not lock.acquire(blocking=False):
            raise ValueError("正在读取行情，请稍后重试")
        try:
            cached = self.cache.get(key)
            if cached and now < cached[0] + VERIFY_COOLDOWN:
                return cached
            if self.blocked_until:
                if now < self.blocked_until:
                    raise ValueError("日线来源暂不可用，请稍后再试")
                self.client = Client()
                self.blocked_until = None
            saved = dict(cached[1]) if cached else {}
            limit = monotonic() + 30
            stopped = None
            for symbol in key[-1]:
                if monotonic() >= limit:
                    stopped = "time"
                    break
                try:
                    check = _second_open(self.client, market, symbol, entry)
                except (
                    FeedError,
                    OSError,
                    ValueError,
                    IndexError,
                    TypeError,
                    KeyError,
                    OverflowError,
                ):
                    check = {"open": None, "prev": None, "issue": "absent"}
                saved[symbol] = _merge_check(saved.get(symbol), check)
                if self.client.blocked:
                    self.blocked_until = now + timedelta(hours=1)
                    stopped = "provider"
                    break
            self.cache = {k: v for k, v in self.cache.items() if v[0] + timedelta(days=2) > now}
            self.cache[key] = (now, saved, stopped)
            return self.cache[key]
        finally:
            lock.release()


class Reader:
    def __init__(self, view):
        self.view = view
        self.verification = Verification()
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

    def read(self, code, h, version, day="", *, refresh=False, verify=False, busy=False, now=None):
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
        if not records and not refresh and not verify:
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
        # Earlier summaries omitted schedules. Only use the very same pre-open snapshot.
        for group in lists.values():
            if group["version"] == state["id"] and record["day"] == state["asOf"]:
                for plan in group["items"]:
                    if "exDate" not in plan:
                        plan.update(
                            _entry_notice(
                                state.get("schedule", {}).get(plan["symbol"], []),
                                plan["symbol"],
                                record["entry"],
                                group["created"],
                            )
                        )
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
        if (refresh or verify) and not available:
            raise ValueError("只能在首次开盘当天、收盘数据入库前手动读取")
        starts = datetime.fromisoformat(record["opening"]) + VERIFY_AFTER
        if verify and (refresh or not codes or now < starts):
            raise ValueError("开盘至少十五分钟后可单独复核日线")
        cache = self._prices(market, entry, codes, refresh, busy, now) if opened else None
        if cache is not None and not settled:
            verified = self.verification.get(market, entry, codes, now, verify, busy, self.lock)
        else:
            verified = None
        if verify and verified is None:
            raise ValueError("请先查询开盘快照，再核对日线")
        through = date_id(entry)
        signal = date_id(date.fromisoformat(record["day"]))
        bars = db.read_market(code, codes) if settled else {}

        def inspect(plan):
            symbol = plan["symbol"]
            ref = plan["price"]
            if settled:
                daily = from_daily(bars.get(symbol), signal, through, ref)
                q = state.get("rows", {}).get(symbol, {}).get("quote", {})
                if q.get("date") == str(entry):
                    return _checked(plan, code, from_quote(q, str(entry), ref), daily, settled=True)
                return position(plan, code, *daily)
            if cache:
                primary = _match(cache[1][symbol], ref)
                if verified:
                    second = verified[1].get(symbol) or {}
                    return _checked(
                        plan,
                        code,
                        primary,
                        _match(second, ref),
                        same_open_dates=second.get("sameOpenDates", ()),
                    )
                return position(plan, code, *primary)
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
            else "checked"
            if verified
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
            "checkFrom": starts.isoformat(timespec="seconds") if available and cache else None,
            "checkedAt": verified[0].isoformat(timespec="seconds") if verified else None,
            "checkStopped": verified[2] if verified else None,
            "checkAgain": max(
                verified[0] + VERIFY_COOLDOWN, self.verification.blocked_until or verified[0]
            ).isoformat(timespec="seconds")
            if verified and available
            else None,
            "lists": {
                k: {**g, "items": [inspect(p) for p in g["items"]]} for k, g in lists.items()
            },
        }
        if db.latest(code, version_only=True) != version:
            raise ValueError("研究版本有变化，请重新打开核对")
        return result
