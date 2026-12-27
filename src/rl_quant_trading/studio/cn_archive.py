"""Local import of a fixed A-share snapshot, using only its data files.

No modules or pickle files are read from the archive. The file version, field
identifiers and record layout must agree before dates are used in research.
The snapshot is not an exchange record of every subsequent restatement.
"""

from __future__ import annotations

from calendar import monthrange
from collections import defaultdict
from datetime import date
import json
from pathlib import Path
import re
import struct
import zipfile

import numpy as np

from .evidence_archive import CN_ZIP, check_file, eligible, save
from .markets import date_id, iso
from .store import pack, stamp
from .prices import clean_bars

QUOTED = "local_cn"
RULES = "cn_constraints_v1"
MEMBERS = "qlib_constituents"
THROUGH = date(2026, 9, 30)
LIMIT_KNOWN, UP_AT_OPEN, DOWN_AT_CLOSE, RESTRICTED = 1, 2, 4, 8
OPEN_FLOOR_KNOWN, DOWN_AT_OPEN = 16, 32
NAMES = {71: ("netprofit_yoy", "profitYoY"), 143: ("roe_waa", "roe"), 159: ("tr_yoy", "salesYoY")}
LAYOUT = np.dtype(
    [("field", "<u4"), ("published", "<u4"), ("period", "<u4"), ("value", "<f8"), ("next", "<u8")]
)


def decode(data, listed=""):
    if (
        len(data) < 72
        or data[:8] != b"QLPITD2\0"
        or struct.unpack_from("<II", data, 8) != (2, LAYOUT.itemsize)
    ):
        raise ValueError("不支持的财务档案")
    (size,) = struct.unpack_from("<Q", data, 32)
    if size * LAYOUT.itemsize != len(data) - 72:
        raise ValueError("财务档案长度错误")
    rows = np.frombuffer(data, dtype=LAYOUT, offset=72)
    records = defaultdict(dict)
    for idx, (_, field) in NAMES.items():
        for obs in rows[rows["field"] == idx]:
            if not np.isfinite(obs["value"]):
                continue
            year, q = divmod(int(obs["period"]), 100)
            if not (2010 <= year <= 2026 and 1 <= q <= 4):
                raise ValueError("财务季度超出预期")
            month = q * 3
            end = str(date(year, month, monthrange(year, month)[1]))
            day = iso(obs["published"])
            key = end, day
            prior = records[key].get(field)
            if prior is not None and prior != float(obs["value"]):
                records[key]["conflict"] = True
            records[key][field] = float(obs["value"])
    seen = set()
    for (period, day), values in sorted(records.items()):
        if period in seen or len(values) < 2 or values.get("conflict"):
            continue
        q = int(period[5:7]) // 3
        r = {
            "kind": "年报" if q == 4 else "累计",
            "period": period,
            "quarters": q,
            "published": day,
            "effective": day,
            "ccy": "CNY",
            **values,
        }
        if eligible(THROUGH, r, listed):
            seen.add(period)
            yield r


def aligned(file, n):
    values = np.frombuffer(file, dtype="<f4")
    if not len(values) or not np.isfinite(values[0]) or int(values[0]) != values[0]:
        raise ValueError("日线起点不完整")
    start = int(values[0])
    if not (0 <= start < n and start + len(values) - 1 <= n):
        raise ValueError("日线与日历不匹配")
    out = np.full(n, np.nan)
    out[start : start + len(values) - 1] = values[1:]
    return out


def daily(get, code, dates):
    def read(key):
        return aligned(get(f"features/{code}/{key}.day.bin"), len(dates))

    op, hi, lo, cl, volume, adjust, ceiling, floor = map(
        read, ("open", "high", "low", "close", "volume", "factor", "up_limit", "down_limit")
    )
    if code.endswith(".BJ"):
        op[dates < 20211115] = np.nan
    valid = (
        np.isfinite(op + hi + lo + cl + volume + adjust)
        & (op > 0)
        & (hi >= np.maximum(op, cl) - 0.00001)
        & (lo <= np.minimum(op, cl) + 0.00001)
        & (lo > 0)
        & (cl > 0)
        & (adjust > 0)
        & (volume > 0)
    )
    known = (
        valid
        & np.isfinite(ceiling + floor)
        & (floor > 0)
        & (ceiling > floor)
        & (cl + 0.005 >= floor)
        & (op <= ceiling + 0.005)
    )
    blocked_buy = known & (op >= ceiling - 0.005)
    blocked_sell = known & (cl <= floor + 0.005)
    rules = {
        "days": dates[known].tolist(),
        "up": dates[blocked_buy].tolist(),
        "down": dates[blocked_sell].tolist(),
        "downAtOpen": dates[known & (op <= floor + 0.005)].tolist(),
    }
    if not valid.any():
        return None, rules
    factor = adjust / adjust[valid][-1]
    bars = np.column_stack([dates, op, hi, lo, cl, np.rint(volume * 100), cl * factor])[valid]
    return clean_bars(bars, THROUGH, full=True), rules


def intervals(blob):
    out = []
    for line in blob.decode("utf-8-sig").splitlines():
        if not line:
            continue
        code, start, end = line.split("\t")
        if not re.fullmatch(r"\d{6}\.(?:SZ|SH|BJ)", code) or not start <= end <= str(THROUGH):
            raise ValueError("历史区间格式异常")
        out.append([code, date_id(date.fromisoformat(start)), date_id(date.fromisoformat(end))])
    return out


def import_data(tape, path: Path, snapshot, progress=print):
    with zipfile.ZipFile(check_file(path, CN_ZIP)) as package:

        def get(rel):
            return package.read("cn_data/" + rel)

        catalog = json.loads(get("financial/fields.json"))
        if (
            catalog["format_version"] != 2
            or catalog["byte_order"] != "little"
            or any(catalog["fields"][str(i)]["name"] != name for i, (name, _) in NAMES.items())
        ):
            raise ValueError("财务指标定义不匹配")
        dates = np.array(
            [
                date_id(date.fromisoformat(v))
                for v in get("calendars/day.txt").decode("utf-8-sig").splitlines()
            ],
            dtype=np.int32,
        )
        if dates[0] != 20100104 or dates[-1] != date_id(THROUGH) or np.any(np.diff(dates) <= 0):
            raise ValueError("A 股日历有误")
        members = {
            key: intervals(get(f"instruments/{key}.txt"))
            for key in ("csi300", "csi500", "csi1000", "st")
        }
        flags = defaultdict(list)
        for s, lo, hi in members["st"]:
            flags[s].append([lo, hi])
        names = set(package.namelist())
        codes = sorted(
            {
                key.split("/")[2]
                for key in names
                if re.fullmatch(r"cn_data/(?:features|financial)/\d{6}\.(?:SH|SZ|BJ)/.+", key)
            }
        )
        reports = {}
        bars_count = known = limit_up = limit_down = 0
        for i in range(0, len(codes), 80):
            batch = []
            rules = []
            for s in codes[i : i + 80]:
                listed = snapshot["rows"].get(s, {}).get("listed")
                if f"cn_data/financial/{s}/pit.data" in names:
                    reports[s] = list(decode(get(f"financial/{s}/pit.data"), listed))
                if f"cn_data/features/{s}/close.day.bin" not in names:
                    continue
                values, check = daily(get, s, dates)
                if values is None:
                    continue
                batch.append((s, "qlib", values))
                bars_count += len(values)
                known += len(check["days"])
                limit_up += len(check["up"])
                limit_down += len(check["down"])
                rules.append((RULES, "cn", s, stamp(), pack({**check, "st": flags.get(s, [])})))
            tape.write_bars_many(QUOTED, batch)
            with tape.db() as con:
                con.executemany("INSERT OR REPLACE INTO records VALUES (?,?,?,?,?)", rules)
            progress(min(i + 80, len(codes)), len(codes), bars_count, known)
        tape.put(MEMBERS, "cn", members)
        result = save(tape, "cn", reports)
        return {**result, "bars": bars_count, "limits": known, "up": limit_up, "down": limit_down}


SUBSETS = {"csi500": ("000905.SH", "中证 500"), "csi1000": ("000852.SH", "中证 1000")}


def flags(tape, p):
    from .evidence_archive import collection

    if not tape.get(MEMBERS, "cn"):
        return None
    result = np.zeros(p.raw.shape, dtype=np.uint8)
    column = {s: i for i, s in enumerate(p.symbols)}
    for s, info in collection(tape, "cn", column, kind=RULES):
        col = column[s]
        day_flags = LIMIT_KNOWN | (OPEN_FLOOR_KNOWN if "downAtOpen" in info else 0)
        for key, flag in (
            ("days", day_flags),
            ("up", UP_AT_OPEN),
            ("down", DOWN_AT_CLOSE),
            ("downAtOpen", DOWN_AT_OPEN),
        ):
            if not info.get(key):
                continue
            days = np.asarray(info[key], dtype=np.int32)
            ix = np.searchsorted(p.dates, days)
            good = (ix < len(p.dates)) & (p.dates[np.minimum(ix, len(p.dates) - 1)] == days)
            result[ix[good], col] |= flag
        for lo, hi in info["st"]:
            result[(p.dates >= lo) & (p.dates <= hi), col] |= RESTRICTED
    p.constraints = result
    # Count quote-days for which exact archival price limits were actually available.
    observed = np.isfinite(p.raw)
    return {
        "dates": int(np.count_nonzero(observed & ((result & LIMIT_KNOWN) > 0))),
        "st": int(np.count_nonzero(observed & ((result & RESTRICTED) > 0))),
    }


def read_subset(tape, mode, until):
    from .factors import panel
    from .markets import MARKETS
    from .net import FeedError

    symbol, name = SUBSETS[mode]
    periods = tape.get(MEMBERS, "cn", default={}).get(mode, [])
    symbols = {s for s, _, _ in periods}
    idx = tape.series("bench_cn", symbol)
    if not symbols or idx is None:
        raise FeedError(f"缺少{name}历史数据")
    last = min(date_id(THROUGH), until)
    idx = idx[(idx[:, 0] >= 20100104) & (idx[:, 0] <= last)]
    if not len(idx) or idx[-1, 0] != last:
        raise FeedError(f"{name}历史截止日不完整")
    data = tape.read_market(QUOTED, symbols)
    p = panel(MARKETS["cn"], idx, data)
    del data
    expected = np.zeros(len(p.dates), np.int32)
    membership = np.zeros(p.closes.shape, bool)
    columns = {s: i for i, s in enumerate(p.symbols)}
    for code, lo, hi in periods:
        # A month-end constituent snapshot is used only from the following
        # exchange session, including the former member on the observation day.
        start, end = np.searchsorted(p.dates, [lo, hi], side="right")
        expected[start:end] += 1
        if code in columns:
            membership[start:end, columns[code]] = True
    meta = {
        "name": name,
        "mode": mode,
        "desired": len(symbols),
        "symbols": len(columns),
        "active": 0,
        "former": 0,
        "wiki": 0,
        "ambiguous": 0,
        "constraints": flags(tape, p),
    }
    return p, membership, expected, meta
