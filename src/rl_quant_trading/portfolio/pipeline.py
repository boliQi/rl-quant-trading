from __future__ import annotations

from dataclasses import asdict
import json
from pathlib import Path

import numpy as np
import pandas as pd

from rl_quant_trading.common.backtest import TRADING_DAYS_PER_YEAR
from rl_quant_trading.common.config import AppConfig, load_config
from rl_quant_trading.common.data import (
    add_market_microstructure_columns,
    export_qlib_bundle,
    filter_by_date_range,
    get_feature_columns,
    load_dataset,
    normalize_datetime_values,
    normalize_interval,
    summarize_dataset_coverage,
    validate_columns,
)
from rl_quant_trading.portfolio.env import PortfolioAllocationEnv, build_candidate_panel


def run_portfolio_research(config_path: str | Path) -> dict[str, Path]:
    config = load_config(config_path)
    if config.app.mode != "portfolio":
        raise ValueError("Portfolio research pipeline requires app.mode to be 'portfolio'.")

    dataset_path = Path(config.data.dataset_path)
    if not dataset_path.exists():
        raise FileNotFoundError(f"Dataset not found at {dataset_path}. Run scripts/download_data.py first.")

    frame = load_dataset(dataset_path)
    validate_columns(frame, ["Date", "Symbol", "Close"])
    feature_columns = get_feature_columns(config.features.feature_set)
    missing_features = [column for column in feature_columns if column not in frame.columns]
    if missing_features:
        raise ValueError(f"Dataset is missing feature columns for feature_set={config.features.feature_set}: {missing_features}")

    qlib_bundle_path = export_qlib_bundle(
        frame,
        config.data.qlib_data_dir,
        universe=config.data.universe,
        feature_set=config.features.feature_set,
    )
    scored_frame, score_metadata = build_signal_scores(frame, config, feature_columns)
    scored_path = _write_dataframe(
        scored_frame,
        Path("artifacts/portfolio") / config.app.market / config.app.experiment_name / "scores.csv",
    )

    segments = {
        name: filter_by_date_range(scored_frame, start_date, end_date)
        for name, (start_date, end_date) in config.workflow.segments().items()
    }
    data_coverage = summarize_dataset_coverage(frame)
    segment_coverage = {
        name: summarize_dataset_coverage(segment_frame)
        for name, segment_frame in segments.items()
    }
    baseline_frame, baseline_summary = evaluate_baselines(segments["test"], config)
    baseline_path = _write_dataframe(
        baseline_frame,
        scored_path.parent / "baseline_returns.csv",
    )
    baseline_summary_path = scored_path.parent / "baseline_summary.json"
    baseline_summary_path.write_text(json.dumps(baseline_summary, indent=2), encoding="utf-8")

    rl_artifacts = run_rl_training(segments, config, feature_columns, scored_path.parent)
    metadata = {
        "feature_set": config.features.feature_set,
        "qlib_bundle_path": str(Path(qlib_bundle_path).resolve()),
        "score_backend": score_metadata,
        "data_coverage": data_coverage,
        "segment_coverage": segment_coverage,
        "reward": asdict(config.reward),
        "rebalance_interval": _rebalance_interval(config),
        "rl": rl_artifacts["metadata"],
    }
    metadata_path = scored_path.parent / "workflow_metadata.json"
    metadata_path.write_text(json.dumps(metadata, indent=2), encoding="utf-8")

    return {
        "scores_path": scored_path,
        "baseline_path": baseline_path,
        "baseline_summary_path": baseline_summary_path,
        "metadata_path": metadata_path,
        "qlib_bundle_path": Path(qlib_bundle_path),
        **{key: value for key, value in rl_artifacts.items() if key.endswith("_path")},
    }


def build_signal_scores(
    frame: pd.DataFrame,
    config: AppConfig,
    feature_columns: list[str],
) -> tuple[pd.DataFrame, dict[str, object]]:
    dataset = frame.copy().sort_values(["Symbol", "Date"]).reset_index(drop=True)
    dataset["Date"] = normalize_datetime_values(dataset["Date"])
    dataset["target_return_1d"] = dataset.groupby("Symbol")["Close"].shift(-1) / dataset["Close"] - 1.0
    dataset["model_score"] = dataset["signal_score"] if "signal_score" in dataset.columns else 0.0

    training = filter_by_date_range(dataset, config.workflow.train_start, config.workflow.train_end)
    training = training.dropna(subset=["target_return_1d"])
    backend = "heuristic"
    details: dict[str, object] = {"backend": backend, "train_rows": int(len(training))}

    try:
        from lightgbm import LGBMRegressor
    except ImportError:
        return dataset, details

    if training.empty:
        return dataset, details

    model = LGBMRegressor(
        random_state=config.rl.seed,
        n_estimators=200,
        learning_rate=0.05,
        num_leaves=31,
        subsample=0.8,
        colsample_bytree=0.8,
    )
    model.fit(training[feature_columns], training["target_return_1d"])
    dataset["model_score"] = model.predict(dataset[feature_columns])
    details["backend"] = "lightgbm"
    return dataset, details


def evaluate_baselines(frame: pd.DataFrame, config: AppConfig) -> tuple[pd.DataFrame, dict[str, dict[str, float]]]:
    enriched = _ensure_targets(frame)
    benchmark = _benchmark_returns(enriched, config.workflow.benchmark)
    equal_weight = _topk_equal_weight_returns(enriched, config.rl.candidate_count, config)
    signal_ranked = _signal_ranked_returns(enriched, config.rl.candidate_count, config)
    periods_per_year = _periods_per_year(config)

    baseline_frame = benchmark.merge(equal_weight, on="Date", how="outer").merge(signal_ranked, on="Date", how="outer")
    baseline_frame = baseline_frame.fillna(0.0).sort_values("Date").reset_index(drop=True)
    summary = {
        "benchmark": summarize_return_frame(
            baseline_frame[["Date", "benchmark_return"]].rename(columns={"benchmark_return": "strategy_return"}),
            config.env.initial_cash,
            periods_per_year,
        ),
        "top20_equal_weight": summarize_return_frame(
            baseline_frame[["Date", "equal_weight_return", "equal_weight_turnover"]].rename(
                columns={"equal_weight_return": "strategy_return", "equal_weight_turnover": "turnover"}
            ),
            config.env.initial_cash,
            periods_per_year,
        ),
        "signal_ranked": summarize_return_frame(
            baseline_frame[["Date", "signal_ranked_return", "signal_ranked_turnover"]].rename(
                columns={"signal_ranked_return": "strategy_return", "signal_ranked_turnover": "turnover"}
            ),
            config.env.initial_cash,
            periods_per_year,
        ),
    }
    return baseline_frame, summary


def run_rl_training(
    segments: dict[str, pd.DataFrame],
    config: AppConfig,
    feature_columns: list[str],
    output_dir: Path,
) -> dict[str, object]:
    try:
        from stable_baselines3 import PPO
        from stable_baselines3.common.callbacks import BaseCallback
    except ImportError as exc:
        metadata = {
            "status": "skipped_missing_dependency",
            "reason": str(exc),
        }
        status_path = output_dir / "rl_status.json"
        status_path.write_text(json.dumps(metadata, indent=2), encoding="utf-8")
        return {"metadata": metadata, "rl_status_path": status_path}

    train_panel = build_candidate_panel(
        segments["train"],
        feature_columns=feature_columns,
        candidate_count=config.rl.candidate_count,
        market_config=config.market,
    )
    valid_panel = build_candidate_panel(
        segments["valid"],
        feature_columns=feature_columns,
        candidate_count=config.rl.candidate_count,
        market_config=config.market,
    )
    test_panel = build_candidate_panel(
        segments["test"],
        feature_columns=feature_columns,
        candidate_count=config.rl.candidate_count,
        market_config=config.market,
    )

    train_env = PortfolioAllocationEnv(
        train_panel,
        initial_cash=config.env.initial_cash,
        market_config=config.market,
        include_cash=config.rl.include_cash,
        reward_config=config.reward,
        rebalance_interval=_rebalance_interval(config),
        allocation_mode=config.rl.allocation_mode,
        residual_scale=config.rl.residual_scale,
        cash_logit_bias=config.rl.cash_logit_bias,
    )
    model = PPO(
        policy=config.rl.policy,
        env=train_env,
        learning_rate=config.rl.learning_rate,
        seed=config.rl.seed,
        verbose=1,
    )
    checkpoint_callback = None
    if config.rl.validation_eval_freq > 0:
        checkpoint_callback = _build_validation_checkpoint_callback(
            BaseCallback,
            valid_panel,
            config,
            output_dir,
        )
    model.learn(total_timesteps=config.rl.total_timesteps, callback=checkpoint_callback)

    checkpoint_history_path = None
    checkpoint_metadata = {
        "enabled": checkpoint_callback is not None,
        "eval_freq": int(config.rl.validation_eval_freq),
        "selected_timestep": int(model.num_timesteps),
        "best_validation_score": None,
        "evaluations": [],
    }
    if checkpoint_callback is not None:
        checkpoint_metadata.update(checkpoint_callback.selection_metadata())
        best_checkpoint_path = checkpoint_callback.best_checkpoint_path.with_suffix(".zip")
        if best_checkpoint_path.exists():
            model = PPO.load(str(best_checkpoint_path), env=train_env)
        else:
            checkpoint_metadata["selected_timestep"] = int(model.num_timesteps)
        checkpoint_history_path = output_dir / "validation_checkpoints.json"
        checkpoint_history_path.write_text(json.dumps(checkpoint_metadata, indent=2), encoding="utf-8")

    model_path = output_dir / "portfolio_model"
    model.save(str(model_path))

    valid_summary, valid_frame = evaluate_rl_policy(model, valid_panel, config)
    test_summary, test_frame = evaluate_rl_policy(model, test_panel, config)

    valid_path = _write_dataframe(valid_frame, output_dir / "rl_valid_returns.csv")
    test_path = _write_dataframe(test_frame, output_dir / "rl_test_returns.csv")
    summary_path = output_dir / "rl_summary.json"
    summary_path.write_text(
        json.dumps({"valid": valid_summary, "test": test_summary}, indent=2),
        encoding="utf-8",
    )
    metadata = {
        "status": "trained",
        "algo": config.rl.algo,
        "task_type": config.rl.task_type,
        "candidate_count": config.rl.candidate_count,
        "reward": asdict(config.reward),
        "rebalance_interval": _rebalance_interval(config),
        "allocation_mode": config.rl.allocation_mode,
        "residual_scale": config.rl.residual_scale,
        "cash_logit_bias": config.rl.cash_logit_bias,
        "checkpoint_selection": checkpoint_metadata,
    }
    outputs = {
        "metadata": metadata,
        "model_path": model_path.with_suffix(".zip"),
        "rl_valid_path": valid_path,
        "rl_test_path": test_path,
        "rl_summary_path": summary_path,
    }
    if checkpoint_history_path is not None:
        outputs["checkpoint_history_path"] = checkpoint_history_path
    return outputs


def _build_validation_checkpoint_callback(base_callback, valid_panel, config: AppConfig, output_dir: Path):
    class ValidationCheckpointCallback(base_callback):
        def __init__(self) -> None:
            super().__init__(verbose=0)
            self.eval_freq = max(int(config.rl.validation_eval_freq), 1)
            self.next_eval = self.eval_freq
            self.best_score = -float("inf")
            self.best_timestep = 0
            self.best_checkpoint_path = output_dir / "portfolio_model_best_validation"
            self.evaluations: list[dict[str, float | int]] = []

        def _on_step(self) -> bool:
            if self.num_timesteps < self.next_eval:
                return True
            summary, _ = evaluate_rl_policy(self.model, valid_panel, config)
            score = validation_selection_score(summary)
            evaluation = {
                "timestep": int(self.num_timesteps),
                "score": float(score),
                **{key: float(value) for key, value in summary.items()},
            }
            self.evaluations.append(evaluation)
            if score > self.best_score:
                self.best_score = score
                self.best_timestep = int(self.num_timesteps)
                self.model.save(str(self.best_checkpoint_path))
            while self.next_eval <= self.num_timesteps:
                self.next_eval += self.eval_freq
            return True

        def selection_metadata(self) -> dict[str, object]:
            return {
                "enabled": True,
                "eval_freq": self.eval_freq,
                "selected_timestep": self.best_timestep,
                "best_validation_score": float(self.best_score) if self.evaluations else None,
                "evaluations": self.evaluations,
            }

    return ValidationCheckpointCallback()


def validation_selection_score(summary: dict[str, float]) -> float:
    """Score a checkpoint using validation metrics only."""
    return float(
        summary.get("total_return", 0.0)
        + 0.2 * summary.get("sharpe", 0.0)
        + 0.5 * summary.get("max_drawdown", 0.0)
        - 0.001 * summary.get("turnover", 0.0)
        - 0.0005 * summary.get("blocked_trade_count", 0.0)
    )


def evaluate_rl_policy(model, panel, config: AppConfig) -> tuple[dict[str, float], pd.DataFrame]:
    env = PortfolioAllocationEnv(
        panel,
        initial_cash=config.env.initial_cash,
        market_config=config.market,
        include_cash=config.rl.include_cash,
        reward_config=config.reward,
        rebalance_interval=_rebalance_interval(config),
        allocation_mode=config.rl.allocation_mode,
        residual_scale=config.rl.residual_scale,
        cash_logit_bias=config.rl.cash_logit_bias,
    )
    observation, _ = env.reset()
    records: list[dict[str, float | str]] = []
    terminated = False
    while not terminated:
        action, _ = model.predict(observation, deterministic=True)
        observation, reward, terminated, _, info = env.step(action)
        records.append(
            {
                "Date": panel.dates[min(len(records), len(panel.dates) - 1)],
                "strategy_return": float(info.get("raw_return", reward)),
                "reward": float(reward),
                "turnover": float(info.get("turnover", 0.0)),
                "portfolio_value": float(info.get("portfolio_value", 0.0)),
                "drawdown": float(info.get("drawdown", 0.0)),
                "realized_volatility": float(info.get("realized_volatility", 0.0)),
                "blocked_trade_count": float(info.get("blocked_trade_count", 0.0)),
                "reward_turnover_penalty": float(info.get("reward_turnover_penalty", 0.0)),
                "reward_drawdown_penalty": float(info.get("reward_drawdown_penalty", 0.0)),
                "reward_volatility_penalty": float(info.get("reward_volatility_penalty", 0.0)),
                "reward_constraint_penalty": float(info.get("reward_constraint_penalty", 0.0)),
                "reward_cash_penalty": float(info.get("reward_cash_penalty", 0.0)),
            }
        )
    frame = pd.DataFrame(records)
    return summarize_return_frame(frame, config.env.initial_cash, _periods_per_year(config)), frame


def summarize_return_frame(
    frame: pd.DataFrame,
    initial_cash: float,
    periods_per_year: int = TRADING_DAYS_PER_YEAR,
) -> dict[str, float]:
    dataset = frame.copy()
    if "turnover" not in dataset.columns:
        dataset["turnover"] = 0.0
    dataset["equity_curve"] = float(initial_cash) * (1.0 + dataset["strategy_return"].fillna(0.0)).cumprod()
    total_return = float(dataset["equity_curve"].iloc[-1] / initial_cash - 1.0) if not dataset.empty else 0.0
    periods = max(len(dataset), 1)
    annual_return = float((1.0 + total_return) ** (periods_per_year / periods) - 1.0) if periods else 0.0
    volatility = float(dataset["strategy_return"].std(ddof=0) * np.sqrt(periods_per_year)) if len(dataset) else 0.0
    sharpe = annual_return / volatility if volatility > 0 else 0.0
    running_max = dataset["equity_curve"].cummax() if not dataset.empty else pd.Series(dtype=float)
    max_drawdown = float((dataset["equity_curve"] / running_max - 1.0).min()) if not dataset.empty else 0.0
    summary = {
        "total_return": total_return,
        "annual_return": annual_return,
        "volatility": volatility,
        "sharpe": float(sharpe),
        "max_drawdown": max_drawdown,
        "turnover": float(dataset["turnover"].sum()),
        "final_equity": float(dataset["equity_curve"].iloc[-1]) if not dataset.empty else float(initial_cash),
    }
    if "reward" in dataset.columns:
        summary["mean_reward"] = float(dataset["reward"].mean()) if not dataset.empty else 0.0
        summary["cumulative_reward"] = float(dataset["reward"].sum()) if not dataset.empty else 0.0
    if "blocked_trade_count" in dataset.columns:
        summary["blocked_trade_count"] = float(dataset["blocked_trade_count"].sum())
    return summary


def _periods_per_year(config: AppConfig) -> int:
    bars_per_day = {
        "1d": 1,
        "1h": 4,
        "30m": 8,
        "15m": 16,
        "5m": 48,
        "1m": 240,
    }
    return TRADING_DAYS_PER_YEAR * bars_per_day[normalize_interval(config.data.interval)]


def _rebalance_interval(config: AppConfig) -> int:
    value = str(config.workflow.rebalance_frequency or "daily").strip().lower()
    intervals = {
        "daily": 1,
        "1d": 1,
        "weekly": 5,
        "1w": 5,
        "5d": 5,
        "monthly": 21,
        "1m": 21,
        "21d": 21,
    }
    if value in intervals:
        return intervals[value]
    # A frequency matching an intraday data bar (e.g. 30m) means every bar.
    if value == normalize_interval(config.data.interval):
        return 1
    try:
        return max(int(value), 1)
    except ValueError as exc:
        raise ValueError(f"Unsupported rebalance_frequency: {config.workflow.rebalance_frequency}") from exc


def _ensure_targets(frame: pd.DataFrame) -> pd.DataFrame:
    dataset = frame.copy().sort_values(["Symbol", "Date"]).reset_index(drop=True)
    if "target_return_1d" not in dataset.columns:
        dataset["target_return_1d"] = dataset.groupby("Symbol")["Close"].shift(-1) / dataset["Close"] - 1.0
    return dataset.dropna(subset=["target_return_1d"]).copy()


def _benchmark_returns(frame: pd.DataFrame, benchmark_symbol: str) -> pd.DataFrame:
    if benchmark_symbol in set(frame["Symbol"]):
        benchmark = frame.loc[frame["Symbol"] == benchmark_symbol, ["Date", "target_return_1d"]].copy()
        benchmark = benchmark.rename(columns={"target_return_1d": "benchmark_return"})
        return benchmark.sort_values("Date").reset_index(drop=True)
    benchmark = frame.groupby("Date", as_index=False)["target_return_1d"].mean()
    benchmark = benchmark.rename(columns={"target_return_1d": "benchmark_return"})
    return benchmark


def _topk_equal_weight_returns(frame: pd.DataFrame, candidate_count: int, config: AppConfig) -> pd.DataFrame:
    records: list[dict[str, float | str]] = []
    previous_weights: dict[str, float] = {}
    cost_rate = (config.market.buy_cost_bps + config.market.sell_cost_bps + config.market.sell_tax_bps) / 20_000
    tradable = _with_investable_flags(frame, config)
    rebalance_interval = _rebalance_interval(config)
    for step, (date, day_frame) in enumerate(tradable.groupby("Date")):
        investable = day_frame.loc[day_frame["is_investable"]]
        if step % rebalance_interval == 0 or not previous_weights:
            ranked = investable.sort_values(
                ["model_score", "liquidity_score", "Symbol"], ascending=[False, False, True]
            ).head(candidate_count)
            if ranked.empty:
                continue
            weights = {symbol: 1.0 / len(ranked) for symbol in ranked["Symbol"]}
            turnover = _portfolio_turnover(previous_weights, weights)
        else:
            weights = previous_weights
            turnover = 0.0
        return_map = dict(zip(day_frame["Symbol"], day_frame["target_return_1d"].astype(float)))
        gross_return = float(sum(weight * return_map.get(symbol, 0.0) for symbol, weight in weights.items()))
        records.append(
            {
                "Date": pd.Timestamp(date),
                "equal_weight_return": gross_return - turnover * cost_rate,
                "equal_weight_turnover": turnover,
            }
        )
        previous_weights = weights
    return pd.DataFrame(records)


def _signal_ranked_returns(frame: pd.DataFrame, candidate_count: int, config: AppConfig) -> pd.DataFrame:
    records: list[dict[str, float | str]] = []
    previous_weights: dict[str, float] = {}
    cost_rate = (config.market.buy_cost_bps + config.market.sell_cost_bps + config.market.sell_tax_bps) / 20_000
    tradable = _with_investable_flags(frame, config)
    rebalance_interval = _rebalance_interval(config)
    for step, (date, day_frame) in enumerate(tradable.groupby("Date")):
        investable = day_frame.loc[day_frame["is_investable"]]
        if step % rebalance_interval == 0 or not previous_weights:
            ranked = investable.sort_values(
                ["model_score", "liquidity_score", "Symbol"], ascending=[False, False, True]
            ).head(candidate_count)
            if ranked.empty:
                continue
            logits = ranked["model_score"].to_numpy(dtype=float)
            weights_array = np.exp(logits - np.max(logits))
            weights_array = weights_array / np.sum(weights_array)
            weights = {
                symbol: float(weight)
                for symbol, weight in zip(ranked["Symbol"].tolist(), weights_array.tolist())
            }
            turnover = _portfolio_turnover(previous_weights, weights)
        else:
            weights = previous_weights
            turnover = 0.0
        return_map = dict(zip(day_frame["Symbol"], day_frame["target_return_1d"].astype(float)))
        gross_return = float(sum(weight * return_map.get(symbol, 0.0) for symbol, weight in weights.items()))
        records.append(
            {
                "Date": pd.Timestamp(date),
                "signal_ranked_return": gross_return - turnover * cost_rate,
                "signal_ranked_turnover": turnover,
            }
        )
        previous_weights = weights
    return pd.DataFrame(records)


def _portfolio_turnover(previous_weights: dict[str, float], current_weights: dict[str, float]) -> float:
    symbols = set(previous_weights) | set(current_weights)
    return float(sum(abs(current_weights.get(symbol, 0.0) - previous_weights.get(symbol, 0.0)) for symbol in symbols))


def _with_investable_flags(frame: pd.DataFrame, config: AppConfig) -> pd.DataFrame:
    dataset = add_market_microstructure_columns(
        frame,
        limit_up_bps=config.market.limit_up_bps,
        limit_down_bps=config.market.limit_down_bps,
        limit_tolerance_bps=config.market.limit_tolerance_bps,
    )
    if "liquidity_score" not in dataset.columns:
        dataset["liquidity_score"] = np.log1p(dataset["Amount"].clip(lower=0)).astype(float)
    min_amount = max(float(config.market.min_liquidity_amount), 0.0)
    dataset["is_liquid"] = True if min_amount <= 0 else dataset["Amount"] >= min_amount
    dataset["is_investable"] = dataset["is_liquid"] & ~dataset["is_limit_up"]
    return dataset


def _write_dataframe(frame: pd.DataFrame, output_path: Path) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(output_path, index=False)
    return output_path
