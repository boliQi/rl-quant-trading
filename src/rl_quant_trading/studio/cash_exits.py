"""Fixed cash merger sensitivity for identified US historical securities.

A curated subset of completed deals with a fixed cash consideration per common
share. No tender elections, stock swaps, contingent rights or inferred recovery.
The supplied dates are legal completion dates, not broker credit dates. Each
source is a public filing on SEC EDGAR. This list is only used during accounting
after a holding has been acquired. Never pass it into training or selection.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .markets import iso

EDGAR = "https://www.sec.gov/Archives/edgar/data/"
LAGS = (5, 20)


@dataclass(frozen=True)
class CashDeal:
    ticker: str
    company: str
    last: int
    completed: int
    dollars: float
    filing: str
    supporting: str = ""


# The exact historical identifier and final price date guard against a later
# reuse of a ticker. A second filing is included when the date or cash terms
# require corroboration. The list was assembled after examining archive gaps.
DEALS = (
    CashDeal(
        "RATL-200302",
        "Rational Software",
        20030220,
        20030221,
        10.50,
        "51143/000095015703000111/s-8.txt",
        "51143/000104746903006346/a2104164z8-k.htm",
    ),
    CashDeal(
        "AWE-200410",
        "AT&T Wireless",
        20041026,
        20041026,
        15.00,
        "1138234/000089534505000190/forms82.txt",
    ),
    CashDeal(
        "TOY-200507",
        "Toys R Us",
        20050721,
        20050721,
        26.75,
        "1040765/000110465905033479/a05-13329_18k.htm",
        "1040765/000110465906015370/a06-1901_110k.htm",
    ),
    CashDeal(
        "RBK-200601",
        "Reebok",
        20060131,
        20060131,
        59.00,
        "770949/000110465906004940/a06-3931_18k.htm",
    ),
    CashDeal(
        "SBL-200701",
        "Symbol Technologies",
        20070109,
        20070109,
        15.00,
        "68505/000095013707000214/c11346e8vk.htm",
    ),
    CashDeal(
        "APCC-200702",
        "American Power Conversion",
        20070214,
        20070214,
        31.00,
        "835910/000119312507031531/dex991.htm",
    ),
    CashDeal(
        "KSE-200708",
        "KeySpan",
        20070824,
        20070824,
        42.00,
        "1062379/000106237907000033/ks8k-merger82407.txt",
    ),
    CashDeal(
        "BOL-200710",
        "Bausch & Lomb",
        20071026,
        20071026,
        65.00,
        "10427/000110465907077288/a07-27657_18k.htm",
    ),
    CashDeal(
        "MIL-201007",
        "Millipore",
        20100714,
        20100714,
        107.00,
        "66479/000095015710000965/form8-k.htm",
    ),
    CashDeal(
        "BMC-201309",
        "BMC Software",
        20130910,
        20130910,
        46.25,
        "835729/000119312513364103/d595671d8k.htm",
    ),
    CashDeal(
        "BEAM-201404",
        "Beam Inc",
        20140430,
        20140430,
        83.50,
        "789073/000119312514172826/d720280d8k.htm",
    ),
    CashDeal(
        "PLL-201508",
        "Pall Corporation",
        20150828,
        20150831,
        127.20,
        "313616/000119312515307569/d53694dex991.htm",
    ),
    CashDeal(
        "HSP-201509", "Hospira", 20150902, 20150903, 90.00, "78003/000007800315000038/n8kp93.htm"
    ),
    CashDeal(
        "PCP-201601",
        "Precision Castparts",
        20160129,
        20160129,
        235.00,
        "79958/000007995816000125/pcp12920168-k.htm",
    ),
    CashDeal(
        "GMCR-201603",
        "Keurig Green Mountain",
        20160302,
        20160303,
        92.00,
        "909954/000110465916102088/a16-5728_18k.htm",
    ),
    CashDeal(
        "ADT-201604",
        "The ADT Corporation",
        20160429,
        20160502,
        42.00,
        "1546640/000119312516582209/d177489d8k.htm",
    ),
    CashDeal(
        "ARG-201605",
        "Airgas",
        20160520,
        20160523,
        143.00,
        "804212/000119312516599268/d176924dex991.htm",
    ),
    CashDeal(
        "CVC-201606",
        "Cablevision Systems",
        20160620,
        20160621,
        34.90,
        "876661/000087666116001048/ruleprovisionnotice.htm",
    ),
    CashDeal(
        "CPGX-201606",
        "Columbia Pipeline Group",
        20160630,
        20160701,
        25.50,
        "1420783/000119312516639275/d395612d8k.htm",
    ),
    CashDeal(
        "HAR-201703",
        "Harman",
        20170310,
        20170310,
        112.00,
        "800459/000119312517078968/d184457dex991.htm",
    ),
    CashDeal(
        "MJN-201706",
        "Mead Johnson",
        20170614,
        20170615,
        90.00,
        "1452575/000110465917039502/a17-15238_18k.htm",
    ),
    CashDeal(
        "WFM-201708",
        "Whole Foods Market",
        20170825,
        20170828,
        42.00,
        "1018724/000119312517269093/d448689d8k.htm",
    ),
    CashDeal(
        "CSRA-201804", "CSRA", 20180403, 20180403, 41.25, "40533/000119312518106365/d512528d8k.htm"
    ),
    CashDeal(
        "MON-201806",
        "Monsanto",
        20180606,
        20180607,
        128.00,
        "1110783/000119312518188226/d587681d8k.htm",
    ),
    CashDeal(
        "XL-201809",
        "XL Group",
        20180911,
        20180912,
        57.60,
        "875159/000087515918000068/axaclosing8-k.htm",
    ),
    CashDeal(
        "EVHC-201810",
        "Envision Healthcare",
        20181010,
        20181011,
        46.00,
        "1678531/000119312518297466/d637722dex991.htm",
    ),
    CashDeal(
        "CA-201811",
        "CA Technologies",
        20181102,
        20181105,
        44.50,
        "356028/000035602818000159/ca-20180930x10q.htm",
    ),
    CashDeal(
        "TIF", "Tiffany", 20210106, 20210107, 131.50, "98246/000119312521004213/d301758d8k.htm"
    ),
    CashDeal(
        "CTXS",
        "Citrix Systems",
        20220929,
        20220930,
        104.00,
        "877890/000119312522256805/d393433d8k.htm",
    ),
    CashDeal(
        "NLSN", "Nielsen", 20221011, 20221011, 28.00, "1492633/000119312522260583/d407513d8k.htm"
    ),
    CashDeal(
        "TWTR", "Twitter", 20221027, 20221027, 54.20, "1418091/000119312522272772/d411753d8k.htm"
    ),
    CashDeal(
        "ATVI",
        "Activision Blizzard",
        20231012,
        20231013,
        95.00,
        "789019/000119312523255762/d537928d8k.htm",
    ),
    CashDeal(
        "CTLT",
        "Catalent",
        20241217,
        20241218,
        63.50,
        "1596783/000119312524280922/d902883dex991.htm",
    ),
    CashDeal(
        "K",
        "Kellanova",
        20251210,
        20251211,
        83.50,
        "55067/000087666125000958/ruleprovisionnotice.htm",
    ),
    CashDeal(
        "DAY",
        "Dayforce",
        20260203,
        20260204,
        70.00,
        "1725057/000114036126003628/ef20064744_ex99-2.htm",
    ),
)


@dataclass(frozen=True)
class Receipt:
    column: int
    day: int
    adjusted: float


def schedule(panel, member, delay, *, deals=DEALS):
    """Recognize proceeds only at the close of a later benchmark session.

    Date matching checks the identity of a completed transaction, never the
    merit of a trade. The last mark is converted from the backtest's adjusted
    units to raw shares before applying the dollar payment. No synthetic bars.
    """
    if panel.market.code != "us" or delay not in LAGS or member.shape != panel.closes.shape:
        raise ValueError("现金收购对照需要美股扩展档案和有效的到账间隔")
    dates = panel.dates
    cols = {s: i for i, s in enumerate(panel.symbols)}
    receipts = {}
    details = []
    for deal in deals:
        if deal.completed > int(dates[-1]):
            continue
        col = cols.get(deal.ticker)
        status = "unmatched"
        pos = np.searchsorted(dates, deal.last)
        paid = int(np.searchsorted(dates, deal.completed, side="right")) + delay - 1
        reported_at = int(np.searchsorted(dates, deal.completed, side="right")) - 1
        quote = None
        if (
            col is not None
            and pos < len(dates)
            and int(dates[pos]) == deal.last
            and deal.last <= deal.completed
            and 0 <= reported_at - pos <= 4
            and member[max(0, pos - 5) : pos + 1, col].any()
        ):
            raw = float(panel.raw[pos, col])
            close = float(panel.closes[pos, col])
            if np.isfinite(raw) and raw > 0:
                quote = raw
            if (
                quote is None
                or not np.isfinite(close)
                or close <= 0
                or not np.isfinite(deal.dollars)
                or deal.dollars <= 0
                or abs(quote / deal.dollars - 1) > 0.03
                or np.isfinite(panel.closes[pos + 1 : paid + 1, col]).any()
                or np.isfinite(panel.opens[pos + 1 : paid + 1, col]).any()
            ):
                status = "conflict"
            elif paid >= len(dates):
                status = "pending"
            elif col in receipts:
                raise ValueError("同一证券不能重复结算")
            else:
                status = "matched"
                receipts[col] = Receipt(col, paid, close * deal.dollars / quote)
        details.append(
            {
                "security": deal.ticker,
                "company": deal.company,
                "last": iso(deal.last),
                "raw": round(quote, 4) if quote is not None else None,
                "amount": deal.dollars,
                "completed": iso(deal.completed),
                "available": iso(dates[paid]) if status == "matched" else None,
                "link": EDGAR + deal.filing,
                "extra": EDGAR + deal.supporting if deal.supporting else None,
                "status": status,
            }
        )
    return receipts, details
