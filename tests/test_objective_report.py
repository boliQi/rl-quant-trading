import json
import shutil
from pathlib import Path

import pandas as pd

from rl_quant_trading.objective import build_rl_objective_report, run_rl_objective_suite


def test_rl_objective_report_summarizes_best_runs_and_gaps() -> None:
    runtime_dir = Path("tests_runtime_objective_report")
    shutil.rmtree(runtime_dir, ignore_errors=True)
    artifacts_dir = runtime_dir / "artifacts"
    portfolio_dir = artifacts_dir / "portfolio" / "cn" / "portfolio_run"
    legacy_dir = artifacts_dir / "legacy_rl" / "us" / "single_asset_run"
    portfolio_dir.mkdir(parents=True, exist_ok=True)
    legacy_dir.mkdir(parents=True, exist_ok=True)

    try:
        (portfolio_dir / "workflow_metadata.json").write_text(
            json.dumps(
                {
                    "rl": {
                        "status": "trained",
                        "algo": "PPO",
                        "task_type": "portfolio_allocation",
                        "candidate_count": 20,
                    },
                    "data_coverage": {
                        "row_count": 4000,
                        "symbol_count": 20,
                        "calendar_count": 200,
                        "start_date": "2024-01-01",
                        "end_date": "2024-10-31",
                        "coverage_ratio": 1.0,
                    },
                }
            ),
            encoding="utf-8",
        )
        (portfolio_dir / "rl_summary.json").write_text(
            json.dumps(
                {
                    "test": {
                        "total_return": 0.08,
                        "benchmark_return": 0.03,
                        "sharpe": 1.0,
                        "max_drawdown": -0.02,
                        "turnover": 1.0,
                    }
                }
            ),
            encoding="utf-8",
        )
        pd.DataFrame(
            {
                "Date": pd.to_datetime(["2024-08-31", "2024-09-30", "2024-10-31"]),
                "strategy_return": [0.02, 0.01, 0.03],
            }
        ).to_csv(portfolio_dir / "rl_test_returns.csv", index=False)
        walk_forward_dir = artifacts_dir / "portfolio" / "cn" / "candidate_walk_forward"
        walk_forward_dir.mkdir(parents=True, exist_ok=True)
        pd.DataFrame(
            [
                {
                    "group": "candidates_20",
                    "fold_count": 4,
                    "mean_score": 0.2,
                    "worst_score": -0.1,
                    "score_std": 0.1,
                    "robust_score": 0.125,
                    "mean_valid_total_return": 0.18,
                    "worst_valid_total_return": -0.03,
                    "positive_fold_ratio": 0.75,
                }
            ]
        ).to_csv(walk_forward_dir / "group_results.csv", index=False)

        (legacy_dir / "metadata.json").write_text(
            json.dumps(
                {
                    "ticker": "AAPL",
                    "market": "us",
                    "algo": "QLEARNING",
                    "pipeline": "legacy_single_asset",
                    "eval_coverage": {
                        "row_count": 60,
                        "symbol_count": 1,
                        "calendar_count": 60,
                        "coverage_ratio": 1.0,
                    },
                    "eval": {
                        "total_return": 0.12,
                        "benchmark_return": 0.04,
                        "sharpe": 1.2,
                        "max_drawdown": -0.04,
                        "turnover": 2.0,
                    },
                    "walk_forward": {
                        "enabled": True,
                        "fold_count": 4,
                        "mean_total_return": 0.02,
                        "worst_total_return": -0.01,
                        "positive_fold_ratio": 0.75,
                        "score": 0.30,
                        "status": "ok",
                    },
                }
            ),
            encoding="utf-8",
        )
        pd.DataFrame(
            {
                "Date": pd.to_datetime(["2024-08-31", "2024-09-30", "2024-10-31"]),
                "strategy_return": [0.04, -0.01, 0.03],
                "portfolio_value": [104000.0, 102960.0, 106048.8],
            }
        ).to_csv(legacy_dir / "eval_trades.csv", index=False)

        outputs = build_rl_objective_report(
            artifacts_dir,
            output_dir=runtime_dir / "objective",
            symbol_target=30,
            calendar_target=252,
            top_n=3,
        )
        report = json.loads(outputs["report_path"].read_text(encoding="utf-8"))

        assert outputs["markdown_path"].exists()
        assert report["experiment_count"] == 2
        assert report["best_single_asset_return"]["ticker"] == "AAPL"
        assert report["best_single_asset_robust"]["ticker"] == "AAPL"
        assert report["best_robust_overall"]
        assert report["top_robust_single_asset"][0]["ticker"] == "AAPL"
        assert report["coverage"]["max_symbol_count"] == 20
        assert report["coverage"]["max_calendar_count"] == 200
        assert report["targets"]["symbol_target_met"] is False
        assert report["targets"]["calendar_target_met"] is False
        assert report["targets"]["has_walk_forward"] is True
        assert report["targets"]["has_portfolio_walk_forward"] is True
        assert report["best_portfolio_walk_forward"]["group"] == "candidates_20"
        assert report["targets"]["trained_symbol_count"] == 0
        assert report["targets"]["eligible_symbol_count"] == 0
        assert report["targets"]["single_asset_training_target_met"] is False
        assert any("Expand the stock universe" in action for action in report["next_actions"])
        assert any("Extend historical coverage" in action for action in report["next_actions"])

        suite_config_path = runtime_dir / "suite.yaml"
        suite_config_path.write_text(
            "\n".join(
                [
                    f"artifacts_dir: {artifacts_dir.as_posix()}",
                    f"output_dir: {(runtime_dir / 'suite_objective').as_posix()}",
                    "targets:",
                    "  symbol_count: 30",
                    "  calendar_count: 252",
                    "run:",
                    "  single_asset_sweeps: false",
                    "  portfolio_reward_sweeps: false",
                    "  leaderboard: true",
                ]
            ),
            encoding="utf-8",
        )
        suite_outputs = run_rl_objective_suite(suite_config_path)
        suite_summary = json.loads(suite_outputs["summary_path"].read_text(encoding="utf-8"))

        assert suite_outputs["report_path"].exists()
        assert [step["step"] for step in suite_summary["steps"]] == ["leaderboard", "objective_report"]
    finally:
        shutil.rmtree(runtime_dir, ignore_errors=True)


def test_objective_report_counts_resolved_but_too_new_symbols(tmp_path: Path) -> None:
    artifacts_dir = tmp_path / "artifacts"
    expansion_dir = artifacts_dir / "data_expansion" / "cn" / "csi300"
    expansion_dir.mkdir(parents=True)
    (expansion_dir / "data_expansion_manifest.json").write_text(
        json.dumps(
            {
                "provider": "test",
                "market": "cn",
                "universe": "csi300",
                "requested_symbol_count": 300,
                "status_counts": {"downloaded": 299, "skipped_insufficient_rows": 1},
                "available_symbols": [f"S{i:03d}" for i in range(299)],
                "failed_symbols": [],
                "coverage": {"symbol_count": 299, "calendar_count": 1260, "coverage_ratio": 0.99},
            }
        ),
        encoding="utf-8",
    )

    outputs = build_rl_objective_report(
        artifacts_dir,
        output_dir=tmp_path / "objective",
        symbol_target=300,
        calendar_target=1260,
    )
    report = json.loads(outputs["report_path"].read_text(encoding="utf-8"))

    assert report["targets"]["symbol_target_met"] is True
    assert report["targets"]["symbol_data_target_met"] is False
    assert report["targets"]["resolved_symbol_count"] == 300
    assert report["best_expanded_data"]["insufficient_history_symbol_count"] == 1
    assert not any("Expand the stock universe" in action for action in report["next_actions"])
