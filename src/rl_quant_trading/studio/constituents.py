"""Independent CSI 300 control using the project's dated constituent history.

Run with python -m rl_quant_trading.studio.constituents after building the archived
daily data. No historical reports, news, or current synthesis enter this comparison.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

from .factors import factors, panel
from .markets import HORIZONS, MARKETS, iso, stamp
from .net import FeedError
from .store import Store
from .validation import _window, labels, simulate, TEST_START

COLUMNS = [
    "Date",
    "Symbol",
    "Open",
    "High",
    "Low",
    "Close",
    "Volume",
    "Dividend",
    "ShareFactor",
    "is_member",
]


def controls(frame: pd.DataFrame, index: np.ndarray):
    if not frame["is_member"].dtype == bool:
        raise ValueError("成分字段必须为布尔值")
    if frame.duplicated(["Date", "Symbol"]).any():
        raise ValueError("成分行情存在重复记录")
    common = index[(index[:, 0] >= frame["Date"].min()) & (index[:, 0] <= frame["Date"].max())]
    if len(common) < 260:
        raise FeedError("沪深 300 指数与历史面板缺少重叠数据")
    frame = frame[frame.Date.isin(common[:, 0])].copy()
    if frame.empty or frame.isna().any(axis=None) or frame["ShareFactor"].le(0).any():
        raise ValueError("成分或公司行动数据缺失")
    frame = frame.sort_values(["Symbol", "Date"])
    # A forward accumulated total-return scale. Never normalize to a future closing date.
    ratios = (frame.Close * frame.ShareFactor + frame.Dividend) / frame.Close
    frame["Adjusted"] = frame.Close * ratios.groupby(frame.Symbol).cumprod()
    fields = ["Date", "Open", "High", "Low", "Close", "Volume", "Adjusted"]
    valid = frame.Volume.gt(0) & frame[fields].gt(0).all(axis=1)
    stock = {
        name: part[fields].to_numpy(dtype=np.float64)
        for name, part in frame[valid].groupby("Symbol", sort=True)
    }
    p = panel(MARKETS["cn"], common, stock)
    member = (
        frame.pivot(index="Date", columns="Symbol", values="is_member")
        .reindex(index=p.dates, columns=p.symbols)
        .eq(True)
        .to_numpy(dtype=bool)
    )
    return p, member


def evaluate_control(p, mask, horizon, f=None):
    """Use the same rule and fixed costs to isolate a change of universe."""
    f = f or factors(p, membership=mask)
    y, _ = labels(p, f, horizon)
    test = _window(p, f, horizon, TEST_START, 99991231)
    report = simulate(
        p, f, test, y, horizon, {"rule": f.rule[horizon][test], "momentum": f.momentum[test]}
    )
    if not report["periods"]:
        raise ValueError("无法生成历史成分对照")
    return {
        "start": report["start"],
        "end": report["end"],
        "periods": report["periods"],
        "universe": int(mask.any(axis=0).sum()),
        "minEligible": min(r["count"] for r in report["cycles"]),
        "maxEligible": max(r["count"] for r in report["cycles"]),
        "rule": report["metrics"]["rule"],
        "momentum": report["metrics"]["momentum"],
        "index": report["index"],
        "dates": [v["signal"] for v in report["cycles"]],
    }


def run_control(db: Store, root: Path):
    benchmark = db.series("cn", MARKETS["cn"].benchmark)
    if benchmark is None:
        raise ValueError("请先更新 A 股基准数据")
    price = pd.read_csv(root / "benchmark.csv")
    price = price[price.Symbol == "000300.SH"]
    matched = (
        price.set_index(price.Date.str.replace("-", "").astype(int))
        .Close.reindex(benchmark[:, 0].astype(int))
        .notna()
    )
    pair = benchmark[matched.to_numpy()]
    series = price.set_index(price.Date.str.replace("-", "").astype(int)).Close
    if not np.allclose(pair[:, 4], series.reindex(pair[:, 0].astype(int)), rtol=0.0001):
        raise ValueError("重叠期间的沪深 300 收盘不一致")
    df = pd.read_csv(root / "daily.csv", usecols=COLUMNS)
    df["Date"] = df.Date.str.replace("-", "").astype(np.int32)
    p, dated = controls(df, pair)
    counts = dated.sum(axis=1)
    if counts.min() < 250 or counts.max() > 300:
        raise ValueError("历史成分覆盖率不足或标记错误")
    fixed = np.broadcast_to(dated[-1], dated.shape)
    summaries = {}
    for method, mask in (("historical", dated), ("fixed", fixed)):
        f = factors(p, membership=mask)
        for h in HORIZONS:
            summaries.setdefault(str(h), {})[method] = evaluate_control(p, mask, h, f)
    for item in summaries.values():
        if item["historical"].pop("dates") != item["fixed"].pop("dates"):
            raise ValueError("对照组评估期不一致")
    report = {
        "created": stamp(),
        "from": iso(p.dates[0]),
        "through": iso(p.dates[-1]),
        "quotedMin": int(counts.min()),
        "quotedMax": int(counts.max()),
        "lastCount": int(counts[-1]),
        "sessions": len(p.dates),
        "studies": summaries,
    }
    db.put("membership_check", "cn", report)
    return report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--history", type=Path, default=Path("data/csi300_history"))
    parser.add_argument("--data", type=Path, default=Path("data/studio"))
    args = parser.parse_args()
    print(json.dumps(run_control(Store(args.data), args.history), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
