from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

TRADING_DAYS_PER_YEAR = 252


@dataclass(slots=True)
class BacktestResult:
    frame: pd.DataFrame
    summary: dict[str, float]


def _max_drawdown(equity_curve: pd.Series) -> float:
    running_max = equity_curve.cummax()
    drawdown = equity_curve / running_max - 1.0
    return float(drawdown.min())


def backtest_positions(
    frame: pd.DataFrame,
    *,
    position_column: str,
    initial_cash: float,
    trading_cost_bps: float,
) -> BacktestResult:
    result = frame.copy().sort_values("Date").reset_index(drop=True)
    result["asset_return"] = result["Close"].pct_change().fillna(0.0)
    result["position"] = result[position_column].shift(1).fillna(0.0).astype(float)
    result["position_shifted"] = result["position"].shift(1).fillna(0.0)
    result["turnover"] = result["position"].diff().abs().fillna(result["position"].abs())
    cost_rate = float(trading_cost_bps) / 10_000
    fill_price = result["Open"] if "Open" in result else result["Close"]
    overnight = (fill_price / result["Close"].shift(1) - 1).fillna(0.0)
    intraday = result["Close"] / fill_price - 1
    result["strategy_return"] = (
        (1 + result["position_shifted"] * overnight) * (1 + result["position"] * intraday) - 1
    )
    result["strategy_return"] -= result["turnover"] * cost_rate
    result["equity_curve"] = float(initial_cash) * (1.0 + result["strategy_return"]).cumprod()
    result["benchmark_curve"] = float(initial_cash) * (1.0 + result["asset_return"]).cumprod()

    total_return = float(result["equity_curve"].iloc[-1] / initial_cash - 1.0)
    benchmark_return = float(result["benchmark_curve"].iloc[-1] / initial_cash - 1.0)
    periods = max(len(result) - 1, 1)
    annual_return = float((1.0 + total_return) ** (TRADING_DAYS_PER_YEAR / periods) - 1.0)
    returns = result["strategy_return"].iloc[1:]
    volatility = float(returns.std(ddof=0) * (TRADING_DAYS_PER_YEAR ** 0.5)) if len(returns) else 0.0
    sharpe = returns.mean() * TRADING_DAYS_PER_YEAR / volatility if volatility > 0 else 0.0

    summary = {
        "total_return": total_return,
        "benchmark_return": benchmark_return,
        "annual_return": annual_return,
        "volatility": volatility,
        "sharpe": float(sharpe),
        "max_drawdown": _max_drawdown(result["equity_curve"]),
        "final_equity": float(result["equity_curve"].iloc[-1]),
    }
    return BacktestResult(frame=result, summary=summary)
