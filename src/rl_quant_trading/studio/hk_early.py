"""Early HSI sensitivity checks from the change log and two independent ticker sets.

Not daily constituent data. We roll *back* from the historical stock archive's
48 symbols, then freeze each prior December's reconstruction for one year.
The 2014-10-31 cross-check uses only the 46 priced securities in the existing
historical index archive and its four documented missing names. Historical IDs
never join the current directory by code alone. See docs/studio_validation.md.
"""

from __future__ import annotations

import argparse
from datetime import date
import hashlib
from io import BytesIO
from pathlib import Path
import re
import zipfile

import numpy as np

from .factors import panel
from .markets import MARKETS, stamp
from .net import Client, FeedError
from .prices import clean_bars
from .store import Store

URL = "https://www.optiontradingtips.com/resources/historical-data/hang-seng/hang-seng-ascii.zip"
SOURCE = "https://www.optiontradingtips.com/resources/historical-data/hang-seng.html"
DIGEST = "2ca443efdb0615b994434449849ff4250a00c8b67c52db1ee9d7d10a6154f5dd"
BOOK = "hsi_early_v1"
MARKET = "hk_retired_v1"
MODES = ("hkprior", "hkearly")
# Annual net additions/removals derived from the historical changes in
# https://zh.wikipedia.org/wiki/恒生指數#歷來變動 (Wikimedia contributors).
# 2014 only through the October cross-check. The December 2014 changes
# are irrelevant: the last selection in this study uses December 2013.
CHANGES = {
    2001: ((66, 762, 883), (142, 315, 223)),
    2002: ((330, 2388), (10, 14)),
    2003: ((551, 1199), (17, 83)),
    2004: ((144, 203), (363, 511)),
    2005: ((17, 83), (20, 97)),
    2006: ((906, 388, 939, 2038, 386, 3988), (203, 179, 992)),
    2007: ((1398, 2628, 2318, 3328, 688, 857, 1088), ()),
    2008: ((700, 2600), (8, 1038, 906)),
    2009: ((836,), (551,)),
    2010: ((1109, 1880, 1898), ()),
    2011: ((1299, 1044, 151, 322), (2038,)),
    2012: ((1928, 135), ()),
    2013: ((992, 27), (2600, 330)),
    2014: ((2319,), (1898,)),
}
# Old issuers in the 48-symbol archive. Not the current owners of a reused symbol.
RETIRED = {
    11: "Hang Seng Bank",
    13: "Hutchison Whampoa",
    494: "Li & Fung",
    1880: "Belle International",
}
# Listings no longer identifiable through the current quote directory.
EXCLUDE = {*RETIRED, 20, 203, 223, 906, 315}


def symbol(n):
    return f"{n:05d}.HK"


def reconstruct(anchor, october):
    """Require both roster anchors and reversible one-to-one changes."""
    known = set(anchor)
    if len(known) != 48 or not RETIRED.keys() <= known or len(october) != 46:
        raise FeedError("早期恒指名单锚点不完整")
    years = {2011: known}
    for year in range(2011, 2000, -1):
        added, removed = map(set, CHANGES[year])
        if not added <= years[year] or removed & years[year]:
            raise FeedError("早期恒指变更记录冲突")
        years[year - 1] = (years[year] - added) | removed
    for year in range(2012, 2015):
        added, removed = map(set, CHANGES[year])
        if not removed <= years[year - 1] or added & years[year - 1]:
            raise FeedError("恒指后续变更记录冲突")
        years[year] = (years[year - 1] - removed) | added
    if years.pop(2014) != (set(october) | RETIRED.keys()) or len(years[2000]) != 33:
        raise FeedError("早期恒指名单未与历史档案对齐")
    return {str(y): sorted(symbol(i) for i in group) for y, group in sorted(years.items())}


def historical_prices(raw: bytes, code: int, calendar):
    if code not in RETIRED:
        raise ValueError("旧行情代码无效")
    values = np.loadtxt(BytesIO(raw), ndmin=2)
    if values.shape[1] != 6:
        raise FeedError("旧股行情字段异常")
    # Belle's listing started in May 2007. Earlier prices with this code
    # belong to another company. This study starts using Belle in 2011.
    first = 20070523 if code == 1880 else 20000101
    match = (values[:, 0] >= first) & np.isin(values[:, 0], calendar)
    before = len(values)
    v = values[match]
    if code == 494:
        # Effective 19 May 2011, two shares for one. This series has a
        # genuine gap until June 2. No execution is imputed in that gap.
        earlier = v[:, 0] < 20110519
        v[earlier, 1:5] *= 0.5
        v[earlier, 5] *= 2
    prices = clean_bars(np.column_stack([v, v[:, 4]]), date(2014, 12, 31), full=True)
    if np.max(np.abs(prices[1:, 4] / prices[:-1, 4] - 1), initial=0) > 0.38:
        raise FeedError("旧股行情存在待核对的大幅跳变")
    return prices, before - len(prices)


def load(tape: Store, path: Path):
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != DIGEST:
        raise FeedError("旧股行情文件校验失败")
    index = tape.series("bench_hk", MARKETS["hk"].benchmark)
    if index is None:
        raise FeedError("请先准备恒生指数历史行情")
    former = tape.read_market("former_hk", set(tape.bar_info("former_hk")))
    october = {int(s[:5]) for s, bars in former.items() if np.any(bars[:, 0] == 20141031)}
    items = []
    omitted = 0
    with zipfile.ZipFile(BytesIO(raw)) as z:
        anchors = {int(f[:4]) for f in z.namelist() if re.fullmatch(r"\d{4}\.HK\.TXT", f)}
        dates = reconstruct(anchors, october)
        for code in RETIRED:
            prices, dropped = historical_prices(z.read(f"{code:04d}.HK.TXT"), code, index[:, 0])
            if len(prices) < 1700 or prices[-1, 0] != 20141231:
                raise FeedError("旧股行情覆盖不足")
            items.append((symbol(code), "hsi-early", prices))
            omitted += dropped
    tape.write_bars_many(MARKET, items)
    meta = {
        "name": "恒生指数",
        "annual": dates,
        "source": SOURCE,
        "created": stamp(),
        "symbols": len(items),
        "rows": sum(len(a) for _, _, a in items),
        "removed": omitted,
    }
    tape.put(BOOK, "hk", meta)
    return meta


def mask(dates, symbols, annual):
    roster = np.zeros((len(dates), len(symbols)), dtype=bool)
    expected = np.zeros(len(dates), np.int32)
    for year, members in annual.items():
        selected = (dates // 10000) == int(year) + 1
        expected[selected] = len(members)
        roster[selected] = np.isin(symbols, members)
    return roster, expected


def read(workspace, tape, mode):
    if mode not in MODES:
        raise ValueError("请选择早期香港样本")
    source = tape.get(BOOK, "hk")
    if not source or set(source["annual"]) != {str(n) for n in range(2000, 2014)}:
        raise FeedError("未准备早期香港变更记录")
    market = MARKETS["hk"]
    current = workspace.latest("hk")["rows"]
    keys = {s for group in source["annual"].values() for s in group}
    eligible = {s for s in keys if s in current and int(s[:5]) not in EXCLUDE}
    index = tape.series("bench_hk", market.benchmark)
    if index is None:
        raise FeedError("缺少恒指历史")
    index = index[(index[:, 0] >= 20000101) & (index[:, 0] <= 20141231)]
    if not len(index) or index[-1, 0] != 20141231:
        raise FeedError("恒指早期资料未对齐")
    prices = {}
    for s, bars in tape.read_market("hk", eligible).items():
        lower = int((current[s].get("listed") or "1900-01-01").replace("-", ""))
        filtered = bars[(bars[:, 0] >= lower) & (bars[:, 0] <= 20141231)]
        if len(filtered):
            prices[s] = filtered
    count = 0
    if mode == "hkearly":
        retired = tape.read_market(MARKET, {symbol(k) for k in RETIRED})
        count = len(retired)
        if count != len(RETIRED):
            raise FeedError("早期旧股报价不全")
        prices.update(retired)
    p = panel(market, index, prices)
    member, expected = mask(p.dates, p.symbols, source["annual"])
    # Quotes exclusively outside the stock's years in the roster cannot
    # support a single signal. Count these names as missing too.
    no_overlap = ~np.any(member & np.isfinite(p.closes), axis=0)
    if no_overlap.any():
        for i in np.flatnonzero(no_overlap):
            del prices[p.symbols[i]]
        p = panel(market, index, prices)
        member, expected = mask(p.dates, p.symbols, source["annual"])
    meta = {
        "mode": mode,
        "name": source["name"],
        "active": len(eligible),
        "desired": len(keys),
        "symbols": len(p.symbols),
        "former": count,
        "ambiguous": 0,
        "wiki": 0,
        "legacy": {
            "until": "2014-12-31",
            "years": len(source["annual"]),
            "missing": len(keys - prices.keys()),
            "extra": count,
            "rows": source["rows"] if count else 0,
            "source": SOURCE,
        },
    }
    return p, member, expected, meta


def main():
    parser = argparse.ArgumentParser(description="港股早期成分近似复原，使用独立旧股行情")
    parser.add_argument("--root", type=Path, default=Path("data/studio"))
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args()
    if args.fetch and not args.archive.is_file():
        blob = Client().get(
            URL, timeout=45, headers={"Accept": "application/zip,application/octet-stream,*/*"}
        )
        if hashlib.sha256(blob).hexdigest() != DIGEST:
            raise FeedError("下载文件与研究版本不符")
        args.archive.parent.mkdir(parents=True, exist_ok=True)
        args.archive.write_bytes(blob)
    meta = load(Store(args.root / "history"), args.archive)
    print({k: v for k, v in meta.items() if k != "annual"})


if __name__ == "__main__":
    main()
