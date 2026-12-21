from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml


@dataclass(slots=True)
class AppSection:
    mode: str = "portfolio"
    market: str = "cn"
    experiment_name: str = "default_experiment"


@dataclass(slots=True)
class DataConfig:
    provider: str = "yfinance"
    ticker: str = ""
    universe: str = "single_asset"
    symbols: list[str] = field(default_factory=list)
    interval: str = "1d"
    start_date: str = "2018-01-01"
    end_date: str = "2024-12-31"
    lookback_days: int | None = None
    dataset_path: str = "data/processed/default.csv"
    qlib_data_dir: str = "data/qlib/default"
    train_split: float | None = None
    membership_path: str = ""
    membership_valid_through: str = ""
    expected_members: int = 0
    benchmark_path: str = ""


@dataclass(slots=True)
class WorkflowConfig:
    train_start: str = "2018-01-01"
    train_end: str = "2022-12-31"
    valid_start: str = "2023-01-01"
    valid_end: str = "2023-12-31"
    test_start: str = "2024-01-01"
    test_end: str = "2024-12-31"
    rebalance_frequency: str = "daily"
    benchmark: str = "000300.SH"
    price_benchmark: str = ""

    def segments(self) -> dict[str, tuple[str, str]]:
        return {
            "train": (self.train_start, self.train_end),
            "valid": (self.valid_start, self.valid_end),
            "test": (self.test_start, self.test_end),
        }


@dataclass(slots=True)
class FeaturesConfig:
    feature_set: str = "alpha158"


@dataclass(slots=True)
class EnvConfig:
    window_size: int = 20
    initial_cash: float = 100000
    trading_cost_bps: float = 10


@dataclass(slots=True)
class MarketConfig:
    lot_size: int = 100
    allow_short: bool = False
    buy_cost_bps: float = 8
    sell_cost_bps: float = 8
    sell_tax_bps: float = 10
    t_plus_one: bool = False
    limit_up_bps: float = 0.0
    limit_down_bps: float = 0.0
    limit_tolerance_bps: float = 5.0
    min_liquidity_amount: float = 0.0


@dataclass(slots=True)
class TrainConfig:
    algo: str = "PPO"
    total_timesteps: int = 20000
    learning_rate: float = 0.0003
    seed: int = 42


@dataclass(slots=True)
class RLConfig:
    task_type: str = "portfolio_allocation"
    algo: str = "PPO"
    total_timesteps: int = 20000
    learning_rate: float = 0.0003
    seed: int = 42
    candidate_count: int = 20
    include_cash: bool = True
    policy: str = "MlpPolicy"
    allocation_mode: str = "softmax"
    residual_scale: float = 1.0
    cash_logit_bias: float = 0.0
    validation_eval_freq: int = 0


@dataclass(slots=True)
class RewardConfig:
    return_weight: float = 1.0
    turnover_penalty: float = 0.0
    drawdown_penalty: float = 0.0
    volatility_penalty: float = 0.0
    constraint_penalty: float = 0.0
    cash_penalty: float = 0.0
    volatility_window: int = 20
    clip_min: float | None = None
    clip_max: float | None = None


@dataclass(slots=True)
class StrategyConfig:
    name: str = "sma_crossover"
    fast_window: int = 10
    slow_window: int = 30
    allow_short: bool = False
    backtest_engine: str = "native"


@dataclass(slots=True)
class ExecutionConfig:
    adapter: str = "mock_vnpy"


@dataclass(slots=True)
class AutomationConfig:
    refresh_data: bool = True
    run_training: bool = True
    generate_orders: bool = True
    output_dir: str = "artifacts/automation"
    as_of_date: str = ""


@dataclass(slots=True)
class DecisionConfig:
    max_positions: int = 20
    cash_weight: float = 0.05
    weighting: str = "softmax"
    current_positions_path: str = ""


@dataclass(slots=True)
class AppConfig:
    app: AppSection
    data: DataConfig
    workflow: WorkflowConfig
    features: FeaturesConfig
    env: EnvConfig
    market: MarketConfig
    rl: RLConfig
    reward: RewardConfig = field(default_factory=RewardConfig)
    train: TrainConfig | None = None
    strategy: StrategyConfig | None = None
    execution: ExecutionConfig = field(default_factory=ExecutionConfig)
    automation: AutomationConfig = field(default_factory=AutomationConfig)
    decision: DecisionConfig = field(default_factory=DecisionConfig)

    @property
    def is_legacy_rl(self) -> bool:
        return self.app.mode == "rl" and self.rl.task_type == "legacy_single_asset"


def _merge_defaults(raw: dict, config_path: Path) -> dict:
    data_section = raw.get("data", {})
    app_section = raw.get("app", {})

    if "mode" not in app_section:
        if "strategy" in raw:
            app_section["mode"] = "rule_based"
        elif "train" in raw:
            app_section["mode"] = "rl"
        else:
            app_section["mode"] = "portfolio"

    app_section.setdefault("market", _infer_market(raw))
    app_section.setdefault("experiment_name", config_path.stem)
    raw["app"] = app_section

    provider_default = "akshare" if app_section["market"] == "cn" else "yfinance"
    data_section.setdefault("provider", provider_default)
    data_section.setdefault("universe", "single_asset" if data_section.get("ticker") else "csi300")
    data_section.setdefault("symbols", [])
    data_section.setdefault("interval", "1d")
    data_section.setdefault("start_date", "2018-01-01")
    data_section.setdefault("end_date", "2024-12-31")
    data_section.setdefault("lookback_days", None)
    data_section.setdefault("dataset_path", _default_dataset_path(app_section["market"], data_section))
    data_section.setdefault(
        "qlib_data_dir",
        f"data/qlib/{app_section['market']}/{data_section['universe']}",
    )
    raw["data"] = data_section

    raw.setdefault(
        "workflow",
        {
            "train_start": "2018-01-01",
            "train_end": "2022-12-31",
            "valid_start": "2023-01-01",
            "valid_end": "2023-12-31",
            "test_start": "2024-01-01",
            "test_end": "2024-12-31",
            "rebalance_frequency": "daily",
            "benchmark": "000300.SH" if app_section["market"] == "cn" else "SPY",
        },
    )
    raw.setdefault(
        "features",
        {
            "feature_set": "legacy_basic" if data_section.get("train_split") is not None else "alpha158",
        },
    )
    raw.setdefault(
        "env",
        {
            "window_size": 20,
            "initial_cash": 100000,
            "trading_cost_bps": 10,
        },
    )
    market_section = _default_market_config(app_section["market"])
    market_section.update(raw.get("market", {}))
    raw["market"] = market_section
    raw.setdefault("execution", {"adapter": "mock_vnpy"})
    raw.setdefault(
        "automation",
        {
            "refresh_data": True,
            "run_training": True,
            "generate_orders": True,
            "output_dir": "artifacts/automation",
            "as_of_date": "",
        },
    )
    raw.setdefault(
        "decision",
        {
            "max_positions": 20,
            "cash_weight": 0.05,
            "weighting": "softmax",
            "current_positions_path": "",
        },
    )

    if "train" in raw and "rl" not in raw:
        train_section = raw["train"]
        raw["rl"] = {
            "task_type": "legacy_single_asset",
            "algo": train_section.get("algo", "PPO"),
            "total_timesteps": train_section.get("total_timesteps", 20000),
            "learning_rate": train_section.get("learning_rate", 0.0003),
            "seed": train_section.get("seed", 42),
            "candidate_count": 1,
            "include_cash": False,
            "policy": "MlpPolicy",
        }
    else:
        raw.setdefault(
            "rl",
            {
                "task_type": "portfolio_allocation",
                "algo": "PPO",
                "total_timesteps": 20000,
                "learning_rate": 0.0003,
                "seed": 42,
                "candidate_count": 20,
                "include_cash": True,
                "policy": "MlpPolicy",
            },
        )

    reward_section = {
        "return_weight": 1.0,
        "turnover_penalty": 0.0,
        "drawdown_penalty": 0.0,
        "volatility_penalty": 0.0,
        "constraint_penalty": 0.0,
        "cash_penalty": 0.0,
        "volatility_window": 20,
        "clip_min": None,
        "clip_max": None,
    }
    reward_section.update(raw.get("reward", {}))
    raw["reward"] = reward_section

    if "strategy" in raw:
        raw["strategy"].setdefault("backtest_engine", "native")
    return raw


def _default_dataset_path(market: str, data_section: dict) -> str:
    universe = data_section.get("universe", "single_asset")
    ticker = data_section.get("ticker", "")
    interval = _dataset_interval_suffix(data_section.get("interval", "1d"))
    if universe and universe != "single_asset":
        return f"data/processed/{market}/{universe}_{interval}.csv"
    safe_ticker = ticker.replace(".", "_") if ticker else "default"
    return f"data/processed/{market}/{safe_ticker}_{interval}.csv"


def _dataset_interval_suffix(interval: str) -> str:
    normalized = str(interval or "1d").strip().lower()
    if normalized in {"1d", "daily", "day", "d"}:
        return "daily"
    return normalized.replace(":", "").replace(" ", "_")


def _default_market_config(market: str) -> dict:
    if market == "cn":
        return {
            "lot_size": 100,
            "allow_short": False,
            "buy_cost_bps": 8,
            "sell_cost_bps": 8,
            "sell_tax_bps": 10,
            "t_plus_one": True,
            "limit_up_bps": 1000,
            "limit_down_bps": 1000,
            "limit_tolerance_bps": 5,
            "min_liquidity_amount": 0,
        }
    return {
        "lot_size": 1,
        "allow_short": False,
        "buy_cost_bps": 5,
        "sell_cost_bps": 5,
        "sell_tax_bps": 0,
        "t_plus_one": False,
        "limit_up_bps": 0,
        "limit_down_bps": 0,
        "limit_tolerance_bps": 0,
        "min_liquidity_amount": 0,
    }


def _infer_market(raw: dict) -> str:
    data_section = raw.get("data", {})
    provider = data_section.get("provider", "")
    ticker = data_section.get("ticker", "")
    universe = data_section.get("universe", "")
    if provider == "akshare" or universe == "csi300":
        return "cn"
    if ticker.endswith((".SS", ".SZ", ".SH")):
        return "cn"
    return "us"


def load_config(path: str | Path) -> AppConfig:
    config_path = Path(path)
    raw = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
    raw = _merge_defaults(raw, config_path)
    return AppConfig(
        app=AppSection(**raw["app"]),
        data=DataConfig(**raw["data"]),
        workflow=WorkflowConfig(**raw["workflow"]),
        features=FeaturesConfig(**raw["features"]),
        env=EnvConfig(**raw["env"]),
        market=MarketConfig(**raw["market"]),
        rl=RLConfig(**raw["rl"]),
        reward=RewardConfig(**raw["reward"]),
        train=TrainConfig(**raw["train"]) if "train" in raw else None,
        strategy=StrategyConfig(**raw["strategy"]) if "strategy" in raw else None,
        execution=ExecutionConfig(**raw["execution"]),
        automation=AutomationConfig(**raw["automation"]),
        decision=DecisionConfig(**raw["decision"]),
    )
