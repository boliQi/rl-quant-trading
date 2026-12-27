"""On-demand charts for the latest completed session. Never used as trading inputs."""

from __future__ import annotations

from collections import defaultdict
from datetime import date, datetime, time, timedelta
import math
import threading
from urllib.parse import quote

from .markets import MARKETS, UTC, date_id, stamp
from .net import Client, FeedError
from .prices import YAHOO, yahoo_symbol
from .store import Store

KEY = "session_bars_v1"
MINUTES = {1: 1, 5: 5}
SOURCES = "Yahoo Finance"
# No synthetic lunch or after-hours points. Auction prints, when present, keep
# their actual timestamps, not the nominal last continuous-trading clock.
OPEN = 9 * 60 + 30


def trading_minutes(market, day, step):
    closing = market.close(day)
    end = closing.hour * 60 + closing.minute
    cut = {"cn": 690, "hk": 720}.get(market.code)
    if cut is None or end <= 780:
        return range(OPEN, end + 1, step)
    return (*range(OPEN, cut + 1, step), *range(780, end + 1, step))


def _number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _clock(i):
    return f"{i // 60:02d}:{i % 60:02d}"


def sessions(market, day, count):
    return [market.shift(day, -i) for i in reversed(range(count))]


def parse(raw, market, symbol, day, count, quote_row, history):
    """Check issuer, dates, prices and reported currency, retaining explicit missing intervals."""
    try:
        result = raw["chart"]["result"][0]
        info = result["meta"]
        timestamps = result["timestamp"]
        values = result["indicators"]["quote"][0]
        prices = values["close"]
        volumes = values.get("volume") or [None] * len(prices)
    except (KeyError, TypeError, IndexError) as exc:
        raise ValueError("该证券暂无可用分时记录") from exc
    step = MINUTES[count]
    ticker = yahoo_symbol(market.code, symbol)
    if (
        info.get("symbol", "").upper() != ticker.upper()
        or info.get("currency") != market.currency
        or info.get("dataGranularity") != f"{step}m"
        or not (len(timestamps) == len(prices) == len(volumes))
        or not 1 <= len(prices) <= 1500
    ):
        raise ValueError("分时数据的证券、币种或采样间隔不一致")
    days = sessions(market, day, count)
    bins = {d: set(trading_minutes(market, d, step)) for d in days}
    ticks = defaultdict(dict)
    previous = None
    for ts, px, v in zip(timestamps, prices, volumes):
        if not _number(ts) or ts != int(ts) or (previous is not None and ts <= previous):
            raise ValueError("分时记录时间重复或异常")
        previous = ts
        moment = datetime.fromtimestamp(ts, market.tz)
        d = moment.date()
        minute = moment.hour * 60 + moment.minute
        if d not in bins or moment.second or moment > market.close(d) or minute < OPEN:
            continue
        # Only HK's closing auction can supply an irregular offset (e.g. 12:06).
        if minute not in bins[d]:
            hour = market.close(d).hour
            if market.code != "hk" or not hour * 60 <= minute <= hour * 60 + 10:
                continue
        if not _number(px) or px <= 0:
            continue
        size = int(v) if _number(v) and v >= 0 and v == int(v) else None
        if (
            minute == {"cn": 690, "hk": 720}.get(market.code)
            and not size
            and market.close(d).hour > 13
        ):
            continue
        ticks[d][minute] = [round(float(px), 6), size]
    output = []
    seen = 0
    for d in days:
        daily = history.get(date_id(d))
        official = (
            quote_row["price"] if d == day else float(daily[4]) if daily is not None else None
        )
        points = ticks[d]
        end = market.close(d)
        last = end.hour * 60 + end.minute
        latest = max(points) if points else None
        close = points[latest][0] if latest is not None else None
        # Minute feeds may omit the closing auction. Clearly label small differences
        # and reject mismatches. A regular-session cash trade must be present.
        if (
            not official
            or not close
            or abs(close / official - 1) > 0.006
            or last - latest > max(15, step * 3)
            or len(points) < max(8, len(bins[d]) // 5)
        ):
            if d == day:
                raise ValueError("该股分时采样不足或与最近收盘价不符，已保留日线")
            points = {}
        if points:
            seen += 1
        times = sorted(bins[d] | set(points))
        output.append(
            {
                "day": str(d),
                "close": official,
                "points": [[_clock(i), *points.get(i, (None, None))] for i in times],
                "samples": len(points),
            }
        )
    if seen < min(3, count):
        raise ValueError("可核对的交易日太少，暂时无法显示五日走势")
    base = quote_row.get("prev")
    if count > 1:
        previous = history.get(date_id(market.shift(days[0], -1)))
        base = float(previous[4]) if previous is not None else None
    base_label = "前收" if count == 1 else "首日前收"
    if not _number(base) or base <= 0:
        base = next(v[1] for r in output for v in r["points"] if v[1] is not None)
        base_label = "首个采样"
    return {
        "symbol": symbol,
        "market": market.code,
        "day": str(day),
        "step": step,
        "fetched": stamp(),
        "source": SOURCES,
        "zone": market.timezone,
        "base": base,
        "baseLabel": base_label,
        "days": output,
        "official": quote_row["price"],
        "complete": seen == count,
    }


def fetch(client, db: Store, market, symbol, day, count, quote_row):
    ticker = yahoo_symbol(market.code, symbol)
    start = market.shift(day, 1 - count)
    stop = day + timedelta(days=1)
    params = {
        "period1": int(datetime.combine(start, time.min, market.tz).timestamp()),
        "period2": int(datetime.combine(stop, time.min, market.tz).timestamp()),
        "interval": f"{MINUTES[count]}m",
        "includePrePost": "false",
        "events": "div,splits",
    }
    raw = client.json(
        YAHOO + quote(ticker, safe=""), params=params, gap=2.0, timeout=14, max_bytes=1_000_000
    )
    array = db.series(market.code, symbol)
    history = {int(r[0]): r for r in array[-15:]} if array is not None else {}
    try:
        return parse(raw, market, symbol, day, count, quote_row, history)
    except (KeyError, IndexError, AttributeError, TypeError, OverflowError, OSError) as exc:
        raise ValueError("分时记录不完整，请保留日线视图") from exc


class Reader:
    """Single request at a time, reading a fixed symbol from an existing snapshot."""

    def __init__(self, view):
        self.view = view
        self.lock = threading.Lock()
        self.client = Client()
        self.blocked_until = None

    def read(self, market, symbol, count, version, *, busy=False, now=None):
        if (
            not isinstance(market, str)
            or market not in MARKETS
            or not isinstance(symbol, str)
            or type(count) is not int
            or count not in MINUTES
            or type(version) is not int
        ):
            raise ValueError("请选择有效市场、证券和分时范围")
        state = self.view.state(market)
        if state["id"] != version or symbol not in state["rows"]:
            raise ValueError("行情已变更，请重新选择证券")
        quote_row = state["rows"][symbol]["quote"]
        mk = MARKETS[market]
        day = date.fromisoformat(state["asOf"])
        now = now or datetime.now(UTC)
        if (
            quote_row.get("date") != str(day)
            or not quote_row.get("price")
            or (quote_row.get("amount") or 0) <= 0
            or symbol.endswith(".BJ")
            or day > mk.completed(now)
        ):
            raise ValueError("该证券暂无可核对的收盘后分时记录")
        key = f"{symbol}:{count}"
        cached = self.view.db.get(KEY, market, key)
        if cached and cached["day"] == str(day) and cached["official"] == quote_row["price"]:
            return {**cached, "id": version, "cached": True}
        if (now.astimezone(mk.tz).date() - day).days > (7 if count == 1 else 46):
            raise ValueError("收盘快照较早，请先更新市场行情")
        if busy or not self.lock.acquire(blocking=False):
            raise ValueError("数据正在更新，请稍后再加载分时")
        try:
            if self.blocked_until:
                if now < self.blocked_until:
                    raise ValueError("分时来源暂不可用，请稍后再试")
                self.blocked_until = None
                self.client = Client()
            try:
                result = fetch(self.client, self.view.db, mk, symbol, day, count, quote_row)
            except FeedError as exc:
                if self.client.blocked:
                    self.blocked_until = now + timedelta(hours=1)
                raise ValueError("分时来源暂未返回可用记录，请稍后重试") from exc
            if self.view.db.latest(market, version_only=True) != version:
                raise ValueError("行情已变更，请重新载入分时")
            self.view.db.put(KEY, market, result, key)
            return {**result, "id": version, "cached": False}
        finally:
            self.lock.release()
