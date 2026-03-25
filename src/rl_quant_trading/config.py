from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml


@dataclass(slots=True)
class DataConfig:
    ticker: str
    start_date: str
    end_date: str
    train_split: float
    dataset_path: str


@dataclass(slots=True)
class EnvConfig:
    window_size: int
    initial_cash: float
    trading_cost_bps: float


@dataclass(slots=True)
class TrainConfig:
    algo: str
    total_timesteps: int
    learning_rate: float
    seed: int


@dataclass(slots=True)
class AppConfig:
    data: DataConfig
    env: EnvConfig
    train: TrainConfig


def load_config(path: str | Path) -> AppConfig:
    config_path = Path(path)
    raw = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    return AppConfig(
        data=DataConfig(**raw["data"]),
        env=EnvConfig(**raw["env"]),
        train=TrainConfig(**raw["train"]),
    )

