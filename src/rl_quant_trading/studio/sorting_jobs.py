"""Shared offline lifecycle for studies of the same data, periods and accounts."""

from __future__ import annotations

from datetime import date

import numpy as np

from . import exchange_exits, experiments, fund_comparison, session_trial as trial
from .history_sources import read_inputs
from .markets import HORIZONS, MARKETS, iso, stamp
from .net import FeedError
from .store import Store
from .timing import STRESS

CHART = "session_fund_chart"
WINDOWS = {"full": "历史全期", "2016": "2016 年起", "recent": "2023 年起", "wide": "当前股票池"}
RETURNS = ("regular", "stress", "zero")
FIELDS = (*RETURNS, "drawdown", "held", "entered", "credited")
TOL = 1.0e-12


def paired(x, y):
    delta = x - y
    good = delta[np.isfinite(delta)]
    if not len(good):
        return None
    return {
        "med": float(np.median(good)),
        "wins": int((good > TOL).sum()),
        "losses": int((good < -TOL).sum()),
        "n": len(good),
    }


def scope_data(raw, state, summarize):
    wide = raw["wide"]
    m = state["market"]
    keys = ["base", "lag5"] if m == "us" and not wide else ["base"]
    if (
        m != raw["market"]
        or raw["through"] > state["asOf"]
        or (wide and raw["through"] != state["asOf"])
        or tuple(raw["columns"]) != trial.rank_controls.STATISTICS
    ):
        raise ValueError("市场、日期或收益定义不一致")
    return {
        key: {
            "asOf": raw["through"],
            "retained": False,
            "tests": {
                str(h): summarize(raw["windows"][str(h)][key], h, key, keys) for h in HORIZONS
            },
        }
        for key in trial.rt.cuts(wide)
    }


def report(state, scopes, passed, note=""):
    m = state["market"]
    if "full" in scopes and scopes["full"]["asOf"] < state["asOf"]:
        note += f"历史成分截至 {scopes['full']['asOf']}，当前池截至 {state['asOf']}。"
    return {
        "version": state["id"],
        "priceKey": state.get("priceKey"),
        "market": m,
        "asOf": state["asOf"],
        "created": stamp(),
        "index": MARKETS[m].index_name,
        "fund": fund_comparison.FUNDS[m],
        "cost": MARKETS[m].cost_bps,
        "extra": round(STRESS * 10000),
        "scopes": scopes,
        "passed": passed,
        "note": note,
    }


def read(db, state, key):
    data = db.get(key, state["market"])
    if not data:
        return None
    price = data.pop("priceKey", None)
    same = price == state["priceKey"] if state.get("priceKey") else data["version"] == state["id"]
    return {**data, "stale": not same or state["asOf"] != data["asOf"]}


def _fund(db, state):
    m = state["market"]
    chart = db.get(CHART, m)
    if not chart:
        return None
    through = date.fromisoformat(state["asOf"])
    bars, _ = fund_comparison.checked_fund(chart, MARKETS[m], through)
    return {iso(row[0]): row for row in bars}


def replay(p, member, tape, funds, client, tick, start, train, stop, *, collect, run, title):
    wide = member is None
    first, last = [int(p.dates[j]) // 10000 for j in (0, -1)]
    size = last - first + 1
    label = "当前股票池" if wide else "历史成分"

    def year_done(year, *_):
        client.check()
        count = year - first + 1
        tick("历史成分逐年训练", count, size, start + (train - start) * count / size)

    tick(f"{label} · {title}", 0, 1, start)
    ranks = collect(p, member, progress=year_done, check=client.check)
    client.check()
    receipts = {"base": None}
    if p.market.code == "us" and not wide:
        receipts["lag5"] = exchange_exits.schedule(p, member, 5, tape)[0]
    keys = list(trial.rt.cuts(wide))

    def step(h, key, n):
        client.check()
        now = HORIZONS.index(h) * (1 + len(keys))
        if not key:
            text = f"{label} · {h} 日分段统计"
        else:
            text = f"{WINDOWS[key]} · {h} 日组合重放"
            now += 1 + keys.index(key) + n / h
        tick(text, n, h, train + (stop - train) * now / (len(HORIZONS) * (1 + len(keys))))

    return run(
        p,
        ranks,
        wide,
        funds=funds,
        receipts=receipts,
        step=step,
        check=client.check,
    )


def build(db, state, client, tick, *, study_key, compute, unpack, make_report):
    """One explicit offline job. Never install incomplete, mismatched or cancelled work."""
    m = state["market"]
    if state["coverage"].get("provisional"):
        raise FeedError("请先核对完整收盘行情")
    client.check()
    tick("读取当前股票池和本地基准", 0, 1, 1)
    notes = []
    try:
        funds = _fund(db, state)
    except (FeedError, ValueError, KeyError, IndexError, TypeError):
        funds = None
        notes.append("本地基金分红或日期未能核实，基金对照留空。")

    try:
        p = experiments.current_panel(db, state)
        current = compute(p, None, None, funds, client, tick, 2, 15, 32)
        scopes = unpack(current, state)
        del p, current
        client.check()
        folder = db.root / "history"
        try:
            if not (folder / "workspace.db").is_file():
                raise FeedError("暂无长历史")
            tape = Store(folder)
            p, mask, _, _ = read_inputs(db, tape, m, "usplus" if m == "us" else "members")
        except FeedError as exc:
            old = db.get(study_key, m, default={})
            for key, value in old.get("scopes", {}).items():
                if key in WINDOWS and key != "wide" and value["asOf"] <= state["asOf"]:
                    scopes[key] = {**value, "retained": True}
            msg = "历史成分沿用旧结果。" if "full" in scopes else "本次只检验当前股票池。"
            notes.append(f"{exc}，{msg}")
        else:
            previous = compute(p, mask, tape, funds, client, tick, 33, 54, 99)
            scopes.update(unpack(previous, state))
    except ValueError as exc:
        raise FeedError(str(exc)) from exc
    result = make_report(state, scopes, "".join(notes))
    client.check()
    if db.latest(m, version_only=True) != state["id"]:
        raise FeedError("行情版本已变化，已保留原检验")
    db.put(study_key, m, result)
    return result


def portfolio_stats(rows, arm, case, methods):
    raw = {
        name: np.array([r["arms"][arm][case][name] for r in rows], dtype=float) for name in methods
    }
    if any(v.shape != (len(rows), len(FIELDS)) or not np.isfinite(v).all() for v in raw.values()):
        raise ValueError("同一起点的组合对照不完整")
    if any(np.any(v[:, 2] > v[:, 1] + TOL) or np.any(v[:, 3] > TOL) for v in raw.values()):
        raise ValueError("滞留折零或回撤数值有误")
    index = np.array([r["index"] for r in rows], dtype=float)
    if not np.isfinite(index).all():
        raise ValueError("同日起点缺少指数")
    fund = np.array([r["fund"] for r in rows], dtype=float)
    stats = {}
    for name, values in raw.items():
        item = stats[name] = {}
        for j, key in enumerate(FIELDS):
            op = np.min if key == "drawdown" else np.max if key == "held" else np.median
            item[key] = float(op(values[:, j]))

    return raw, index, fund, stats


def compare(rows, arm, case, methods, target_name, controls):
    raw, index, fund, stats = portfolio_stats(rows, arm, case, methods)
    changes = {}
    for j, key in enumerate(RETURNS):
        target = raw[target_name][:, j]
        d = {name: paired(target, raw[name][:, j]) for name in controls}
        d["index"] = paired(target, index)
        if key == "stress":
            d["fund"] = paired(target, fund)
        changes[key] = d
    checks = {
        key: all(changes[key][k]["wins"] * 2 > len(rows) for k in (*controls, "index"))
        for key in ("stress", "zero")
    }
    worst = stats[target_name]["drawdown"]
    checks["risk"] = all(worst + TOL >= stats[c]["drawdown"] for c in controls)
    return {"methods": stats, "changes": changes, "checks": checks}


def offsets(raw, h, keys):
    rows = raw["offsets"]
    if (
        len(rows) != h
        or len({v["start"] for v in rows}) != h
        or any(set(r["arms"]) != set(keys) for r in rows)
    ):
        raise ValueError("对照起点或结算情形不完整")
    if not all(r["annual"] and r["days"] >= 365 for r in rows):
        raise ValueError("各起点都需要至少一年的完整记录，已保留原检验")
    return rows
