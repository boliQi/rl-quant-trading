import json
import os
import shutil
from pathlib import Path

import numpy as np
import pandas as pd

from rl_quant_trading.common.data import build_features
from rl_quant_trading.rl.training import TabularQPolicy, train_from_config


def _make_single_asset_dataset() -> pd.DataFrame:
    dates = pd.date_range("2024-01-01", periods=60, freq="D")
    close = 20 + np.sin(np.arange(60) / 4) + np.arange(60) * 0.05
    frame = pd.DataFrame(
        {
            "Date": dates,
            "Open": close,
            "High": close + 0.5,
            "Low": close - 0.5,
            "Close": close,
            "Volume": [10000] * 60,
        }
    )
    return build_features(frame, "legacy_basic")


def test_train_from_config_runs_dependency_light_q_learning() -> None:
    runtime_dir = Path("tests_runtime_q_learning")
    shutil.rmtree(runtime_dir, ignore_errors=True)
    runtime_dir.mkdir(parents=True, exist_ok=True)
    original_cwd = Path.cwd()

    try:
        dataset_path = (runtime_dir / "single_asset.csv").resolve()
        config_path = (runtime_dir / "q_learning.yaml").resolve()
        _make_single_asset_dataset().to_csv(dataset_path, index=False)
        config_path.write_text(
            "\n".join(
                [
                    "app:",
                    "  mode: rl",
                    "  market: us",
                    "  experiment_name: q_learning_test",
                    "data:",
                    "  ticker: TEST",
                    "  train_split: 0.7",
                    f"  dataset_path: {dataset_path.as_posix()}",
                    "env:",
                    "  window_size: 5",
                    "  initial_cash: 10000",
                    "  trading_cost_bps: 0",
                    "train:",
                    "  algo: QLEARNING",
                    "  total_timesteps: 80",
                    "  learning_rate: 0.4",
                    "  seed: 7",
                ]
            ),
            encoding="utf-8",
        )

        os.chdir(runtime_dir)
        model_path = train_from_config(config_path)
        metadata_path = Path("artifacts/legacy_rl/us/q_learning_test/metadata.json")
        trades_path = Path("artifacts/legacy_rl/us/q_learning_test/eval_trades.csv")
        summary_path = Path("artifacts/legacy_rl/us/q_learning_test/eval_summary.json")

        policy = TabularQPolicy.from_dict(json.loads(model_path.read_text(encoding="utf-8")))
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        summary = json.loads(summary_path.read_text(encoding="utf-8"))
        trades = pd.read_csv(trades_path)

        assert policy.q_table
        assert metadata["algo"] == "QLEARNING"
        assert metadata["pipeline"] == "legacy_single_asset"
        assert metadata["model_path"].endswith("q_learning_policy.json")
        assert "total_return" in summary
        assert not trades.empty
        assert set(trades["action_name"]).issubset({"hold", "buy", "sell"})
    finally:
        os.chdir(original_cwd)
        shutil.rmtree(runtime_dir, ignore_errors=True)
