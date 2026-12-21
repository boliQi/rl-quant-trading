import json
import shutil
from pathlib import Path

import pandas as pd

from rl_quant_trading.data_expansion import expand_market_dataset
from rl_quant_trading.objective import run_rl_objective_suite


def _fake_symbol_frame(symbol: str, rows: int = 8) -> pd.DataFrame:
    dates = pd.date_range("2024-01-01", periods=rows, freq="D")
    base = 10 + len(symbol)
    return pd.DataFrame(
        {
            "Date": dates,
            "Symbol": symbol,
            "Open": [base + i * 0.1 for i in range(rows)],
            "High": [base + i * 0.1 + 0.2 for i in range(rows)],
            "Low": [base + i * 0.1 - 0.2 for i in range(rows)],
            "Close": [base + i * 0.1 for i in range(rows)],
            "Volume": [10000 + i for i in range(rows)],
        }
    )


def test_expand_market_dataset_writes_coverage_manifest(monkeypatch) -> None:
    runtime_dir = Path("tests_runtime_data_expansion")
    shutil.rmtree(runtime_dir, ignore_errors=True)
    runtime_dir.mkdir(parents=True, exist_ok=True)

    def fake_download_symbol_data(**kwargs):
        if kwargs["symbol"] == "CCC":
            raise ValueError("provider failed")
        return _fake_symbol_frame(kwargs["symbol"])

    monkeypatch.setattr("rl_quant_trading.data_expansion.download_symbol_data", fake_download_symbol_data)

    try:
        dataset_path = (runtime_dir / "expanded.csv").resolve()
        qlib_dir = (runtime_dir / "qlib").resolve()
        config_path = (runtime_dir / "expansion.yaml").resolve()
        config_path.write_text(
            "\n".join(
                [
                    "app:",
                    "  mode: portfolio",
                    "  market: us",
                    "  experiment_name: expansion_unit",
                    "data:",
                    "  provider: yfinance",
                    "  universe: csi300",
                    "  symbols: [AAA, BBB, CCC]",
                    "  interval: 1d",
                    "  start_date: 2024-01-01",
                    "  end_date: 2024-01-08",
                    f"  dataset_path: {dataset_path.as_posix()}",
                    f"  qlib_data_dir: {qlib_dir.as_posix()}",
                    "features:",
                    "  feature_set: legacy_basic",
                    "expansion:",
                    "  min_rows_per_symbol: 5",
                    "  continue_on_error: true",
                    f"  output_dir: {(runtime_dir / 'expansion_artifacts').as_posix()}",
                ]
            ),
            encoding="utf-8",
        )

        outputs = expand_market_dataset(config_path)
        dataset = pd.read_csv(outputs["dataset_path"])
        manifest = json.loads(outputs["manifest_path"].read_text(encoding="utf-8"))

        assert set(dataset["Symbol"]) == {"AAA", "BBB"}
        assert "return_1d" in dataset.columns
        assert manifest["requested_symbol_count"] == 3
        assert manifest["status_counts"]["downloaded"] == 2
        assert manifest["status_counts"]["failed"] == 1
        assert manifest["coverage"]["symbol_count"] == 2
        assert outputs["qlib_data_dir"].exists()
    finally:
        shutil.rmtree(runtime_dir, ignore_errors=True)


def test_expand_market_dataset_reuses_existing_symbols(monkeypatch) -> None:
    runtime_dir = Path("tests_runtime_data_expansion_reuse")
    shutil.rmtree(runtime_dir, ignore_errors=True)
    runtime_dir.mkdir(parents=True, exist_ok=True)
    calls: list[str] = []

    def fake_download_symbol_data(**kwargs):
        calls.append(kwargs["symbol"])
        return _fake_symbol_frame(kwargs["symbol"])

    monkeypatch.setattr("rl_quant_trading.data_expansion.download_symbol_data", fake_download_symbol_data)

    try:
        dataset_path = (runtime_dir / "expanded.csv").resolve()
        existing = _fake_symbol_frame("AAA")
        existing.to_csv(dataset_path, index=False)
        config_path = (runtime_dir / "expansion.yaml").resolve()
        config_path.write_text(
            "\n".join(
                [
                    "app:",
                    "  mode: portfolio",
                    "  market: us",
                    "  experiment_name: expansion_reuse_unit",
                    "data:",
                    "  provider: yfinance",
                    "  universe: csi300",
                    "  symbols: [AAA, BBB]",
                    "  interval: 1d",
                    "  start_date: 2024-01-01",
                    "  end_date: 2024-01-08",
                    f"  dataset_path: {dataset_path.as_posix()}",
                    "features:",
                    "  feature_set: legacy_basic",
                    "expansion:",
                    "  min_rows_per_symbol: 5",
                    "  append_existing: true",
                    "  reuse_existing: true",
                    f"  output_dir: {(runtime_dir / 'expansion_artifacts').as_posix()}",
                ]
            ),
            encoding="utf-8",
        )

        outputs = expand_market_dataset(config_path)
        manifest = json.loads(outputs["manifest_path"].read_text(encoding="utf-8"))
        dataset = pd.read_csv(outputs["dataset_path"])

        assert calls == ["BBB"]
        assert manifest["status_counts"]["reused_existing"] == 1
        assert manifest["status_counts"]["downloaded"] == 1
        assert manifest["reused_symbols"] == ["AAA"]
        assert set(dataset["Symbol"]) == {"AAA", "BBB"}
    finally:
        shutil.rmtree(runtime_dir, ignore_errors=True)


def test_objective_suite_can_run_data_expansion_step(monkeypatch) -> None:
    runtime_dir = Path("tests_runtime_objective_data_expansion")
    shutil.rmtree(runtime_dir, ignore_errors=True)
    runtime_dir.mkdir(parents=True, exist_ok=True)

    def fake_download_symbol_data(**kwargs):
        return _fake_symbol_frame(kwargs["symbol"], rows=12)

    monkeypatch.setattr("rl_quant_trading.data_expansion.download_symbol_data", fake_download_symbol_data)

    try:
        artifacts_dir = (runtime_dir / "artifacts").resolve()
        expansion_config = (runtime_dir / "expansion.yaml").resolve()
        suite_config = (runtime_dir / "suite.yaml").resolve()
        expansion_config.write_text(
            "\n".join(
                [
                    "app:",
                    "  mode: portfolio",
                    "  market: us",
                    "  experiment_name: suite_expansion",
                    "data:",
                    "  provider: yfinance",
                    "  universe: csi300",
                    "  symbols: [AAA, BBB, CCC]",
                    "  start_date: 2024-01-01",
                    "  end_date: 2024-01-12",
                    f"  dataset_path: {(runtime_dir / 'expanded.csv').as_posix()}",
                    "features:",
                    "  feature_set: legacy_basic",
                    "expansion:",
                    "  min_rows_per_symbol: 5",
                    f"  output_dir: {(artifacts_dir / 'data_expansion' / 'us' / 'suite_expansion').as_posix()}",
                ]
            ),
            encoding="utf-8",
        )
        suite_config.write_text(
            "\n".join(
                [
                    f"artifacts_dir: {artifacts_dir.as_posix()}",
                    f"output_dir: {(runtime_dir / 'objective').as_posix()}",
                    "targets:",
                    "  symbol_count: 4",
                    "  calendar_count: 20",
                    "run:",
                    "  data_expansions: true",
                    "  single_asset_sweeps: false",
                    "  portfolio_reward_sweeps: false",
                    "  leaderboard: true",
                    "data_expansions:",
                    f"  - {expansion_config.as_posix()}",
                ]
            ),
            encoding="utf-8",
        )

        outputs = run_rl_objective_suite(suite_config)
        summary = json.loads(outputs["summary_path"].read_text(encoding="utf-8"))
        report = json.loads(outputs["report_path"].read_text(encoding="utf-8"))

        assert summary["steps"][0]["step"] == "data_expansion"
        assert summary["steps"][0]["status"] == "ok"
        assert report["data_expansions"][0]["coverage_symbol_count"] == 3
        assert report["best_expanded_data"]["coverage_calendar_count"] == 12
    finally:
        shutil.rmtree(runtime_dir, ignore_errors=True)
