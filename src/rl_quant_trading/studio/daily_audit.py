"""Check the latest tradable bar against its dated quote before publishing the plan."""

from __future__ import annotations

from collections import Counter
import math

import numpy as np

from .prices import SOURCES

FIELDS = ("open", "high", "low", "price", "shares")


def _number(value):
    return (
        float(value)
        if isinstance(value, (float, int, np.number))
        and not isinstance(value, bool)
        and value > 0
        and math.isfinite(value)
        else None
    )


def agrees(market, field, bar, quote):
    """Use the same tolerances for reporting, manual review and independent confirmation."""
    if field == "shares":
        return abs(bar - quote) <= max(100 if market == "cn" else 2, 0.001 * quote)
    return abs(bar - quote) <= max(0.00005, 0.00025 * quote)


def differences(market, series, quote, day):
    """Report a missing measurement separately. A price near zero is not a missing value."""
    if series is None or not len(series) or series[-1, 0] != int(day.replace("-", "")):
        raise ValueError("日线日期已变化，请完成更新后再核对")
    items = []
    for j, key in enumerate(FIELDS, 1):
        daily = _number(series[-1, j])
        ref = _number(quote.get(key)) if quote.get("date") == day else None
        if daily is None or ref is None:
            items.append({"field": key, "daily": daily, "quote": ref, "delta": None})
        elif not agrees(market, key, daily, ref):
            items.append({"field": key, "daily": daily, "quote": ref, "delta": daily / ref - 1})
    return items


def verified_cn_close(bars, quote, evidence, day):
    """Correct only a corroborated latest candle. The adjusted close and history cannot move."""
    point = np.asarray(evidence, dtype=float)
    if (
        bars is None
        or not len(bars)
        or point.shape != (7,)
        or not (np.isfinite(point) & (point > 0)).all()
        or not (np.isfinite(bars[-1]) & (bars[-1] > 0)).all()
        or point[4] != point[6]
        or point[0] != int(day.replace("-", ""))
        or bars[-1, 0] != point[0]
        or quote.get("date") != day
        or not _number(quote.get("amount"))
        or abs(bars[-1, 4] - point[4]) > 5e-5
        or point[2] < max(point[1], point[4])
        or point[3] > min(point[1], point[4])
    ):
        raise ValueError("不能核对最新开高低收")
    for i, k in enumerate(FIELDS, 1):
        ref = _number(quote.get(k))
        if ref is None or not agrees("cn", k, float(point[i]), ref):
            raise ValueError("独立日线与快照不一致")
    updated = bars.copy()
    updated[-1, 1:4] = point[1:4]
    updated[-1, 5] = point[5]
    return updated


def reference_file(db, day):
    return db.root / "confirmations" / f"cn-{day}.csv"


def load_confirmations(path, day):
    """Optional local export with raw, same-session A-share prices. Reject ambiguous rows."""
    import csv
    import logging
    import re

    if not path.is_file():
        return {}
    seen = set()
    result = {}
    try:
        with path.open(encoding="utf-8-sig", newline="") as handle:
            for item in csv.DictReader(handle, strict=True):
                if item.get("date") != day or not re.fullmatch(
                    r"(sz|sh)\.[0-9]{6}", item.get("code") or ""
                ):
                    continue
                market, code = item["code"].split(".")
                symbol = f"{code}.{market.upper()}"
                if symbol in seen:
                    result.pop(symbol, None)
                    continue
                seen.add(symbol)
                if item.get("adjustflag") != "3" or item.get("tradestatus") != "1":
                    continue
                try:
                    opened, high, low, close, size, amount, prior, move = (
                        float(item[k])
                        for k in (
                            "open",
                            "high",
                            "low",
                            "close",
                            "volume",
                            "amount",
                            "preclose",
                            "pctChg",
                        )
                    )
                except (ValueError, TypeError, KeyError):
                    continue
                point = np.array(
                    [int(day.replace("-", "")), opened, high, low, close, size, close], float
                )
                if (
                    not np.all(np.isfinite(point) & (point > 0))
                    or not all(math.isfinite(x) for x in (amount, prior, move))
                    or prior <= 0
                    or not size.is_integer()
                    or not low * 0.995 <= amount / size <= high * 1.005
                    or abs((close / prior - 1) * 100 - move) > 0.00016
                ):
                    continue
                result[symbol] = (point, amount, prior)
    except (OSError, csv.Error, UnicodeError):
        logging.getLogger(__name__).warning("无法读取本地收盘复核文件，保留原日线")
        return {}
    return result


def confirm_export(db, day, rows, meta):
    """Apply a trusted local confirmation only when the independent quote also agrees."""
    records = load_confirmations(reference_file(db, day), day)
    selected = sorted(
        s for s in records.keys() & meta.keys() if meta[s]["source"].split("+")[-1] == "yahoo"
    )
    changed = 0
    for start in range(0, len(selected), 96):
        series = db.read_market("cn", set(selected[start : start + 96]))
        pending = []
        for symbol, bars in series.items():
            q = rows[symbol].get("quote") or {}
            point, amount, prior = records[symbol]
            if (
                not _number(q.get("prev"))
                or abs(q["prev"] / prior - 1) > 0.0001
                or not _number(q.get("amount"))
                or abs(q["amount"] / amount - 1) > 0.01
            ):
                continue
            try:
                if not differences("cn", bars, q, day):
                    continue
                corrected = verified_cn_close(bars, q, point, day)
            except ValueError:
                continue
            if not differences("cn", corrected, q, day):
                pending.append((symbol, meta[symbol]["source"] + "+baostock", corrected))
        if pending:
            db.write_bars_many("cn", pending)
            changed += len(pending)
    return changed


def capture(m, day, rows, series):
    """Keep only exceptional fields with the immutable snapshot, independent of later refreshes."""
    result = {}
    for symbol, prices in series.items():
        issues = differences(m, prices, rows[symbol].get("quote") or {}, day)
        if issues:
            result[symbol] = issues
    return result


def summary(issues, ratings):
    different = {s for s, items in issues.items() if any(i["delta"] is not None for i in items)}
    return {
        "changed": len(different),
        "rated": len(different.intersection(ratings)),
        "incomplete": sum(any(i["delta"] is None for i in items) for items in issues.values()),
    }


def read(db, state):
    """Use the frozen review if present. Recheck both boundaries on older releases."""
    m = state["market"]
    day = state["asOf"]
    bars = state["bars"]
    keys = list(bars)
    rated = state.get("ratings", {}).get("5", {})
    issues = state.get("dailyDifferences")
    if issues is None:

        def validate():
            info = db.bar_info(m)
            if any(info.get(s) != v for s, v in bars.items()) or state["id"] != db.latest(
                m, version_only=True
            ):
                raise ValueError("日线版本有变化，请完成本次更新后再核对")

        validate()
        issues = {}
        for start in range(0, len(keys), 256):
            chunk = set(keys[start : start + 256])
            series = db.read_market(m, chunk)
            if series.keys() != chunk:
                raise ValueError("当期日线不完整，请完成本次更新后再核对")
            issues.update(capture(m, day, state["rows"], series))
        validate()
    elif state["id"] != db.latest(m, version_only=True):
        raise ValueError("日线版本有变化，请刷新后再核对")
    fields = Counter()
    skips = Counter()
    out = []
    for symbol, items in issues.items():
        source = bars[symbol]["source"]
        label = " + ".join(
            "腾讯增量" if t == "qt" else SOURCES.get(t, t) for t in source.split("+")
        )
        for diff in items:
            counts = skips if diff["delta"] is None else fields
            counts[diff["field"]] += 1
            out.append(
                dict(
                    diff,
                    symbol=symbol,
                    name=state["rows"][symbol]["name"],
                    rated=symbol in rated,
                    source=label,
                )
            )
    out.sort(
        key=lambda r: (
            r["delta"] is None,
            r["field"] == "shares",
            -abs(r["delta"] or 0),
            r["symbol"],
        )
    )
    return {
        "market": m,
        "id": state["id"],
        "day": day,
        "count": len(keys),
        "incremental": sum("qt" in row["source"].split("+") for row in bars.values()),
        "matched": len(keys) - len(issues),
        **summary(issues, rated),
        "fields": {k: {"different": fields[k], "missing": skips[k]} for k in FIELDS},
        "items": out,
    }
