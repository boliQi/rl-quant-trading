"""Paired, price-only experiments, isolated from the decision and sizing paths."""

from __future__ import annotations

import numpy as np

from .challengers import TITLES, challengers
from .factors import factors, panel, ranks
from .learning import rolling_scores
from .long_range import POOL, Signals, TradingBands, _leaders, run_phase
from .markets import HORIZONS, MARKETS, iso
from .timing import sample_rows
from .universe import research_histories
from .validation import PICKS, TEST_START, _predict, _train, labels

SCENARIOS = {"ten": (PICKS, False), "five": (5, False), "window": (PICKS, True)}
SCOPES = {"full": 0, "recent": 20230101, "wide": TEST_START}
REFERENCE = "blend"


def current_panel(db, state):
    """Reconstruct a current snapshot only if its stored quotes have not moved on."""
    from .engine import price_key

    m = state["market"]
    mk = MARKETS[m]
    data = db.read_market(m, set(state["bars"]) | {mk.benchmark})
    prices = research_histories(m, state["rows"], data)
    p = panel(mk, data[mk.benchmark], prices)
    if iso(p.dates[-1]) != state["asOf"] or (
        state.get("priceKey") and state["priceKey"] != price_key(p)
    ):
        raise ValueError("行情已变化，请先完成本次行情更新")
    return p


def _current_signals(p, f, h, *, observe_scores=None):
    """Like the desktop holdout, freeze the tree at TEST_START, update rolling fits in time."""
    target, end = labels(p, f, h)
    model, report = _train(p, f, target, end, TEST_START, h)
    if model is None or not report["lastLabel"] or report["lastLabel"] >= report["split"]:
        raise ValueError("缺少检验期之前完成训练的树模型")
    rows = sample_rows(p, f, h, TEST_START, 99991231)
    trained = np.zeros(len(rows), bool)
    rolling, _ = rolling_scores(p, f, target, end, h, rows, trained=trained)
    trained &= f.valid[rows].sum(axis=1) >= POOL
    if not np.any(trained):
        raise ValueError("没有足够的可比日期")
    rows, rolling = rows[trained], rolling[trained]
    tree = _predict(model, f, rows)
    positions = f.days[rows]
    valid = f.valid[rows]
    rule = f.rule[h][rows]
    rule_rank = ranks(rule, valid)
    scores = {
        "rule": rule,
        "momentum": f.momentum[rows],
        REFERENCE: 0.65 * rule_rank + 0.35 * tree,
        "rolling": rolling,
        **challengers(f, rows, h, rule_rank, tree, rolling),
    }
    out = Signals.empty(len(p.dates))
    if observe_scores is not None:
        observe_scores(
            h, positions, np.arange(len(p.symbols)), valid, scores[REFERENCE], f.raw["atr"][rows]
        )
    out.fits.append(report)
    out.count[positions] = valid.sum(axis=1)
    out.ready[positions] = True
    out.atr = {}
    for name, values in scores.items():
        if not np.all(np.isfinite(values[valid])):
            raise ValueError("候选量价分异常")
        if name == REFERENCE:
            order = _leaders(values, valid, 2 * PICKS)
            top = order[:, :PICKS]
            out.reserve = np.full_like(out.top[REFERENCE], -1)
            out.reserve[positions] = order[:, PICKS:]
        else:
            top = _leaders(values, valid)
        out.top[name] = np.full((len(p.dates), PICKS), -1, dtype=np.int32)
        out.top[name][positions] = top
        out.atr[name] = np.full(out.top[name].shape, np.nan, dtype=np.float32)
        out.atr[name][positions] = f.raw["atr"][rows[:, None], top]
    return out


KEY = "sorting_experiment_v1"
LABELS = {"full": "全部历史", "recent": "近年成分", "wide": "当前股票池"}


def _median(values):
    return float(np.median(values))


def _paired(phases, picks):
    """Keep the pair for each offset. A difference of medians is not a paired difference."""
    if not phases or any(not r or r["days"] < 365 or r["cycles"] <= r["cashOnly"] for r in phases):
        raise ValueError("所有起点都需要有实际信号及至少一年检验区间")
    methods = {}
    lines = [r["stats"] for r in phases]
    hold = np.array([row["hold"]["annual"] for row in lines])
    reference = np.array([row[REFERENCE]["stressAnnual"] for row in lines])
    slots = sum((r["cycles"] - r["cashOnly"]) * picks for r in phases)
    for key in lines[0]:
        if key in {"hold", "index"}:
            continue
        details = [row[key] for row in lines]
        stress = np.array([d["stressAnnual"] for d in details])
        worst = np.array([d["hardAnnual"] for d in details])
        drawdowns = [d["drawdown"] for d in details]
        entered = sum(d["entries"] for d in details)
        methods[key] = {
            "annual": _median([d["annual"] for d in details]),
            "stress": _median(stress),
            "hard": _median(worst),
            "difference": _median(stress - reference),
            "drawdown": _median(drawdowns),
            "worst": min(drawdowns),
            "fill": entered / slots,
            "locked": max(d["lockedWeight"] for d in details),
            "indexWins": int((stress > hold).sum()),
            "hardWins": int((worst > hold).sum()),
            "referenceWins": int((stress > reference).sum()),
            "positive": int((stress > 0).sum()),
            "series": stress.tolist(),
            "floor": worst.tolist(),
        }
    return {
        "offsets": [
            {
                "start": r["start"],
                "end": r["end"],
                "cycles": r["cycles"],
                "cashOnly": r["cashOnly"],
                "hold": r["stats"]["hold"]["annual"],
            }
            for r in phases
        ],
        "hold": _median(hold),
        "interval": _median([r["index"]["annual"] for r in lines]),
        "slots": slots,
        "methods": methods,
    }


def _turnover(rows):
    comparison = {}
    for method in ("direct", "keep"):
        legs = [r[method] for r in rows]
        comparison[method] = {
            **{
                k: _median([leg[k] for leg in legs])
                for k in ("annual", "stressAnnual", "hardAnnual", "turnover")
            },
            "worst": min(leg["drawdown"] for leg in legs),
            "locked": max(leg["lockedWeight"] for leg in legs),
            "wins": sum(int(r[method]["stressAnnual"] > r["hold"]) for r in rows),
        }
    return {
        **comparison,
        "hold": _median([r["hold"] for r in rows]),
        "paired": _median([r["keep"]["stressAnnual"] - r["direct"]["stressAnnual"] for r in rows]),
        "start": rows[0]["start"],
        "end": max(r["end"] for r in rows),
        "count": len(rows),
    }


def summarize(as_of, count, result, turnover):
    tests = {}
    for h, cases in result.items():
        if set(cases) != set(SCENARIOS) or any(len(x) != int(h) for x in cases.values()):
            raise ValueError("必须保留三种交易条件和全部起点")
        tests[h] = {k: _paired(rows, SCENARIOS[k][0]) for k, rows in cases.items()}
    return {"asOf": as_of, "symbols": count, "tests": tests, "turnover": _turnover(turnover)}


def screen(scopes, h):
    """No ranking promotion. Explain which of the pre-declared gates did not hold."""
    eligible = [key for key in TITLES if h == 5 or key != "pullback"]
    flags = {}
    for key in eligible:
        issues = []
        for label in SCOPES:
            scope = scopes.get(label)
            if scope is None:
                issues.append(LABELS[label] + "缺样本")
                continue
            trials = scope["tests"][str(h)]
            ref = trials["ten"]["methods"][REFERENCE]
            item = trials["ten"]["methods"][key]
            reasons = []
            if item["positive"] * 2 <= h:
                reasons.append("加压后盈利起点不足半数")
            if item["referenceWins"] * 2 <= h:
                reasons.append("多数起点未超过融合")
            if item["indexWins"] * 2 <= h:
                reasons.append("多数起点未超过指数")
            if item["worst"] < ref["worst"] or item["drawdown"] < ref["drawdown"]:
                reasons.append("回撤加深")
            for name, desc in (("five", "前五"), ("window", "开盘区间")):
                alt = trials[name]["methods"][key]
                if min(alt["indexWins"], alt["referenceWins"], alt["positive"]) * 2 <= h:
                    reasons.append(desc + "结果未通过")
            if reasons:
                issues.append(LABELS[label] + " · " + "、".join(reasons))
        flags[key] = issues
    return flags


def report(state, scopes, note=""):
    from .markets import stamp
    from .timing import STRESS

    m = state["market"]
    return {
        "created": stamp(),
        "version": state["id"],
        "priceKey": state.get("priceKey"),
        "asOf": state["asOf"],
        "index": MARKETS[m].index_name,
        "cost": MARKETS[m].cost_bps,
        "extra": round(STRESS * 10000),
        "scopes": scopes,
        "note": note,
        "checks": {str(h): screen(scopes, h) for h in HORIZONS},
    }


def read(db, state):
    result = db.get(KEY, state["market"])
    if not result:
        return None
    match = result["version"] == state["id"]
    if state.get("priceKey"):
        match = result.get("priceKey") == state["priceKey"]
    return {k: v for k, v in result.items() if k != "priceKey"} | {
        "stale": not match or result["asOf"] != state["asOf"]
    }


def _run_scope(p, signals, key, client, tick, start, stop):
    from . import entry_review, exit_review, holding_periods
    from .retention import turnover

    total = len(HORIZONS) * (len(SCENARIOS) + 4) + 1
    i = 0

    def advance(label):
        nonlocal i
        client.check()
        tick(LABELS[key] + " · " + label, i, total, start + (stop - start) * i / total)
        i += 1

    labels = {"ten": "前十", "five": "前五", "window": "开盘区间"}
    result = replay(
        p, signals, key, lambda _, h, item: advance(f"{h} 日{labels[item]}"), check=client.check
    )
    advance("换手")
    flow = turnover(p, signals[5], SCOPES[key], check=client.check)
    scope = summarize(iso(p.dates[-1]), len(p.symbols), result, flow)
    try:
        runs = holding_periods.compare(
            p,
            signals,
            key,
            lambda _, h, item: advance(f"{h} 日间隔 · {labels[item]}"),
            check=client.check,
        )
        scope["holding"] = holding_periods.summarize(runs)
    except holding_periods.InsufficientInterval as exc:
        scope["holdingNote"] = str(exc)
    exits = exit_review.compare(
        p, signals, [key], lambda _, h, item: advance(f"{h} 日失效线"), check=client.check
    )[key]
    scope["exitReview"] = {h: exit_review.summarize(rows) for h, rows in exits.items()}
    entries = entry_review.compare(
        p, signals, key, lambda _, h: advance(f"{h} 日入场与名次"), check=client.check
    )
    scope["entryReview"] = {h: entry_review.summarize(rows) for h, rows in entries.items()}
    return scope


def build(db, state, client, tick):
    """Run locally. Never replace a valid report with an incomplete or cancelled run."""
    from .history_sources import read_inputs
    from .long_range import forecast
    from .net import FeedError
    from .store import Store

    m = state["market"]
    scopes = {}
    tick("读取当前股票池", 0, 1, 1)
    client.check()
    try:
        wide = current_panel(db, state)
        tick("计算滚动排名和树模型", 0, 1, 5)
        current = current_signals(wide, check=client.check)
        scopes["wide"] = _run_scope(wide, current, "wide", client, tick, 18, 30)
        del current, wide
    except ValueError as exc:
        raise FeedError(str(exc)) from exc
    client.check()
    folder = db.root / "history"
    note = ""
    try:
        if not (folder / "workspace.db").is_file():
            raise FeedError("暂无长历史")
        p, membership, _, _ = read_inputs(
            db, Store(folder), m, "usplus" if m == "us" else "members"
        )
    except FeedError as exc:
        previous = db.get(KEY, m, default={})
        for k in ("full", "recent"):
            value = previous.get("scopes", {}).get(k)
            if value and value["asOf"] <= state["asOf"]:
                scopes[k] = value
        note = str(exc) + (
            "，历史成分沿用原检验。" if "full" in scopes else "，本次仅检验当前股票池。"
        )
    else:
        first, last = (int(p.dates[i]) // 10000 for i in (0, -1))
        total = last - first + 1

        def training(year, *_):
            client.check()
            count = year - first + 1
            tick("历史成分逐年训练", count, total, 30 + 25 * count / total)

        signals = forecast(p, membership, training, alternatives=True)
        for key, lo, hi in (("full", 55, 89), ("recent", 89, 99)):
            try:
                scopes[key] = _run_scope(p, signals, key, client, tick, lo, hi)
            except ValueError as exc:
                raise FeedError(str(exc)) from exc
    client.check()
    if db.latest(m, version_only=True) != state["id"]:
        raise FeedError("行情版本已变化，已保留原对照")
    output = report(state, scopes, note)
    client.check()
    db.put(KEY, m, output)
    return output


def current_signals(p, *, check=None, observe_scores=None):
    f = factors(p)
    result = {}
    for h in HORIZONS:
        if check:
            check()
        result[h] = _current_signals(p, f, h, observe_scores=observe_scores)
    return result


def replay(p, forecasts, scope, progress=None, *, check=None):
    """All offsets trade the same dates for every method. Restart from cash for each scope."""
    bands = TradingBands(p)
    out = {}
    for h, s in forecasts.items():
        starts = np.flatnonzero(s.ready & (p.dates >= SCOPES[scope]))
        if not len(starts) or starts[0] + 2 * h > len(p.dates):
            raise ValueError("没有足够的完整持有期")
        start = int(starts[0])
        out[str(h)] = trials = {}
        for key, (picks, conditional) in SCENARIOS.items():
            if progress:
                progress(scope, h, key)
            phases = trials[key] = []
            for offset in range(h):
                if check:
                    check()
                phases.append(
                    run_phase(
                        p,
                        s,
                        h,
                        start + offset,
                        None,
                        bands,
                        arms=tuple(s.top),
                        conditional=conditional,
                        picks=picks,
                    )
                )
    return out
