from __future__ import annotations

from dataclasses import asdict
import json
from pathlib import Path

import numpy as np
import pandas as pd

from rl_quant_trading.common.backtest import TRADING_DAYS_PER_YEAR
from rl_quant_trading.common.config import AppConfig, load_config
from rl_quant_trading.common.data import (
    export_qlib_bundle,
    filter_by_date_range,
    get_feature_columns,
    load_dataset,
    normalize_interval,
    summarize_dataset_coverage,
    validate_columns,
)
from rl_quant_trading.common.point_in_time import apply_membership, benchmark_prices, cutoff_time, visible_bars
from rl_quant_trading.portfolio.scoring import build_signal_scores
from rl_quant_trading.portfolio.env import PortfolioAllocationEnv, build_candidate_panel


def run_portfolio_research(config_path: str | Path, *, as_of=None, baselines_only: bool = False) -> dict[str, Path]:
    config = load_config(config_path)
    if config.app.mode != "portfolio":
        raise ValueError("Portfolio research pipeline requires app.mode to be 'portfolio'.")

    dataset_path = Path(config.data.dataset_path)
    if not dataset_path.exists():
        prepare = "prepare_csi300_history" if config.data.membership_path else "download_data"
        raise FileNotFoundError(f"Dataset not found at {dataset_path}. Run scripts/{prepare}.py first.")

    workflow = config.workflow
    validation_only = (workflow.valid_start, workflow.valid_end) == (workflow.test_start, workflow.test_end)
    if any(pd.Timestamp(start) > cutoff_time(end) for start, end in workflow.segments().values()):
        raise ValueError("Invalid workflow date range")
    if cutoff_time(workflow.train_end) >= pd.Timestamp(workflow.valid_start) or (
        not validation_only and cutoff_time(workflow.valid_end) >= pd.Timestamp(workflow.test_start)
    ):
        raise ValueError("Workflow periods must be chronological and disjoint")
    frame = load_dataset(dataset_path, market=config.app.market)
    cutoff = as_of or config.automation.as_of_date or workflow.test_end
    frame = visible_bars(frame, cutoff, config)
    for name, (start, end) in workflow.segments().items():
        if name == "test" or not baselines_only:
            count = frame.loc[frame.Date.between(pd.Timestamp(start), cutoff_time(end)), "Date"].nunique()
            if count < 2:
                raise ValueError(f"Need at least two visible bars in {name} as of {cutoff}")
    validate_columns(frame, ["Date", "Symbol", "Close"])
    feature_columns = get_feature_columns(config.features.feature_set)
    missing_features = [column for column in feature_columns if column not in frame.columns]
    if missing_features:
        raise ValueError(f"Dataset is missing feature columns for feature_set={config.features.feature_set}: {missing_features}")

    scored_frame, score_metadata = build_signal_scores(frame, config, feature_columns)
    run_name = config.app.experiment_name + ("_baselines" if baselines_only else "")
    bundle = Path(config.data.qlib_data_dir)
    if as_of is not None:
        suffix = cutoff_time(cutoff, config.app.market).strftime("_asof_%Y%m%d_%H%M%S")
        run_name += suffix
        bundle = bundle.with_name(bundle.name + suffix)
    qlib_bundle_path = export_qlib_bundle(
        scored_frame.drop(columns=["model_score"]),
        bundle,
        universe=config.data.universe,
        feature_set=config.features.feature_set,
    )
    run_dir = Path("artifacts/portfolio") / config.app.market / run_name
    (run_dir / "replay_audit.json").unlink(missing_ok=True)
    scored_path = _write_dataframe(
        scored_frame,
        run_dir / "scores.csv",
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

    if baselines_only:
        rl_artifacts = {"metadata": {"status": "baselines_only"}}
    else:
        rl_artifacts = run_rl_training(segments, config, feature_columns, scored_path.parent)
    member_counts = scored_frame.groupby("Date").is_member.sum()
    metadata = {
        "evaluation": "validation_only" if validation_only else "holdout",
        "execution": "next_open" if "Open" in frame else "next_close",
        "as_of": str(cutoff),
        "universe": {
            "mode": "historical" if config.data.membership_path else "static",
            "membership_path": config.data.membership_path,
            "expected_members": config.data.expected_members,
            "min_quoted_members": int(member_counts.min()),
            "max_quoted_members": int(member_counts.max()),
        },
        "benchmark": {"symbol": config.workflow.benchmark, "path": config.data.benchmark_path,
                      "price_reference": config.workflow.price_benchmark,
                      "total_return": baseline_summary["benchmark"]["total_return"]},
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


def _portfolio_env(panel, config: AppConfig) -> PortfolioAllocationEnv:
    return PortfolioAllocationEnv(
        panel, initial_cash=config.env.initial_cash, market_config=config.market,
        include_cash=config.rl.include_cash, reward_config=config.reward,
        rebalance_interval=_rebalance_interval(config), allocation_mode=config.rl.allocation_mode,
        residual_scale=config.rl.residual_scale, cash_logit_bias=config.rl.cash_logit_bias,
    )


def evaluate_baselines(frame: pd.DataFrame, config: AppConfig) -> tuple[pd.DataFrame, dict]:
    data = apply_membership(frame, config)
    benchmark = benchmark_prices(data, config)
    data.loc[data.Symbol.isin([config.workflow.benchmark, config.workflow.price_benchmark]), "is_member"] = False
    panel = build_candidate_panel(data, feature_columns=[], candidate_count=config.rl.candidate_count,
                                  market_config=config.market)
    if benchmark is None:
        # Diagnostic equal-weight universe, explicitly requested in the config.
        prices = data.pivot(index="Date", columns="Symbol", values="Close").sort_index().ffill()
        members = data.pivot(index="Date", columns="Symbol", values="is_member").eq(True)
        gross = prices.copy()
        if "ShareFactor" in data:
            gross *= data.pivot(index="Date", columns="Symbol", values="ShareFactor").fillna(1.0)
        if "Dividend" in data:
            gross += data.pivot(index="Date", columns="Symbol", values="Dividend").fillna(0.0)
        returns = (gross / prices.shift() - 1).where(members.shift(fill_value=False)).mean(axis=1)
    else:
        returns = benchmark.pct_change(fill_method=None)
    result = pd.DataFrame({"Date": panel.execution_dates, "signal_date": panel.dates,
                           "benchmark_return": returns.iloc[1:].to_numpy()})
    if not np.isfinite(result.benchmark_return).all():
        raise ValueError("Benchmark has missing returns")
    summary = {"benchmark": summarize_return_frame(
        result.rename(columns={"benchmark_return": "strategy_return"}),
        config.env.initial_cash, _periods_per_year(config))}
    if config.workflow.price_benchmark:
        prices = benchmark_prices(data, config, symbol=config.workflow.price_benchmark)
        if prices is None:
            raise ValueError("price_benchmark requires an index symbol")
        result["price_benchmark_return"] = prices.pct_change(fill_method=None).iloc[1:].to_numpy()
        summary["price_benchmark"] = summarize_return_frame(
            result.rename(columns={"price_benchmark_return": "strategy_return"}),
            config.env.initial_cash, _periods_per_year(config))
    strategies = ["equal_weight", "signal_ranked", "zero_residual"]
    if "return_20d" in data:
        strategies.append("momentum_20_equal")
    scored_panel = panel
    for strategy in strategies:
        panel = scored_panel
        # Only change the ranking signal for the stock-selection control.
        if strategy == "momentum_20_equal":
            panel = build_candidate_panel(
                data, feature_columns=[], candidate_count=config.rl.candidate_count,
                market_config=config.market, score_column="return_20d",
            )
        env = _portfolio_env(panel, config)
        env.reset()
        records = []
        for i, scores in enumerate(panel.scores):
            if strategy == "zero_residual":
                *_, info = env.step(np.zeros(env.action_size))
            else:
                weights = np.zeros(env.action_size)
                n = int(np.isfinite(scores).sum())
                if n:
                    logits = scores[:n] if strategy == "signal_ranked" else np.zeros(n)
                    raw = np.exp(logits - logits.max())
                    weights[:n] = raw / raw.sum()
                *_, info = env.step_weights(weights)
            records.append({"strategy_return": info["raw_return"], "turnover": info["turnover"],
                            "blocked_trade_count": info["blocked_trade_count"],
                            "unpriced_holdings": info["unpriced_holdings"]})
        history = pd.DataFrame(records)
        result[f"{strategy}_return"] = history.strategy_return
        result[f"{strategy}_turnover"] = history.turnover
        summary[strategy] = summarize_return_frame(history, config.env.initial_cash, _periods_per_year(config))
    return result, summary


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

    train_env = _portfolio_env(train_panel, config)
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
        if checkpoint_callback.evaluations and best_checkpoint_path.exists():
            model = PPO.load(str(best_checkpoint_path), env=train_env)
        else:
            checkpoint_metadata["selected_timestep"] = int(model.num_timesteps)
        checkpoint_history_path = output_dir / "validation_checkpoints.json"
        checkpoint_history_path.write_text(json.dumps(checkpoint_metadata, indent=2), encoding="utf-8")

    model_path = output_dir / "portfolio_model"
    model.save(str(model_path))

    valid_summary, valid_frame = evaluate_rl_policy(model, valid_panel, config)
    validation_only = (config.workflow.valid_start, config.workflow.valid_end) == (
        config.workflow.test_start, config.workflow.test_end)
    if not validation_only:
        test_summary, test_frame = evaluate_rl_policy(model, test_panel, config)

    valid_path = _write_dataframe(valid_frame, output_dir / "rl_valid_returns.csv")
    summary = {"valid": valid_summary}
    if not validation_only:
        test_path = _write_dataframe(test_frame, output_dir / "rl_test_returns.csv")
        summary["test"] = test_summary
    summary_path = output_dir / "rl_summary.json"
    summary_path.write_text(
        json.dumps(summary, indent=2),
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
        **({"rl_test_path": test_path} if not validation_only else {}),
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
    env = _portfolio_env(panel, config)
    observation, _ = env.reset()
    records: list[dict[str, float | str]] = []
    terminated = False
    while not terminated:
        action, _ = model.predict(observation, deterministic=True)
        observation, reward, terminated, _, info = env.step(action)
        records.append(
            {
                "Date": panel.execution_dates[len(records)],
                "signal_date": panel.dates[len(records)],
                "unpriced_holdings": info["unpriced_holdings"],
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
    sharpe = dataset["strategy_return"].mean() * periods_per_year / volatility if volatility > 0 else 0.0
    running_max = dataset["equity_curve"].cummax().clip(lower=initial_cash) if not dataset.empty else pd.Series(dtype=float)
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
    if "unpriced_holdings" in dataset.columns:
        summary["held_without_quote_bars"] = int(dataset.unpriced_holdings.gt(0).sum())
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


def _write_dataframe(frame: pd.DataFrame, output_path: Path) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(output_path, index=False)
    return output_path
