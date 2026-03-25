from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from rl_quant_trading.common.config import AppConfig, load_config
from rl_quant_trading.common.data import FEATURE_COLUMNS, load_dataset, validate_columns
from rl_quant_trading.common.env import TradingEnv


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


def train_from_config(config_path: str | Path) -> Path:
    config = load_config(config_path)
    if config.app.mode != "rl":
        raise ValueError("RL pipeline requires app.mode to be 'rl'.")
    if config.train is None:
        raise ValueError("RL config must include a train section.")

    dataset_path = Path(config.data.dataset_path)
    if not dataset_path.exists():
        raise FileNotFoundError(f"Dataset not found at {dataset_path}. Run scripts/download_data.py first.")

    train_frame, eval_frame = split_train_eval(load_dataset(dataset_path), config.data.train_split)
    env = build_env(train_frame, config)

    if config.train.algo.upper() != "PPO":
        raise ValueError("Only PPO is wired up in this starter template.")

    from stable_baselines3 import PPO

    model = PPO(
        policy="MlpPolicy",
        env=env,
        learning_rate=config.train.learning_rate,
        verbose=1,
        seed=config.train.seed,
    )
    model.learn(total_timesteps=config.train.total_timesteps)

    output_dir = Path("artifacts/rl") / config.app.market / config.app.experiment_name
    output_dir.mkdir(parents=True, exist_ok=True)
    model_path = output_dir / "model"
    metadata_path = output_dir / "metadata.json"
    model.save(str(model_path))
    metadata_path.write_text(
        json.dumps(
            {
                "ticker": config.data.ticker,
                "market": config.app.market,
                "algo": config.train.algo,
                "train_rows": len(train_frame),
                "eval_rows": len(eval_frame),
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    return model_path.with_suffix(".zip")
