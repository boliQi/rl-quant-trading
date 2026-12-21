from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from typing import Any

import pandas as pd
import yaml

from rl_quant_trading.portfolio.pipeline import run_portfolio_research


DEFAULT_REWARD_VARIANTS: list[dict[str, Any]] = [
    {
        "name": "return_only",
        "reward": {
            "return_weight": 1.0,
            "turnover_penalty": 0.0,
            "drawdown_penalty": 0.0,
            "volatility_penalty": 0.0,
            "constraint_penalty": 0.0,
            "cash_penalty": 0.0,
            "volatility_window": 20,
            "clip_min": -0.1,
            "clip_max": 0.1,
        },
    },
    {
        "name": "balanced",
        "reward": {
            "return_weight": 1.0,
            "turnover_penalty": 0.001,
            "drawdown_penalty": 0.05,
            "volatility_penalty": 0.02,
            "constraint_penalty": 0.0005,
            "cash_penalty": 0.0,
            "volatility_window": 20,
            "clip_min": -0.1,
            "clip_max": 0.1,
        },
    },
    {
        "name": "low_turnover",
        "reward": {
            "return_weight": 1.0,
            "turnover_penalty": 0.003,
            "drawdown_penalty": 0.05,
            "volatility_penalty": 0.02,
            "constraint_penalty": 0.0005,
            "cash_penalty": 0.0,
            "volatility_window": 20,
            "clip_min": -0.1,
            "clip_max": 0.1,
        },
    },
    {
        "name": "risk_control",
        "reward": {
            "return_weight": 1.0,
            "turnover_penalty": 0.001,
            "drawdown_penalty": 0.1,
            "volatility_penalty": 0.05,
            "constraint_penalty": 0.001,
            "cash_penalty": 0.0,
            "volatility_window": 20,
            "clip_min": -0.1,
            "clip_max": 0.1,
        },
    },
]


DEFAULT_SCORE_WEIGHTS: dict[str, float] = {
    "valid.total_return": 1.0,
    "valid.sharpe": 0.2,
    "valid.max_drawdown": 0.5,
    "valid.turnover": -0.001,
    "valid.blocked_trade_count": -0.0005,
}


def run_reward_sweep(config_path: str | Path) -> dict[str, Path]:
    sweep_config_path = Path(config_path)
    sweep_config = yaml.safe_load(sweep_config_path.read_text(encoding="utf-8")) or {}
    base_config_path = _resolve_existing_path(
        sweep_config.get("base_config", "configs/portfolio/cn_csi300_ppo.yaml"),
        sweep_config_path.parent,
    )
    base_config = yaml.safe_load(base_config_path.read_text(encoding="utf-8")) or {}

    base_experiment_name = base_config.get("app", {}).get("experiment_name", base_config_path.stem)
    variants = sweep_config.get("variants") or DEFAULT_REWARD_VARIANTS
    score_weights = sweep_config.get("score_weights") or DEFAULT_SCORE_WEIGHTS
    continue_on_error = bool(sweep_config.get("continue_on_error", True))

    output_dir = Path(
        sweep_config.get(
            "output_dir",
            Path("artifacts/portfolio")
            / base_config.get("app", {}).get("market", "cn")
            / f"{base_experiment_name}_reward_sweep",
        )
    )
    output_dir.mkdir(parents=True, exist_ok=True)
    generated_config_dir = output_dir / "configs"
    generated_config_dir.mkdir(parents=True, exist_ok=True)

    rows: list[dict[str, Any]] = []
    for variant in variants:
        variant_name = _safe_name(str(variant["name"]))
        generated_config = _build_variant_config(
            base_config=base_config,
            base_experiment_name=base_experiment_name,
            variant=variant,
            variant_name=variant_name,
        )
        generated_config_path = generated_config_dir / f"{variant_name}.yaml"
        generated_config_path.write_text(
            yaml.safe_dump(generated_config, sort_keys=False, allow_unicode=False),
            encoding="utf-8",
        )

        row: dict[str, Any] = {
            "variant": variant_name,
            "group": str(variant.get("group", "")),
            "fold": str(variant.get("fold", "")),
            "experiment_name": generated_config["app"]["experiment_name"],
            "config_path": str(generated_config_path),
            "status": "pending",
        }
        try:
            outputs = run_portfolio_research(generated_config_path)
            row.update(_collect_run_outputs(outputs, score_weights))
        except Exception as exc:
            if not continue_on_error:
                raise
            row["status"] = "failed"
            row["error"] = str(exc)
        rows.append(row)

    results_frame = _rank_results(pd.DataFrame(rows))
    results_path = output_dir / "sweep_results.csv"
    results_frame.to_csv(results_path, index=False)
    summary_path = output_dir / "sweep_summary.json"
    best_config_path = _write_best_config(results_frame, output_dir)
    group_results = _aggregate_group_results(results_frame)
    group_results_path = None
    if not group_results.empty:
        group_results_path = output_dir / "group_results.csv"
        group_results.to_csv(group_results_path, index=False)
    best_row = results_frame.iloc[0].to_dict() if not results_frame.empty else {}
    best_group = group_results.iloc[0].to_dict() if not group_results.empty else {}
    summary = {
        "base_config": str(base_config_path),
        "score_weights": score_weights,
        "best_variant": best_row.get("variant", ""),
        "best_score": best_row.get("score"),
        "results_path": str(results_path),
        "best_config_path": str(best_config_path) if best_config_path else "",
        "best_group": best_group.get("group", ""),
        "best_group_robust_score": best_group.get("robust_score"),
        "group_results_path": str(group_results_path) if group_results_path else "",
    }
    summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    outputs = {"results_path": results_path, "summary_path": summary_path}
    if best_config_path:
        outputs["best_config_path"] = best_config_path
    if group_results_path:
        outputs["group_results_path"] = group_results_path
    return outputs


def _build_variant_config(
    *,
    base_config: dict[str, Any],
    base_experiment_name: str,
    variant: dict[str, Any],
    variant_name: str,
) -> dict[str, Any]:
    generated_config = copy.deepcopy(base_config)
    generated_config.setdefault("app", {})
    generated_config["app"]["experiment_name"] = f"{base_experiment_name}_{variant_name}"
    reward = copy.deepcopy(generated_config.get("reward", {}))
    reward.update(variant.get("reward", {}))
    generated_config["reward"] = reward
    _deep_update(generated_config, copy.deepcopy(variant.get("overrides", {})))
    return generated_config


def _collect_run_outputs(outputs: dict[str, Path], score_weights: dict[str, float]) -> dict[str, Any]:
    row: dict[str, Any] = {"status": "completed"}
    summary_path = outputs.get("rl_summary_path")
    metadata_path = outputs.get("metadata_path")
    if metadata_path and Path(metadata_path).exists():
        metadata = json.loads(Path(metadata_path).read_text(encoding="utf-8"))
        row["status"] = metadata.get("rl", {}).get("status", row["status"])
    if not summary_path or not Path(summary_path).exists():
        row["score"] = None
        return row

    summary = json.loads(Path(summary_path).read_text(encoding="utf-8"))
    row["rl_summary_path"] = str(summary_path)
    row["score"] = _score_summary(summary, score_weights)
    row.update(_flatten_summary(summary))
    return row


def _flatten_summary(summary: dict[str, Any]) -> dict[str, float]:
    row: dict[str, float] = {}
    for split_name, metrics in summary.items():
        if not isinstance(metrics, dict):
            continue
        for metric_name, metric_value in metrics.items():
            if isinstance(metric_value, int | float):
                row[f"{split_name}_{metric_name}"] = float(metric_value)
    return row


def _score_summary(summary: dict[str, Any], score_weights: dict[str, float]) -> float:
    score = 0.0
    for metric_path, weight in score_weights.items():
        score += float(weight) * _summary_metric(summary, metric_path)
    return float(score)


def _summary_metric(summary: dict[str, Any], metric_path: str) -> float:
    split_name, _, metric_name = metric_path.partition(".")
    if not split_name or not metric_name:
        return 0.0
    value = summary.get(split_name, {}).get(metric_name, 0.0)
    return float(value) if isinstance(value, int | float) else 0.0


def _rank_results(results_frame: pd.DataFrame) -> pd.DataFrame:
    if results_frame.empty:
        return results_frame
    ranked = results_frame.copy()
    ranked["_score_sort"] = pd.to_numeric(ranked.get("score"), errors="coerce").fillna(-float("inf"))
    ranked = ranked.sort_values(["_score_sort", "variant"], ascending=[False, True]).drop(columns=["_score_sort"])
    return ranked.reset_index(drop=True)


def _aggregate_group_results(results_frame: pd.DataFrame) -> pd.DataFrame:
    if results_frame.empty or "group" not in results_frame.columns:
        return pd.DataFrame()
    grouped_source = results_frame.loc[results_frame["group"].fillna("").astype(str).str.len() > 0].copy()
    if grouped_source.empty:
        return pd.DataFrame()
    grouped_source["score"] = pd.to_numeric(grouped_source["score"], errors="coerce")
    grouped_source = grouped_source.dropna(subset=["score"])
    if grouped_source.empty:
        return pd.DataFrame()

    rows: list[dict[str, Any]] = []
    for group_name, group_frame in grouped_source.groupby("group", sort=True):
        scores = group_frame["score"].astype(float)
        row: dict[str, Any] = {
            "group": str(group_name),
            "fold_count": int(len(group_frame)),
            "mean_score": float(scores.mean()),
            "worst_score": float(scores.min()),
            "score_std": float(scores.std(ddof=0)),
        }
        row["robust_score"] = row["mean_score"] - 0.5 * row["score_std"] + 0.25 * row["worst_score"]
        for metric in (
            "valid_total_return",
            "valid_sharpe",
            "valid_max_drawdown",
            "valid_turnover",
            "valid_blocked_trade_count",
        ):
            if metric in group_frame.columns:
                values = pd.to_numeric(group_frame[metric], errors="coerce").dropna()
                if not values.empty:
                    row[f"mean_{metric}"] = float(values.mean())
                    row[f"worst_{metric}"] = float(values.min())
        if "valid_total_return" in group_frame.columns:
            returns = pd.to_numeric(group_frame["valid_total_return"], errors="coerce").dropna()
            row["positive_fold_ratio"] = float((returns > 0.0).mean()) if not returns.empty else 0.0
        rows.append(row)

    return pd.DataFrame(rows).sort_values(
        ["robust_score", "group"], ascending=[False, True]
    ).reset_index(drop=True)


def _write_best_config(results_frame: pd.DataFrame, output_dir: Path) -> Path | None:
    if results_frame.empty:
        return None
    best_row = results_frame.iloc[0]
    if pd.isna(best_row.get("score")):
        return None
    source_path = Path(str(best_row["config_path"]))
    if not source_path.exists():
        return None
    best_config_path = output_dir / "best_config.yaml"
    best_config_path.write_text(source_path.read_text(encoding="utf-8"), encoding="utf-8")
    return best_config_path


def _deep_update(target: dict[str, Any], overrides: dict[str, Any]) -> dict[str, Any]:
    for key, value in overrides.items():
        if isinstance(value, dict) and isinstance(target.get(key), dict):
            _deep_update(target[key], value)
        else:
            target[key] = value
    return target


def _resolve_existing_path(path_value: str | Path, config_dir: Path) -> Path:
    path = Path(path_value)
    if path.is_absolute() or path.exists():
        return path
    return config_dir / path


def _safe_name(value: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9_.-]+", "_", value.strip())
    return safe.strip("_.-") or "variant"
