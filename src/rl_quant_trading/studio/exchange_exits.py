"""Optional accounting sensitivity on historical US index members.

These SEC filings document consideration, not the date cash reached any account.
Only the fixed portion is credited. Exchange shares are marked and liquidated on
the assumed availability date. No synthetic OHLC bars or new training features.
"""

from __future__ import annotations

from dataclasses import dataclass
import math

import numpy as np

from . import cash_exits, long_range as lr
from .markets import iso


@dataclass(frozen=True)
class Deal:
    symbol: str
    name: str
    last: int
    completed: int
    cash: float
    filing: str
    successor: str = ""
    ratio: float = 0.0
    rights: float = 0.0
    supporting: str = ""


# Identified after reviewing gaps, not a complete point-in-time delisting feed.
# "rights" is the contractual cap used solely to check price units.
DEALS = (
    Deal(
        "WLA-200006",
        "Warner-Lambert",
        20000619,
        20000619,
        0,
        "78003/000095012301002716/y46668ex13-a.htm",
        "PFE",
        2.75,
    ),
    Deal(
        "UPR-200007",
        "Union Pacific Resources",
        20000714,
        20000714,
        0,
        "949061/000095013300003095/e8-k.txt",
        "APC-201908",
        0.455,
    ),
    Deal(
        "PHA-200304",
        "Pharmacia",
        20030415,
        20030416,
        0,
        "78003/000007800303000172/q2-031pfe.htm",
        "PFE",
        1.4,
    ),
    Deal(
        "WYE-200910",
        "Wyeth",
        20091015,
        20091015,
        33,
        "78003/000115752309007071/a6076404ex99_1.htm",
        "PFE",
        0.985,
    ),
    Deal(
        "Q-201103",
        "Qwest",
        20110331,
        20110401,
        0,
        "1037949/000110465911018718/a11-9685_18k.htm",
        "LUMN",
        0.1664,
    ),
    Deal(
        "CVH-201305",
        "Coventry Health Care",
        20130506,
        20130507,
        27.3,
        "1122304/000095010313002893/dp38134_8k.htm",
        "AET-201811",
        0.3885,
    ),
    Deal(
        "CFN-201503",
        "CareFusion",
        20150316,
        20150317,
        49,
        "10795/000119312515273035/d44470dex991.htm",
        "BDX",
        0.0777,
    ),
    Deal(
        "KRFT-201507",
        "Kraft Foods Group",
        20150702,
        20150702,
        16.5,
        "1545158/000119312515244355/d36612d8k.htm",
        "KHC",
        1,
    ),
    Deal(
        "CB-201601",
        "Chubb",
        20160114,
        20160114,
        62.93,
        "896159/000119312516430900/d113231d8k.htm",
        "CB",
        0.6019,
    ),
    Deal(
        "HOT-201609",
        "Starwood",
        20160922,
        20160923,
        21,
        "1048286/000119312516718014/d241360d8k.htm",
        "MAR",
        0.8,
    ),
    Deal(
        "STJ-201701",
        "St. Jude Medical",
        20170104,
        20170104,
        46.75,
        "1800/000110465917000934/a17-1375_18k.htm",
        "ABT",
        0.8708,
    ),
    Deal(
        "LLTC-201703",
        "Linear Technology",
        20170310,
        20170310,
        46,
        "6281/000000628119000144/adi-20191102.htm",
        "ADI",
        0.2321,
    ),
    Deal(
        "BCR-201712",
        "C. R. Bard",
        20171228,
        20171229,
        222.93,
        "9892/000119312517383532/d489045d8k.htm",
        "BDX",
        0.5077,
    ),
    Deal(
        "ESRX-201812",
        "Express Scripts",
        20181220,
        20181220,
        48.75,
        "1532063/000114036118045477/form8k.htm",
        "CI",
        0.2434,
    ),
    Deal(
        "SCG-201812",
        "SCANA",
        20181231,
        20190101,
        0,
        "715957/000119312519000622/d681735d8k.htm",
        "D",
        0.669,
    ),
    Deal(
        "APC-201908",
        "Anadarko",
        20190808,
        20190808,
        59,
        "797468/000079746820000004/oxy10k12-31x2019.htm",
        "OXY",
        0.2934,
    ),
    Deal(
        "TSS",
        "Total System Services",
        20190917,
        20190918,
        0,
        "1123360/000112336020000009/gpn20191231-10k.htm",
        "GPN",
        0.8101,
    ),
    Deal(
        "WCG",
        "WellCare",
        20200123,
        20200123,
        120,
        "1071739/000107173920000226/cnc-20200930.htm",
        "CNC",
        3.38,
    ),
    Deal(
        "AGN",
        "Allergan",
        20200508,
        20200508,
        120.3,
        "1551152/000155115221000008/R30.htm",
        "ABBV",
        0.866,
    ),
    Deal(
        "FLIR",
        "FLIR Systems",
        20210513,
        20210514,
        28,
        "1094285/000109428523000053/tdy-20230101.htm",
        "TDY",
        0.0718,
    ),
    Deal(
        "PBCT",
        "People's United Financial",
        20220401,
        20220401,
        0,
        "36270/000119312522094296/d349120d8k.htm",
        "MTB",
        0.118,
    ),
    Deal(
        "DRE",
        "Duke Realty",
        20220930,
        20221003,
        0,
        "783280/000110465922105242/tm2227228d1_8k.htm",
        "PLD",
        0.475,
    ),
    Deal(
        "NXTL-200508",
        "Nextel",
        20050812,
        20050812,
        0.84629198,
        "101830/000010183005000215/k20050815exh992.txt",
        "S-202004",
        1.26750218,
    ),
    Deal(
        "CELG",
        "Celgene",
        20191120,
        20191120,
        50,
        "14272/000114036119021048/ex99_1.htm",
        "BMY",
        1,
        rights=9,
        supporting="14272/000114036121000023/brhc10018575_8k.htm",
    ),
    Deal(
        "WBA",
        "Walgreens Boots Alliance",
        20250827,
        20250828,
        11.45,
        "1618921/000119312525190603/d87240d8k.htm",
        rights=3,
        supporting="1618921/000119312525190603/d87240dex991.htm",
    ),
    Deal(
        "HOLX",
        "Hologic",
        20260406,
        20260407,
        76,
        "859737/000119312526144632/d135035d8k.htm",
        rights=3,
        supporting="859737/000119312525244423/d72397d8k.htm",
    ),
    Deal(
        "WBD",
        "Warner Bros. Discovery",
        20261005,
        20261006,
        31.01666668,
        "2041610/000204161026000067/R9.htm",
        supporting="2041610/000110465926112829/tm2626659d2_8k.htm",
    ),
)


@dataclass(frozen=True)
class Credit(cash_exits.Receipt):
    stock_part: float


def _archived(bars, p, k, ref, end):
    """Cross-check survivor history against a second local, unscaled vintage.

    The return agreement test uses no day after the reference close. Only
    raw and adjusted levels from the same source can be combined.
    """
    if bars is None or not len(bars):
        return None
    low = max(0, ref - 126)
    dates = p.dates[low : end + 1]
    indices = np.searchsorted(bars[:, 0], dates)
    if indices[-1] >= len(bars):
        return None
    data = bars[indices]
    same = data[:, 0] == dates
    i = ref - low
    quotes = data[i:, 1:7]
    if not np.all(same[i:]) or not np.all(np.isfinite(quotes) & (quotes > 0)):
        return None
    src = data[: i + 1, 6]
    dest = p.closes[low : ref + 1, k].astype(float)
    valid = same[: i + 1] & np.isfinite(src) & (src > 0) & np.isfinite(dest) & (dest > 0)
    j = np.flatnonzero(valid[1:] & valid[:-1])
    if len(j) < 40:
        return None
    delta = np.abs(np.log(src[j + 1] / src[j]) - np.log(dest[j + 1] / dest[j]))
    median, upper = np.quantile(delta, [0.5, 0.9])
    if median > 0.0005 or upper > 0.002:
        return None
    # Use the panel's storage precision, without overwriting the original bars.
    levels = (
        p.raw.dtype.type(data[i, 4]),
        p.closes.dtype.type(data[i, 6]),
        p.closes.dtype.type(data[-1, 6]),
        p.volume.dtype.type(data[-1, 5]),
    )
    return levels, {
        "source": "WIKI",
        "support": len(j),
        "medianError": float(median),
        "upperError": float(upper),
    }


def _stock(deal, quote, scale, old, levels, info):
    if not all(math.isfinite(x) and x > 0 for x in levels):
        info["status"] = "missing"
        return None
    raw, base, close, _ = map(float, levels)
    if quote <= deal.cash or not np.isclose(old, quote, rtol=1e-6, atol=1e-5):
        return None
    deviation = deal.ratio * raw / (quote - deal.cash) - 1
    info.update(witness=raw, deviation=deviation)
    if abs(deviation) > 0.03:
        info["status"] = "mismatch"
        return None
    leg = deal.ratio * raw * close / base
    if not math.isfinite(leg) or leg <= 0:
        return None
    info.update(stockLeg=leg)
    return leg * scale


def _consideration(p, member, lag, source, cols, d, info):
    j = cols.get(d.symbol)
    k = cols.get(d.successor)
    dates = p.dates
    t = int(np.searchsorted(dates, d.last))
    mark = int(np.searchsorted(dates, d.completed, side="right")) - 1
    end = mark + lag
    if (
        j is None
        or t >= len(dates)
        or dates[t] != d.last
        or not 0 <= mark - t <= 4
        or not member[max(0, t - 5) : t + 1, j].any()
    ):
        return None
    if end >= len(dates):
        info["status"] = "pending"
        return None
    info["status"] = "conflict"
    old = float(p.closes[t, j])
    raw = float(p.raw[t, j])
    if (
        not all(math.isfinite(v) and v > 0 for v in (old, raw))
        or np.isfinite(p.closes[t + 1 : end + 1, j]).any()
        or np.isfinite(p.opens[t + 1 : end + 1, j]).any()
    ):
        return None
    info["raw"] = raw
    scale = old / raw
    leg = 0.0
    if d.successor:
        if k is None:
            info["status"] = "successor"
            return None
        ref = t
        # Kraft Heinz began trading after the Kraft Foods deal closed.
        if d.symbol == "KRFT-201507" and not np.isfinite(p.raw[t, k]):
            ref = mark + 1
        if not member[max(0, ref - 5) : min(ref + 6, end + 1), k].any():
            info["status"] = "successor"
            return None
        info["ref"] = iso(dates[ref])
        levels = p.raw[ref, k], p.closes[ref, k], p.closes[end, k], p.volume[end, k]
        leg = _stock(d, raw, scale, old, levels, info)
        if leg is None and source is not None and info["status"] in ("missing", "mismatch"):
            witness = _archived(source.series("wiki_us", d.successor), p, k, ref, end)
            if witness:
                trial = {**info, "previous": info["status"], "verified": witness[1]}
                leg = _stock(d, raw, scale, old, witness[0], trial)
                if leg is not None:
                    info.update(trial)
        if leg is None:
            return None
    elif not 0.97 * d.cash <= raw <= 1.03 * (d.cash + d.rights):
        return None
    info.update(status="matched", available=iso(dates[end]))
    return Credit(j, end, d.cash * scale + leg, leg)


def schedule(p, member, lag, source=None, *, deals=DEALS):
    if (
        p.market.code != "us"
        or lag not in cash_exits.LAGS
        or member is None
        or member.shape != p.closes.shape
        or member.dtype != bool
    ):
        raise ValueError("并购检验需要美股历史成分和有效的到账间隔")
    receipts, details = cash_exits.schedule(p, member, lag)
    seen = {d["security"] for d in details}
    cols = {s: i for i, s in enumerate(p.symbols)}
    for d in deals:
        if (
            d.symbol in seen
            or d.symbol == d.successor
            or d.last > d.completed
            or not all(math.isfinite(v) and v >= 0 for v in (d.ratio, d.cash, d.rights))
            or bool(d.successor) != (d.ratio > 0)
            or not d.cash + d.ratio > 0
        ):
            raise ValueError("并购标识或换股、现金条款有误")
        seen.add(d.symbol)
        if d.completed > p.dates[-1]:
            continue
        info = {
            "security": d.symbol,
            "company": d.name,
            "last": iso(d.last),
            "completed": iso(d.completed),
            "successor": d.successor,
            "ratio": d.ratio,
            "amount": d.cash,
            "excludedRights": d.rights,
            "status": "unmatched",
            "available": None,
            "link": cash_exits.EDGAR + d.filing,
            "extra": cash_exits.EDGAR + d.supporting if d.supporting else None,
        }
        details.append(info)
        receipt = _consideration(p, member, lag, source, cols, d, info)
        if receipt is not None:
            receipts[receipt.column] = receipt
    return receipts, details


def credit(book, nav, t, receipts, paid):
    """Settle existing locked positions at the correct close, after Account.step.

    No new allocation inside a holding cycle. Cash becomes investable only at
    the next rebalance. Neither a blocked entry nor a normal sale earns a credit.
    """
    for j in list(book.locked):
        item = receipts.get(j)
        if item is None or not t < item.day <= t + len(nav):
            continue
        leg = getattr(item, "stock_part", 0.0)
        if (
            j in paid
            or j != item.column
            or not math.isfinite(item.adjusted)
            or not 0 <= leg <= item.adjusted
            or item.adjusted <= 0
        ):
            raise ValueError("重复或无效的并购结算")
        quantity, mark = book.locked.pop(j)
        cash = quantity * item.adjusted - quantity * leg * book.half
        delta = cash - quantity * mark
        nav[item.day - t - 1 :] += delta[0]
        book.nav += delta
        book.cash += cash
        paid.add(j)


class TimingStudy:
    """Optional extension to rank_timing's three portfolios, with identical picks."""

    def __init__(self, p, member, source):
        self.panel = p
        self.receipts, self.deals = {}, {}
        for lag in cash_exits.LAGS:
            self.receipts[lag], self.deals[lag] = schedule(p, member, lag, source)

    def _run(self, s, h, start, scale, share, bands, days, receipts):
        p = self.panel
        arms = ("all", "timed", "equal")
        accounts = {a: lr.Account(p.market.cost_bps / 10000) for a in arms}
        curves = {a: [] for a in arms}
        paid = {a: set() for a in arms}
        for t in range(start, len(p.dates) - h, h):
            picks = s.top["blend"][t] if s.ready[t] else None
            for name, weight in zip(arms, (1.0, scale[t], share), strict=True):
                book = accounts[name]
                nav, _ = book.step(p, bands, t, h, picks, weight)
                credit(book, nav, t, receipts, paid[name])
                curves[name].append(nav)
        return {
            a: {
                "annual": lr.annual(book.nav[0], days),
                "stressAnnual": lr.annual(book.nav[1], days),
                "hardAnnual": lr.annual(book.cash[1], days),
                "drawdown": lr.drawdown(np.concatenate(curves[a])),
                "stress": float(book.nav[1] - 1),
                "zero": float(book.cash[1] - 1),
                "unresolved": len(book.locked),
                "credited": len(paid[a]),
            }
            for a, book in accounts.items()
        }

    def __call__(self, s, h, ic, bands, rows):
        from .rank_timing import decisions

        scale = decisions(ic, h, int(np.flatnonzero(s.ready)[0]))[1]
        for row in rows:
            start = np.searchsorted(self.panel.dates, int(row["start"].replace("-", "")))
            row["settlements"] = {
                lag: self._run(s, h, start, scale, row["share"], bands, row["days"], receipts)
                for lag, receipts in self.receipts.items()
            }
