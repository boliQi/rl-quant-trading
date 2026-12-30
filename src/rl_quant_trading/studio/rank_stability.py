"""Read-only sensitivity of the published ranking to the tree's feature sampling."""

from __future__ import annotations

import numpy as np

from . import ranking
from .markets import HORIZONS, stamp
from .net import FeedError

KEY = "rank_stability_v1"
RUNS = 5


def ordinal(values):
    """Rows are runs. Equal values retain the original panel or symbol order."""
    order = np.argsort(-values, axis=1, kind="stable")
    return 1 + np.argsort(order, axis=1)


def project(state, h, symbols, valid, rule, trees):
    """Project onto the rated names only after checking the full price universe."""
    ratings = state["ratings"][str(h)]
    method = state["studies"][str(h)]["selected"]
    positions = {k: i for i, k in enumerate(symbols)}
    names = sorted(ratings)
    if len(names) < 2 or not ratings.keys() <= positions.keys():
        raise FeedError("缺少本期可对照的评分股票")
    cols = np.array([positions[k] for k in names])
    forecasts = 0.65 * rule + 0.35 * trees
    if (
        forecasts.shape != (RUNS, len(symbols))
        or not valid[cols].all()
        or not np.isfinite(forecasts[:, valid]).all()
    ):
        raise FeedError("量价信号与本期股票范围不一致")
    base = np.flatnonzero(valid)
    places = np.zeros(len(symbols), dtype=int)
    places[base] = ordinal(forecasts[:1, base])[0]
    for i, k in enumerate(names):
        item = ratings[k]
        ref = item.get("comparison") or {}
        if (
            ref.get("total") != len(base)
            or ref.get("method") != method
            or ref.get("places", {}).get("blend") != places[cols[i]]
        ):
            raise FeedError("首次训练未复现原有融合名次，请先核查本期数据和模型版本")
    values = forecasts[:, cols]
    blend = ordinal(values)
    # Match the historical experiment even on ties. Average tree ranks
    # before blending, preserving the original arithmetic and panel order.
    pooled_scores = 0.65 * rule + 0.35 * trees.mean(axis=0, dtype=np.float64)
    pooled = ordinal(pooled_scores[None, cols])[0]
    composite = np.empty_like(values, dtype=float)
    for j, code in enumerate(names):
        item = ratings[code]
        if method == "blend" and ranking.rounded(values[0, j], 2) != item["parts"]["price"]:
            raise FeedError("首次训练与已发布的量价分不一致")
        for i in range(RUNS):
            if method == "blend":
                parts = {**item["parts"], "price": ranking.rounded(values[i, j], 2)}
                composite[i, j] = ranking.combined_score(parts, item["deductions"], h)
            else:
                composite[i, j] = item["score"]
    if not np.isfinite(composite).all():
        raise FeedError("综合分不可用")
    overall = ordinal(composite)
    rows = []
    for j, code in enumerate(names):
        item = ratings[code]
        if item["score"] != composite[0, j] or item["rank"] != overall[0, j]:
            raise FeedError("综合分或名次未能复现，已停止对照")
        row = state["rows"][code]
        rows.append(
            {
                "symbol": code,
                "name": row["name"],
                "sector": row["sector"],
                "blend": blend[:, j].tolist(),
                "pooled": int(pooled[j]),
                "scores": composite[:, j].tolist(),
                "overall": overall[:, j].tolist(),
            }
        )
    return {
        "method": method,
        "priceWeight": ranking.WEIGHTS[h]["price"],
        "universe": len(base),
        "rows": rows,
    }


def period(state, p, f, h, client, tick, start):
    from . import validation

    target, end = validation.labels(p, f, h)
    fit, training = validation._training_window(p, f, target, end, validation.TEST_START, h)
    if fit is None or training["lastLabel"] >= training["split"]:
        raise FeedError("样本不足或缺少 LightGBM，无法重现本期量价融合")
    if training != state["studies"][str(h)].get("testFit"):
        raise FeedError("训练窗口与已发布研究不一致")
    client.check()
    rows = np.array([len(f.days) - 1])
    rule = validation.ranks(f.rule[h][rows], f.valid[rows])
    runs = []
    seeds = []
    for i in range(RUNS):
        client.check()
        tick(f"复算 {h} 日排序", i, RUNS, start + 42 * i / RUNS)
        model = fit(i)
        seeds.append(model.get_params()["random_state"])
        tree = validation._predict(model, f, rows)
        runs.append(tree[0])
    del fit
    client.check()
    return {
        **project(state, h, p.symbols, f.valid[-1], rule[0], np.stack(runs)),
        "training": training,
        "seeds": seeds,
    }


def calculate(state, p, client, tick):
    from . import experiments

    if state["coverage"].get("provisional") or not state.get("priceKey"):
        raise FeedError("请使用核对后的完整收盘版本")
    client.check()
    tick("核对量价特征", 0, 1, 4)
    f = experiments.factors(p)
    if not len(f.days) or f.days[-1] != len(p.dates) - 1:
        raise FeedError("缺少本期量价特征")
    groups = {}
    for i, h in enumerate(HORIZONS):
        groups[str(h)] = period(state, p, f, h, client, tick, 12 + i * 42)
    return {
        "asOf": state["asOf"],
        "created": stamp(),
        "market": state["market"],
        "snapshot": state["id"],
        "priceKey": state["priceKey"],
        "periods": groups,
    }


def build(db, state, client, tick):
    from . import experiments

    m = state["market"]
    client.check()
    tick("核对本期收盘数据", 0, 1, 1)
    try:
        p = experiments.current_panel(db, state)
        report = calculate(state, p, client, tick)
    except ValueError as ex:
        raise FeedError(str(ex)) from ex
    tick("核对已发布名次", RUNS, RUNS, 98)
    client.check()
    if db.latest(m, version_only=True) != state["id"]:
        raise FeedError("行情版本已变化，请在新版本上重新对照")
    db.put(KEY, m, report)
    return report


def read(db, state):
    m = state["market"]
    report = db.get(KEY, m)
    if (
        not isinstance(report, dict)
        or report.get("snapshot") != state["id"]
        or report.get("asOf") != state["asOf"]
        or report.get("market") != m
        or not report.get("priceKey")
        or report["priceKey"] != state.get("priceKey")
        or not isinstance(report.get("periods"), dict)
        or state["coverage"].get("provisional")
    ):
        return None
    return report
