"""Offline batch report. Publish aggregate scores only, without user settings or quotes."""

from __future__ import annotations

import argparse
import csv
from datetime import date
from pathlib import Path

from . import indices, rate_archive as source, rate_study
from .markets import HORIZONS, MARKETS, date_id, iso
from .store import Store


def _summary(report, h):
    full = len(report["phases"]) == h
    measured = report["scores"]
    losses = [row["brier"] for row in measured]
    if not measured:
        losses = [None] * 4
    prior, base, extra, late = losses
    return {
        "样本状态": "全起点可比" if full else "部分起点" if report["phases"] else "样本不足",
        "首次检验": report["first"],
        "最后结算": report["end"],
        "检验年份数": len(report["years"]),
        "检验窗口": report["tested"],
        "可比起点": len(report["phases"]),
        "历史频率误差": prior,
        "价格误差": base,
        "加指标误差": extra,
        "延后指标误差": late,
        "加指标相对价格误差减少量": measured[2]["change"] if measured else None,
        "延后指标相对价格误差减少量": measured[3]["change"] if measured else None,
        "加指标后误差更小的年份数": sum(r["plus"] > 0 for r in report["years"])
        if measured
        else None,
        "加指标后误差更小的起点数": sum(r["plus"] > 0 for r in report["phases"])
        if report["phases"]
        else None,
        "误差低于价格模型": int(extra < base) if full else None,
        "两种延迟均优于价格及历史频率": int(max(extra, late) < min(base, prior)) if full else None,
        "指标至少延后自然日": rate_study.LAG,
        "敏感性延后自然日": report["delay"],
        "训练最多年数": report["yearsBack"],
        "训练最少年份数": report["minYears"],
        "训练最少窗口数": report["minTrain"],
        "误差口径": "Brier，越小越好，非收益率",
    }


def batch(db, markets, progress=None):
    """Check each installed index against the same set of shared economic observations."""
    data = db.get(source.KEY, "global")
    if not data or set(data.get("points", {})) != set(source.METRICS):
        raise ValueError("请先更新利率与汇率资料")
    records = []
    versions = {}
    for m in markets:
        snapshot = db.latest(m)
        if not snapshot:
            raise ValueError(f"{MARKETS[m].name}尚未建立行情，请先更新或单独选择市场")
        versions[m] = snapshot["id"]
        through = date_id(date.fromisoformat(snapshot["asOf"]))
        group = indices.key(m)
        files = db.bar_info(group)
        for item in indices.BOOK[m]:
            if item.key == "^VIX":
                continue
            bars = db.series(group, item.key)
            if bars is None or not len(bars := bars[bars[:, 0] <= through]):
                if progress:
                    progress(MARKETS[m].name, item.name, "指数历史待补")
                continue
            for key, metric in source.METRICS.items():
                for h in HORIZONS:
                    report = rate_study.evaluate(
                        bars, data["points"][key], metric, h, validation=True
                    )["validation"]
                    records.append(
                        {
                            "市场": MARKETS[m].name,
                            "指数": item.name,
                            "指数代码": item.key,
                            "周期交易日": h,
                            "外部指标": metric.name,
                            "指标代码": key,
                            **_summary(report, h),
                            "行情快照": snapshot["asOf"],
                            "指数截止": iso(bars[-1, 0]),
                            "来源": metric.source,
                            "来源说明": metric.note,
                            "来源链接": metric.url,
                            "指标取得时间UTC": data["fetched"],
                            "指数取得时间UTC": files[item.key]["fetched"],
                        }
                    )
            if progress:
                progress(MARKETS[m].name, item.name, len(records))
        if files != db.bar_info(group):
            raise ValueError("指数历史已变化，请重试")
    if (
        any(db.latest(m, version_only=True) != v for m, v in versions.items())
        or (db.get(source.KEY, "global") or {}).get("fetched") != data["fetched"]
    ):
        raise ValueError("资料版本已变化，请重试")
    if not records:
        raise ValueError("未找到可核对的股票指数")
    return records


def write(path, rows):
    # All strings come from the built-in source catalog, literal labels or timestamps.
    # Quote spreadsheet formula prefixes as an extra precaution for imported archives.
    def cell(x):
        return "'" + x if isinstance(x, str) and x.lstrip().startswith(("=", "@", "+", "-")) else x

    with path.open("x", encoding="utf-8-sig", newline="") as f:
        output = csv.writer(f)
        keys = list(rows[0])
        output.writerow(keys)
        output.writerows([cell(row[key]) for key in keys] for row in rows)


def main():
    parser = argparse.ArgumentParser(description="按市场批量检验外部指标，只读取本机档案。")
    parser.add_argument("--market", choices=["all", *MARKETS], default="all")
    parser.add_argument("--root", type=Path, default=Path("data/studio"))
    parser.add_argument("--csv", type=Path, help="可选的新 CSV 文件，已存在的文件不会覆盖")
    args = parser.parse_args()
    if args.csv and (
        args.csv.suffix.lower() != ".csv" or args.csv.exists() or not args.csv.parent.is_dir()
    ):
        parser.error("请选择现有目录中的新 CSV 文件")
    if not (args.root / "workspace.db").is_file():
        parser.error("找不到已安装的资料库")
    rows = batch(Store(args.root), list(MARKETS) if args.market == "all" else [args.market], print)
    for h in HORIZONS:
        subset = [r for r in rows if r["周期交易日"] == h]
        comparable = [r for r in subset if r["可比起点"] == h]
        print(
            h,
            "日",
            len(subset),
            "组，全起点可比",
            len(comparable),
            "组，优于价格",
            sum(r["误差低于价格模型"] for r in comparable),
            "组，两种延迟均优于两项对照",
            sum(r["两种延迟均优于价格及历史频率"] for r in comparable),
            "组",
        )
    if args.csv:
        write(args.csv, rows)


if __name__ == "__main__":
    main()
