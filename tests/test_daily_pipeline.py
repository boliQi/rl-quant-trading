import json
import os
import shutil
from pathlib import Path

import pandas as pd

from rl_quant_trading.automation.daily_pipeline import run_daily_pipeline
from rl_quant_trading.common.data import build_features


def _make_portfolio_dataset() -> pd.DataFrame:
    dates = pd.date_range("2024-01-01", periods=24, freq="D")
    rows = []
    for symbol_index, symbol in enumerate(["AAA", "BBB", "CCC"]):
        base_price = 10 + symbol_index * 4
        for offset, date in enumerate(dates):
            close = base_price + offset * (0.4 + symbol_index * 0.1)
            rows.append(
                {
                    "Date": date,
                    "Symbol": symbol,
                    "Open": close * 0.99,
                    "High": close * 1.01,
                    "Low": close * 0.98,
                    "Close": close,
                    "Volume": 100000 + symbol_index * 1000 + offset,
                }
            )
    return build_features(pd.DataFrame(rows), "alpha158")


def test_daily_pipeline_writes_rebalance_artifacts() -> None:
    runtime_dir = Path("tests_runtime_daily_pipeline")
    shutil.rmtree(runtime_dir, ignore_errors=True)
    runtime_dir.mkdir(parents=True, exist_ok=True)

    dataset_path = (runtime_dir / "portfolio_dataset.csv").resolve()
    config_path = (runtime_dir / "daily.yaml").resolve()
    original_cwd = Path.cwd()

    try:
        _make_portfolio_dataset().to_csv(dataset_path, index=False)
        config_path.write_text(
            "\n".join(
                [
                    "app:",
                    "  mode: portfolio",
                    "  market: cn",
                    "  experiment_name: daily_pipeline_test",
                    "data:",
                    "  provider: akshare",
                    "  universe: csi300",
                    "  symbols: [AAA, BBB, CCC]",
                    "  start_date: auto",
                    "  end_date: today",
                    "  lookback_days: 90",
                    f"  dataset_path: {dataset_path.as_posix()}",
                    f"  qlib_data_dir: {(runtime_dir / 'qlib').resolve().as_posix()}",
                    "workflow:",
                    "  train_start: 2024-01-01",
                    "  train_end: 2024-01-12",
                    "  valid_start: 2024-01-13",
                    "  valid_end: 2024-01-18",
                    "  test_start: 2024-01-19",
                    "  test_end: 2024-01-24",
                    "  benchmark: 000300.SH",
                    "features:",
                    "  feature_set: alpha158",
                    "env:",
                    "  initial_cash: 100000",
                    "  window_size: 20",
                    "  trading_cost_bps: 10",
                    "market:",
                    "  lot_size: 100",
                    "  allow_short: false",
                    "  buy_cost_bps: 8",
                    "  sell_cost_bps: 8",
                    "  sell_tax_bps: 10",
                    "rl:",
                    "  task_type: portfolio_allocation",
                    "  algo: PPO",
                    "  total_timesteps: 16",
                    "  learning_rate: 0.0003",
                    "  seed: 42",
                    "  candidate_count: 2",
                    "  include_cash: true",
                    "  policy: MlpPolicy",
                    "automation:",
                    "  refresh_data: false",
                    "  run_training: false",
                    "  generate_orders: true",
                    "  output_dir: artifacts/automation",
                    "decision:",
                    "  max_positions: 2",
                    "  cash_weight: 0.1",
                    "  weighting: equal",
                    "  current_positions_path: ''",
                    "execution:",
                    "  adapter: mock_vnpy",
                ]
            ),
            encoding="utf-8",
        )

        os.chdir(runtime_dir)
        outputs = run_daily_pipeline(config_path, as_of_date="2024-01-24", skip_download=True, skip_training=True)

        assert outputs["scores_path"].exists()
        assert outputs["target_allocation_path"].exists()
        assert outputs["orders_path"].exists()
        assert outputs["blocked_orders_path"].exists()
        assert outputs["summary_path"].exists()

        allocation = json.loads(outputs["target_allocation_path"].read_text(encoding="utf-8"))
        assert allocation["cash_weight"] == 0.1
        assert len(allocation["weights"]) == 2
    finally:
        os.chdir(original_cwd)
        shutil.rmtree(runtime_dir, ignore_errors=True)
