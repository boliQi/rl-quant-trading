"""Independent historical membership checks with one-month-lagged public snapshots."""

from __future__ import annotations

from datetime import date, timedelta
import re

import numpy as np

from .markets import date_id, iso, stamp
from .net import Client, FeedError
from .store import Store

SOURCE = "https://yfiua.github.io/index-constituents"
INDEX = {"cn": "csi300", "hk": "hsi", "us": "sp500"}


def normalize(code: str, market: str):
    if market == "cn" and re.fullmatch(r"\d{6}\.(?:SS|SH|SZ|BJ)", code):
        return code.replace(".SS", ".SH")
    if market == "us" and re.fullmatch(r"[A-Z]{1,6}(?:[.\-][A-Z])?", code):
        return code.replace("-", ".")
    if market == "us" and re.fullmatch(r"\d{6,9}[A-Z]", code):
        # Unmapped vendor IDs stay in the coverage denominator, never in a tradable symbol.
        return "UNMAPPED_" + code
    if market == "hk" and re.fullmatch(r"\d{1,5}\.HK", code):
        return code.zfill(8)
    raise ValueError("成分股代码格式异常")


def parse(contents, market):
    if not isinstance(contents, list):
        raise FeedError("月度名单格式异常")
    members = sorted({normalize(r["Symbol"], market) for r in contents})
    low, high = {"cn": (295, 305), "us": (495, 510), "hk": (70, 110)}[market]
    if not low <= len(members) <= high:
        raise FeedError("成分数量超出可核实范围")
    return members


def capture(db: Store, client: Client, m: str, start: date, end: date, *, offline=False):
    """A file labeled January is first used for February signals. Never fill a gap forward."""
    t = start.replace(day=1)
    total = (end.year - t.year) * 12 + end.month - t.month + 1
    done = 0
    while t <= end:
        client.check()
        client.report(m, "monthly", done, total)
        previous = t - timedelta(days=1)
        key = previous.strftime("%Y-%m")
        data = db.get("monthly_list", m, key)
        if not data and not offline:
            url = f"{SOURCE}/{previous:%Y/%m}/constituents-{INDEX[m]}.json"
            members = parse(client.json(url, gap=1.25, max_bytes=250000), m)
            data = {"members": members, "url": url, "observed": stamp()}
            db.put("monthly_list", m, data, key)
        if not data:
            raise FeedError(f"缺少 {key} 历史成分，不能使用现有名单代替")
        yield date_id(t), data["members"]
        done += 1
        t = (t + timedelta(days=32)).replace(day=1)
    client.report(m, "monthly", done, total)


def mask(p, dated):
    dates = np.array(sorted(dated))
    assigned = np.searchsorted(dates, p.dates, side="right") - 1
    membership = np.zeros(p.closes.shape, dtype=bool)
    expected = np.zeros(len(p.dates), dtype=int)
    for i, key in enumerate(dates):
        sel = (assigned == i) & (p.dates // 100 == key // 100)
        membership[sel] = np.isin(p.symbols, dated[key])
        expected[sel] = len(dated[key])
    return membership, expected


def summary(p, member, expected):
    take = expected > 0
    if not take.any():
        raise FeedError("指数和历史成分日期不重合")
    quoted = (member & np.isfinite(p.closes)).sum(axis=1)[take]
    n = expected[take]
    return {
        "from": iso(p.dates[take][0]),
        "through": iso(p.dates[take][-1]),
        "sessions": int(take.sum()),
        "targetMin": int(n.min()),
        "targetMax": int(n.max()),
        "quotedMin": int(quoted.min()),
        "quotedMax": int(quoted.max()),
        "coverage": round(float((quoted / n).mean()), 5),
        "coverageMin": round(float((quoted / n).min()), 5),
        "source": "yfiua/index-constituents",
        "lagMonths": 1,
        "created": stamp(),
    }
