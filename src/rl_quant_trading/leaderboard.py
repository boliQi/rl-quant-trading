from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import pandas as pd


DEFAULT_LEADERBOARD_SCORE_WEIGHTS: dict[str, float] = {
    "total_return": 1.0,
    "excess_return": 0.5,
    "sharpe": 0.2,
    "max_drawdown": 0.5,
    "turnover": -0.001,
    "blocked_trade_count": -0.0005,
    "idle_return": -0.25,
}
DEFAULT_COVERAGE_SCORE_WEIGHT = 0.01
DEFAULT_STABILITY_SCORE_WEIGHT = 0.05
DEFAULT_WALK_FORWARD_SCORE_WEIGHT = 0.05
DEFAULT_UNVALIDATED_SINGLE_ASSET_CONFIDENCE = 0.25
DEFAULT_ROBUST_WALK_FORWARD_WEIGHT = 0.1
DEFAULT_ROBUST_NEGATIVE_RETURN_WEIGHT = 2.0
DEFAULT_ROBUST_MIN_POSITIVE_FOLD_RATIO = 0.5


def build_experiment_leaderboard(
    artifacts_dir: str | Path = "artifacts",
    *,
    output_dir: str | Path | None = None,
    score_weights: dict[str, float] | None = None,
    coverage_score_weight: float = DEFAULT_COVERAGE_SCORE_WEIGHT,
    stability_score_weight: float = DEFAULT_STABILITY_SCORE_WEIGHT,
    walk_forward_score_weight: float = DEFAULT_WALK_FORWARD_SCORE_WEIGHT,
) -> dict[str, Path]:
    artifacts_path = Path(artifacts_dir)
    leaderboard = collect_experiment_rows(
        artifacts_path,
        score_weights=score_weights or DEFAULT_LEADERBOARD_SCORE_WEIGHTS,
        coverage_score_weight=coverage_score_weight,
        stability_score_weight=stability_score_weight,
        walk_forward_score_weight=walk_forward_score_weight,
    )
    report_dir = Path(output_dir) if output_dir is not None else artifacts_path / "leaderboards"
    report_dir.mkdir(parents=True, exist_ok=True)
    leaderboard_path = report_dir / "experiment_leaderboard.csv"
    summary_path = report_dir / "experiment_leaderboard_summary.json"
    leaderboard.to_csv(leaderboard_path, index=False)
    summary = {
        "artifacts_dir": str(artifacts_path),
        "score_weights": score_weights or DEFAULT_LEADERBOARD_SCORE_WEIGHTS,
        "coverage_score_weight": coverage_score_weight,
        "stability_score_weight": stability_score_weight,
        "walk_forward_score_weight": walk_forward_score_weight,
        "robust_walk_forward_weight": DEFAULT_ROBUST_WALK_FORWARD_WEIGHT,
        "robust_negative_return_weight": DEFAULT_ROBUST_NEGATIVE_RETURN_WEIGHT,
        "robust_min_positive_fold_ratio": DEFAULT_ROBUST_MIN_POSITIVE_FOLD_RATIO,
        "unvalidated_single_asset_confidence": DEFAULT_UNVALIDATED_SINGLE_ASSET_CONFIDENCE,
        "experiment_count": int(len(leaderboard)),
        "best": leaderboard.iloc[0].to_dict() if not leaderboard.empty else {},
        "best_robust": _best_ranked_row(leaderboard, "robust_objective_score"),
    }
    summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return {"leaderboard_path": leaderboard_path, "summary_path": summary_path}


def collect_experiment_rows(
    artifacts_dir: str | Path = "artifacts",
    *,
    score_weights: dict[str, float] | None = None,
    coverage_score_weight: float = DEFAULT_COVERAGE_SCORE_WEIGHT,
    stability_score_weight: float = DEFAULT_STABILITY_SCORE_WEIGHT,
    walk_forward_score_weight: float = DEFAULT_WALK_FORWARD_SCORE_WEIGHT,
) -> pd.DataFrame:
    artifacts_path = Path(artifacts_dir)
    weights = score_weights or DEFAULT_LEADERBOARD_SCORE_WEIGHTS
    rows = [
        *_collect_portfolio_rows(
            artifacts_path / "portfolio",
            weights,
            coverage_score_weight,
            stability_score_weight,
            walk_forward_score_weight,
        ),
        *_collect_legacy_single_asset_rows(
            artifacts_path / "legacy_rl",
            weights,
            coverage_score_weight,
            stability_score_weight,
            walk_forward_score_weight,
        ),
    ]
    return _rank_rows(pd.DataFrame(rows))


def _collect_portfolio_rows(
    portfolio_dir: Path,
    score_weights: dict[str, float],
    coverage_score_weight: float,
    stability_score_weight: float,
    walk_forward_score_weight: float,
) -> list[dict[str, Any]]:
    if not portfolio_dir.exists():
        return []

    rows: list[dict[str, Any]] = []
    for summary_path in portfolio_dir.rglob("rl_summary.json"):
        run_dir = summary_path.parent
        summary = _read_json(summary_path)
        if not summary:
            continue
        metadata = _read_json(run_dir / "workflow_metadata.json")
        if metadata.get("evaluation") == "validation_only":
            continue
        rl_metadata = metadata.get("rl", {}) if isinstance(metadata.get("rl"), dict) else {}
        metrics = _select_metrics(summary)
        benchmark = _metadata_dict(metadata.get("benchmark"))
        if "total_return" in benchmark:
            metrics = {**metrics, "benchmark_return": benchmark["total_return"]}
        row = {
            "scope": "portfolio",
            "benchmark": benchmark.get("symbol", ""),
            "execution": metadata.get("execution", "unknown"),
            "universe_mode": _metadata_dict(metadata.get("universe")).get("mode", "unknown"),
            "market": run_dir.parent.name,
            "experiment_name": run_dir.name,
            "status": rl_metadata.get("status", "unknown"),
            "algo": rl_metadata.get("algo", ""),
            "task_type": rl_metadata.get("task_type", "portfolio_allocation"),
            "ticker": "",
            "candidate_count": rl_metadata.get("candidate_count", ""),
            "summary_path": str(summary_path),
            "metadata_path": str(run_dir / "workflow_metadata.json"),
            "score": _score_metrics(metrics, score_weights),
        }
        row.update(_flatten_coverage(metadata.get("data_coverage", {}), "data"))
        for split_name, coverage in _metadata_dict(metadata.get("segment_coverage", {})).items():
            row.update(_flatten_coverage(coverage, f"{split_name}_coverage"))
        row.update(_flatten_split_metrics(summary))
        row.update(_flatten_selected_metrics(metrics))
        row.update(_summarize_return_stability(_first_existing_path([run_dir / "rl_test_returns.csv", run_dir / "rl_valid_returns.csv"])))
        _add_objective_scores(row, coverage_score_weight, stability_score_weight, walk_forward_score_weight)
        rows.append(row)
    return rows


def _collect_legacy_single_asset_rows(
    legacy_dir: Path,
    score_weights: dict[str, float],
    coverage_score_weight: float,
    stability_score_weight: float,
    walk_forward_score_weight: float,
) -> list[dict[str, Any]]:
    if not legacy_dir.exists():
        return []

    rows: list[dict[str, Any]] = []
    for metadata_path in legacy_dir.rglob("metadata.json"):
        metadata = _read_json(metadata_path)
        if metadata.get("pipeline") != "legacy_single_asset":
            continue
        run_dir = metadata_path.parent
        metrics = _legacy_eval_metrics(metadata, run_dir)
        if not metrics:
            continue
        row = {
            "scope": "single_asset",
            "market": metadata.get("market", run_dir.parent.name),
            "experiment_name": run_dir.name,
            "status": "evaluated",
            "algo": metadata.get("algo", ""),
            "task_type": "legacy_single_asset",
            "ticker": metadata.get("ticker", ""),
            "candidate_count": 1,
            "summary_path": str(run_dir / "eval_summary.json"),
            "metadata_path": str(metadata_path),
            "score": _score_metrics(metrics, score_weights),
        }
        row.update(_flatten_coverage(metadata.get("train_coverage", {}), "train_coverage"))
        row.update(_flatten_coverage(metadata.get("eval_coverage", {}), "eval_coverage"))
        row.update({f"eval_{key}": value for key, value in metrics.items() if isinstance(value, int | float)})
        row.update(_flatten_walk_forward(metadata.get("walk_forward", {})))
        row.update(_flatten_selected_metrics(metrics))
        row.update(_summarize_return_stability(run_dir / "eval_trades.csv"))
        _add_objective_scores(row, coverage_score_weight, stability_score_weight, walk_forward_score_weight)
        rows.append(row)
    return rows


def _legacy_eval_metrics(metadata: dict[str, Any], run_dir: Path) -> dict[str, Any]:
    if isinstance(metadata.get("eval"), dict):
        return metadata["eval"]
    eval_summary_path = run_dir / "eval_summary.json"
    return _read_json(eval_summary_path)


def _select_metrics(summary: dict[str, Any]) -> dict[str, Any]:
    for split_name in ("test", "valid", "eval"):
        metrics = summary.get(split_name)
        if isinstance(metrics, dict):
            return metrics
    return {}


def _score_metrics(metrics: dict[str, Any], score_weights: dict[str, float]) -> float:
    enriched_metrics = dict(metrics)
    if "total_return" in enriched_metrics and "benchmark_return" in enriched_metrics:
        enriched_metrics["excess_return"] = float(enriched_metrics["total_return"]) - float(
            enriched_metrics["benchmark_return"]
        )
    enriched_metrics["idle_return"] = float(
        float(enriched_metrics.get("turnover", 0.0)) <= 0.0
        and float(enriched_metrics.get("total_return", 0.0)) <= 0.0
    )
    score = 0.0
    for metric_name, weight in score_weights.items():
        value = enriched_metrics.get(metric_name, 0.0)
        if isinstance(value, int | float):
            score += float(weight) * float(value)
    return float(score)


def _add_objective_scores(
    row: dict[str, Any],
    coverage_score_weight: float,
    stability_score_weight: float,
    walk_forward_score_weight: float,
) -> None:
    performance_score = _numeric(row.get("score"), 0.0)
    coverage_score = _coverage_score(row)
    stability_score = _numeric(row.get("stability_score"), 0.0)
    walk_forward_score = _numeric(row.get("walk_forward_score"), 0.0)
    row["performance_score"] = performance_score
    row["coverage_score"] = coverage_score
    row["stability_score"] = stability_score
    row["walk_forward_score"] = walk_forward_score
    row["objective_score"] = (
        performance_score
        + float(coverage_score_weight) * coverage_score
        + float(stability_score_weight) * stability_score
        + float(walk_forward_score_weight) * walk_forward_score
    )
    row["robust_objective_score"] = _robust_objective_score(row)


def _robust_objective_score(row: dict[str, Any]) -> float:
    objective_score = _numeric(row.get("objective_score"), 0.0)
    if row.get("scope") != "single_asset":
        row["walk_forward_confidence"] = 1.0
        return objective_score

    fold_count = _numeric(row.get("walk_forward_fold_count"), 0.0)
    if fold_count <= 0.0:
        row["walk_forward_confidence"] = DEFAULT_UNVALIDATED_SINGLE_ASSET_CONFIDENCE
        return (
            objective_score * DEFAULT_UNVALIDATED_SINGLE_ASSET_CONFIDENCE
            if objective_score > 0.0
            else objective_score
        )

    positive_fold_ratio = min(max(_numeric(row.get("walk_forward_positive_fold_ratio"), 0.0), 0.0), 1.0)
    row["walk_forward_confidence"] = positive_fold_ratio
    discounted_objective = objective_score * positive_fold_ratio if objective_score > 0.0 else objective_score
    total_return = _first_numeric(row, ["eval_total_return", "test_total_return", "total_return"])
    negative_return_penalty = DEFAULT_ROBUST_NEGATIVE_RETURN_WEIGHT * min(total_return, 0.0)
    consistency_shortfall_penalty = -max(
        DEFAULT_ROBUST_MIN_POSITIVE_FOLD_RATIO - positive_fold_ratio,
        0.0,
    )
    row["robust_negative_return_penalty"] = negative_return_penalty
    row["robust_consistency_shortfall_penalty"] = consistency_shortfall_penalty
    return (
        discounted_objective
        + DEFAULT_ROBUST_WALK_FORWARD_WEIGHT * _numeric(row.get("walk_forward_score"), 0.0)
        + negative_return_penalty
        + consistency_shortfall_penalty
    )


def _coverage_score(row: dict[str, Any]) -> float:
    if row.get("scope") == "portfolio":
        symbol_count = _first_numeric(row, ["data_symbol_count", "test_coverage_symbol_count"])
        calendar_count = _first_numeric(row, ["data_calendar_count", "test_coverage_calendar_count"])
        coverage_ratio = _first_numeric(row, ["data_coverage_ratio", "test_coverage_coverage_ratio"], default=0.0)
    else:
        symbol_count = _first_numeric(row, ["eval_coverage_symbol_count", "train_coverage_symbol_count"])
        calendar_count = _first_numeric(row, ["eval_coverage_calendar_count", "train_coverage_calendar_count"])
        coverage_ratio = _first_numeric(
            row,
            ["eval_coverage_coverage_ratio", "train_coverage_coverage_ratio"],
            default=0.0,
        )
    if symbol_count <= 0 or calendar_count <= 0:
        return 0.0
    clipped_ratio = min(max(coverage_ratio, 0.0), 1.0)
    return float(math.log1p(symbol_count) * math.log1p(calendar_count) * clipped_ratio)


def _summarize_return_stability(path: Path | None) -> dict[str, float | str]:
    if path is None or not path.exists():
        return {
            "returns_path": "",
            "stability_period_count": 0,
            "stability_positive_period_ratio": 0.0,
            "stability_worst_period_return": 0.0,
            "stability_mean_period_return": 0.0,
            "stability_score": 0.0,
        }
    try:
        frame = pd.read_csv(path, parse_dates=["Date"])
    except (OSError, ValueError):
        return {
            "returns_path": str(path),
            "stability_period_count": 0,
            "stability_positive_period_ratio": 0.0,
            "stability_worst_period_return": 0.0,
            "stability_mean_period_return": 0.0,
            "stability_score": 0.0,
        }
    if frame.empty or "Date" not in frame.columns or "strategy_return" not in frame.columns:
        return {
            "returns_path": str(path),
            "stability_period_count": 0,
            "stability_positive_period_ratio": 0.0,
            "stability_worst_period_return": 0.0,
            "stability_mean_period_return": 0.0,
            "stability_score": 0.0,
        }

    dataset = frame.copy()
    dataset["strategy_return"] = pd.to_numeric(dataset["strategy_return"], errors="coerce").fillna(0.0)
    dataset["period"] = dataset["Date"].dt.to_period("M")
    period_returns = dataset.groupby("period")["strategy_return"].apply(lambda values: (1.0 + values).prod() - 1.0)
    if period_returns.empty:
        return {
            "returns_path": str(path),
            "stability_period_count": 0,
            "stability_positive_period_ratio": 0.0,
            "stability_worst_period_return": 0.0,
            "stability_mean_period_return": 0.0,
            "stability_score": 0.0,
        }

    positive_ratio = float((period_returns > 0.0).mean())
    worst_period_return = float(period_returns.min())
    mean_period_return = float(period_returns.mean())
    period_count = int(len(period_returns))
    stability_score = math.log1p(period_count) * (positive_ratio + min(worst_period_return, 0.0))
    return {
        "returns_path": str(path),
        "stability_period_count": period_count,
        "stability_positive_period_ratio": positive_ratio,
        "stability_worst_period_return": worst_period_return,
        "stability_mean_period_return": mean_period_return,
        "stability_score": float(stability_score),
    }


def _first_existing_path(paths: list[Path]) -> Path | None:
    for path in paths:
        if path.exists():
            return path
    return None


def _first_numeric(row: dict[str, Any], keys: list[str], default: float = 0.0) -> float:
    for key in keys:
        value = row.get(key)
        numeric = _numeric(value, None)
        if numeric is not None:
            return numeric
    return default


def _numeric(value: Any, default: float | None = 0.0) -> float | None:
    if isinstance(value, int | float):
        return float(value)
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _flatten_selected_metrics(metrics: dict[str, Any]) -> dict[str, float]:
    row: dict[str, float] = {}
    enriched_metrics = dict(metrics)
    if "total_return" in enriched_metrics and "benchmark_return" in enriched_metrics:
        enriched_metrics["excess_return"] = float(enriched_metrics["total_return"]) - float(
            enriched_metrics["benchmark_return"]
        )
    enriched_metrics["idle_return"] = float(
        float(enriched_metrics.get("turnover", 0.0)) <= 0.0
        and float(enriched_metrics.get("total_return", 0.0)) <= 0.0
    )
    for key, value in enriched_metrics.items():
        if isinstance(value, int | float):
            row[key] = float(value)
    return row


def _flatten_split_metrics(summary: dict[str, Any]) -> dict[str, float]:
    row: dict[str, float] = {}
    for split_name, metrics in summary.items():
        if not isinstance(metrics, dict):
            continue
        for metric_name, value in metrics.items():
            if isinstance(value, int | float):
                row[f"{split_name}_{metric_name}"] = float(value)
    return row


def _flatten_coverage(coverage: Any, prefix: str) -> dict[str, Any]:
    if not isinstance(coverage, dict):
        return {}
    row: dict[str, Any] = {}
    for key, value in coverage.items():
        if isinstance(value, int | float | str):
            row[f"{prefix}_{key}"] = value
    return row


def _flatten_walk_forward(summary: Any) -> dict[str, Any]:
    if not isinstance(summary, dict):
        return {}
    row: dict[str, Any] = {}
    for key, value in summary.items():
        if isinstance(value, int | float | str | bool):
            row[f"walk_forward_{key}"] = value
    return row


def _metadata_dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _rank_rows(frame: pd.DataFrame) -> pd.DataFrame:
    if frame.empty:
        return frame
    ranked = frame.copy()
    sort_column = "objective_score" if "objective_score" in ranked.columns else "score"
    ranked["_score_sort"] = pd.to_numeric(ranked.get(sort_column), errors="coerce").fillna(-float("inf"))
    ranked = ranked.sort_values(
        ["_score_sort", "scope", "experiment_name"],
        ascending=[False, True, True],
    )
    return ranked.drop(columns=["_score_sort"]).reset_index(drop=True)


def _best_ranked_row(frame: pd.DataFrame, score_column: str) -> dict[str, Any]:
    if frame.empty or score_column not in frame.columns:
        return {}
    scores = pd.to_numeric(frame[score_column], errors="coerce")
    if scores.notna().sum() == 0:
        return {}
    return frame.loc[scores.idxmax()].to_dict()


def _read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {}
