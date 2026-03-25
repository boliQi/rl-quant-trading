from __future__ import annotations

from pathlib import Path

import pandas as pd
from stable_baselines3 import PPO

from rl_quant_trading.config import AppConfig, load_config
from rl_quant_trading.env import TradingEnv

FEATURE_COLUMNS = [
    "return_1d",
    "return_5d",
    "ma_fast_ratio",
    "ma_slow_ratio",
    "volume_zscore",
]


def load_dataset(path: str | Path) -> pd.DataFrame:
    frame = pd.read_csv(path, parse_dates=["Date"])
    missing = [column for column in FEATURE_COLUMNS + ["Close"] if column not in frame.columns]
    if missing:
        raise ValueError(f"Dataset is missing required columns: {missing}")
    return frame.sort_values("Date").reset_index(drop=True)


def split_train_eval(frame: pd.DataFrame, train_split: float) -> tuple[pd.DataFrame, pd.DataFrame]:
    split_index = int(len(frame) * train_split)
    if split_index <= 20 or split_index >= len(frame):
        raise ValueError("train_split results in an invalid train/eval split.")
    return frame.iloc[:split_index].copy(), frame.iloc[split_index:].copy()


def build_env(frame: pd.DataFrame, config: AppConfig) -> TradingEnv:
    return TradingEnv(
        frame=frame,
        feature_columns=FEATURE_COLUMNS,
        window_size=config.env.window_size,
        initial_cash=config.env.initial_cash,
        trading_cost_bps=config.env.trading_cost_bps,
    )


def train_from_config(config_path: str | Path) -> Path:
    config = load_config(config_path)
    dataset_path = Path(config.data.dataset_path)
    if not dataset_path.exists():
        raise FileNotFoundError(
            f"Dataset not found at {dataset_path}. Run scripts/download_data.py first."
        )

    train_frame, _ = split_train_eval(load_dataset(dataset_path), config.data.train_split)
    env = build_env(train_frame, config)

    if config.train.algo.upper() != "PPO":
        raise ValueError("Only PPO is wired up in this starter template.")

    model = PPO(
        policy="MlpPolicy",
        env=env,
        learning_rate=config.train.learning_rate,
        verbose=1,
        seed=config.train.seed,
    )
    model.learn(total_timesteps=config.train.total_timesteps)

    output_dir = Path("artifacts/models")
    output_dir.mkdir(parents=True, exist_ok=True)
    output_path = output_dir / f"{config.data.ticker.lower()}_{config.train.algo.lower()}"
    model.save(str(output_path))
    return output_path.with_suffix(".zip")

