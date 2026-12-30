"""Daily histories, independent quote checks, and bounded incremental updates."""

from __future__ import annotations

from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, datetime, timedelta, timezone
import re
from urllib.parse import quote

import numpy as np

from .markets import CALENDAR_YEARS, Market, date_id, iso
from .net import Client, FeedError
from .store import Store

CSI_INDEX = "https://www.csindex.com.cn/csindex-home/perf/index-perf"
YAHOO = "https://query1.finance.yahoo.com/v8/finance/chart/"
EM_KLINE = "https://push2his.eastmoney.com/api/qt/stock/kline/get"
TENCENT_KLINE = "https://web.ifzq.gtimg.cn/appstock/app/"
TENCENT_NEW = "https://proxy.finance.qq.com/ifzqgtimg/appstock/app/newfqkline/get"
BSE_OPEN = date(2021, 11, 15)
SOURCES = {
    "yahoo": "Yahoo Finance",
    "em": "东方财富",
    "tencent": "腾讯证券",
    "csi": "中证指数",
    "csi_checked": "中证指数 · 最新一日由腾讯和 Yahoo Finance 互校",
    "baostock": "BaoStock",
    "baostock_pct": "BaoStock · 按前收参考价复权",
}
LIMIT = 1550
PRICE_EPS = 0.003
IDLE_REF = "idle_quote_check_v1"


def yahoo_symbol(market: str, symbol: str) -> str:
    if symbol.startswith("^"):
        return symbol
    if market == "cn":
        return symbol.replace(".SH", ".SS")
    if market == "hk":
        return str(int(symbol.split(".")[0])).zfill(4) + ".HK"
    return symbol.replace(".", "-")


def clean_bars(rows, through: date, *, index=False, full=False) -> np.ndarray:
    x = np.asarray(rows, dtype="<f8")
    if x.ndim != 2 or x.shape[1] != 7 or not len(x):
        raise FeedError("日线为空")
    valid = np.isfinite(x).all(axis=1) & (x[:, 0] <= date_id(through))
    earliest = 19000101 if full else 19900101
    valid &= (x[:, 0] >= earliest) & (x[:, 1:5] > 0).all(axis=1) & (x[:, 6] > 0)
    valid &= x[:, 2] >= np.maximum(x[:, 1], x[:, 4]) * 0.9999
    valid &= x[:, 3] <= np.minimum(x[:, 1], x[:, 4]) * 1.0001
    valid &= x[:, 5] >= 0
    if not index:
        valid &= x[:, 5] > 0
    x = x[valid]
    if not len(x) or not (np.diff(x[:, 0]) > 0).all():
        raise FeedError("无有效交易日或日线时间重复")
    return x if full else x[-LIMIT:]


def opening_price(value, market: str) -> float:
    """Undo float32 storage noise at a quoted decimal, preserving finer prices."""
    price = float(value)
    if not 0 < price < 100_000_000:
        return price
    decimal = round(price, {"cn": 2, "hk": 3, "us": 4}[market])
    return decimal if float(np.float32(decimal)) == price else price


def same_entry_basis(prior, current, reference):
    """An unchanged previous close alone cannot rule out a split or dividend at entry."""
    values = np.array([prior[4], prior[6], current[4], current[6], reference], dtype=float)
    return bool(
        np.all(np.isfinite(values) & (values > 0))
        and abs(prior[4] / reference - 1) <= 0.003
        and abs((prior[6] / prior[4]) / (current[6] / current[4]) - 1) <= 0.003
    )


def _agrees(a, b, tolerance=PRICE_EPS):
    return bool(a and b and a > 0 and b > 0 and abs(a / b - 1) <= tolerance)


def archive_matches(bars, quote_row, reference=None):
    """Validate display-only history against a dated reference without carrying a price forward."""
    if bars is None or len(bars) < 2 or not quote_row.get("date") or not quote_row.get("price"):
        return False
    try:
        day = date.fromisoformat(quote_row["date"])
        lag = (day - date.fromisoformat(iso(bars[-1, 0]))).days
    except (ValueError, TypeError, OverflowError):
        return False
    if lag < 0:
        return False
    if _agrees(bars[-1, 4], quote_row["price"]):
        return True
    # Some HK quotes change on days with no share trades. Keep such an
    # observation separately, bound to the price tape that supplied it.
    if (
        reference
        and quote_row.get("amount") == 0
        and quote_row.get("shares") == 0
        and lag > 0
        and reference.get("day") == str(day)
        and reference.get("last") == int(bars[-1, 0])
        and reference.get("trade") == float(bars[-1, 4])
        and _agrees(reference.get("ref"), quote_row["price"], tolerance=1e-5)
        and _agrees(reference.get("prev"), quote_row.get("prev"), tolerance=1e-5)
    ):
        return True
    return (
        quote_row.get("amount") == 0
        and not quote_row.get("shares")
        and 0 < lag <= 30
        and _agrees(bars[-1, 4], quote_row.get("prev"))
    )


def _point(quote_row: dict) -> np.ndarray | None:
    if not all(
        quote_row.get(k) and quote_row[k] > 0 for k in ("open", "high", "low", "price", "shares")
    ):
        return None
    price = quote_row["price"]
    return np.array(
        [
            int(quote_row["date"].replace("-", "")),
            quote_row["open"],
            quote_row["high"],
            quote_row["low"],
            price,
            quote_row["shares"],
            price,
        ],
        dtype="<f8",
    )


def reconcile_cents(bars, quote_row, through):
    """Reconcile a US close rounded to cents against a higher-precision quote.

    Never relax the normal percentage check. Require all four prices to
    round consistently, exact share volume, date and prior close agreement.
    """
    if (
        len(bars) < 2
        or quote_row.get("date") != str(through)
        or bars[-1, 0] != date_id(through)
        or _agrees(bars[-1, 4], quote_row.get("price"))
    ):
        return bars
    point = _point(quote_row)
    if (
        point is None
        or point[4] >= 2
        or point[5] != bars[-1, 5]
        or not _agrees(bars[-2, 4], quote_row.get("prev"))
        or not np.isclose(bars[-1, 6], bars[-1, 4], rtol=1e-5, atol=0)
        or not np.allclose(np.round(bars[-1, 1:5], 2), bars[-1, 1:5], rtol=0, atol=1e-7)
        or not np.allclose(point[1:5], bars[-1, 1:5], rtol=0, atol=0.0050001)
        or point[2] < max(point[1], point[4])
        or point[3] > min(point[1], point[4])
    ):
        return bars
    result = bars.copy()
    result[-1] = point
    return result


def append_session(existing: np.ndarray, quote_row: dict, previous_day: date, through: date):
    """Append a single session only if the reported reference price still agrees."""
    if (
        not len(existing)
        or existing[-1, 0] != date_id(previous_day)
        or quote_row.get("date") != str(through)
    ):
        return None
    if not _agrees(existing[-1, 4], quote_row.get("prev"), 0.0001):
        # An ex-rights day or a corporate action requires the full adjusted path.
        return None
    point = _point(quote_row)
    if point is None or abs(point[4] / existing[-1, 4] - 1) > 0.35:
        return None
    point[6] *= existing[-1, 6] / existing[-1, 4]
    result = clean_bars(np.vstack([existing, point]), through)
    return result if result[-1, 0] == date_id(through) else None


def yahoo_chart(
    client: Client,
    market: Market,
    symbol: str,
    day: date,
    *,
    since: date | None = None,
) -> dict:
    ticker = yahoo_symbol(market.code, symbol)
    period = {"range": "5y"}
    epoch = datetime(1970, 1, 1, tzinfo=timezone.utc)
    if since is not None:
        if since < date(1900, 1, 1) or day < since:
            raise ValueError("不支持的历史区间")
        # Windows cannot convert all negative timestamps via the system C runtime.
        period = {
            "period1": int(
                (datetime.combine(since, datetime.min.time(), market.tz) - epoch).total_seconds()
            ),
            "period2": int(
                (
                    datetime.combine(day + timedelta(days=1), datetime.min.time(), market.tz)
                    - epoch
                ).total_seconds()
            ),
        }
    return client.json(
        YAHOO + quote(ticker, safe=""),
        params={"interval": "1d", **period, "events": "div,splits"},
        gap=1.6 if since else 1.35,
        timeout=24 if since else 12,
    )


def parse_chart(
    raw, market: Market, symbol: str, quote_row: dict, day: date, *, since=None, index=False
):
    ticker = yahoo_symbol(market.code, symbol)
    epoch = datetime(1970, 1, 1, tzinfo=timezone.utc)
    data = raw["chart"]["result"][0]
    meta = data["meta"]
    if meta["symbol"].upper() != ticker.upper() or meta.get("currency") != market.currency:
        raise FeedError("证券代码或币种不一致")
    if since and meta.get("dataGranularity") != "1d":
        raise FeedError("历史频率不是日线")
    q = data["indicators"]["quote"][0]
    closes = data["indicators"]["adjclose"][0]["adjclose"]
    days = [
        date_id((epoch + timedelta(seconds=t)).astimezone(market.tz).date())
        for t in data["timestamp"]
    ]
    x = np.column_stack(
        [days, q["open"], q["high"], q["low"], q["close"], q["volume"], closes]
    ).astype("<f8")
    # Some HK half-day bars arrive with zero volume. Use the independently
    # timestamped full OHLC quote, never an invented volume or a carried fill.
    if (
        len(x)
        and x[-1, 0] == date_id(day)
        and not x[-1, 5] > 0
        and quote_row.get("date") == str(day)
    ):
        point = _point(quote_row)
        if point is not None and _agrees(meta.get("regularMarketPrice"), point[4]):
            x[-1] = point
    if since:
        x = x[x[:, 0] >= date_id(since)]
    bars = clean_bars(x, day, index=index or symbol == market.benchmark, full=bool(since))
    return reconcile_cents(bars, quote_row, day) if market.code == "us" and not index else bars


def _yahoo(
    client: Client,
    market: Market,
    symbol: str,
    quote_row: dict,
    day: date,
    *,
    since: date | None = None,
    index=False,
) -> np.ndarray:
    raw = yahoo_chart(client, market, symbol, day, since=since)
    return parse_chart(raw, market, symbol, quote_row, day, since=since, index=index)


def _em(client: Client, market: Market, symbol: str, quote_row: dict, day: date) -> np.ndarray:
    if market.code == "cn":
        sid = ("1." if symbol.endswith(".SH") else "0.") + symbol[:6]
    elif market.code == "hk":
        sid = "116." + symbol[:5]
    else:
        suffix = quote_row.get("id", "").split(".")[-1]
        sid = {"OQ": "105.", "N": "106.", "A": "107.", "AM": "107."}.get(suffix, "105.") + symbol
    raw = client.json(
        EM_KLINE,
        params={
            "secid": sid,
            "klt": 101,
            "fqt": 1,
            "lmt": 1400 if market.code == "hk" else LIMIT,
            "end": 20500101,
            "fields1": "f1,f2,f3,f4,f5,f6",
            "fields2": "f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61",
        },
        gap=0.78,
    )
    data = raw["data"]
    if not data or data["code"] != sid.split(".", 1)[1]:
        raise FeedError("未匹配历史代码")
    rows = []
    multiplier = 100 if market.code == "cn" else 1
    for line in data["klines"]:
        dt, op, close, high, low, vol = line.split(",")[:6]
        rows.append(
            [int(dt.replace("-", "")), op, high, low, close, float(vol) * multiplier, close]
        )
    return clean_bars(rows, day)


def _tencent(
    client: Client,
    market: Market,
    symbol: str,
    quote_row: dict,
    day: date,
    *,
    window: tuple[date, date] | None = None,
    idle_reference: dict | None = None,
) -> np.ndarray:
    from .universe import vendor_code

    ticker = vendor_code(market.code, symbol)
    if market.code == "us":
        full = quote_row.get("id", "")
        if not re.fullmatch(r"[A-Z.]+\.(?:OQ|N|AM|A)", full):
            raise FeedError("美股缺少交易所标识")
        ticker = "us" + full
    prefix = {"cn": "", "hk": "hk", "us": "us"}[market.code]
    # The legacy endpoint can return just today's quote for a Beijing ticker.
    bj = market.code == "cn" and symbol.endswith(".BJ")
    url = TENCENT_NEW if bj else TENCENT_KLINE + prefix + "fqkline/get"
    dates = ",".join(map(str, window)) if window else ","
    data = client.json(url, params={"param": f"{ticker},day,{dates},640,qfq"}, gap=1.25)["data"][
        ticker
    ]
    rows = []
    for bar in data.get("qfqday") or data["day"]:
        dt, op, close, high, low, vol = bar[:6]
        if (bj and dt < str(BSE_OPEN)) or (window and not str(window[0]) <= dt <= str(window[1])):
            continue
        rows.append(
            [
                int(dt.replace("-", "")),
                op,
                high,
                low,
                close,
                float(vol) * (100 if market.code == "cn" else 1),
                close,
            ]
        )
    bars = clean_bars(rows, day)
    if idle_reference is not None and market.code == "hk" and len(rows) >= 3 and len(bars) > 1:
        # Zero-volume close and prior reference can corroborate the current
        # quote. Neither becomes a tradable observation or a chart point.
        prev, end = rows[-2:]
        if (
            int(bars[-1, 0]) <= prev[0] < end[0] <= date_id(day)
            and end[5] == 0
            and iso(end[0]) == quote_row.get("date")
            and all(_agrees(float(end[i]), float(end[4]), 1e-5) for i in (1, 2, 3))
            and all(x[5] == 0 for x in rows if x[0] > bars[-1, 0])
        ):
            idle_reference.update(
                day=iso(end[0]),
                last=int(bars[-1, 0]),
                trade=float(bars[-1, 4]),
                ref=float(end[4]),
                prev=float(prev[4]),
            )
    return reconcile_cents(bars, quote_row, day) if market.code == "us" else bars


def confirmed_last_close(official, supplement, check, market, day):
    """Bridge one delayed CSI close only. Cross-check the existing series and all four prices."""
    if (
        market.code != "cn"
        or market.benchmark != "000300.SH"
        or not market.session(day)
        or len(official) < 300
        or len(supplement) < 21
        or not len(check)
        or any(x.ndim != 2 or x.shape[1] != 7 for x in (official, supplement, check))
        or official[-1, 0] != date_id(market.shift(day, -1))
        or supplement[-1, 0] != date_id(day)
        or check[-1, 0] != date_id(day)
    ):
        raise FeedError("沪深 300 最新收盘日期未能核对")
    expected = [market.shift(day, -n) for n in range(20, 0, -1)]
    if all(d.year in CALENDAR_YEARS for d in expected) and not np.array_equal(
        official[-20:, 0], [date_id(d) for d in expected]
    ):
        raise FeedError("沪深 300 近期交易日不连续")
    if (
        not np.all(np.diff(official[-20:, 0]) > 0)
        or not np.isfinite(supplement[-1, 1:5]).all()
        or not np.array_equal(official[-20:, 0], supplement[-21:-1, 0])
        or not np.allclose(official[-20:, 1:5], supplement[-21:-1, 1:5], rtol=0, atol=0.02)
        or not np.allclose(check[-1, 1:5], supplement[-1, 1:5], rtol=0, atol=0.02)
    ):
        raise FeedError("沪深 300 两个来源的开高低收未能核对")
    point = supplement[-1].copy()
    # Volume units differ. The benchmark is a price index.
    point[5] = 0
    point[6] = point[4]
    combined = clean_bars(np.vstack([official, point]), day, index=True)
    if combined[-1, 0] != date_id(day):
        raise FeedError("沪深 300 收盘无效")
    return combined


def fetch_index(client: Client, market: Market, day: date) -> tuple[str, np.ndarray]:
    if market.code != "cn":
        bars = _yahoo(client, market, market.benchmark, {}, day)
        name = "yahoo"
    else:
        raw = client.json(
            CSI_INDEX,
            params={"indexCode": "000300", "startDate": "20200102", "endDate": str(date_id(day))},
        )
        rows = [
            [
                d["tradeDate"],
                d["open"],
                d["high"],
                d["low"],
                d["close"],
                d.get("tradingVol") or 0,
                d["close"],
            ]
            for d in raw["data"]
            if d["indexCode"] == "000300"
        ]
        bars = clean_bars(rows, day, index=True)
        name = "csi"
        if bars[-1, 0] == date_id(market.shift(day, -1)) and len(bars) >= 300:
            from .indices import BOOK, read_cn_hk

            spec = next(s for s in BOOK["cn"] if s.key == market.benchmark)
            supplement = read_cn_hk(client, spec, day, day)
            check = _yahoo(client, market, market.benchmark, {}, day, index=True)
            bars = confirmed_last_close(bars, supplement, check, market, day)
            name = "csi_checked"
    if len(bars) < 300:
        raise FeedError("基准数据不足")
    return name, bars


def fetch_history(client: Client, market: Market, row: dict, day: date):
    code, q = row["symbol"], row["quote"]
    if q.get("date") != day.isoformat():
        raise FeedError("缺少同日交叉报价")
    order = {
        "cn": ["em", "yahoo", "tencent"],
        "hk": ["em", "yahoo", "tencent"],
        "us": ["yahoo", "tencent", "em"],
    }[market.code]
    if code.endswith(".BJ"):
        order = ["tencent", "em"]
    issues = []
    single = None
    for key in order:
        try:
            method = {"yahoo": _yahoo, "em": _em, "tencent": _tencent}[key]
            bars = method(client, market, code, q, day)
            if (
                market.code == "cn"
                and key == "yahoo"
                and day.year in CALENDAR_YEARS
                and q.get("amount", 0) > 0
                and iso(bars[-1, 0]) < str(day)
            ):
                # The history can stop at yesterday even when two or more days
                # are missing locally. Apply exactly the single-day checks used
                # on a warm cache. Never bridge a missing session or ex-date.
                closed = append_session(bars, q, market.shift(day, -1), day)
                if closed is not None:
                    return key + "+qt", closed
            if iso(bars[-1, 0]) != str(day):
                raise FeedError("未同步至最近收盘")
            if not _agrees(bars[-1, 4], q.get("price")):
                raise FeedError("收盘价交叉核对不一致")
            if len(bars) == 1:
                if single is None:
                    single = (key, bars)
                continue
            return key, bars
        except (ValueError, IndexError, TypeError, KeyError, FeedError) as exc:
            issues.append(f"{key} {str(exc)[:60]}")
    if single is not None:
        return single
    raise FeedError(" / ".join(issues))


def preserve_history(previous, incoming):
    """Keep a longer verified history if a shorter download only adds a recent tail.

    Require matching dated OHLCV and adjusted prices around the seam. Reject
    rebased shares or unmatched corporate actions rather than guessing a split.
    """
    if (
        previous is None
        or len(previous) < 20
        or len(incoming) < 21
        or previous[0, 0] >= incoming[0, 0]
        or previous[-1, 0] >= incoming[-1, 0]
    ):
        return None
    end = int(np.searchsorted(incoming[:, 0], previous[-1, 0], side="right"))
    if end < 20 or not 1 <= len(incoming) - end <= 10:
        return None
    # Some providers omit a traded session from an otherwise compatible
    # series. Require *every* one of the last 20 saved bars to be present
    # in the new series. Only the incoming series may contain extra days.
    a = previous[-20:]
    offsets = np.searchsorted(incoming[:end, 0], a[:, 0])
    if offsets[-1] >= end or end - offsets[0] > 40:
        return None
    b = incoming[offsets]
    if not (
        np.array_equal(a[:, 0], b[:, 0])
        and np.all(a[:, 1:] > 0)
        and np.all(b[:, 1:] > 0)
        and np.allclose(a[:, 1:5], b[:, 1:5], rtol=0.00025, atol=0.00005)
        and np.allclose(a[:, 5], b[:, 5], rtol=0.001, atol=2)
    ):
        return None
    ratio = b[:, 6] / a[:, 6]
    if not np.allclose(ratio, ratio[-1], rtol=0.00008, atol=0):
        return None
    retained = previous.copy()
    retained[:, 6] *= float(np.median(ratio))
    # Keep the original raw prices and volumes for overlapping dates.
    tail = incoming[offsets[0] :].copy()
    tail[offsets - offsets[0]] = retained[-len(a) :]
    return np.vstack([retained[: -len(a)], tail])[-LIMIT:]


def quote_issue(q):
    """Missing fields and conflicting prices call for different checks."""
    try:
        point = _point(q)
    except (KeyError, TypeError, ValueError, OverflowError):
        return "gapQuote"
    if point is None or not np.isfinite(point).all():
        return "gapQuote"
    if point[2] < max(point[1], point[4]) * 0.9999 or point[3] > min(point[1], point[4]) * 1.0001:
        return "gapRange"
    return None


def daily_queue(needed, rows, protected, recheck, attempts):
    """Rank only unresolved daily downloads. Keep the calling order on ties."""

    def order(symbol):
        if symbol in protected:
            return (0, 0, False)
        if symbol in recheck:
            return (1, 0, False)
        # Give every other stock a turn before retrying a failed one.
        # Conflicting ranges still have a reported opening print, so seek
        # an independent daily bar. Never append the conflicting quote.
        missing = quote_issue(rows[symbol]["quote"]) == "gapQuote"
        return (2, attempts.get(symbol, 0), missing)

    return sorted(needed, key=order)


def update_panel(
    client: Client,
    db: Store,
    market: Market,
    rows: dict,
    symbols: list[str],
    day: date,
    *,
    workers=3,
    deep=False,
    network_budget=None,
    renew=(),
    recheck=(),
    priority=(),
) -> dict:
    """All downloads are restartable. Old snapshots remain visible while warming the cache."""
    info = db.bar_info(market.code)
    counts, errors = Counter(), {}
    from . import short_sessions

    adjusted = set(renew)
    verify = set(recheck)
    proofs = short_sessions.lookup(db, market, day)
    needed = []
    prev = market.shift(day, -1)
    total = len(symbols)
    previous_id, current_id = date_id(prev), date_id(day)
    for start in range(0, total, 128):
        client.check()
        batch = symbols[start : start + 128]
        previous = {
            s
            for s in batch
            if not deep
            and s not in adjusted
            and (info.get(s, {}).get("last_day") == previous_id or s in verify)
        }
        histories = db.read_market(market.code, previous) if previous else {}
        updates = []
        for symbol in batch:
            if (
                not deep
                and symbol not in verify
                and info.get(symbol, {}).get("last_day") == current_id
            ):
                counts["cache"] += 1
                continue
            if symbol in histories:
                prior = histories[symbol]
                if symbol in verify and len(prior) and prior[-1, 0] == current_id:
                    prior = prior[:-1]
                fresh = append_session(prior, rows[symbol]["quote"], prev, day)
                if fresh is not None:
                    fresh = short_sessions.restore(fresh, proofs.get(symbol))
                    source = info[symbol]["source"].split("+")[0] + "+qt"
                    updates.append((symbol, source, fresh))
                    continue
            needed.append(symbol)
        if updates:
            client.check()
            db.write_bars_many(market.code, updates)
            counts["incremental"] += len(updates)
            client.report(market.code, "bars", start + len(batch) - len(needed), total)
    attempts = {}
    if network_budget is not None and len(needed) > network_budget:
        ledger = db.get("history_attempts", market.code) or {}
        if ledger.get("day") == str(day):
            attempts = {s: n for s, n in ledger["failures"].items() if s in rows}
        counts["deferred"] = len(needed) - network_budget
        needed = daily_queue(needed, rows, set(priority) | adjusted, verify, attempts)[
            :network_budget
        ]
    done = total - len(needed)
    client.report(market.code, "bars", done, total)

    def collect(code):
        from .gapfill import on_refresh

        client.check()
        source, series = fetch_history(client, market, rows[code], day)
        series = on_refresh(db, market.code, code, source.split("+")[0], series)
        series = short_sessions.restore(series, proofs.get(code))
        if len(series) < 2 and info.get(code, {}).get("count", 0) > 1:
            raise FeedError("仅取得最新一日，保留旧历史")
        if not deep and code not in adjusted and len(series) < info.get(code, {}).get("count", 0):
            merged = preserve_history(db.series(market.code, code), series)
            if merged is not None:
                series = merged
                # Preserve the original archive identity while naming the
                # actual supplement(s) used at the seam.
                prior = info[code]["source"].split("+")[0]
                additions = source.replace("tencent", "qt").split("+")
                source = "+".join(dict.fromkeys([prior, *additions]))
        db.write_bars(market.code, code, source, series)
        return source

    with ThreadPoolExecutor(max_workers=workers) as pool:
        pending = {pool.submit(collect, code): code for code in needed}
        try:
            for f in as_completed(pending):
                client.check()
                code = pending[f]
                try:
                    counts[f.result()] += 1
                except FeedError as exc:
                    counts["skipped"] += 1
                    errors[code] = str(exc)
                done += 1
                client.report(market.code, "bars", done, total)
        finally:
            for future in pending:
                future.cancel()
    if counts["deferred"] and needed:
        for code in needed:
            if code in errors:
                attempts[code] = attempts.get(code, 0) + 1
            else:
                attempts.pop(code, None)
        db.put("history_attempts", market.code, {"day": str(day), "failures": attempts})
    db.put("quote_errors", market.code, errors)
    return dict(counts)
