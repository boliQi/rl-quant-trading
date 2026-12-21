from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from rl_quant_trading.common.backtest import TRADING_DAYS_PER_YEAR
from rl_quant_trading.common.config import AppConfig, load_config
from rl_quant_trading.common.data import (
    FEATURE_COLUMNS,
    load_dataset,
    summarize_dataset_coverage,
    validate_columns,
)
from rl_quant_trading.common.env import TradingEnv


STATE_BINS = [-0.02, -0.005, 0.005, 0.02]


def split_train_eval(frame: pd.DataFrame, train_split: float) -> tuple[pd.DataFrame, pd.DataFrame]:
    split_index = int(len(frame) * train_split)
    if split_index <= 20 or split_index >= len(frame):
        raise ValueError("train_split results in an invalid train/eval split.")
    return frame.iloc[:split_index].copy(), frame.iloc[split_index:].copy()


def build_env(frame: pd.DataFrame, config: AppConfig) -> TradingEnv:
    validate_columns(frame, FEATURE_COLUMNS + ["Close"])
    return TradingEnv(
        frame=frame,
        feature_columns=FEATURE_COLUMNS,
        window_size=config.env.window_size,
        initial_cash=config.env.initial_cash,
        trading_cost_bps=config.env.trading_cost_bps,
    )


def evaluate_policy(model, frame: pd.DataFrame, config: AppConfig) -> tuple[pd.DataFrame, dict[str, float]]:
    env = build_env(frame, config)
    observation, info = env.reset()
    previous_value = float(info["portfolio_value"])
    records: list[dict[str, float | str]] = []
    terminated = False

    while not terminated:
        action, _ = model.predict(observation, deterministic=True)
        action_value = _coerce_discrete_action(action)
        observation, reward, terminated, _, info = env.step(action_value)
        portfolio_value = float(info["portfolio_value"])
        strategy_return = portfolio_value / max(previous_value, 1e-9) - 1.0
        step_index = int(info["step"])
        records.append(
            {
                "Date": frame.reset_index(drop=True).loc[step_index, "Date"],
                "Close": float(info["price"]),
                "action": action_value,
                "action_name": _action_name(action_value),
                "shares": float(info["shares"]),
                "cash": float(info["cash"]),
                "portfolio_value": portfolio_value,
                "strategy_return": strategy_return,
                "reward": float(reward),
                "position": float(info["shares"] > 0),
            }
        )
        previous_value = portfolio_value

    trades = pd.DataFrame(records)
    summary = summarize_policy_evaluation(trades, frame, config.env.initial_cash)
    return trades, summary


def summarize_policy_evaluation(
    trades: pd.DataFrame,
    frame: pd.DataFrame,
    initial_cash: float,
    periods_per_year: int = TRADING_DAYS_PER_YEAR,
) -> dict[str, float]:
    if trades.empty:
        return {
            "total_return": 0.0,
            "benchmark_return": 0.0,
            "annual_return": 0.0,
            "volatility": 0.0,
            "sharpe": 0.0,
            "max_drawdown": 0.0,
            "turnover": 0.0,
            "final_equity": float(initial_cash),
        }

    dataset = trades.copy()
    dataset["equity_curve"] = dataset["portfolio_value"].astype(float)
    total_return = float(dataset["equity_curve"].iloc[-1] / initial_cash - 1.0)
    periods = max(len(dataset), 1)
    annual_return = float((1.0 + total_return) ** (periods_per_year / periods) - 1.0)
    volatility = float(dataset["strategy_return"].std(ddof=0) * np.sqrt(periods_per_year))
    sharpe = dataset["strategy_return"].mean() * periods_per_year / volatility if volatility > 0 else 0.0
    running_max = dataset["equity_curve"].cummax().clip(lower=initial_cash)
    max_drawdown = float((dataset["equity_curve"] / running_max - 1.0).min())
    turnover = float(dataset["position"].diff().abs().fillna(dataset["position"].abs()).sum())

    benchmark_frame = frame.reset_index(drop=True).copy()
    first_step = max(len(benchmark_frame) - len(dataset) - 1, 0)
    benchmark_slice = benchmark_frame.iloc[first_step:].copy()
    if benchmark_slice.empty:
        benchmark_return = 0.0
    else:
        benchmark_return = float(benchmark_slice["Close"].iloc[-1] / benchmark_slice["Close"].iloc[0] - 1.0)

    return {
        "total_return": total_return,
        "benchmark_return": benchmark_return,
        "annual_return": annual_return,
        "volatility": volatility,
        "sharpe": float(sharpe),
        "max_drawdown": max_drawdown,
        "turnover": turnover,
        "final_equity": float(dataset["equity_curve"].iloc[-1]),
    }


def _coerce_discrete_action(action) -> int:
    if isinstance(action, np.ndarray):
        return int(action.reshape(-1)[0])
    return int(action)


def _action_name(action: int) -> str:
    return {0: "hold", 1: "buy", 2: "sell"}.get(action, "unknown")


class TabularQPolicy:
    def __init__(self, q_table: dict[str, list[float]], *, bins: list[float] | None = None) -> None:
        self.q_table = q_table
        self.bins = bins or STATE_BINS

    def predict(self, observation, deterministic: bool = True):
        state_key = _observation_state_key(observation, self.bins)
        q_values = self.q_table.get(state_key, [0.0, 0.0, 0.0])
        return np.array([int(np.argmax(q_values))]), None

    def to_dict(self) -> dict[str, Any]:
        return {
            "model_type": "tabular_q_learning",
            "bins": self.bins,
            "q_table": self.q_table,
        }

    @classmethod
    def from_dict(cls, payload: dict[str, Any]) -> "TabularQPolicy":
        return cls(
            q_table={str(key): [float(value) for value in values] for key, values in payload["q_table"].items()},
            bins=[float(value) for value in payload.get("bins", STATE_BINS)],
        )


def train_q_learning_policy(frame: pd.DataFrame, config: AppConfig) -> TabularQPolicy:
    env = build_env(frame, config)
    rng = np.random.default_rng(config.train.seed if config.train else config.rl.seed)
    total_timesteps = max(int(config.train.total_timesteps if config.train else config.rl.total_timesteps), 1)
    learning_rate = float(config.train.learning_rate if config.train else config.rl.learning_rate)
    gamma = 0.95
    epsilon = 0.30
    min_epsilon = 0.02
    epsilon_decay = 0.995
    q_table: dict[str, list[float]] = {}
    steps = 0
    episode = 0

    while steps < total_timesteps:
        observation, _ = env.reset(seed=(config.train.seed if config.train else config.rl.seed) + episode)
        terminated = False
        while not terminated and steps < total_timesteps:
            state_key = _observation_state_key(observation, STATE_BINS)
            q_values = q_table.setdefault(state_key, [0.0, 0.0, 0.0])
            if rng.random() < epsilon:
                action = int(rng.integers(0, 3))
            else:
                action = int(np.argmax(q_values))
            next_observation, reward, terminated, _, _ = env.step(action)
            next_state_key = _observation_state_key(next_observation, STATE_BINS)
            next_q_values = q_table.setdefault(next_state_key, [0.0, 0.0, 0.0])
            target = float(reward) + (0.0 if terminated else gamma * max(next_q_values))
            q_values[action] += learning_rate * (target - q_values[action])
            observation = next_observation
            steps += 1
        epsilon = max(min_epsilon, epsilon * epsilon_decay)
        episode += 1

    return TabularQPolicy(q_table)


def _observation_state_key(observation, bins: list[float]) -> str:
    array = np.asarray(observation, dtype=float)
    latest = array[-1]
    return_1d_bin = int(np.digitize(latest[0], bins))
    return_5d_bin = int(np.digitize(latest[1], bins))
    position = int(latest[-2] > 0.0)
    equity_bin = int(np.digitize(latest[-1] - 1.0, bins))
    return f"{return_1d_bin}:{return_5d_bin}:{position}:{equity_bin}"


def train_from_config(config_path: str | Path) -> Path:
    config = load_config(config_path)
    if config.app.mode != "rl":
        raise ValueError("Legacy RL pipeline requires app.mode to be 'rl'.")
    if config.train is None or config.data.train_split is None:
        raise ValueError("Legacy RL config must include the legacy train section and data.train_split.")

    dataset_path = Path(config.data.dataset_path)
    if not dataset_path.exists():
        raise FileNotFoundError(f"Dataset not found at {dataset_path}. Run scripts/download_data.py first.")

    train_frame, eval_frame = split_train_eval(load_dataset(dataset_path), config.data.train_split)

    output_dir = Path("artifacts/legacy_rl") / config.app.market / config.app.experiment_name
    output_dir.mkdir(parents=True, exist_ok=True)
    metadata_path = output_dir / "metadata.json"
    eval_trades_path = output_dir / "eval_trades.csv"
    eval_summary_path = output_dir / "eval_summary.json"
    algo = config.train.algo.upper()

    if algo in {"QLEARNING", "Q_LEARNING", "TABULAR_Q"}:
        policy = train_q_learning_policy(train_frame, config)
        model_path = output_dir / "q_learning_policy.json"
        model_path.write_text(json.dumps(policy.to_dict(), indent=2), encoding="utf-8")
        eval_trades, eval_summary = evaluate_policy(policy, eval_frame, config)
        eval_trades.to_csv(eval_trades_path, index=False)
        eval_summary_path.write_text(json.dumps(eval_summary, indent=2), encoding="utf-8")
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
        return model_path

    if algo != "PPO":
        raise ValueError("Legacy RL supports PPO and QLEARNING.")

    try:
        from stable_baselines3 import PPO
    except ImportError as exc:
        raise ImportError("stable-baselines3 is required for the legacy RL pipeline.") from exc

    env = build_env(train_frame, config)
    model = PPO(
        policy="MlpPolicy",
        env=env,
        learning_rate=config.train.learning_rate,
        verbose=1,
        seed=config.train.seed,
    )
    model.learn(total_timesteps=config.train.total_timesteps)

    model_path = output_dir / "model"
    model.save(str(model_path))
    eval_trades, eval_summary = evaluate_policy(model, eval_frame, config)
    eval_trades.to_csv(eval_trades_path, index=False)
    eval_summary_path.write_text(json.dumps(eval_summary, indent=2), encoding="utf-8")
    model_artifact_path = model_path.with_suffix(".zip")
    _write_legacy_metadata(
        metadata_path=metadata_path,
        config=config,
        train_frame=train_frame,
        eval_frame=eval_frame,
        eval_summary=eval_summary,
        eval_summary_path=eval_summary_path,
        eval_trades_path=eval_trades_path,
        model_path=model_artifact_path,
    )
    return model_artifact_path


def _write_legacy_metadata(
    *,
    metadata_path: Path,
    config: AppConfig,
    train_frame: pd.DataFrame,
    eval_frame: pd.DataFrame,
    eval_summary: dict[str, float],
    eval_summary_path: Path,
    eval_trades_path: Path,
    model_path: Path,
) -> None:
    metadata_path.write_text(
        json.dumps(
            {
                "ticker": config.data.ticker,
                "market": config.app.market,
                "algo": config.train.algo,
                "model_path": str(model_path),
                "train_rows": len(train_frame),
                "eval_rows": len(eval_frame),
                "train_coverage": summarize_dataset_coverage(train_frame),
                "eval_coverage": summarize_dataset_coverage(eval_frame),
                "eval_summary_path": str(eval_summary_path),
                "eval_trades_path": str(eval_trades_path),
                "eval": eval_summary,
                "pipeline": "legacy_single_asset",
                "execution": "next_open" if "Open" in eval_frame else "next_close",
            },
            indent=2,
        ),
        encoding="utf-8",
    )
