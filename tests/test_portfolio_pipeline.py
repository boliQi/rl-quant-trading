import json
import os
import shutil
from pathlib import Path

import pandas as pd
import pytest

from rl_quant_trading.common.data import build_features
from rl_quant_trading.common.config import load_config
from rl_quant_trading.portfolio import pipeline as portfolio_pipeline
from rl_quant_trading.portfolio.audit import audit_portfolio_run
from rl_quant_trading.portfolio.pipeline import run_portfolio_research, validation_selection_score


def _make_dataset() -> pd.DataFrame:
    dates = pd.date_range("2024-01-01", periods=20, freq="D")
    rows = []
    for symbol_index, symbol in enumerate(["AAA", "BBB", "CCC"]):
        base_price = 10 + symbol_index * 3
        for offset, date in enumerate(dates):
            close = base_price + offset * (0.5 + symbol_index * 0.1)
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


def test_shipped_intraday_configs_rebalance_once_per_bar() -> None:
    for path in (
        "configs/automation/cn_intraday_rebalance.yaml",
        "configs/portfolio/cn_a_share_intraday_sample_ppo.yaml",
        "configs/portfolio/cn_a_share_intraday_yfinance_sample_ppo.yaml",
    ):
        config = load_config(Path(path))
        assert config.data.interval == "30m"
        assert portfolio_pipeline._rebalance_interval(config) == 1


def test_validation_selection_score_uses_only_validation_metrics() -> None:
    score = validation_selection_score(
        {
            "total_return": 0.25,
            "sharpe": 1.0,
            "max_drawdown": -0.2,
            "turnover": 50.0,
            "blocked_trade_count": 20.0,
        }
    )
    assert score == 0.29


def test_validation_checkpoint_callback_keeps_best_validation_model(tmp_path, monkeypatch) -> None:
    class FakeBaseCallback:
        def __init__(self, verbose: int = 0) -> None:
            self.verbose = verbose
            self.num_timesteps = 0
            self.model = None

    class FakeModel:
        def save(self, path: str) -> None:
            Path(f"{path}.zip").write_text("checkpoint", encoding="utf-8")

    summaries = iter(
        [
            {"total_return": 0.20, "sharpe": 1.0, "max_drawdown": -0.1},
            {"total_return": 0.10, "sharpe": 0.5, "max_drawdown": -0.2},
        ]
    )
    monkeypatch.setattr(
        portfolio_pipeline,
        "evaluate_rl_policy",
        lambda model, panel, config: (next(summaries), pd.DataFrame()),
    )
    config = load_config(Path("configs/portfolio/cn_csi300_ppo.yaml"))
    config.rl.validation_eval_freq = 5
    callback = portfolio_pipeline._build_validation_checkpoint_callback(
        FakeBaseCallback,
        object(),
        config,
        tmp_path,
    )
    callback.model = FakeModel()

    callback.num_timesteps = 5
    assert callback._on_step()
    callback.num_timesteps = 10
    assert callback._on_step()

    selection = callback.selection_metadata()
    assert selection["selected_timestep"] == 5
    assert len(selection["evaluations"]) == 2
    assert callback.best_checkpoint_path.with_suffix(".zip").exists()


def test_portfolio_pipeline_writes_bundle_and_baselines() -> None:
    runtime_dir = Path("tests_runtime_portfolio")
    shutil.rmtree(runtime_dir, ignore_errors=True)
    runtime_dir.mkdir(parents=True, exist_ok=True)

    dataset_path = (runtime_dir / "portfolio_dataset.csv").resolve()
    config_path = (runtime_dir / "portfolio.yaml").resolve()
    qlib_dir = (runtime_dir / "qlib_bundle").resolve()
    original_cwd = Path.cwd()

    try:
        _make_dataset().to_csv(dataset_path, index=False)
        config_path.write_text(
            "\n".join(
                [
                    "app:",
                    "  mode: portfolio",
                    "  market: cn",
                    "  experiment_name: test_portfolio_pipeline",
                    "data:",
                    "  provider: akshare",
                    "  universe: csi300",
                    "  symbols: [AAA, BBB, CCC]",
                    "  start_date: 2024-01-01",
                    "  end_date: 2024-01-20",
                    f"  dataset_path: {dataset_path.as_posix()}",
                    f"  qlib_data_dir: {qlib_dir.as_posix()}",
                    "workflow:",
                    "  train_start: 2024-01-01",
                    "  train_end: 2024-01-10",
                    "  valid_start: 2024-01-11",
                    "  valid_end: 2024-01-15",
                    "  test_start: 2024-01-16",
                    "  test_end: 2024-01-20",
                    "  rebalance_frequency: daily",
                    "  benchmark: universe_mean",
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
                    "  total_timesteps: 1000",
                    "  learning_rate: 0.0003",
                    "  seed: 42",
                    "  candidate_count: 2",
                    "  include_cash: true",
                    "  policy: MlpPolicy",
                    "execution:",
                    "  adapter: mock_vnpy",
                ]
            ),
            encoding="utf-8",
        )

        os.chdir(runtime_dir)
        outputs = run_portfolio_research(config_path)
        assert outputs["scores_path"].exists()
        assert outputs["baseline_path"].exists()
        assert outputs["metadata_path"].exists()
        assert outputs["qlib_bundle_path"].exists()
        assert (Path(outputs["qlib_bundle_path"]) / "metadata.json").exists()

        metadata = json.loads(outputs["metadata_path"].read_text(encoding="utf-8"))
        assert metadata["score_backend"]["backend"] in {"heuristic", "lightgbm"}
        assert metadata["reward"]["return_weight"] == 1.0
        assert metadata["data_coverage"]["symbol_count"] == 3
        assert metadata["data_coverage"]["calendar_count"] == 20
        assert metadata["data_coverage"]["coverage_ratio"] == 1.0
        assert metadata["segment_coverage"]["train"]["calendar_count"] == 10
        assert metadata["rl"]["status"] in {"trained", "skipped_missing_dependency"}
        if metadata["rl"]["status"] == "trained":
            report = audit_portfolio_run(config_path)
            assert report["return_periods"] == 4
            assert report["max_equity_error"] < 1e-6
            trades = pd.read_csv(outputs["rl_test_path"])
            trades.loc[0, "strategy_return"] += 0.01
            trades.to_csv(outputs["rl_test_path"], index=False)
            with pytest.raises(ValueError, match="strategy_return"):
                audit_portfolio_run(config_path)
        replay = run_portfolio_research(config_path, as_of="2024-01-19T14:00:00", baselines_only=True)
        assert replay["scores_path"] != outputs["scores_path"]
        assert pd.read_csv(replay["scores_path"]).Date.max() == "2024-01-18"
        assert len(pd.read_csv(replay["baseline_path"])) == 2
        assert "model_path" not in replay
        with pytest.raises(ValueError, match="visible bars in test"):
            run_portfolio_research(config_path, as_of="2024-01-16")
    finally:
        os.chdir(original_cwd)
        shutil.rmtree(runtime_dir, ignore_errors=True)
        shutil.rmtree(Path("artifacts") / "portfolio" / "cn" / "test_portfolio_pipeline", ignore_errors=True)
