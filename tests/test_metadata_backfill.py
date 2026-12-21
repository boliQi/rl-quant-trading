import json
import os
import shutil
from pathlib import Path

import pandas as pd

from rl_quant_trading.common.data import build_features
from rl_quant_trading.metadata import backfill_experiment_metadata


def _make_portfolio_dataset() -> pd.DataFrame:
    dates = pd.date_range("2024-01-01", periods=8, freq="D")
    rows = []
    for symbol in ["AAA", "BBB"]:
        for offset, date in enumerate(dates):
            close = 10.0 + offset
            rows.append(
                {
                    "Date": date,
                    "Symbol": symbol,
                    "Open": close,
                    "High": close + 0.5,
                    "Low": close - 0.5,
                    "Close": close,
                    "Volume": 1000,
                }
            )
    return build_features(pd.DataFrame(rows), "alpha158")


def test_backfill_portfolio_metadata_adds_coverage_without_retraining() -> None:
    runtime_dir = Path("tests_runtime_metadata_backfill")
    shutil.rmtree(runtime_dir, ignore_errors=True)
    runtime_dir.mkdir(parents=True, exist_ok=True)
    original_cwd = Path.cwd()

    try:
        dataset_path = (runtime_dir / "dataset.csv").resolve()
        config_path = (runtime_dir / "portfolio.yaml").resolve()
        qlib_dir = (runtime_dir / "qlib").resolve()
        _make_portfolio_dataset().to_csv(dataset_path, index=False)
        config_path.write_text(
            "\n".join(
                [
                    "app:",
                    "  mode: portfolio",
                    "  market: cn",
                    "  experiment_name: backfill_test",
                    "data:",
                    "  provider: yfinance",
                    "  universe: csi300",
                    f"  dataset_path: {dataset_path.as_posix()}",
                    f"  qlib_data_dir: {qlib_dir.as_posix()}",
                    "workflow:",
                    "  train_start: 2024-01-01",
                    "  train_end: 2024-01-04",
                    "  valid_start: 2024-01-05",
                    "  valid_end: 2024-01-06",
                    "  test_start: 2024-01-07",
                    "  test_end: 2024-01-08",
                    "features:",
                    "  feature_set: alpha158",
                    "rl:",
                    "  algo: PPO",
                    "  task_type: portfolio_allocation",
                    "  candidate_count: 2",
                ]
            ),
            encoding="utf-8",
        )

        os.chdir(runtime_dir)
        metadata_path = Path("artifacts/portfolio/cn/backfill_test/workflow_metadata.json")
        metadata_path.parent.mkdir(parents=True, exist_ok=True)
        metadata_path.write_text(json.dumps({"rl": {"status": "trained"}}), encoding="utf-8")

        outputs = backfill_experiment_metadata(config_path)
        metadata = json.loads(outputs["metadata_path"].read_text(encoding="utf-8"))

        assert metadata["rl"]["status"] == "trained"
        assert metadata["data_coverage"]["symbol_count"] == 2
        assert metadata["data_coverage"]["calendar_count"] == 8
        assert metadata["segment_coverage"]["train"]["calendar_count"] == 4
        assert metadata["segment_coverage"]["test"]["coverage_ratio"] == 1.0
    finally:
        os.chdir(original_cwd)
        shutil.rmtree(runtime_dir, ignore_errors=True)
