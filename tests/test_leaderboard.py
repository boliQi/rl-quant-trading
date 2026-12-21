import json
import shutil
from pathlib import Path

import pandas as pd

from rl_quant_trading.leaderboard import build_experiment_leaderboard, collect_experiment_rows


def test_leaderboard_collects_portfolio_and_single_asset_artifacts() -> None:
    runtime_dir = Path("tests_runtime_leaderboard")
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
                        "row_count": 600,
                        "symbol_count": 20,
                        "calendar_count": 30,
                        "start_date": "2024-01-01",
                        "end_date": "2024-01-30",
                        "coverage_ratio": 1.0,
                    },
                    "segment_coverage": {
                        "test": {
                            "row_count": 200,
                            "symbol_count": 20,
                            "calendar_count": 10,
                            "coverage_ratio": 1.0,
                        }
                    },
                }
            ),
            encoding="utf-8",
        )
        (portfolio_dir / "rl_summary.json").write_text(
            json.dumps(
                {
                    "valid": {"total_return": 0.03, "sharpe": 0.5, "max_drawdown": -0.03},
                    "test": {
                        "total_return": 0.10,
                        "sharpe": 1.0,
                        "max_drawdown": -0.02,
                        "turnover": 2.0,
                        "blocked_trade_count": 0.0,
                    },
                }
            ),
            encoding="utf-8",
        )
        pd.DataFrame(
            {
                "Date": pd.to_datetime(["2024-01-31", "2024-02-29", "2024-03-31"]),
                "strategy_return": [0.03, 0.02, -0.01],
                "turnover": [0.2, 0.1, 0.1],
            }
        ).to_csv(portfolio_dir / "rl_test_returns.csv", index=False)
        (legacy_dir / "metadata.json").write_text(
            json.dumps(
                {
                    "ticker": "AAPL",
                    "market": "us",
                    "algo": "PPO",
                    "pipeline": "legacy_single_asset",
                    "eval_coverage": {
                        "row_count": 50,
                        "symbol_count": 1,
                        "calendar_count": 50,
                        "coverage_ratio": 1.0,
                    },
                    "eval": {
                        "total_return": 0.15,
                        "benchmark_return": 0.04,
                        "sharpe": 0.7,
                        "max_drawdown": -0.05,
                        "turnover": 1.0,
                    },
                    "walk_forward": {
                        "enabled": True,
                        "fold_count": 3,
                        "mean_total_return": 0.04,
                        "worst_total_return": -0.01,
                        "positive_fold_ratio": 0.67,
                        "score": 0.30,
                        "status": "ok",
                    },
                }
            ),
            encoding="utf-8",
        )
        pd.DataFrame(
            {
                "Date": pd.to_datetime(["2024-01-31", "2024-02-29", "2024-03-31"]),
                "strategy_return": [0.05, -0.03, 0.02],
                "portfolio_value": [105000.0, 101850.0, 103887.0],
            }
        ).to_csv(legacy_dir / "eval_trades.csv", index=False)

        leaderboard = collect_experiment_rows(artifacts_dir)
        outputs = build_experiment_leaderboard(artifacts_dir, output_dir=runtime_dir / "leaderboard")

        written = pd.read_csv(outputs["leaderboard_path"])
        summary = json.loads(outputs["summary_path"].read_text(encoding="utf-8"))

        assert set(leaderboard["scope"]) == {"portfolio", "single_asset"}
        single_asset = leaderboard.loc[leaderboard["scope"] == "single_asset"].iloc[0]
        portfolio = leaderboard.loc[leaderboard["scope"] == "portfolio"].iloc[0]
        assert single_asset["score"] > portfolio["score"]
        assert portfolio["coverage_score"] > single_asset["coverage_score"]
        assert leaderboard.iloc[0]["objective_score"] >= leaderboard.iloc[1]["objective_score"]
        assert leaderboard.iloc[0]["scope"] == "portfolio"
        assert written.iloc[0]["experiment_name"] == "portfolio_run"
        assert int(written.loc[written["scope"] == "portfolio", "data_symbol_count"].iloc[0]) == 20
        assert int(written.loc[written["scope"] == "single_asset", "eval_coverage_calendar_count"].iloc[0]) == 50
        assert int(written.loc[written["scope"] == "single_asset", "walk_forward_fold_count"].iloc[0]) == 3
        assert float(written.loc[written["scope"] == "single_asset", "walk_forward_score"].iloc[0]) > 0.0
        assert int(written.loc[written["scope"] == "portfolio", "stability_period_count"].iloc[0]) == 3
        assert float(written.loc[written["scope"] == "portfolio", "stability_positive_period_ratio"].iloc[0]) > 0.0
        assert "coverage_score_weight" in summary
        assert "stability_score_weight" in summary
        assert "walk_forward_score_weight" in summary
        assert "robust_walk_forward_weight" in summary
        assert "robust_negative_return_weight" in summary
        assert "robust_min_positive_fold_ratio" in summary
        assert "robust_objective_score" in written.columns
        assert "walk_forward_confidence" in written.columns
        assert summary["experiment_count"] == 2
        assert summary["best"]["experiment_name"] == "portfolio_run"
    finally:
        shutil.rmtree(runtime_dir, ignore_errors=True)


def test_robust_score_downweights_unstable_high_return(tmp_path: Path) -> None:
    artifacts_dir = tmp_path / "artifacts"
    cases = {
        "unstable_high_return": {
            "ticker": "HIGH",
            "total_return": 1.0,
            "sharpe": 1.0,
            "max_drawdown": -0.20,
            "positive_fold_ratio": 0.20,
            "walk_forward_score": -0.20,
        },
        "stable_return": {
            "ticker": "STABLE",
            "total_return": 0.25,
            "sharpe": 0.8,
            "max_drawdown": -0.10,
            "positive_fold_ratio": 0.80,
            "walk_forward_score": 0.40,
        },
    }
    for run_name, case in cases.items():
        run_dir = artifacts_dir / "legacy_rl" / "cn" / run_name
        run_dir.mkdir(parents=True)
        (run_dir / "metadata.json").write_text(
            json.dumps(
                {
                    "ticker": case["ticker"],
                    "market": "cn",
                    "algo": "QLEARNING",
                    "pipeline": "legacy_single_asset",
                    "eval_coverage": {
                        "symbol_count": 1,
                        "calendar_count": 252,
                        "coverage_ratio": 1.0,
                    },
                    "eval": {
                        "total_return": case["total_return"],
                        "benchmark_return": 0.0,
                        "sharpe": case["sharpe"],
                        "max_drawdown": case["max_drawdown"],
                        "turnover": 1.0,
                    },
                    "walk_forward": {
                        "enabled": True,
                        "fold_count": 5,
                        "positive_fold_ratio": case["positive_fold_ratio"],
                        "score": case["walk_forward_score"],
                        "status": "ok",
                    },
                }
            ),
            encoding="utf-8",
        )

    leaderboard = collect_experiment_rows(artifacts_dir)
    objective_best = leaderboard.sort_values("objective_score", ascending=False).iloc[0]
    robust_best = leaderboard.sort_values("robust_objective_score", ascending=False).iloc[0]

    assert objective_best["ticker"] == "HIGH"
    assert robust_best["ticker"] == "STABLE"
    assert float(objective_best["walk_forward_confidence"]) == 0.20
    assert float(robust_best["walk_forward_confidence"]) == 0.80
