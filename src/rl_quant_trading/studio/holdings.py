"""Optional user-entered inventory. Market requests never include quantity, cost or risk fields."""

from __future__ import annotations

from collections import defaultdict
import math

from .markets import MARKETS
from .ranking import issuer


def _positive(value, field, ceiling):
    if type(value) not in (int, float) or not 0 < value <= ceiling or not math.isfinite(value):
        raise ValueError(f"{field}需要是有效的正数")
    return value


def save(db, snapshot, payload):
    m = snapshot["market"]
    code = payload.get("symbol")
    revision = payload.get("version", "")
    if m not in MARKETS or not isinstance(code, str) or not isinstance(revision, str):
        raise ValueError("请先选择有效的市场和证券")
    # A delisted name must remain removable while the archive lacks a quote.
    if payload.get("remove") is True:
        db.set_holding(m, code, None, revision)
        return
    row = snapshot["rows"].get(code)
    if not row or payload.get("id") != snapshot["id"]:
        raise ValueError("数据已更新或股票不在当前名单，请重新选择")
    shares = _positive(payload.get("shares"), "股数", 100_000_000)
    if m != "us" and not float(shares).is_integer():
        raise ValueError("A 股和港股按整数股登记")
    if round(shares, 6) != shares:
        raise ValueError("股数最多保留六位小数")
    basis = payload.get("basis")
    if basis is not None:
        basis = _positive(basis, "每股成本", 10_000_000)
    stress = _positive(payload.get("stressPct"), "预留风险比例", 100)
    if stress < 0.1 or round(stress, 2) != stress:
        raise ValueError("预留风险比例应在 0.1% 至 100% 之间，最多两位小数")
    db.set_holding(
        m,
        code,
        {
            "name": row["name"],
            "sector": row["sector"],
            "issuer": issuer(row),
            "shares": shares,
            "basis": basis,
            "stressPct": stress,
        },
        revision,
    )


def evaluate(snapshot, prefs, positions):
    """Simulate new commitments only after setting aside existing market value and risk."""
    m = snapshot["market"]
    budget = prefs["budget"][m]
    risk_cap = budget * prefs["riskCapPct"] / 100
    sector_cap = budget * prefs["sectorPct"] / 100
    items = []
    sectors = defaultdict(float)
    invested = reserved = 0.0
    missing = 0
    warnings = []
    for holding in positions:
        code = holding["symbol"]
        row = snapshot["rows"].get(code)
        q = (row or {}).get("quote", {})
        sector = row["sector"] if row else holding["sector"]
        name = row["name"] if row else holding["name"]
        item = {
            **holding,
            "name": name,
            "sector": sector,
            "price": None,
            "value": None,
            "pnl": None,
            "profitRate": None,
            "risk": None,
            "quoteDay": q.get("date"),
            "issuer": issuer(row) if row else holding["issuer"],
            "listed": bool(row),
        }
        mark = q.get("price")
        if not (
            mark and mark > 0 and q.get("date") == snapshot["asOf"] and (q.get("amount") or 0) > 0
        ):
            missing += 1
        else:
            basis = holding["basis"]
            amount = round(mark * holding["shares"], 2)
            risk = round(amount * holding["stressPct"] / 100, 2)
            item.update(
                price=mark,
                value=amount,
                risk=risk,
                pnl=round((mark - basis) * holding["shares"], 2) if basis else None,
                profitRate=round(mark / basis - 1, 6) if basis else None,
            )
            sectors[sector] += amount
            invested += amount
            reserved += risk
            if amount > budget * prefs["maxPct"] / 100:
                warnings.append(f"{name} 市值超过单股上限")
        items.append(item)
    if missing:
        warnings.insert(0, f"{missing} 条仓位无同日有效收盘价，暂停本市场新增模拟仓位")
    if positions and invested >= budget:
        warnings.append("已登记市值达到或超过市场预算")
    if positions and reserved >= risk_cap:
        warnings.append("已有仓位的风险预留已用尽组合风险额度")
    for sector, amount in sectors.items():
        if sector == "未分类":
            warnings.append("有仓位尚未分类，请核实行业重叠")
        elif amount > sector_cap:
            warnings.append(f"{sector} 已超行业上限")
    return {
        "items": items,
        "missing": missing,
        "value": round(invested, 2),
        "risk": round(reserved, 2),
        "free": 0.0 if missing else max(0.0, round(budget - invested, 2)),
        "availableRisk": 0.0 if missing else max(0.0, round(risk_cap - reserved, 2)),
        "sectorValue": dict(sectors),
        "warnings": warnings,
    }
