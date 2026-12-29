"""Offline session attribution. Keep descriptive ranks and the execution test separate."""

from __future__ import annotations

from datetime import date

import numpy as np

from . import exchange_exits, experiments, fund_comparison, session_trial as trial
from .history_sources import read_inputs
from .markets import HORIZONS, MARKETS, iso, stamp
from .net import FeedError
from .store import Store
from .timing import STRESS

KEY = "session_study_v1"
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


def compare(rows, arm, case):
    """Pair the same start dates before comparing. Don't subtract separate medians."""
    raw = {
        name: np.array([r["arms"][arm][case][name] for r in rows], dtype=float)
        for name in trial.METHODS
    }
    if any(v.shape != (len(rows), len(FIELDS)) or not np.isfinite(v).all() for v in raw.values()):
        raise ValueError("同一起点的时段对照不完整")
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

    changes = {}
    for j, key in enumerate(RETURNS):
        target = raw["split"][:, j]
        d = {name: paired(target, raw[name][:, j]) for name in trial.CONTROLS}
        d["index"] = paired(target, index)
        if key == "stress":
            d["fund"] = paired(target, fund)
        changes[key] = d
    checks = {
        key: all(changes[key][k]["wins"] * 2 > len(rows) for k in (*trial.CONTROLS, "index"))
        for key in ("stress", "zero")
    }
    worst = stats["split"]["drawdown"]
    checks["risk"] = all(worst + TOL >= stats[c]["drawdown"] for c in trial.CONTROLS)
    return {"methods": stats, "changes": changes, "checks": checks}


def summarize(raw, h, scope, keys):
    rows = raw["offsets"]
    if (
        len(rows) != h
        or len({v["start"] for v in rows}) != h
        or any(set(r["arms"]) != set(keys) for r in rows)
    ):
        raise ValueError("时段对照起点或结算情形不完整")
    if not all(r["annual"] and r["days"] >= 365 for r in rows):
        raise ValueError("各起点都需要至少一年的完整记录，已保留原检验")
    arms = {key: {name: compare(rows, key, name) for name in trial.ACCOUNTS} for key in keys}
    holding = raw["pool"]["methods"]["split"]["holding"]
    ic = [holding["icVsRolling"], holding["icVsDuplicate"]]
    gain = all(v["mean"] is not None and v["mean"] > 0 for v in ic)
    bound = all(v["interval"] is not None and v["interval"][0] > 0 for v in ic)
    checks = {
        "gain": gain,
        "bounds": bound if scope == "full" else None,
        **{
            key: all(all(x["checks"].values()) for x in cases.values())
            for key, cases in arms.items()
        },
    }
    return {
        "start": min(r["start"] for r in rows),
        "end": max(r["end"] for r in rows),
        "pool": raw["pool"],
        "arms": arms,
        "checks": checks,
        "offsets": rows,
    }


def scope_data(raw, state):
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


def report(state, scopes, note=""):
    m = state["market"]
    if "full" in scopes and scopes["full"]["asOf"] < state["asOf"]:
        note += f"历史成分截至 {scopes['full']['asOf']}，当前池截至 {state['asOf']}。"
    passed = {}
    for h in HORIZONS:
        passed[str(h)] = all(
            key in scopes
            and not scopes[key]["retained"]
            and scopes[key]["asOf"] == state["asOf"]
            and all(v is not False for v in scopes[key]["tests"][str(h)]["checks"].values())
            for key in WINDOWS
        )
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


def read(db, state):
    data = db.get(KEY, state["market"])
    if not data:
        return None
    key = data.pop("priceKey", None)
    same = key == state["priceKey"] if state.get("priceKey") else data["version"] == state["id"]
    return {**data, "stale": not same or state["asOf"] != data["asOf"]}


def _fund(db, state):
    m = state["market"]
    chart = db.get(CHART, m)
    if not chart:
        return None
    through = date.fromisoformat(state["asOf"])
    bars, _ = fund_comparison.checked_fund(chart, MARKETS[m], through)
    return {iso(row[0]): row for row in bars}


def _replay(p, member, tape, funds, client, tick, start, train, stop):
    wide = member is None
    first, last = [int(p.dates[j]) // 10000 for j in (0, -1)]
    size = last - first + 1
    label = "当前股票池" if wide else "历史成分"

    def year_done(year, *_):
        client.check()
        count = year - first + 1
        tick("历史成分逐年训练", count, size, start + (train - start) * count / size)

    tick(label + " · 训练四组量价排序", 0, 1, start)
    ranks = trial.collect(p, member, progress=year_done, check=client.check)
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

    return trial.run(
        p,
        ranks,
        wide,
        funds=funds,
        receipts=receipts,
        step=step,
        check=client.check,
    )


def build(db, state, client, tick):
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
        current = _replay(p, None, None, funds, client, tick, 2, 15, 32)
        scopes = scope_data(current, state)
        del p, current
        client.check()
        folder = db.root / "history"
        try:
            if not (folder / "workspace.db").is_file():
                raise FeedError("暂无长历史")
            tape = Store(folder)
            p, mask, _, _ = read_inputs(db, tape, m, "usplus" if m == "us" else "members")
        except FeedError as exc:
            old = db.get(KEY, m, default={})
            for key, value in old.get("scopes", {}).items():
                if key in WINDOWS and key != "wide" and value["asOf"] <= state["asOf"]:
                    scopes[key] = {**value, "retained": True}
            msg = "历史成分沿用旧结果。" if "full" in scopes else "本次只检验当前股票池。"
            notes.append(f"{exc}，{msg}")
        else:
            previous = _replay(p, mask, tape, funds, client, tick, 33, 54, 99)
            scopes.update(scope_data(previous, state))
    except ValueError as exc:
        raise FeedError(str(exc)) from exc
    result = report(state, scopes, "".join(notes))
    client.check()
    if db.latest(m, version_only=True) != state["id"]:
        raise FeedError("行情版本已变化，已保留原检验")
    db.put(KEY, m, result)
    return result
