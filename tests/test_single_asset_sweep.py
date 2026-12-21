import json
import os
import shutil
from pathlib import Path

import numpy as np
import pandas as pd

from rl_quant_trading.common.data import build_features
from rl_quant_trading.rl.single_asset_sweep import run_single_asset_q_learning_sweep


def _make_multi_symbol_dataset() -> pd.DataFrame:
    dates = pd.date_range("2024-01-01", periods=50, freq="D")
    rows = []
    for symbol_index, symbol in enumerate(["AAA", "BBB"]):
        close = 10 + symbol_index + np.arange(len(dates)) * (0.05 + symbol_index * 0.01)
        for date, price in zip(dates, close):
            rows.append(
                {
                    "Date": date,
                    "Symbol": symbol,
                    "Open": price,
                    "High": price + 0.2,
                    "Low": price - 0.2,
                    "Close": price,
                    "Volume": 10000,
                }
            )
    return build_features(pd.DataFrame(rows), "alpha158")


def test_single_asset_q_learning_sweep_writes_per_symbol_artifacts() -> None:
    runtime_dir = Path("tests_runtime_single_asset_sweep")
    shutil.rmtree(runtime_dir, ignore_errors=True)
    runtime_dir.mkdir(parents=True, exist_ok=True)
    original_cwd = Path.cwd()

    try:
        dataset_path = (runtime_dir / "multi_symbol.csv").resolve()
        config_path = (runtime_dir / "sweep.yaml").resolve()
        _make_multi_symbol_dataset().to_csv(dataset_path, index=False)
        config_path.write_text(
            "\n".join(
                [
                    "app:",
                    "  mode: rl",
                    "  market: us",
                    "  experiment_name: unit_q_sweep",
                    "data:",
                    "  provider: csv",
                    f"  dataset_path: {dataset_path.as_posix()}",
                    "  train_split: 0.7",
                    "  symbols: [AAA, BBB]",
                    "env:",
                    "  window_size: 5",
                    "  initial_cash: 10000",
                    "  trading_cost_bps: 0",
                    "train:",
                    "  algo: QLEARNING",
                    "  total_timesteps: 50",
                    "  learning_rate: 0.3",
                    "  seed: 3",
                    "sweep:",
                    "  min_rows: 30",
                    "  reuse_existing: true",
                    "  walk_forward:",
                    "    enabled: true",
                    "    train_rows: 25",
                    "    eval_rows: 10",
                    "    step_rows: 10",
                    "    min_folds: 2",
                ]
            ),
            encoding="utf-8",
        )

        os.chdir(runtime_dir)
        outputs = run_single_asset_q_learning_sweep(config_path)
        results = pd.read_csv(outputs["results_path"], float_precision="round_trip")
        summary = json.loads(outputs["summary_path"].read_text(encoding="utf-8"))

        assert set(results["symbol"]) == {"AAA", "BBB"}
        assert set(results["status"]) == {"trained"}
        assert set(results["reused_existing"]) == {False}
        assert set(results["walk_forward_status"]) == {"ok"}
        assert int(results["walk_forward_fold_count"].min()) >= 2
        assert "walk_forward_score" in results.columns
        assert "selection_score" in results.columns
        assert summary["trained_count"] == 2
        assert summary["available_symbol_count"] == 2
        assert summary["eligible_symbol_count"] == 2
        assert summary["skipped_insufficient_rows_count"] == 0
        assert summary["failed_count"] == 0
        assert summary["walk_forward"]["enabled"] is True
        assert "selection_score_weights" in summary
        assert summary["reused_count"] == 0
        assert summary["best"]["selection_score"] == results.iloc[0]["selection_score"]
        for experiment_name in results["experiment_name"]:
            assert (Path("artifacts/legacy_rl/us") / experiment_name / "metadata.json").exists()
            assert (Path("artifacts/legacy_rl/us") / experiment_name / "eval_trades.csv").exists()
            assert (Path("artifacts/legacy_rl/us") / experiment_name / "walk_forward_folds.csv").exists()

        outputs = run_single_asset_q_learning_sweep(config_path)
        reused_results = pd.read_csv(outputs["results_path"])
        reused_summary = json.loads(outputs["summary_path"].read_text(encoding="utf-8"))

        assert set(reused_results["status"]) == {"trained"}
        assert set(reused_results["reused_existing"]) == {True}
        assert reused_summary["trained_count"] == 2
        assert reused_summary["reused_count"] == 2
    finally:
        os.chdir(original_cwd)
        shutil.rmtree(runtime_dir, ignore_errors=True)
