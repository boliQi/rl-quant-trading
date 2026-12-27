"""A separate close-only research view of market indices with optional OHLC charts.

Quotes live in a disjoint namespace. No index in this board enters the stock
universe, cross-sectional training, or simulated holdings.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np

from .markets import MARKETS, UTC, date_id, iso
from .net import Cancelled, Client, FeedError
from .prices import TENCENT_KLINE, TENCENT_NEW, SOURCES, _agrees, _yahoo, clean_bars
from .store import Store

CNI = "https://hq.cnindex.com.cn/market/market/getIndexDailyDataWithDataFormat"
PROVIDERS = {**SOURCES, "cni": "国证指数"}


@dataclass(frozen=True)
class Index:
    key: str
    name: str
    first: int
    vendor: str = ""

    @property
    def source(self):
        if self.vendor == "cni":
            return "cni"
        return "tencent" if self.vendor else "yahoo"


BOOK = {
    "cn": (
        Index("000300.SH", "沪深 300", 2004, "sh000300"),
        Index("000001.SH", "上证综指", 1990, "sh000001"),
        Index("399001.SZ", "深证成指", 1991, "cni"),
        Index("399006.SZ", "创业板指", 2010, "cni"),
        Index("000688.SH", "科创 50", 2019, "sh000688"),
        Index("899050.BJ", "北证 50", 2022, "bj899050"),
        Index("000016.SH", "上证 50", 2003, "sh000016"),
        Index("000905.SH", "中证 500", 2005, "sh000905"),
        Index("000852.SH", "中证 1000", 2012, "sh000852"),
        Index("000985.SH", "中证全指", 2005, "sh000985"),
        Index("399005.SZ", "中小 100", 2006, "cni"),
        Index("399317.SZ", "国证 A 指", 2002, "cni"),
        Index("399673.SZ", "创业板 50", 2010, "cni"),
        Index("000510.SH", "中证 A500", 2004, "sh000510"),
        Index("000922.SH", "中证红利", 2004, "sh000922"),
        Index("000015.SH", "上证红利", 2004, "sh000015"),
        Index("000698.SH", "科创 100", 2019, "sh000698"),
        Index("000680.SH", "科创综指", 2019, "sh000680"),
    ),
    "hk": (
        Index("^HSI", "恒生指数", 1986),
        Index("HSCEI", "恒生中国企业指数", 1994, "hkHSCEI"),
        Index("HSTECH", "恒生科技指数", 2014, "hkHSTECH"),
        Index("HSCCI", "恒生香港中资企业指数", 1997, "hkHSCCI"),
        Index("HSF", "恒生金融", 1985, "hkHSF"),
        Index("HSU", "恒生公用事业", 1985, "hkHSU"),
        Index("HSP", "恒生地产", 1985, "hkHSP"),
        Index("HSC", "恒生工商", 1985, "hkHSC"),
    ),
    "us": (
        Index("^GSPC", "标普 500", 1927),
        Index("^IXIC", "纳斯达克综合", 1971),
        Index("^NDX", "纳斯达克 100", 1985),
        Index("^DJI", "道琼斯工业平均", 1900),
        Index("^RUT", "罗素 2000", 1978),
        Index("^SOX", "费城半导体", 1993),
        Index("^VIX", "标普 500 波动率", 1990),
        Index("^MID", "标普中盘 400", 1981),
        Index("^SP600", "标普小盘 600", 1989),
        Index("^NYA", "纽交所综合", 1960),
        Index("^NBI", "纳斯达克生物科技", 1993),
        Index("^BKX", "KBW 银行", 1993),
        Index("^XAU", "费城金银", 1983),
        Index("^HGX", "费城住宅", 2002),
        Index("^DJT", "道琼斯运输", 1992),
        Index("^DJU", "道琼斯公用事业", 1992),
    ),
}


def key(m):
    return "index_" + m


def read_cni(client, spec, through, full):
    code = spec.key.split(".")[0]
    start = date(spec.first, 1, 1) if full else through - timedelta(days=850)
    payload = client.json(
        CNI,
        params={
            "indexCode": code,
            "startDate": str(start),
            "endDate": str(through),
            "frequency": "day",
        },
        gap=1.8,
        timeout=20,
    )
    data = payload["data"]
    if str(data["indexCode"]) != code or data["item"][:6] != [
        "timestamp",
        "current",
        "high",
        "open",
        "low",
        "close",
    ]:
        raise FeedError("国证指数代码或行情列不匹配")
    rows = []
    for record in data["data"]:
        day = date.fromisoformat(record[0])
        if not start <= day <= through or None in record[2:6]:
            # Base dates and some backfilled dates have a close only.
            continue
        hi, op, lo, close = map(float, record[2:6])
        rows.append([date_id(day), op, hi, lo, close, 0, close])
    return clean_bars(sorted(rows), through, index=True, full=True)


def read_cn_hk(client, spec, through, end, *, start=None):
    url = TENCENT_NEW if start is None else TENCENT_KLINE + "fqkline/get"
    raw = client.json(
        url, params={"param": f"{spec.vendor},day,{start or ''},{end},640,qfq"}, gap=1.8, timeout=20
    )
    block = raw["data"][spec.vendor]
    records = block.get("day") or block["qfqday"]
    earliest = max(start or date.min, date(spec.first, 1, 1))
    rows = []
    for row in records:
        day = date.fromisoformat(row[0])
        if not earliest <= day <= min(end, through) or day.weekday() >= 5:
            continue
        # HKEX cancelled all sessions on this day. Some feeds repeat Friday's close.
        if spec.vendor.startswith("hk") and day == date(2023, 7, 17):
            continue
        op, close, hi, lo, volume = map(float, row[1:6])
        # Volume units differ across providers and eras. Do not use this field in calculations.
        rows.append([date_id(day), op, hi, lo, close, volume, close])
    return clean_bars(rows, through, index=True, full=True)


def concatenate(early, late):
    """Join only identical codes and feeds using a complete common window."""
    i = int(np.searchsorted(early[:, 0], late[0, 0]))
    part = early[i:]
    n = len(part)
    if (
        n < 15
        or n > len(late)
        or not np.array_equal(part[:, 0], late[:n, 0])
        or not np.allclose(part[:, 1:5], late[:n, 1:5], rtol=0.0001, atol=0.002)
    ):
        raise FeedError("指数历史相邻区间无法互相核对")
    return np.vstack([early[:i], late])


def fill_cn_sessions(client, spec, bars, through, reference):
    """Only add dates on a reference calendar, bracketed by matching OHLC on both sides."""
    if reference is None or len(bars) < 41:
        return bars
    calendar = reference[:, 0]
    missing = np.setdiff1d(calendar, bars[:, 0], assume_unique=True)
    missing = missing[(missing > bars[19, 0]) & (missing < bars[-20, 0])]
    gaps = np.unique(np.searchsorted(bars[:, 0], missing))
    for offset in reversed(gaps[:4]):
        left, right = int(offset - 20), int(offset + 20)
        start, end = (date.fromisoformat(iso(bars[i, 0])) for i in (left, right - 1))
        try:
            alt = read_cn_hk(client, spec, through, end, start=start)
            required = calendar[(calendar >= bars[left, 0]) & (calendar <= bars[right - 1, 0])]
            if not np.array_equal(alt[:, 0], required) or len(alt) <= 40:
                continue
            # Keep all existing observations and only insert the verified middle.
            anchors = np.vstack((alt[:20], alt[-20:]))
            if not np.array_equal(anchors[:, 0], bars[left:right, 0]) or not np.allclose(
                anchors[:, 1:5], bars[left:right, 1:5], rtol=0.0001, atol=0.002
            ):
                continue
            bars = np.vstack((bars[:offset], alt[20:-20], bars[offset:]))
        except Cancelled:
            raise
        except (FeedError, KeyError, ValueError, TypeError, IndexError):
            continue
    return bars


def fetch_one(client, m, spec, through, *, full, stored=None, reference=None):
    if spec.source == "cni":
        bars = read_cni(client, spec, through, full)
    elif spec.vendor:
        bars = read_cn_hk(client, spec, through, through)
        if full:
            for _ in range(25):
                if len(bars) < 25 or int(bars[0, 0]) <= spec.first * 10000 + 101:
                    break
                stop = date.fromisoformat(iso(bars[24, 0]))
                earlier = read_cn_hk(client, spec, through, stop)
                if earlier[0, 0] >= bars[0, 0]:
                    break
                bars = concatenate(earlier, bars)
            if m == "cn" and not spec.key.endswith(".BJ"):
                bars = fill_cn_sessions(client, spec, bars, through, reference)
    else:
        start = date(spec.first, 1, 1) if full else through - timedelta(days=800)
        bars = _yahoo(client, MARKETS[m], spec.key, {}, through, since=start, index=True)
    if stored is not None and stored[0, 0] < bars[0, 0]:
        bars = concatenate(stored[stored[:, 0] <= date_id(through)], bars)
    if len(bars) < 65 or bars[-1, 0] != date_id(through):
        raise FeedError("指数资料尚未更新到该收盘日")
    if np.max(np.diff([date.fromisoformat(iso(t)).toordinal() for t in bars[:, 0]])) > 35:
        raise FeedError("指数历史缺少整段报价")
    return bars


def refresh(db, client, m, through, *, full=False, report=None):
    before = db.bar_info(key(m))
    errors = {}
    count = 0
    for spec in BOOK[m]:
        client.check()
        item = before.get(spec.key)
        if (
            item
            and item["last_day"] >= date_id(through)
            and not full
            and item["source"] == spec.source
        ):
            continue
        replace_feed = bool(item and item["source"] != spec.source)
        stored = db.series(key(m), spec.key) if item and item["source"] == spec.source else None
        try:
            try:
                reference = db.series(key(m), MARKETS[m].benchmark) if full and m == "cn" else None
                bars = fetch_one(
                    client,
                    m,
                    spec,
                    through,
                    full=full or replace_feed,
                    stored=stored,
                    reference=reference,
                )
            except Cancelled:
                raise
            except (FeedError, KeyError, TypeError, IndexError, ValueError) as exc:
                if not full or stored is not None:
                    raise
                errors[spec.key] = "早期历史待补 · " + str(exc)[:60]
                bars = fetch_one(client, m, spec, through, full=False)
            if spec.key == MARKETS[m].benchmark:
                original = db.series(m, spec.key)
                if (
                    original is not None
                    and original[-1, 0] == date_id(through)
                    and not _agrees(bars[-1, 4], original[-1, 4], 0.0005)
                ):
                    raise FeedError("日常基准和指数收盘不一致")
            if replace_feed and item["last_day"] == date_id(through):
                old = db.series(key(m), spec.key)
                if not _agrees(bars[-1, 4], old[-1, 4], 0.0005):
                    raise FeedError("不同来源的指数收盘不一致")
            if item and len(bars) < item["count"]:
                raise FeedError("保留现有的较长版本")
            db.write_bars(key(m), spec.key, spec.source, bars)
            count += 1
            if report:
                report(m, spec.key, iso(bars[0, 0]), iso(bars[-1, 0]), len(bars))
        except Cancelled:
            raise
        except (FeedError, KeyError, TypeError, IndexError, ValueError, OverflowError) as exc:
            errors[spec.key] = str(exc)[:100]
            if report:
                report(m, spec.key, errors[spec.key])
    return {"updated": count, "issues": errors}


def collect(db, client, m, day, *, offline=False):
    """Reuse up-to-date indices, leaving stale charts available with their price dates."""
    updated = 0
    if not offline:
        updated = refresh(db, client, m, day)["updated"]
    latest = db.bar_info(key(m))
    results = []
    for source, url in (
        ("cni", "https://www.cnindex.com.cn/"),
        ("tencent", "https://stockapp.finance.qq.com/"),
        ("yahoo", "https://finance.yahoo.com/markets/world-indices/"),
    ):
        group = [x.key for x in BOOK[m] if x.source == source]
        if not group:
            continue
        ok = [
            latest[s]
            for s in group
            if s in latest
            and latest[s]["last_day"] == date_id(day)
            and latest[s]["source"] == source
        ]
        if offline and not ok and not latest:
            continue
        results.append(
            {
                "kind": "index",
                "name": PROVIDERS[source] + " · 指数行情",
                "url": url,
                "count": len(ok),
                "state": ("ok" if updated else "cached")
                if len(ok) == len(group)
                else "partial"
                if ok
                else "failed",
                "date": str(day) if ok else "",
                "fetched": min((r["fetched"] for r in ok), default=""),
            }
        )
    return results


def quotes(db, state, symbol=""):
    m = state["market"]
    specs = {x.key: x for x in BOOK[m]}
    if symbol and symbol not in specs:
        raise ValueError("不支持该指数")
    result = {"id": state["id"], "market": m, "asOf": state["asOf"], "items": [], "missing": []}
    end = date_id(date.fromisoformat(state["asOf"]))
    scope = {symbol} if symbol else set(specs)
    info = db.bar_info(key(m))
    data = db.read_market(key(m), scope)
    fallback = MARKETS[m].benchmark
    for code, spec in specs.items():
        if code not in scope:
            continue
        bars = data.get(code)
        source = info.get(code, {}).get("source")
        if code == fallback and (bars is None or bars[-1, 0] < end):
            alt = db.series(m, code)
            if alt is not None and alt[-1, 0] == end:
                bars = alt
                source = db.bar_info(m).get(code, {}).get("source")
        if bars is not None:
            bars = bars[bars[:, 0] <= end]
        if bars is None or len(bars) < 2:
            result["missing"].append(spec.name)
            continue
        recent = bars[-280:]
        first = int(np.searchsorted(bars[:, 0], int(bars[-1, 0]) // 10000 * 10000))

        def change(n):
            return round(float(bars[-1, 4] / bars[-1 - n, 4] - 1), 8) if n < len(bars) else None

        row = {
            "code": code,
            "name": spec.name,
            "primary": code == fallback,
            "source": PROVIDERS.get((source or "").split("+")[0], "本地基准"),
            "date": iso(bars[-1, 0]),
            "start": iso(bars[0, 0]),
            "count": len(bars),
            "point": round(float(bars[-1, 4]), 4),
            "open": round(float(bars[-1, 1]), 4),
            "high": round(float(bars[-1, 2]), 4),
            "low": round(float(bars[-1, 3]), 4),
            "prev": round(float(bars[-2, 4]), 4),
            "ytd": change(len(bars) - first),
            "series": [[iso(t), round(float(v), 4)] for t, v in recent[:, [0, 4]]],
            **{f"r{n}": change(n) for n in (1, 5, 20, 63, 126, 252)},
        }
        result["items"].append(row)
        if symbol:
            result["chart"] = [[iso(d), *prices, 0, None] for d, *prices in bars[:, :5].tolist()]
    return result


def main():
    parser = argparse.ArgumentParser(description="更新指数行情，供跨周期对照")
    parser.add_argument("--root", type=Path, default=Path("data/studio"))
    parser.add_argument("--market", choices=["all", *MARKETS], default="all")
    parser.add_argument("--full", action="store_true", help="从提供方补充可核对的更早历史")
    args = parser.parse_args()
    db = Store(args.root)
    client = Client()
    for m in MARKETS if args.market == "all" else [args.market]:
        state = db.latest(m)
        if not state:
            parser.error("请先完成本机市场日常更新")
        through = min(MARKETS[m].completed(datetime.now(UTC)), date.fromisoformat(state["asOf"]))
        print(m, refresh(db, client, m, through, full=args.full, report=print))


if __name__ == "__main__":
    main()
