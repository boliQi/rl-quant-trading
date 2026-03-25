from __future__ import annotations

import pandas as pd

from rl_quant_trading.common.config import StrategyConfig
from rl_quant_trading.common.data import validate_columns


def sma_crossover(frame: pd.DataFrame, strategy: StrategyConfig) -> pd.DataFrame:
    if strategy.fast_window >= strategy.slow_window:
        raise ValueError("fast_window must be smaller than slow_window.")

    result = frame.copy().sort_values("Date").reset_index(drop=True)
    validate_columns(result, ["Date", "Close"])
    result["ma_fast"] = result["Close"].rolling(strategy.fast_window).mean()
    result["ma_slow"] = result["Close"].rolling(strategy.slow_window).mean()
    result["signal"] = 0.0
    result.loc[result["ma_fast"] > result["ma_slow"], "signal"] = 1.0
    if strategy.allow_short:
        result.loc[result["ma_fast"] < result["ma_slow"], "signal"] = -1.0
    result["signal"] = result["signal"].fillna(0.0)
    return result


def build_signals(frame: pd.DataFrame, strategy: StrategyConfig) -> pd.DataFrame:
    if strategy.name == "sma_crossover":
        return sma_crossover(frame, strategy)
    raise ValueError(f"Unsupported rule-based strategy: {strategy.name}")
