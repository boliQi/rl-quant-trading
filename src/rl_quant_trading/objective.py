from __future__ import annotations

import json
from numbers import Integral, Real
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd
import yaml

from rl_quant_trading.common.data import load_dataset, summarize_dataset_coverage
from rl_quant_trading.data_expansion import expand_market_dataset
from rl_quant_trading.leaderboard import build_experiment_leaderboard
from rl_quant_trading.portfolio.experiments import run_reward_sweep
from rl_quant_trading.rl.single_asset_sweep import run_single_asset_q_learning_sweep


DEFAULT_SYMBOL_TARGET = 300
DEFAULT_CALENDAR_TARGET = 1260
DEFAULT_TOP_N = 10
OBJECTIVE_TEXT = (
    "Use reinforcement learning as the core method to maximize comprehensive portfolio return "
    "and best single-stock buy/sell return across the broadest feasible stock universe and longest feasible history."
)


def build_rl_objective_report(
    artifacts_dir: str | Path = "artifacts",
    *,
    output_dir: str | Path | None = None,
    leaderboard_path: str | Path | None = None,
    symbol_target: int = DEFAULT_SYMBOL_TARGET,
    calendar_target: int = DEFAULT_CALENDAR_TARGET,
    top_n: int = DEFAULT_TOP_N,
) -> dict[str, Path]:
    artifacts_path = Path(artifacts_dir)
    report_dir = Path(output_dir) if output_dir is not None else artifacts_path / "objective"
    report_dir.mkdir(parents=True, exist_ok=True)

    if leaderboard_path is None:
        leaderboard_outputs = build_experiment_leaderboard(artifacts_path)
        leaderboard_path = leaderboard_outputs["leaderboard_path"]
    leaderboard = _read_leaderboard(Path(leaderboard_path))
    report = _build_report_payload(
        leaderboard,
        artifacts_path=artifacts_path,
        leaderboard_path=Path(leaderboard_path),
        symbol_target=int(symbol_target),
        calendar_target=int(calendar_target),
        top_n=int(top_n),
    )

    report_path = report_dir / "rl_objective_report.json"
    markdown_path = report_dir / "rl_objective_report.md"
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    markdown_path.write_text(_render_markdown_report(report), encoding="utf-8")
    return {"report_path": report_path, "markdown_path": markdown_path}


def run_rl_objective_suite(config_path: str | Path) -> dict[str, Path]:
    suite_config_path = Path(config_path)
    raw = yaml.safe_load(suite_config_path.read_text(encoding="utf-8")) or {}
    artifacts_dir = Path(raw.get("artifacts_dir", "artifacts"))
    output_dir = Path(raw.get("output_dir", artifacts_dir / "objective"))
    output_dir.mkdir(parents=True, exist_ok=True)
    run_section = raw.get("run", {})
    targets = raw.get("targets", {})
    continue_on_error = bool(raw.get("continue_on_error", True))
    step_records: list[dict[str, Any]] = []

    if bool(run_section.get("data_expansions", False)):
        for expansion_path in raw.get("data_expansions", []):
            step_records.append(
                _run_step(
                    "data_expansion",
                    expansion_path,
                    lambda path: expand_market_dataset(path),
                    continue_on_error=continue_on_error,
                )
            )

    if bool(run_section.get("single_asset_sweeps", False)):
        for sweep_path in raw.get("single_asset_sweeps", []):
            step_records.append(
                _run_step(
                    "single_asset_sweep",
                    sweep_path,
                    lambda path: run_single_asset_q_learning_sweep(path),
                    continue_on_error=continue_on_error,
                )
            )

    if bool(run_section.get("portfolio_reward_sweeps", False)):
        for sweep_path in raw.get("portfolio_reward_sweeps", []):
            step_records.append(
                _run_step(
                    "portfolio_reward_sweep",
                    sweep_path,
                    lambda path: run_reward_sweep(path),
                    continue_on_error=continue_on_error,
                )
            )

    leaderboard_path: Path | None = None
    if bool(run_section.get("leaderboard", True)):
        leaderboard_outputs = build_experiment_leaderboard(artifacts_dir)
        leaderboard_path = leaderboard_outputs["leaderboard_path"]
        step_records.append({"step": "leaderboard", "status": "ok", **_stringify_paths(leaderboard_outputs)})
    elif raw.get("leaderboard_path"):
        leaderboard_path = Path(raw["leaderboard_path"])

    report_outputs = build_rl_objective_report(
        artifacts_dir,
        output_dir=output_dir,
        leaderboard_path=leaderboard_path,
        symbol_target=int(targets.get("symbol_count", DEFAULT_SYMBOL_TARGET)),
        calendar_target=int(targets.get("calendar_count", DEFAULT_CALENDAR_TARGET)),
        top_n=int(raw.get("top_n", DEFAULT_TOP_N)),
    )
    step_records.append({"step": "objective_report", "status": "ok", **_stringify_paths(report_outputs)})

    summary_path = output_dir / "suite_summary.json"
    summary = {
        "config_path": str(suite_config_path),
        "artifacts_dir": str(artifacts_dir),
        "output_dir": str(output_dir),
        "generated_at": datetime.now(tz=UTC).isoformat(),
        "steps": step_records,
        "report_path": str(report_outputs["report_path"]),
        "markdown_path": str(report_outputs["markdown_path"]),
    }
    summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return {"summary_path": summary_path, **report_outputs}


def _build_report_payload(
    leaderboard: pd.DataFrame,
    *,
    artifacts_path: Path,
    leaderboard_path: Path,
    symbol_target: int,
    calendar_target: int,
    top_n: int,
) -> dict[str, Any]:
    prepared = _with_coverage_columns(leaderboard)
    scope_counts = prepared["scope"].fillna("unknown").value_counts().to_dict() if "scope" in prepared else {}
    portfolio_rows = prepared.loc[prepared.get("scope", pd.Series(dtype=str)) == "portfolio"].copy()
    single_asset_rows = prepared.loc[prepared.get("scope", pd.Series(dtype=str)) == "single_asset"].copy()

    best_overall = _best_row(prepared, "objective_score")
    best_robust_overall = _best_row(prepared, "robust_objective_score")
    best_portfolio = _best_row(portfolio_rows, "objective_score")
    best_single_asset_objective = _best_row(single_asset_rows, "objective_score")
    best_single_asset_robust = _best_row(single_asset_rows, "robust_objective_score")
    best_single_asset_return = _best_row(single_asset_rows, "eval_total_return")
    best_walk_forward = _best_row(single_asset_rows, "walk_forward_score")
    coverage = _coverage_summary(prepared)
    single_asset_sweeps = _collect_single_asset_sweep_summaries(artifacts_path)
    best_single_asset_sweep = _best_sweep_coverage(single_asset_sweeps)
    _merge_sweep_coverage(coverage, best_single_asset_sweep)
    data_expansions = _collect_data_expansion_manifests(artifacts_path)
    best_expanded_data = _best_expanded_data(data_expansions)
    portfolio_walk_forward = _collect_portfolio_walk_forward_summaries(artifacts_path)
    best_portfolio_walk_forward = portfolio_walk_forward[0] if portfolio_walk_forward else {}
    eligible_symbol_count = int(best_single_asset_sweep.get("eligible_symbol_count", 0))
    resolved_symbol_count = max(
        int(coverage["max_symbol_count"]),
        int(best_expanded_data.get("resolved_symbol_count", 0)),
    )
    target_status = {
        "symbol_target": int(symbol_target),
        "calendar_target": int(calendar_target),
        "symbol_target_met": bool(resolved_symbol_count >= symbol_target),
        "symbol_data_target_met": bool(coverage["max_symbol_count"] >= symbol_target),
        "calendar_target_met": bool(coverage["max_calendar_count"] >= calendar_target),
        "data_symbol_count": int(coverage.get("max_symbol_count", 0)),
        "resolved_symbol_count": resolved_symbol_count,
        "eligible_symbol_count": eligible_symbol_count,
        "trained_symbol_count": int(coverage.get("max_trained_symbol_count", 0)),
        "single_asset_training_target_met": bool(
            eligible_symbol_count > 0
            and int(coverage.get("max_trained_symbol_count", 0)) >= eligible_symbol_count
        ),
        "has_portfolio_rl": bool(len(portfolio_rows) > 0),
        "has_single_asset_rl": bool(len(single_asset_rows) > 0),
        "has_walk_forward": bool(_numeric_series(prepared, ["walk_forward_fold_count"]).max() > 0),
        "has_portfolio_walk_forward": bool(best_portfolio_walk_forward),
    }

    return {
        "objective": OBJECTIVE_TEXT,
        "generated_at": datetime.now(tz=UTC).isoformat(),
        "artifacts_dir": str(artifacts_path),
        "leaderboard_path": str(leaderboard_path),
        "experiment_count": int(len(prepared)),
        "scope_counts": {str(key): int(value) for key, value in scope_counts.items()},
        "targets": target_status,
        "coverage": coverage,
        "best_overall": best_overall,
        "best_robust_overall": best_robust_overall,
        "best_portfolio": best_portfolio,
        "best_portfolio_walk_forward": best_portfolio_walk_forward,
        "best_single_asset_objective": best_single_asset_objective,
        "best_single_asset_robust": best_single_asset_robust,
        "best_single_asset_return": best_single_asset_return,
        "best_single_asset_walk_forward": best_walk_forward,
        "single_asset_sweeps": single_asset_sweeps,
        "best_single_asset_sweep": best_single_asset_sweep,
        "data_expansions": data_expansions,
        "best_expanded_data": best_expanded_data,
        "portfolio_walk_forward": portfolio_walk_forward,
        "top_overall": _top_rows(prepared, "objective_score", top_n),
        "top_robust_overall": _top_rows(prepared, "robust_objective_score", top_n),
        "top_single_asset": _top_rows(single_asset_rows, "objective_score", top_n),
        "top_robust_single_asset": _top_rows(single_asset_rows, "robust_objective_score", top_n),
        "top_portfolio": _top_rows(portfolio_rows, "objective_score", top_n),
        "next_actions": _next_actions(
            target_status,
            coverage,
            best_single_asset_robust,
            best_expanded_data,
            best_single_asset_sweep,
            best_portfolio_walk_forward,
        ),
    }


def _read_leaderboard(path: Path) -> pd.DataFrame:
    if not path.exists():
        return pd.DataFrame()
    try:
        return pd.read_csv(path)
    except pd.errors.EmptyDataError:
        return pd.DataFrame()


def _with_coverage_columns(frame: pd.DataFrame) -> pd.DataFrame:
    if frame.empty:
        return frame.copy()
    prepared = frame.copy()
    prepared["_objective_symbol_count"] = _numeric_series(
        prepared,
        [
            "data_symbol_count",
            "test_coverage_symbol_count",
            "eval_coverage_symbol_count",
            "train_coverage_symbol_count",
            "candidate_count",
        ],
    )
    prepared["_objective_calendar_count"] = _numeric_series(
        prepared,
        [
            "data_calendar_count",
            "test_coverage_calendar_count",
            "eval_coverage_calendar_count",
            "train_coverage_calendar_count",
        ],
    )
    prepared["_objective_coverage_ratio"] = _numeric_series(
        prepared,
        [
            "data_coverage_ratio",
            "test_coverage_coverage_ratio",
            "eval_coverage_coverage_ratio",
            "train_coverage_coverage_ratio",
        ],
    )
    return prepared


def _coverage_summary(frame: pd.DataFrame) -> dict[str, Any]:
    if frame.empty:
        return {
            "max_symbol_count": 0,
            "max_calendar_count": 0,
            "max_coverage_ratio": 0.0,
            "max_experiment_symbol_count": 0,
            "max_experiment_calendar_count": 0,
            "max_trained_symbol_count": 0,
            "broadest_experiment": {},
            "longest_experiment": {},
        }
    symbol_counts = _numeric_series(frame, ["_objective_symbol_count"])
    calendar_counts = _numeric_series(frame, ["_objective_calendar_count"])
    coverage_ratios = _numeric_series(frame, ["_objective_coverage_ratio"])
    broadest = frame.loc[symbol_counts.idxmax()] if not symbol_counts.empty else pd.Series(dtype=object)
    longest = frame.loc[calendar_counts.idxmax()] if not calendar_counts.empty else pd.Series(dtype=object)
    return {
        "max_symbol_count": int(symbol_counts.max()) if not symbol_counts.empty else 0,
        "max_calendar_count": int(calendar_counts.max()) if not calendar_counts.empty else 0,
        "max_coverage_ratio": float(coverage_ratios.max()) if not coverage_ratios.empty else 0.0,
        "max_experiment_symbol_count": int(symbol_counts.max()) if not symbol_counts.empty else 0,
        "max_experiment_calendar_count": int(calendar_counts.max()) if not calendar_counts.empty else 0,
        "max_trained_symbol_count": 0,
        "broadest_experiment": _project_row(broadest),
        "longest_experiment": _project_row(longest),
    }


def _collect_single_asset_sweep_summaries(artifacts_path: Path) -> list[dict[str, Any]]:
    legacy_dir = artifacts_path / "legacy_rl"
    if not legacy_dir.exists():
        return []
    sweeps: list[dict[str, Any]] = []
    for summary_path in legacy_dir.rglob("single_asset_q_learning_sweep_summary.json"):
        try:
            summary = json.loads(summary_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            continue
        dataset_path = Path(summary.get("dataset_path", ""))
        coverage = _dataset_coverage(dataset_path)
        best = summary.get("best", {}) if isinstance(summary.get("best"), dict) else {}
        sweeps.append(
            {
                "summary_path": str(summary_path),
                "dataset_path": str(dataset_path),
                "symbol_count": int(summary.get("symbol_count", 0)),
                "available_symbol_count": int(summary.get("available_symbol_count", 0)),
                "eligible_symbol_count": int(summary.get("eligible_symbol_count", 0)),
                "trained_count": int(summary.get("trained_count", 0)),
                "skipped_insufficient_rows_count": int(summary.get("skipped_insufficient_rows_count", 0)),
                "failed_count": int(summary.get("failed_count", 0)),
                "coverage_symbol_count": int(coverage.get("symbol_count", 0)),
                "coverage_calendar_count": int(coverage.get("calendar_count", 0)),
                "coverage_ratio": float(coverage.get("coverage_ratio", 0.0)),
                "best_symbol": best.get("symbol", ""),
                "best_eval_total_return": float(best.get("eval_total_return", 0.0)),
                "best_walk_forward_score": float(best.get("walk_forward_score", 0.0)),
            }
        )
    return sorted(
        sweeps,
        key=lambda item: (item["trained_count"], item["coverage_calendar_count"]),
        reverse=True,
    )


def _best_sweep_coverage(sweeps: list[dict[str, Any]]) -> dict[str, Any]:
    return sweeps[0] if sweeps else {}


def _merge_sweep_coverage(coverage: dict[str, Any], best_sweep: dict[str, Any]) -> None:
    if not best_sweep:
        return
    coverage["max_symbol_count"] = max(
        int(coverage.get("max_symbol_count", 0)),
        int(best_sweep.get("coverage_symbol_count", 0)),
    )
    coverage["max_trained_symbol_count"] = max(
        int(coverage.get("max_trained_symbol_count", 0)),
        int(best_sweep.get("trained_count", 0)),
    )
    coverage["max_calendar_count"] = max(
        int(coverage.get("max_calendar_count", 0)),
        int(best_sweep.get("coverage_calendar_count", 0)),
    )
    coverage["best_single_asset_sweep"] = best_sweep


def _dataset_coverage(dataset_path: Path) -> dict[str, Any]:
    if not dataset_path.exists():
        return {}
    try:
        return summarize_dataset_coverage(load_dataset(dataset_path))
    except (OSError, ValueError):
        return {}


def _collect_data_expansion_manifests(artifacts_path: Path) -> list[dict[str, Any]]:
    expansion_dir = artifacts_path / "data_expansion"
    if not expansion_dir.exists():
        return []
    manifests: list[dict[str, Any]] = []
    for manifest_path in expansion_dir.rglob("data_expansion_manifest.json"):
        try:
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            continue
        coverage = manifest.get("coverage", {}) if isinstance(manifest.get("coverage"), dict) else {}
        status_counts = manifest.get("status_counts", {}) if isinstance(manifest.get("status_counts"), dict) else {}
        requested_symbol_count = int(manifest.get("requested_symbol_count", 0))
        failed_symbol_count = int(len(manifest.get("failed_symbols", [])))
        manifests.append(
            {
                "manifest_path": str(manifest_path),
                "provider": manifest.get("provider", ""),
                "market": manifest.get("market", ""),
                "universe": manifest.get("universe", ""),
                "interval": manifest.get("interval", ""),
                "start_date": manifest.get("start_date", ""),
                "end_date": manifest.get("end_date", ""),
                "dataset_path": manifest.get("dataset_path", ""),
                "requested_symbol_count": requested_symbol_count,
                "downloaded_symbol_count": int(len(manifest.get("downloaded_symbols", []))),
                "available_symbol_count": int(len(manifest.get("available_symbols", []))),
                "failed_symbol_count": failed_symbol_count,
                "insufficient_history_symbol_count": int(status_counts.get("skipped_insufficient_rows", 0)),
                "resolved_symbol_count": max(requested_symbol_count - failed_symbol_count, 0),
                "coverage_symbol_count": int(coverage.get("symbol_count", 0)),
                "coverage_calendar_count": int(coverage.get("calendar_count", 0)),
                "coverage_ratio": float(coverage.get("coverage_ratio", 0.0)),
            }
        )
    return sorted(
        manifests,
        key=lambda item: (item["coverage_symbol_count"], item["coverage_calendar_count"]),
        reverse=True,
    )


def _best_expanded_data(manifests: list[dict[str, Any]]) -> dict[str, Any]:
    return manifests[0] if manifests else {}


def _collect_portfolio_walk_forward_summaries(artifacts_path: Path) -> list[dict[str, Any]]:
    portfolio_dir = artifacts_path / "portfolio"
    if not portfolio_dir.exists():
        return []
    summaries: list[dict[str, Any]] = []
    for results_path in portfolio_dir.rglob("group_results.csv"):
        try:
            frame = pd.read_csv(results_path)
        except (OSError, pd.errors.EmptyDataError):
            continue
        for _, row in frame.iterrows():
            summaries.append(
                {
                    "results_path": str(results_path),
                    "group": str(row.get("group", "")),
                    "fold_count": int(row.get("fold_count", 0)),
                    "robust_score": float(row.get("robust_score", 0.0)),
                    "mean_score": float(row.get("mean_score", 0.0)),
                    "worst_score": float(row.get("worst_score", 0.0)),
                    "score_std": float(row.get("score_std", 0.0)),
                    "mean_total_return": float(row.get("mean_valid_total_return", 0.0)),
                    "worst_total_return": float(row.get("worst_valid_total_return", 0.0)),
                    "positive_fold_ratio": float(row.get("positive_fold_ratio", 0.0)),
                }
            )
    return sorted(summaries, key=lambda item: item["robust_score"], reverse=True)


def _best_row(frame: pd.DataFrame, sort_column: str) -> dict[str, Any]:
    if frame.empty or sort_column not in frame.columns:
        return {}
    sortable = frame.copy()
    sortable["_sort"] = pd.to_numeric(sortable[sort_column], errors="coerce").fillna(-float("inf"))
    if sortable["_sort"].max() == -float("inf"):
        return {}
    return _project_row(sortable.sort_values("_sort", ascending=False).iloc[0])


def _top_rows(frame: pd.DataFrame, sort_column: str, top_n: int) -> list[dict[str, Any]]:
    if frame.empty or sort_column not in frame.columns:
        return []
    sortable = frame.copy()
    sortable["_sort"] = pd.to_numeric(sortable[sort_column], errors="coerce").fillna(-float("inf"))
    sortable = sortable.sort_values("_sort", ascending=False).head(max(int(top_n), 1))
    return [_project_row(row) for _, row in sortable.iterrows()]


def _project_row(row: pd.Series) -> dict[str, Any]:
    if row.empty:
        return {}
    preferred_keys = [
        "scope",
        "market",
        "experiment_name",
        "ticker",
        "algo",
        "task_type",
        "objective_score",
        "robust_objective_score",
        "performance_score",
        "coverage_score",
        "stability_score",
        "walk_forward_score",
        "walk_forward_confidence",
        "robust_negative_return_penalty",
        "robust_consistency_shortfall_penalty",
        "total_return",
        "test_total_return",
        "eval_total_return",
        "sharpe",
        "test_sharpe",
        "eval_sharpe",
        "max_drawdown",
        "test_max_drawdown",
        "eval_max_drawdown",
        "turnover",
        "test_turnover",
        "eval_turnover",
        "candidate_count",
        "_objective_symbol_count",
        "_objective_calendar_count",
        "_objective_coverage_ratio",
        "data_start_date",
        "data_end_date",
        "eval_coverage_start_date",
        "eval_coverage_end_date",
        "walk_forward_fold_count",
        "walk_forward_mean_total_return",
        "walk_forward_worst_total_return",
        "walk_forward_positive_fold_ratio",
        "summary_path",
        "metadata_path",
    ]
    return {key: _json_value(row.get(key)) for key in preferred_keys if key in row.index and _json_value(row.get(key)) is not None}


def _next_actions(
    targets: dict[str, Any],
    coverage: dict[str, Any],
    best_single_asset: dict[str, Any],
    best_expanded_data: dict[str, Any],
    best_single_asset_sweep: dict[str, Any],
    best_portfolio_walk_forward: dict[str, Any],
) -> list[str]:
    actions: list[str] = []
    if not targets["has_portfolio_rl"]:
        actions.append("Run at least one portfolio RL experiment so comprehensive return can be optimized directly.")
    if not targets["has_single_asset_rl"]:
        actions.append("Run at least one single-asset RL sweep so per-stock buy/sell return can be ranked.")
    if not targets["symbol_target_met"]:
        actions.append(
            f"Expand the stock universe from {coverage['max_symbol_count']} symbols toward {targets['symbol_target']} symbols."
        )
    if not targets["calendar_target_met"]:
        actions.append(
            f"Extend historical coverage from {coverage['max_calendar_count']} bars/days toward {targets['calendar_target']} bars/days."
        )
    if not targets["has_walk_forward"]:
        actions.append("Enable walk-forward validation for single-asset sweeps before trusting a high one-shot return.")
    if not targets["has_portfolio_walk_forward"]:
        actions.append("Run grouped portfolio walk-forward sweeps before promoting a one-period portfolio winner.")
    if best_single_asset and float(best_single_asset.get("walk_forward_score", 0.0)) <= 0.0:
        actions.append("Improve single-stock RL robustness: a top single-asset candidate has non-positive walk-forward score.")
    if best_portfolio_walk_forward and float(best_portfolio_walk_forward.get("worst_total_return", 0.0)) <= 0.0:
        actions.append("Improve portfolio downside robustness: the best cross-fold candidate still has a negative worst-year return.")
    if best_expanded_data:
        expanded_symbols = int(best_expanded_data.get("coverage_symbol_count", 0))
        expanded_calendar = int(best_expanded_data.get("coverage_calendar_count", 0))
        trained_symbols = int(best_single_asset_sweep.get("trained_count", 0)) if best_single_asset_sweep else 0
        eligible_symbols = (
            int(best_single_asset_sweep.get("eligible_symbol_count", 0)) if best_single_asset_sweep else 0
        )
        training_target = eligible_symbols or expanded_symbols
        if training_target > trained_symbols:
            actions.append(
                f"Expand RL sweeps from {trained_symbols} trained symbols toward "
                f"{training_target} history-eligible symbols."
            )
        elif expanded_symbols > coverage["max_symbol_count"] or expanded_calendar > coverage["max_calendar_count"]:
            actions.append(
                "Run portfolio and single-asset RL experiments on the expanded dataset "
                f"({expanded_symbols} symbols, {expanded_calendar} bars/days)."
            )
    if not actions:
        actions.append(
            "Tune portfolio candidate selection, rebalance frequency, and policy settings against validation "
            "objective_score while preserving full single-asset coverage."
        )
    return actions


def _render_markdown_report(report: dict[str, Any]) -> str:
    best_overall = report.get("best_overall", {})
    best_robust = report.get("best_robust_overall", {})
    best_single = report.get("best_single_asset_return", {})
    best_robust_single = report.get("best_single_asset_robust", {})
    best_portfolio_walk_forward = report.get("best_portfolio_walk_forward", {})
    coverage = report.get("coverage", {})
    targets = report.get("targets", {})
    lines = [
        "# RL Objective Report",
        "",
        f"Generated: {report.get('generated_at', '')}",
        "",
        "## Current Best",
        "",
        f"- Best overall: {_format_experiment(best_overall)}",
        f"- Best robust overall: {_format_experiment(best_robust, score_key='robust_objective_score')}",
        f"- Best single-stock return: {_format_experiment(best_single)}",
        f"- Best robust single-stock: {_format_experiment(best_robust_single, score_key='robust_objective_score')}",
        f"- Best portfolio walk-forward group: {_format_walk_forward_group(best_portfolio_walk_forward)}",
        "",
        "## Coverage",
        "",
        f"- Experiments: {report.get('experiment_count', 0)}",
        f"- Usable / resolved universe: {coverage.get('max_symbol_count', 0)} / {targets.get('resolved_symbol_count', 0)}",
        f"- Trained / history-eligible single stocks: {coverage.get('max_trained_symbol_count', 0)} / {targets.get('eligible_symbol_count', 0)}",
        f"- Max calendar count: {coverage.get('max_calendar_count', 0)} / {targets.get('calendar_target', 0)}",
        f"- Max coverage ratio: {coverage.get('max_coverage_ratio', 0.0):.4f}",
        "",
        "## Next Actions",
        "",
    ]
    lines.extend(f"- {action}" for action in report.get("next_actions", []))
    lines.extend(["", "## Top Overall", ""])
    for row in report.get("top_overall", []):
        lines.append(f"- {_format_experiment(row)}")
    lines.append("")
    return "\n".join(lines)


def _format_experiment(row: dict[str, Any], *, score_key: str = "objective_score") -> str:
    if not row:
        return "n/a"
    name = row.get("experiment_name", "unknown")
    ticker = row.get("ticker")
    label = f"{name} ({ticker})" if ticker else str(name)
    score = row.get(score_key)
    total_return = row.get("total_return", row.get("eval_total_return", row.get("test_total_return")))
    details = []
    if score is not None:
        score_label = "robust" if score_key == "robust_objective_score" else "objective"
        details.append(f"{score_label}={float(score):.4f}")
    if total_return is not None:
        details.append(f"return={float(total_return):.4f}")
    return f"{label}: {', '.join(details)}" if details else label


def _format_walk_forward_group(row: dict[str, Any]) -> str:
    if not row:
        return "n/a"
    return (
        f"{row.get('group', 'unknown')}: robust={float(row.get('robust_score', 0.0)):.4f}, "
        f"mean_return={float(row.get('mean_total_return', 0.0)):.4f}, "
        f"worst_return={float(row.get('worst_total_return', 0.0)):.4f}, "
        f"positive_folds={float(row.get('positive_fold_ratio', 0.0)):.2%}"
    )


def _numeric_series(frame: pd.DataFrame, columns: list[str]) -> pd.Series:
    if frame.empty:
        return pd.Series(dtype=float)
    values = pd.Series([float("nan")] * len(frame), index=frame.index, dtype=float)
    for column in columns:
        if column in frame.columns:
            column_values = pd.to_numeric(frame[column], errors="coerce")
            values = values.combine_first(column_values)
    return values.fillna(0.0).astype(float)


def _json_value(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, bool):
        return value
    if isinstance(value, Integral):
        return int(value)
    if isinstance(value, Real):
        return None if pd.isna(value) else float(value)
    if pd.isna(value):
        return None
    return value


def _run_step(
    step_name: str,
    path: str | Path,
    runner,
    *,
    continue_on_error: bool,
) -> dict[str, Any]:
    try:
        outputs = runner(path)
        return {"step": step_name, "config_path": str(path), "status": "ok", **_stringify_paths(outputs)}
    except Exception as exc:
        if not continue_on_error:
            raise
        return {"step": step_name, "config_path": str(path), "status": "failed", "error": str(exc)}


def _stringify_paths(outputs: dict[str, Path]) -> dict[str, str]:
    return {key: str(value) for key, value in outputs.items()}
