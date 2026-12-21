import numpy as np
import pandas as pd

from rl_quant_trading.common.config import (
    AppConfig,
    AppSection,
    DataConfig,
    EnvConfig,
    FeaturesConfig,
    MarketConfig,
    RLConfig,
    WorkflowConfig,
)
from rl_quant_trading.common.data import FEATURE_COLUMNS
from rl_quant_trading.rl.training import evaluate_policy


class BuyAndHoldModel:
    def __init__(self) -> None:
        self._calls = 0

    def predict(self, observation, deterministic: bool = True):
        self._calls += 1
        action = 1 if self._calls == 1 else 0
        return np.array([action]), None


def _make_legacy_frame() -> pd.DataFrame:
    dates = pd.date_range("2024-01-01", periods=30, freq="D")
    close = np.linspace(10.0, 20.0, len(dates))
    frame = pd.DataFrame({"Date": dates, "Close": close})
    frame["return_1d"] = frame["Close"].pct_change().fillna(0.0)
    frame["return_5d"] = frame["Close"].pct_change(5).fillna(0.0)
    frame["ma_fast_ratio"] = frame["Close"] / frame["Close"].rolling(5, min_periods=1).mean() - 1.0
    frame["ma_slow_ratio"] = frame["Close"] / frame["Close"].rolling(20, min_periods=1).mean() - 1.0
    frame["volume_zscore"] = 0.0
    return frame


def _make_config() -> AppConfig:
    return AppConfig(
        app=AppSection(mode="rl", market="us", experiment_name="legacy_eval_test"),
        data=DataConfig(ticker="TEST", train_split=0.8, dataset_path="unused.csv"),
        workflow=WorkflowConfig(),
        features=FeaturesConfig(feature_set="legacy_basic"),
        env=EnvConfig(window_size=5, initial_cash=1000, trading_cost_bps=0),
        market=MarketConfig(lot_size=1),
        rl=RLConfig(task_type="legacy_single_asset", candidate_count=1, include_cash=False),
    )


def test_evaluate_policy_exports_single_asset_returns_and_actions() -> None:
    trades, summary = evaluate_policy(BuyAndHoldModel(), _make_legacy_frame(), _make_config())

    assert not trades.empty
    assert set(FEATURE_COLUMNS).issubset(_make_legacy_frame().columns)
    assert trades.iloc[0]["action_name"] == "buy"
    assert trades["portfolio_value"].iloc[-1] > trades["portfolio_value"].iloc[0]
    assert summary["total_return"] > 0.0
    assert summary["benchmark_return"] > 0.0
    assert "max_drawdown" in summary
    assert summary["turnover"] >= 1.0
