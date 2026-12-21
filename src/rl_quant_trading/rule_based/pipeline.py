from __future__ import annotations

import json
from pathlib import Path

from rl_quant_trading.common.backtest import backtest_positions
from rl_quant_trading.common.config import load_config
from rl_quant_trading.common.data import load_dataset
from rl_quant_trading.rule_based.backtesting_adapter import run_backtesting_py
from rl_quant_trading.rule_based.strategies import build_signals


def run_from_config(config_path: str | Path) -> dict[str, Path]:
    config = load_config(config_path)
    if config.app.mode != "rule_based":
        raise ValueError("Rule-based pipeline requires app.mode to be 'rule_based'.")
    if config.strategy is None:
        raise ValueError("Rule-based config must include a strategy section.")

    dataset_path = Path(config.data.dataset_path)
    if not dataset_path.exists():
        raise FileNotFoundError(f"Dataset not found at {dataset_path}. Run scripts/download_data.py first.")

    frame = load_dataset(dataset_path)
    signals = build_signals(frame, config.strategy)
    if config.strategy.backtest_engine == "backtesting_py":
        result = run_backtesting_py(
            signals,
            initial_cash=config.env.initial_cash,
            trading_cost_bps=config.env.trading_cost_bps,
        )
    else:
        result = backtest_positions(
            signals,
            position_column="signal",
            initial_cash=config.env.initial_cash,
            trading_cost_bps=config.env.trading_cost_bps,
        )

    output_dir = Path("artifacts/rule_based") / config.app.market / config.app.experiment_name
    output_dir.mkdir(parents=True, exist_ok=True)
    signals_path = output_dir / "signals.csv"
    summary_path = output_dir / "summary.json"
    result.frame.to_csv(signals_path, index=False)
    summary_path.write_text(json.dumps(result.summary, indent=2), encoding="utf-8")
    return {"signals_path": signals_path, "summary_path": summary_path}
