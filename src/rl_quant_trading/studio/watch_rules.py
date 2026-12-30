"""Private, local close alerts and saved stock filters.

The view is rebuilt from one completed market snapshot. No background
execution, trading instruction, device notification or history of past hits
is implied. Acknowledgement belongs to a quote, not a model recalculation.
"""

from __future__ import annotations

import math
from uuid import uuid4

from .markets import stamp
from .patterns import valid_selection
from .store import pack, unpack

RULE = "watch_close_v1"
PRESET = "stock_filters_v1"
LIMITS = {RULE: 200, PRESET: 36}
THRESHOLDS = ("above", "below", "gain", "loss")

CHOICES = {
    "scope": ("all", "traded", "core", "extended", "rated", "unrated"),
    "view": ("总览", "基本面", "趋势风险", "历史覆盖", "技术选股", "周期对照", "排名变化"),
    "depth": (
        "",
        "empty",
        "short",
        "126",
        "252",
        "756",
        "1260",
        "2520",
        "old",
        "gaps",
        "gapQuote",
        "gapRange",
        "gapDaily",
        "gapRecheck",
    ),
    "sort": (
        "price",
        "change",
        "cap",
        "amount",
        "pe",
        "roe",
        "profitYoY",
        "salesYoY",
        "short",
        "long",
        "r5",
        "r20",
        "r63",
        "vol",
        "dd",
        "historyStart",
        "historyEnd",
        "historyDays",
        "amount20",
        "r1y",
        "r3y",
        "r5y",
        "dd1y",
        "streak",
        "volRatio",
        "amplitude",
        "gap5",
        "gap20",
        "gap60",
    ),
    "schedule": ("", "exDate", "reportDate", "unlockDate"),
    "upcoming": ("", "7", "30", "90"),
    "newsScope": ("", "matched", "empty", "partial", "unchecked"),
}
NUMBERS = {"minScore": 100, "maxPE": 1e8, "minCap": 1e9, "maxVol": 1e6}
TOGGLES = {"direction", "wireOnly", "check", "watched", "profit", "clear", "anyPattern"}
TEXT = {"query", "group", "industry", "matter", "exclusion", "chartRules", "sentence"}
DEFAULTS = {"depth": "", "exclusion": "", "anyPattern": False, "chartRules": "", "sentence": ""}


def text_ok(x, limit):
    return isinstance(x, str) and len(x) <= limit and all(c.isprintable() for c in x)


def numeric(x):
    return type(x) in (float, int) and -1e12 < x < 1e12 and math.isfinite(x)


def criteria(raw, market):
    if isinstance(raw, dict):
        raw = {**DEFAULTS, **raw}
    if (
        not isinstance(raw, dict)
        or raw.keys() != (CHOICES.keys() | NUMBERS.keys() | TOGGLES | TEXT)
        or any(raw[k] not in choices for k, choices in CHOICES.items())
        or any(type(raw[k]) is not bool for k in TOGGLES)
        or any(not text_ok(raw[k], 120) for k in TEXT)
        or not valid_selection(raw["chartRules"])
        or any(
            raw[k] != "" and not (numeric(raw[k]) and 0 <= raw[k] <= bound)
            for k, bound in NUMBERS.items()
        )
        or (market != "cn" and raw["schedule"] == "unlockDate")
    ):
        raise ValueError("请核对筛选范围、数值和排序")
    return dict(raw)


def thresholds(raw):
    if not isinstance(raw, dict) or not raw or not set(raw).issubset(THRESHOLDS):
        raise ValueError("至少填写一个有效的提醒条件")
    for k, v in raw.items():
        bound = {"gain": 100000, "loss": 100}.get(k, 100000000)
        if not numeric(v) or not 0 < v <= bound or round(v, 4) != v:
            raise ValueError("条件须为正数，最多 4 位小数，跌幅不超过 100%")
    if "above" in raw and "below" in raw and raw["above"] <= raw["below"]:
        raise ValueError("上限应高于下限")
    return dict(raw)


def evaluate(data, rule, stale):
    code = rule["symbol"]
    row = data["rows"].get(code)
    q = row["quote"] if row else {}
    price, change = q.get("price"), q.get("change")
    active = (
        numeric(price)
        and price > 0
        and numeric(q.get("amount"))
        and q["amount"] > 0
        and q.get("date") == data["asOf"]
    )
    matches = []
    if active:
        tests = rule["levels"]
        if "above" in tests and price >= tests["above"]:
            matches.append("above")
        if "below" in tests and price <= tests["below"]:
            matches.append("below")
        if numeric(change):
            if "gain" in tests and change >= tests["gain"]:
                matches.append("gain")
            if "loss" in tests and -change >= tests["loss"]:
                matches.append("loss")
    incomplete = not active or (
        not numeric(change) and bool({"gain", "loss"} & rule["levels"].keys())
    )
    signature = [data["asOf"], price, change, matches]
    seen = bool(matches and rule.get("seen") == signature)
    return {
        "symbol": code,
        "name": row["name"] if row else rule["name"],
        "market": data["market"],
        "date": data["asOf"],
        "price": price if active else None,
        "change": change if active and numeric(change) else None,
        "available": bool(row),
        "incomplete": incomplete,
        "stale": stale,
        "levels": rule["levels"],
        "version": rule["version"],
        "seen": seen,
        "matches": matches,
        "unread": bool(matches and not stale and not seen),
    }


def items(db, data, stale):
    with db.db() as con:
        rows = con.execute(
            """SELECT kind,payload FROM records WHERE market=? AND kind IN (?,?)
               ORDER BY updated DESC,item""",
            (data["market"], RULE, PRESET),
        ).fetchall()
    alerts = [evaluate(data, unpack(row["payload"]), stale) for row in rows if row["kind"] == RULE]
    alerts.sort(key=lambda a: (not a["unread"], not a["matches"], a["symbol"]))
    filters = [unpack(row["payload"]) for row in rows if row["kind"] == PRESET]
    for item in filters:
        item["criteria"] = {**DEFAULTS, **item["criteria"]}
    return {
        "triggers": alerts,
        "filters": filters,
    }


def change(db, data, action, payload):
    market = data["market"]
    op = payload.get("op")
    kind = RULE if action == "watch_close" else PRESET
    key = payload.get("symbol" if kind == RULE else "name")
    if not text_ok(key, 40 if kind == RULE else 24) or not key.strip() or key != key.strip():
        raise ValueError("请核对证券代码或方案名称")
    with db.db() as con:
        con.execute("BEGIN IMMEDIATE")
        args = (kind, market, key)
        row = con.execute(
            "SELECT payload FROM records WHERE kind=? AND market=? AND item=?", args
        ).fetchone()
        old = unpack(row[0]) if row else None
        if payload.get("version", "") != (old["version"] if old else ""):
            raise ValueError("记录已变更，请刷新后再编辑")
        if op == "remove" and old:
            con.execute("DELETE FROM records WHERE kind=? AND market=? AND item=?", args)
            return
        if op not in ("save", "seen") or (op == "seen" and (kind != RULE or not old)):
            raise ValueError("不支持的操作")
        if (
            not old
            and con.execute(
                "SELECT COUNT(*) FROM records WHERE kind=? AND market=?", args[:2]
            ).fetchone()[0]
            >= LIMITS[kind]
        ):
            raise ValueError(f"每个市场最多保存 {LIMITS[kind]} 条，请先整理已有记录")
        if kind == RULE:
            latest = con.execute(
                "SELECT max(id) FROM snapshots WHERE market=?", (market,)
            ).fetchone()[0]
            if (
                type(payload.get("id")) is not int
                or payload["id"] != latest
                or data["id"] != latest
            ):
                raise ValueError("收盘资料已更新，请重新核对")
            if key not in data["rows"]:
                raise ValueError("证券不在当前市场")
            if op == "seen":
                result = evaluate(data, old, False)
                if not result["matches"]:
                    raise ValueError("当前尚未达到提醒条件")
                value = {
                    **old,
                    "seen": [data["asOf"], result["price"], result["change"], result["matches"]],
                }
            else:
                value = {
                    "symbol": key,
                    "name": data["rows"][key]["name"],
                    "levels": thresholds(payload.get("levels")),
                }
        else:
            value = {"name": key, "criteria": criteria(payload.get("criteria"), market)}
        value["version"] = uuid4().hex
        con.execute(
            "INSERT OR REPLACE INTO records VALUES(?,?,?,?,?)", (*args, stamp(), pack(value))
        )
