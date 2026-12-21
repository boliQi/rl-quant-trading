from __future__ import annotations

import pandas as pd

from rl_quant_trading.common.backtest import BacktestResult


def run_backtesting_py(
    frame: pd.DataFrame,
    *,
    initial_cash: float,
    trading_cost_bps: float,
) -> BacktestResult:
    try:
        from backtesting import Backtest, Strategy
    except ImportError as exc:
        raise ImportError("backtesting.py is required when strategy.backtest_engine='backtesting_py'.") from exc

    dataset = frame.copy().sort_values("Date").reset_index(drop=True)
    if "Open" not in dataset.columns:
        dataset["Open"] = dataset["Close"]
    if "High" not in dataset.columns:
        dataset["High"] = dataset["Close"]
    if "Low" not in dataset.columns:
        dataset["Low"] = dataset["Close"]
    if "Volume" not in dataset.columns:
        dataset["Volume"] = 0.0
    dataset["Signal"] = dataset["signal"].fillna(0.0).astype(float)
    dataset = dataset.set_index("Date")

    class SignalStrategy(Strategy):
        def init(self) -> None:
            pass

        def next(self) -> None:
            signal = float(self.data.Signal[-1])
            if signal > 0:
                if self.position.is_short:
                    self.position.close()
                if not self.position.is_long:
                    self.buy()
            elif signal < 0:
                if self.position.is_long:
                    self.position.close()
                if not self.position.is_short:
                    self.sell()
            elif self.position:
                self.position.close()

    backtest = Backtest(
        dataset,
        SignalStrategy,
        cash=float(initial_cash),
        commission=float(trading_cost_bps) / 10_000,
        exclusive_orders=True,
        trade_on_close=False,
    )
    stats = backtest.run()
    equity_curve = stats.get("_equity_curve")
    result_frame = dataset.reset_index()
    if isinstance(equity_curve, pd.DataFrame) and "Equity" in equity_curve.columns:
        result_frame["equity_curve"] = equity_curve["Equity"].to_numpy()
    summary = {
        "total_return": float(stats.get("Return [%]", 0.0) / 100.0),
        "benchmark_return": float(stats.get("Buy & Hold Return [%]", 0.0) / 100.0),
        "annual_return": float(stats.get("Return (Ann.) [%]", 0.0) / 100.0),
        "volatility": float(stats.get("Volatility (Ann.) [%]", 0.0) / 100.0),
        "sharpe": float(stats.get("Sharpe Ratio", 0.0)),
        "max_drawdown": float(stats.get("Max. Drawdown [%]", 0.0) / 100.0),
        "final_equity": float(stats.get("Equity Final [$]", initial_cash)),
    }
    return BacktestResult(frame=result_frame, summary=summary)
