import json
import os
import shutil
from pathlib import Path

import pandas as pd

from rl_quant_trading.rule_based.pipeline import run_from_config


def test_rule_based_pipeline_writes_outputs() -> None:
    runtime_dir = Path("tests_runtime")
    shutil.rmtree(runtime_dir, ignore_errors=True)
    runtime_dir.mkdir(parents=True, exist_ok=True)

    dataset_path = (runtime_dir / "dataset.csv").resolve()
    config_path = (runtime_dir / "rule_based.yaml").resolve()
    original_cwd = Path.cwd()

    try:
        pd.DataFrame(
            {
                "Date": pd.date_range("2024-01-01", periods=80, freq="D"),
                "Close": list(range(100, 140)) + list(range(140, 100, -1)),
                "Open": list(range(100, 140)) + list(range(140, 100, -1)),
                "High": list(range(101, 141)) + list(range(141, 101, -1)),
                "Low": list(range(99, 139)) + list(range(139, 99, -1)),
                "Volume": [1000] * 80,
            }
        ).to_csv(dataset_path, index=False)

        config_path.write_text(
            "\n".join(
                [
                    "app:",
                    "  mode: rule_based",
                    "  market: us",
                    "  experiment_name: pipeline_test",
                    "data:",
                    "  provider: yfinance",
                    "  ticker: TEST",
                    "  universe: single_asset",
                    "  start_date: 2024-01-01",
                    "  end_date: 2024-03-20",
                    "  train_split: 0.8",
                    f"  dataset_path: {dataset_path.as_posix()}",
                    "features:",
                    "  feature_set: legacy_basic",
                    "env:",
                    "  window_size: 20",
                    "  initial_cash: 100000",
                    "  trading_cost_bps: 10",
                    "strategy:",
                    "  name: sma_crossover",
                    "  fast_window: 5",
                    "  slow_window: 20",
                    "  allow_short: false",
                    "  backtest_engine: native",
                ]
            ),
            encoding="utf-8",
        )

        os.chdir(runtime_dir)
        outputs = run_from_config(config_path)
        assert outputs["signals_path"].exists()
        assert outputs["summary_path"].exists()

        summary = json.loads(outputs["summary_path"].read_text(encoding="utf-8"))
        assert "total_return" in summary
        assert "max_drawdown" in summary
    finally:
        os.chdir(original_cwd)
        shutil.rmtree(runtime_dir, ignore_errors=True)
