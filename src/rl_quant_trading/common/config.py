from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml


@dataclass(slots=True)
class AppSection:
    mode: str = "rl"
    market: str = "us"
    experiment_name: str = "default_experiment"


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
class StrategyConfig:
    name: str
    fast_window: int = 10
    slow_window: int = 30
    allow_short: bool = False


@dataclass(slots=True)
class AppConfig:
    app: AppSection
    data: DataConfig
    env: EnvConfig
    train: TrainConfig | None = None
    strategy: StrategyConfig | None = None


def _merge_defaults(raw: dict, config_path: Path) -> dict:
    app_section = raw.get("app", {})
    if "mode" not in app_section:
        app_section["mode"] = "rl" if "train" in raw else "rule_based"
    app_section.setdefault("market", "us")
    app_section.setdefault("experiment_name", config_path.stem)
    raw["app"] = app_section
    raw.setdefault("env", {"window_size": 20, "initial_cash": 100000, "trading_cost_bps": 10})
    return raw


def load_config(path: str | Path) -> AppConfig:
    config_path = Path(path)
    raw = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
    raw = _merge_defaults(raw, config_path)
    return AppConfig(
        app=AppSection(**raw["app"]),
        data=DataConfig(**raw["data"]),
        env=EnvConfig(**raw["env"]),
        train=TrainConfig(**raw["train"]) if "train" in raw else None,
        strategy=StrategyConfig(**raw["strategy"]) if "strategy" in raw else None,
    )
