import json
import shutil
from pathlib import Path

import pandas as pd
import yaml

from rl_quant_trading.portfolio import experiments
from rl_quant_trading.portfolio.experiments import _aggregate_group_results, run_reward_sweep


def test_group_results_rank_cross_fold_robustness() -> None:
    results = pd.DataFrame(
        [
            {"group": "narrow", "score": 0.40, "valid_total_return": 0.50},
            {"group": "narrow", "score": -0.10, "valid_total_return": -0.05},
            {"group": "wide", "score": 0.22, "valid_total_return": 0.25},
            {"group": "wide", "score": 0.20, "valid_total_return": 0.23},
        ]
    )

    grouped = _aggregate_group_results(results)

    assert grouped.iloc[0]["group"] == "wide"
    assert grouped.iloc[0]["fold_count"] == 2
    assert grouped.iloc[0]["positive_fold_ratio"] == 1.0
    assert grouped.iloc[1]["positive_fold_ratio"] == 0.5


def test_reward_sweep_ranks_variants_by_validation_score(monkeypatch) -> None:
    runtime_dir = Path("tests_runtime_reward_sweep")
    shutil.rmtree(runtime_dir, ignore_errors=True)
    runtime_dir.mkdir(parents=True, exist_ok=True)
    base_config_path = (runtime_dir / "base_portfolio.yaml").resolve()
    sweep_config_path = (runtime_dir / "sweep.yaml").resolve()
    output_dir = (runtime_dir / "sweep_outputs").resolve()
    fake_artifact_dir = (runtime_dir / "fake_artifacts").resolve()

    try:
        base_config_path.write_text(
            "\n".join(
                [
                    "app:",
                    "  mode: portfolio",
                    "  market: cn",
                    "  experiment_name: sweep_base",
                    "data:",
                    "  dataset_path: dummy.csv",
                    "reward:",
                    "  return_weight: 1.0",
                    "  turnover_penalty: 0.0",
                ]
            ),
            encoding="utf-8",
        )
        sweep_config_path.write_text(
            "\n".join(
                [
                    f"base_config: {base_config_path.as_posix()}",
                    f"output_dir: {output_dir.as_posix()}",
                    "score_weights:",
                    "  valid.total_return: 1.0",
                    "  valid.sharpe: 0.1",
                    "  valid.max_drawdown: 0.5",
                    "variants:",
                    "  - name: return_only",
                    "    reward:",
                    "      turnover_penalty: 0.0",
                    "  - name: risk_first",
                    "    reward:",
                    "      turnover_penalty: 0.01",
                ]
            ),
            encoding="utf-8",
        )

        def fake_run_portfolio_research(config_path: str | Path) -> dict[str, Path]:
            config = yaml.safe_load(Path(config_path).read_text(encoding="utf-8"))
            experiment_name = config["app"]["experiment_name"]
            variant_name = experiment_name.removeprefix("sweep_base_")
            valid_return = 0.05 if variant_name == "return_only" else 0.12
            run_dir = fake_artifact_dir / variant_name
            run_dir.mkdir(parents=True, exist_ok=True)
            summary_path = run_dir / "rl_summary.json"
            metadata_path = run_dir / "workflow_metadata.json"
            summary_path.write_text(
                json.dumps(
                    {
                        "valid": {
                            "total_return": valid_return,
                            "sharpe": 0.8,
                            "max_drawdown": -0.02,
                            "turnover": 1.0,
                        },
                        "test": {
                            "total_return": valid_return / 2,
                            "sharpe": 0.4,
                            "max_drawdown": -0.03,
                        },
                    }
                ),
                encoding="utf-8",
            )
            metadata_path.write_text(json.dumps({"rl": {"status": "trained"}}), encoding="utf-8")
            return {"rl_summary_path": summary_path, "metadata_path": metadata_path}

        monkeypatch.setattr(experiments, "run_portfolio_research", fake_run_portfolio_research)

        outputs = run_reward_sweep(sweep_config_path)

        results = pd.read_csv(outputs["results_path"])
        summary = json.loads(outputs["summary_path"].read_text(encoding="utf-8"))
        best_config = yaml.safe_load(outputs["best_config_path"].read_text(encoding="utf-8"))

        assert results.iloc[0]["variant"] == "risk_first"
        assert summary["best_variant"] == "risk_first"
        assert best_config["app"]["experiment_name"] == "sweep_base_risk_first"
        assert best_config["reward"]["turnover_penalty"] == 0.01
    finally:
        shutil.rmtree(runtime_dir, ignore_errors=True)
