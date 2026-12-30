"""Restartable public market ingestion. Keep the last usable inputs when a provider fails."""

from __future__ import annotations

from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import logging

from . import freshness
from .context import recent
from .fundamentals import profiles, read_reports
from .markets import Market, date_id
from .net import Cancelled, Client, FeedError
from .prices import fetch_index, update_panel, SOURCES
from .ranking import _missing
from .store import Store
from .universe import choose, directory, join_listings, quotes

logger = logging.getLogger(__name__)
DEFAULT_SIZE = {"cn": 3200, "hk": 950, "us": 2350}
FINANCE_LINKS = {
    "cn": "https://data.eastmoney.com/bbsj/",
    "hk": "https://hk.eastmoney.com/",
    "us": "https://stock.eastmoney.com/america.html",
}


def _fetch(db, client, m, now, key, period, getter, *, offline, required=False, fraction=0.7):
    old = db.get(key, m) or {}
    if m == "hk" and old and key in ("profiles", "reports", "quotes"):
        # Upgrade old caches on a normal online update, without breaking offline reads.
        field = {"profiles": "currency", "reports": "periodType", "quotes": "securityClass"}[key]
        if not any(field in record for record in old.values()):
            period = 0
    updated = db.updated(key, m)
    if old and (offline or recent(updated, now, hours=period)):
        return old, "cached"
    if not offline:
        client.check()
        try:
            fresh = getter()

            def count(item):
                return len(item.get("instruments", {})) if key == "listings" else len(item)

            if not fresh or count(fresh) < fraction * count(old):
                raise FeedError("覆盖数量明显下降")
            client.check()
            if key == "reports" and old:
                from .financial_history import retain_previous

                retain_previous(db, m, old, fresh)
            db.put(key, m, fresh)
            return fresh, "ok"
        except Cancelled:
            raise
        except Exception as exc:
            logger.warning("%s %s: %s", m, key, type(exc).__name__)
    if old:
        return old, "fallback"
    if required:
        raise FeedError(
            f"{m.upper()} 暂时缺少{ {'listings': '证券名录', 'quotes': '同日行情'}.get(key, '数据') }，请稍后重试"
        )
    return {}, "failed"


def _early(db, market, day, kind, fetched):
    # A response may arrive after the buffer although its request started
    # during it. Persist the request-side marker until a settled read succeeds.
    return freshness.provisional(market, day, fetched) or db.get(
        "unsettled_request", market.code, kind
    ) == str(day)


def _benchmark(db, client, market, day, offline, *, settled=False):
    m, code = market.code, market.benchmark
    detail = db.bar_info(m).get(code, {})
    retry = settled and _early(db, market, day, "index", detail.get("fetched"))
    if not offline and (
        retry or detail.get("last_day") != date_id(day) or detail.get("source") == "csi_checked"
    ):
        try:
            source, bars = fetch_index(client, market, day)
            if bars[-1, 0] == date_id(day) and (
                retry or detail.get("last_day") != date_id(day) or source == "csi"
            ):
                db.write_bars(m, code, source, bars)
                if retry:
                    db.put("unsettled_request", m, None, "index")
                detail = db.bar_info(m)[code]
        except Cancelled:
            raise
        except Exception as exc:
            logger.warning("%s 基准: %s", m, type(exc).__name__)
    if detail.get("last_day") != date_id(day):
        raise FeedError(f"{market.index_name} 暂无 {day} 完整日线，已保留原有快照")
    return detail


def _supply(db, client, market, now, offline):
    m = market.code
    day = market.completed(now)
    client.report(m, "directory", 0, 1)

    def listings():
        company_profiles = profile.result()[0] if profile else None
        data, logs = directory(client, market, day, company_profiles)
        return {"instruments": data, "logs": logs, "day": str(day)}

    with ThreadPoolExecutor(max_workers=3) as pool:
        settled = now >= market.close(day) + freshness.DELAY
        if not offline and not settled:
            for feed in ("quotes", "index"):
                db.put("unsettled_request", m, str(day), feed)
        idx = pool.submit(_benchmark, db, client, market, day, offline, settled=settled)
        report = pool.submit(
            _fetch,
            db,
            client,
            m,
            now,
            "reports",
            8,
            lambda: read_reports(client, m, now),
            offline=offline,
            fraction=0.6,
        )
        profile = pool.submit(
            _fetch,
            db,
            client,
            m,
            now,
            "profiles",
            72,
            lambda: profiles(client, m),
            offline=offline,
        )
        catalog, cat_state = _fetch(
            db,
            client,
            m,
            now,
            "listings",
            16,
            listings,
            offline=offline,
            required=True,
            fraction=0.85,
        )
        items = catalog["instruments"]
        ref = idx.result()
        client.report(m, "directory", 1, 1)
        old = db.get("quotes", m, default={})
        previous_matches = sum(q["date"] == str(day) and q["amount"] > 0 for q in old.values())
        threshold = int(len(items) * (0.42 if m == "hk" else 0.65))

        def count_closes(data):
            return sum(
                q["date"] == str(day)
                and q["amount"] > 0
                and code in items
                and (
                    not items[code].get("profileOnly")
                    or (q.get("currency") == "HKD" and q.get("securityClass") == "GP")
                )
                for code, q in data.items()
            )

        def today():
            data = quotes(client, market, list(items), day)
            matched = count_closes(data)
            if matched < max(threshold, previous_matches * 0.9):
                raise FeedError(f"{day} 收盘报价不完整")
            return data

        early = _early(db, market, day, "quotes", db.updated("quotes", m))
        if previous_matches and settled and early and not offline:
            # A long update can write bars after the buffer using a snapshot taken before it.
            # Keep this cutoff on disk so an interrupted recheck can be resumed.
            # The store timestamps bars to whole seconds. Align the boundary
            # so a refresh completed during this very second is accepted.
            db.put(
                "close_review", m, {"day": str(day), "before": now.isoformat(timespec="seconds")}
            )
        # Intraday requests cannot replace yesterday's completed, broader close.
        prices, price_state = _fetch(
            db,
            client,
            m,
            now,
            "quotes",
            12 if previous_matches >= threshold and not (early and settled) else 0,
            today,
            offline=offline,
            required=True,
            fraction=0.7,
        )
        if early and settled and price_state == "ok":
            db.put("unsettled_request", m, None, "quotes")
        matched = count_closes(prices)
        if matched < max(10, threshold):
            raise FeedError(f"{market.name} {day} 收盘报价不完整，当前研究保留原日期")
        client.report(m, "reports", 0, 1)
        info, profile_state = profile.result() if profile else ({}, "cached")
        reports, rpt_state = report.result()
        client.report(m, "reports", 1, 1)
    feeds = [
        {
            **v,
            "state": cat_state if v["count"] else "failed",
            "kind": "directory",
            "fetched": db.updated("listings", m),
        }
        for v in catalog["logs"]
    ]
    feeds += [
        {
            "name": "腾讯证券 · 收盘快照",
            "count": matched,
            "kind": "quotes",
            "url": "https://stock.qq.com/",
            "state": price_state,
            "fetched": db.updated("quotes", m),
        },
        {
            "name": f"{market.index_name} · {SOURCES.get(ref['source'], '')}",
            "count": ref["count"],
            "state": "cached",
            "kind": "index",
            "fetched": ref["fetched"],
            "url": "https://www.csindex.com.cn/" if m == "cn" else "https://finance.yahoo.com/",
        },
        {
            "name": "东方财富 · 财务指标",
            "kind": "reports",
            "count": len(set(items).intersection(reports)),
            "state": rpt_state,
            "url": FINANCE_LINKS[m],
            "fetched": db.updated("reports", m),
        },
    ]
    if info or m != "cn":
        feeds.append(
            {
                "name": "东方财富 · 公司资料",
                "kind": "directory",
                "state": profile_state,
                "url": FINANCE_LINKS[m],
                "fetched": db.updated("profiles", m),
                "count": len(set(items).intersection(info)),
            }
        )
    rows = join_listings(market, items, prices, info, reports, day)
    if m == "hk":
        from .hk_archive import update_display

        update_display(db, rows)
    return rows, feeds


def request_codes(db: Store, m: str, focus: str = "") -> list[str]:
    """Only public symbols enter a feed request. Check current holdings before watch lists."""
    codes = [focus] if focus else []
    codes.extend(x["symbol"] for x in db.holdings(m))
    codes.extend(x["symbol"] for x in db.watches(m))
    codes.extend(x["symbol"] for x in db.saved() if x["status"] == "tracking" and x["market"] == m)
    return list(dict.fromkeys(codes))


def _check_gap(market, day, fresh, info, limit, previous_count):
    """Do not spend the daily download budget on a known unpublishable gap."""
    if previous_count <= 100:
        return
    current, previous = date_id(day), date_id(market.shift(day, -1))
    ready = sum(info.get(s, {}).get("last_day") in (current, previous) for s in fresh)
    missing = len(fresh) - ready
    if ready + min(limit, missing) < previous_count * 0.60:
        raise FeedError(
            f"至少 {missing:,} 只股票需要补充历史，超出日常更新的 {limit} 只限额。"
            "已保留原研究，请在数据中心选择「扩充日线」，可中途停止并续传。"
        )


def pending_rechecks(info, today, review):
    if not review or review.get("day") != str(today):
        return set()
    cutoff = datetime.fromisoformat(review["before"]).replace(microsecond=0)
    return {
        symbol
        for symbol, record in info.items()
        if record["last_day"] == date_id(today)
        and record.get("fetched")
        and datetime.fromisoformat(record["fetched"]) < cutoff
    }


def supply(
    db: Store,
    client: Client,
    market: Market,
    now: datetime,
    *,
    mode="daily",
    focus="",
    previous_count=0,
    renew=(),
):
    """Allow bounded updates, complete chart/news passes, and offline recalculation."""
    m, day = market.code, market.completed(now)
    if mode not in {"daily", "cached", "research", "news", "scan", "expand", "rebuild", "inspect"}:
        raise ValueError("未知更新模式")
    rows, feeds = _supply(
        db, client, market, now, mode in {"cached", "research", "news", "scan", "inspect"}
    )
    if focus and focus not in rows:
        raise ValueError("缺少该证券")
    info = db.bar_info(m)
    old = [s for s in info if s in rows]
    requested = request_codes(db, m, focus)
    priority = list(dict.fromkeys(requested + list(renew)))
    desired = choose(market, rows, day, DEFAULT_SIZE[m], priority)
    # Liquidity, lot and capitalization rules affect priority and eligibility, not access
    # to daily charts. Every trading line belongs in the history denominator.
    extras = [s for s, r in rows.items() if _missing(market, r, day) == "尚未载入历史"]
    desired = list(dict.fromkeys([*desired, *extras, *old, *rows]))
    fresh = [
        s
        for s in desired
        if (rows[s]["quote"].get("date") == str(day) and rows[s]["quote"].get("amount", 0) > 0)
    ]
    counters = {}
    provisional = now < market.close(day) + freshness.DELAY or any(
        _early(db, market, day, feed["kind"], feed.get("fetched"))
        for feed in feeds
        if feed["kind"] in {"quotes", "index"}
    )
    review = db.get("close_review", m) if not provisional else None
    if mode in {"daily", "inspect", "expand", "rebuild"}:
        limit = (min(200, len(priority) + 55) if old else 80) if mode == "daily" else None
        if mode == "daily":
            _check_gap(market, day, fresh, info, limit, previous_count)
        target = [focus] if mode == "inspect" and focus else fresh
        counters = update_panel(
            client,
            db,
            market,
            rows,
            target,
            day,
            deep=mode == "rebuild",
            network_budget=limit,
            renew=renew,
            recheck=pending_rechecks(info, day, review),
            priority=priority,
        )
        if mode == "inspect" and counters.get("skipped") and focus not in old:
            raise FeedError("未取得可交叉核对的日线，保留原结果")
        info = db.bar_info(m)
        db.put("panel", m, desired)
    pending = pending_rechecks(info, day, review)
    # Bind outstanding rechecks to this snapshot. A new download may already
    # be in progress when the user inspects the previous close.
    if pending:
        rows = rows.copy()
        for s in pending.intersection(fresh):
            rows[s] = {**rows[s], "pendingClose": True}
    eligible = {
        s: info[s]
        for s in fresh
        if s not in pending and info.get(s, {}).get("last_day") == date_id(day)
    }
    if m == "cn" and not provisional and mode in {"daily", "expand", "rebuild"}:
        from .daily_audit import confirm_export

        if confirm_export(db, str(day), rows, eligible):
            info = db.bar_info(m)
            eligible = {s: info[s] for s in eligible}
    sources = Counter(v["source"] for v in eligible.values())
    for key, count in sorted(sources.items()):
        source, *supplements = key.split("+")
        extra = "".join(
            " + " + ("腾讯" if item == "qt" else SOURCES.get(item, item)) + "增量"
            for item in supplements
        )
        feeds.append(
            {
                "name": SOURCES.get(source, key) + extra + " · 日线",
                "kind": "bars",
                "state": "cached",
                "count": count,
                "url": {
                    "em": "https://quote.eastmoney.com/",
                    "tencent": "https://stock.qq.com/",
                    "baostock": "https://www.baostock.com/mainContent?file=stockKData.md",
                    "baostock_pct": "https://www.baostock.com/mainContent?file=stockKData.md",
                    "yahoo": "https://finance.yahoo.com/",
                }.get(source, ""),
                "fetched": max(v["fetched"] for v in eligible.values() if v["source"] == key),
            }
        )
    if len(eligible) < 12:
        raise FeedError("同日历史序列不足 12 只，请稍后重试或扩充样本")
    return (
        rows,
        feeds,
        eligible,
        {
            "target": len(fresh),
            "provisional": provisional,
            "pendingCloses": len(pending.intersection(fresh)),
            "progress": counters,
            "missingHistories": len(fresh) - len(eligible),
            "historyDepth": {
                str(n): sum(record["count"] >= n for record in eligible.values())
                for n in (2, 126, 252, 756, 1260)
            },
        },
    )
