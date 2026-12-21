from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Any

import pandas as pd
import yaml

from rl_quant_trading.common.config import (
    AppConfig,
    AppSection,
    DataConfig,
    EnvConfig,
    FeaturesConfig,
    MarketConfig,
    RLConfig,
    TrainConfig,
    WorkflowConfig,
)
from rl_quant_trading.common.data import build_features, load_dataset, validate_columns
from rl_quant_trading.rl.training import (
    _write_legacy_metadata,
    evaluate_policy,
    split_train_eval,
    train_q_learning_policy,
)


SINGLE_ASSET_SELECTION_WEIGHTS: dict[str, float] = {
    "total_return": 3.0,
    "excess_return": 0.2,
    "sharpe": 0.1,
    "max_drawdown": 0.5,
    "turnover": -0.001,
    "walk_forward_score": 0.05,
    "idle_return": -0.25,
}


def run_single_asset_q_learning_sweep(config_path: str | Path) -> dict[str, Path]:
    sweep_config_path = Path(config_path)
    raw = yaml.safe_load(sweep_config_path.read_text(encoding="utf-8")) or {}
    dataset = load_dataset(raw["data"]["dataset_path"])
    validate_columns(dataset, ["Date", "Symbol", "Open", "High", "Low", "Close", "Volume"])

    market = raw.get("app", {}).get("market", "cn")
    base_experiment_name = raw.get("app", {}).get("experiment_name", sweep_config_path.stem)
    requested_symbols = raw.get("data", {}).get("symbols") or sorted(dataset["Symbol"].dropna().unique())
    sweep_section = raw.get("sweep", {})
    min_rows = int(sweep_section.get("min_rows", 40))
    max_symbols = int(sweep_section.get("max_symbols", 0))
    reuse_existing = _as_bool(sweep_section.get("reuse_existing", False))
    available_symbols = [symbol for symbol in requested_symbols if symbol in set(dataset["Symbol"])]
    symbol_row_counts = dataset.groupby("Symbol", observed=True).size()
    eligible_symbol_count = sum(int(symbol_row_counts.get(symbol, 0)) >= min_rows for symbol in available_symbols)
    symbols = available_symbols
    if max_symbols > 0:
        symbols = symbols[:max_symbols]

    output_dir = Path(raw.get("output_dir", Path("artifacts/legacy_rl") / market / base_experiment_name))
    output_dir.mkdir(parents=True, exist_ok=True)
    rows: list[dict[str, Any]] = []

    for symbol in symbols:
        symbol_frame = dataset.loc[dataset["Symbol"] == symbol].copy().sort_values("Date").reset_index(drop=True)
        experiment_name = f"{base_experiment_name}_{_safe_symbol(symbol)}"
        row = {
            "symbol": symbol,
            "experiment_name": experiment_name,
            "rows": int(len(symbol_frame)),
            "status": "pending",
        }
        if len(symbol_frame) < min_rows:
            row["status"] = "skipped_insufficient_rows"
            rows.append(row)
            continue

        config = _symbol_config(raw, symbol=symbol, market=market, experiment_name=experiment_name)
        walk_forward_settings = _walk_forward_settings(sweep_section, window_size=config.env.window_size)
        artifact_dir = Path("artifacts/legacy_rl") / market / experiment_name
        if reuse_existing:
            existing_row = _existing_artifact_row(
                artifact_dir=artifact_dir,
                symbol=symbol,
                experiment_name=experiment_name,
                rows=len(symbol_frame),
                walk_forward_settings=walk_forward_settings,
            )
            if existing_row is not None:
                rows.append(existing_row)
                continue
        try:
            legacy_frame = build_features(symbol_frame, "legacy_basic")
            train_frame, eval_frame = split_train_eval(legacy_frame, config.data.train_split or 0.7)
            policy = train_q_learning_policy(train_frame, config)
            artifact_dir.mkdir(parents=True, exist_ok=True)
            model_path = artifact_dir / "q_learning_policy.json"
            eval_trades_path = artifact_dir / "eval_trades.csv"
            eval_summary_path = artifact_dir / "eval_summary.json"
            metadata_path = artifact_dir / "metadata.json"

            model_path.write_text(json.dumps(policy.to_dict(), indent=2), encoding="utf-8")
            eval_trades, eval_summary = evaluate_policy(policy, eval_frame, config)
            eval_trades.to_csv(eval_trades_path, index=False)
            eval_summary_path.write_text(json.dumps(eval_summary, indent=2), encoding="utf-8")
            walk_forward_summary: dict[str, Any] = {}
            _write_legacy_metadata(
                metadata_path=metadata_path,
                config=config,
                train_frame=train_frame,
                eval_frame=eval_frame,
                eval_summary=eval_summary,
                eval_summary_path=eval_summary_path,
                eval_trades_path=eval_trades_path,
                model_path=model_path,
            )
            if walk_forward_settings["enabled"]:
                walk_forward_folds, walk_forward_summary = _run_walk_forward_evaluation(
                    legacy_frame,
                    config,
                    settings=walk_forward_settings,
                )
                walk_forward_folds_path = artifact_dir / "walk_forward_folds.csv"
                walk_forward_folds.to_csv(walk_forward_folds_path, index=False)
                _append_walk_forward_metadata(
                    metadata_path=metadata_path,
                    summary=walk_forward_summary,
                    settings=walk_forward_settings,
                    folds_path=walk_forward_folds_path,
                )
                row.update(
                    {
                        "walk_forward_folds_path": str(walk_forward_folds_path),
                        **{
                            f"walk_forward_{key}": value
                            for key, value in walk_forward_summary.items()
                            if isinstance(value, int | float | str)
                        },
                    }
                )
            selection_score = _single_asset_selection_score(eval_summary, walk_forward_summary)
            row.update(
                {
                    "status": "trained",
                    "reused_existing": False,
                    "selection_score": selection_score,
                    "model_path": str(model_path),
                    "metadata_path": str(metadata_path),
                    **{f"eval_{key}": value for key, value in eval_summary.items()},
                }
            )
        except Exception as exc:
            row["status"] = "failed"
            row["error"] = str(exc)
        rows.append(row)

    results = pd.DataFrame(rows)
    if not results.empty and "selection_score" in results.columns:
        results = results.sort_values(
            ["selection_score", "eval_total_return", "symbol"],
            ascending=[False, False, True],
        ).reset_index(drop=True)
    elif not results.empty and "eval_total_return" in results.columns:
        results = results.sort_values(["eval_total_return", "symbol"], ascending=[False, True]).reset_index(drop=True)
    results_path = output_dir / "single_asset_q_learning_sweep_results.csv"
    summary_path = output_dir / "single_asset_q_learning_sweep_summary.json"
    results.to_csv(results_path, index=False)
    summary = {
        "dataset_path": raw["data"]["dataset_path"],
        "available_symbol_count": len(available_symbols),
        "eligible_symbol_count": int(eligible_symbol_count),
        "symbol_count": len(symbols),
        "trained_count": int((results["status"] == "trained").sum()) if "status" in results.columns else 0,
        "skipped_insufficient_rows_count": (
            int((results["status"] == "skipped_insufficient_rows").sum()) if "status" in results.columns else 0
        ),
        "failed_count": int((results["status"] == "failed").sum()) if "status" in results.columns else 0,
        "reused_count": _count_reused_results(results),
        "walk_forward": _walk_forward_settings(
            sweep_section,
            window_size=int(raw.get("env", {}).get("window_size", 20)),
        ),
        "selection_score_weights": SINGLE_ASSET_SELECTION_WEIGHTS,
        "best": results.iloc[0].to_dict() if not results.empty else {},
    }
    summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    return {"results_path": results_path, "summary_path": summary_path}


def _count_reused_results(results: pd.DataFrame) -> int:
    if results.empty or "reused_existing" not in results.columns:
        return 0
    return int(
        results["reused_existing"]
        .map(lambda value: value is True or str(value).strip().lower() == "true")
        .sum()
    )


def _symbol_config(raw: dict[str, Any], *, symbol: str, market: str, experiment_name: str) -> AppConfig:
    data_section = raw.get("data", {})
    env_section = raw.get("env", {})
    train_section = raw.get("train", {})
    return AppConfig(
        app=AppSection(mode="rl", market=market, experiment_name=experiment_name),
        data=DataConfig(
            provider=data_section.get("provider", "csv"),
            ticker=symbol,
            universe="single_asset",
            interval=data_section.get("interval", "1d"),
            train_split=float(data_section.get("train_split", 0.7)),
            dataset_path=data_section["dataset_path"],
        ),
        workflow=WorkflowConfig(),
        features=FeaturesConfig(feature_set="legacy_basic"),
        env=EnvConfig(
            window_size=int(env_section.get("window_size", 20)),
            initial_cash=float(env_section.get("initial_cash", 100000)),
            trading_cost_bps=float(env_section.get("trading_cost_bps", 10)),
        ),
        market=MarketConfig(lot_size=1, allow_short=False),
        rl=RLConfig(task_type="legacy_single_asset", candidate_count=1, include_cash=False),
        train=TrainConfig(
            algo="QLEARNING",
            total_timesteps=int(train_section.get("total_timesteps", 1000)),
            learning_rate=float(train_section.get("learning_rate", 0.2)),
            seed=int(train_section.get("seed", 42)),
        ),
    )


def _existing_artifact_row(
    *,
    artifact_dir: Path,
    symbol: str,
    experiment_name: str,
    rows: int,
    walk_forward_settings: dict[str, Any],
) -> dict[str, Any] | None:
    metadata_path = artifact_dir / "metadata.json"
    if not metadata_path.exists():
        return None
    try:
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None
    if metadata.get("pipeline") != "legacy_single_asset" or metadata.get("ticker") != symbol:
        return None
    if metadata.get("execution") != "next_open":
        return None

    eval_summary = metadata.get("eval")
    if not isinstance(eval_summary, dict):
        eval_summary_path = artifact_dir / "eval_summary.json"
        if not eval_summary_path.exists():
            return None
        try:
            eval_summary = json.loads(eval_summary_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return None
    if not _existing_model_path(metadata, artifact_dir).exists():
        return None

    walk_forward_summary = metadata.get("walk_forward", {})
    if walk_forward_settings["enabled"] and not _walk_forward_metadata_matches(
        walk_forward_summary,
        walk_forward_settings,
    ):
        return None

    row: dict[str, Any] = {
        "symbol": symbol,
        "experiment_name": experiment_name,
        "rows": int(rows),
        "status": "trained",
        "reused_existing": True,
        "selection_score": _single_asset_selection_score(eval_summary, walk_forward_summary),
        "model_path": str(_existing_model_path(metadata, artifact_dir)),
        "metadata_path": str(metadata_path),
        **{f"eval_{key}": value for key, value in eval_summary.items() if isinstance(value, int | float)},
    }
    if isinstance(walk_forward_summary, dict):
        row.update(
            {
                **{
                    f"walk_forward_{key}": value
                    for key, value in walk_forward_summary.items()
                    if isinstance(value, int | float | str)
                },
            }
        )
    if metadata.get("walk_forward_folds_path"):
        row["walk_forward_folds_path"] = metadata["walk_forward_folds_path"]
    return row


def _existing_model_path(metadata: dict[str, Any], artifact_dir: Path) -> Path:
    model_path = Path(str(metadata.get("model_path", artifact_dir / "q_learning_policy.json")))
    if model_path.exists():
        return model_path
    fallback = artifact_dir / model_path.name
    return fallback


def _walk_forward_metadata_matches(summary: Any, settings: dict[str, Any]) -> bool:
    if not isinstance(summary, dict):
        return False
    if summary.get("status") not in {"ok", "too_few_folds"}:
        return False
    if int(summary.get("fold_count", 0)) < int(settings.get("min_folds", 1)):
        return False
    for key in ("train_rows", "eval_rows", "step_rows", "max_folds", "min_folds"):
        if int(summary.get(key, -1)) != int(settings.get(key, -2)):
            return False
    return True


def _single_asset_selection_score(eval_summary: dict[str, float], walk_forward_summary: dict[str, Any]) -> float:
    total_return = float(eval_summary.get("total_return", 0.0))
    benchmark_return = float(eval_summary.get("benchmark_return", 0.0))
    metrics = {
        "total_return": total_return,
        "excess_return": total_return - benchmark_return,
        "sharpe": float(eval_summary.get("sharpe", 0.0)),
        "max_drawdown": float(eval_summary.get("max_drawdown", 0.0)),
        "turnover": float(eval_summary.get("turnover", 0.0)),
        "walk_forward_score": float(walk_forward_summary.get("score", 0.0)),
    }
    metrics["idle_return"] = float(metrics["turnover"] <= 0.0 and metrics["total_return"] <= 0.0)
    score = 0.0
    for key, weight in SINGLE_ASSET_SELECTION_WEIGHTS.items():
        score += float(weight) * metrics[key]
    return float(score)


def _run_walk_forward_evaluation(
    frame: pd.DataFrame,
    config: AppConfig,
    *,
    settings: dict[str, Any],
) -> tuple[pd.DataFrame, dict[str, Any]]:
    train_rows = int(settings["train_rows"])
    eval_rows = int(settings["eval_rows"])
    step_rows = int(settings["step_rows"])
    max_folds = int(settings.get("max_folds", 0))
    fold_rows: list[dict[str, Any]] = []

    fold_index = 0
    start = 0
    while start + train_rows + eval_rows <= len(frame):
        if max_folds > 0 and fold_index >= max_folds:
            break
        train_frame = frame.iloc[start : start + train_rows].copy()
        eval_frame = frame.iloc[start + train_rows : start + train_rows + eval_rows].copy()
        if len(train_frame) <= config.env.window_size or len(eval_frame) <= config.env.window_size:
            start += step_rows
            continue

        policy = train_q_learning_policy(train_frame, config)
        _, eval_summary = evaluate_policy(policy, eval_frame, config)
        fold_rows.append(
            {
                "fold": fold_index,
                "train_start": _date_value(train_frame["Date"].iloc[0]),
                "train_end": _date_value(train_frame["Date"].iloc[-1]),
                "eval_start": _date_value(eval_frame["Date"].iloc[0]),
                "eval_end": _date_value(eval_frame["Date"].iloc[-1]),
                "train_rows": int(len(train_frame)),
                "eval_rows": int(len(eval_frame)),
                **{key: value for key, value in eval_summary.items() if isinstance(value, int | float)},
            }
        )
        fold_index += 1
        start += step_rows

    folds = pd.DataFrame(fold_rows)
    return folds, _summarize_walk_forward(folds, settings)


def _summarize_walk_forward(folds: pd.DataFrame, settings: dict[str, Any]) -> dict[str, Any]:
    summary: dict[str, Any] = {
        "enabled": bool(settings.get("enabled", False)),
        "train_rows": int(settings["train_rows"]),
        "eval_rows": int(settings["eval_rows"]),
        "step_rows": int(settings["step_rows"]),
        "max_folds": int(settings.get("max_folds", 0)),
        "min_folds": int(settings.get("min_folds", 1)),
        "fold_count": int(len(folds)),
        "mean_total_return": 0.0,
        "median_total_return": 0.0,
        "best_total_return": 0.0,
        "worst_total_return": 0.0,
        "positive_fold_ratio": 0.0,
        "mean_sharpe": 0.0,
        "worst_max_drawdown": 0.0,
        "score": 0.0,
        "status": "no_folds",
    }
    if folds.empty or "total_return" not in folds.columns:
        return summary

    total_returns = pd.to_numeric(folds["total_return"], errors="coerce").fillna(0.0)
    sharpes = pd.to_numeric(folds.get("sharpe", pd.Series(dtype=float)), errors="coerce").fillna(0.0)
    drawdowns = pd.to_numeric(folds.get("max_drawdown", pd.Series(dtype=float)), errors="coerce").fillna(0.0)
    fold_count = int(len(total_returns))
    positive_fold_ratio = float((total_returns > 0.0).mean())
    worst_total_return = float(total_returns.min())
    mean_total_return = float(total_returns.mean())
    consistency_bonus = max(positive_fold_ratio - 0.5, 0.0)
    walk_forward_score = math.log1p(fold_count) * (
        consistency_bonus + mean_total_return + min(worst_total_return, 0.0)
    )
    summary.update(
        {
            "fold_count": fold_count,
            "mean_total_return": mean_total_return,
            "median_total_return": float(total_returns.median()),
            "best_total_return": float(total_returns.max()),
            "worst_total_return": worst_total_return,
            "positive_fold_ratio": positive_fold_ratio,
            "mean_sharpe": float(sharpes.mean()) if not sharpes.empty else 0.0,
            "worst_max_drawdown": float(drawdowns.min()) if not drawdowns.empty else 0.0,
            "score": float(walk_forward_score),
            "status": "ok" if fold_count >= int(settings.get("min_folds", 1)) else "too_few_folds",
        }
    )
    return summary


def _append_walk_forward_metadata(
    *,
    metadata_path: Path,
    summary: dict[str, Any],
    settings: dict[str, Any],
    folds_path: Path,
) -> None:
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    metadata["walk_forward"] = summary
    metadata["walk_forward_settings"] = settings
    metadata["walk_forward_folds_path"] = str(folds_path)
    metadata_path.write_text(json.dumps(metadata, indent=2), encoding="utf-8")


def _walk_forward_settings(sweep_section: dict[str, Any], *, window_size: int) -> dict[str, Any]:
    raw = sweep_section.get("walk_forward", {})
    if not isinstance(raw, dict):
        raw = {}
    eval_rows = _positive_int(raw.get("eval_rows", max(window_size * 2, window_size + 1)))
    return {
        "enabled": _as_bool(raw.get("enabled", False)),
        "train_rows": max(_positive_int(raw.get("train_rows", max(window_size * 4, window_size + 1))), window_size + 1),
        "eval_rows": max(eval_rows, window_size + 1),
        "step_rows": _positive_int(raw.get("step_rows", eval_rows)),
        "min_folds": _positive_int(raw.get("min_folds", 1)),
        "max_folds": max(int(raw.get("max_folds", 0)), 0),
    }


def _positive_int(value: Any, default: int = 1) -> int:
    try:
        return max(int(value), 1)
    except (TypeError, ValueError):
        return max(int(default), 1)


def _as_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, int | float):
        return bool(value)
    return str(value).strip().lower() in {"1", "true", "yes", "y", "on"}


def _date_value(value: Any) -> str:
    return pd.Timestamp(value).isoformat()


def _safe_symbol(symbol: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", symbol).strip("_")
