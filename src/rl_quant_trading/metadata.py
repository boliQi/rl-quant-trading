from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path

from rl_quant_trading.common.config import AppConfig, load_config
from rl_quant_trading.common.data import filter_by_date_range, load_dataset, summarize_dataset_coverage
from rl_quant_trading.rl.training import split_train_eval


def backfill_experiment_metadata(config_path: str | Path) -> dict[str, Path]:
    config = load_config(config_path)
    if config.app.mode == "portfolio":
        return _backfill_portfolio_metadata(config)
    if config.app.mode == "rl":
        return _backfill_legacy_rl_metadata(config)
    raise ValueError("Metadata backfill currently supports app.mode='portfolio' and app.mode='rl'.")


def _backfill_portfolio_metadata(config: AppConfig) -> dict[str, Path]:
    dataset = load_dataset(config.data.dataset_path)
    metadata_path = Path("artifacts/portfolio") / config.app.market / config.app.experiment_name / "workflow_metadata.json"
    metadata = _read_json(metadata_path)
    segments = {
        name: filter_by_date_range(dataset, start_date, end_date)
        for name, (start_date, end_date) in config.workflow.segments().items()
    }
    metadata.update(
        {
            "feature_set": config.features.feature_set,
            "qlib_bundle_path": str(Path(config.data.qlib_data_dir).resolve()),
            "data_coverage": summarize_dataset_coverage(dataset),
            "segment_coverage": {
                name: summarize_dataset_coverage(segment_frame)
                for name, segment_frame in segments.items()
            },
            "reward": asdict(config.reward),
        }
    )
    metadata.setdefault(
        "rl",
        {
            "status": "unknown",
            "algo": config.rl.algo,
            "task_type": config.rl.task_type,
            "candidate_count": config.rl.candidate_count,
        },
    )
    _write_json(metadata_path, metadata)
    return {"metadata_path": metadata_path}


def _backfill_legacy_rl_metadata(config: AppConfig) -> dict[str, Path]:
    if config.data.train_split is None:
        raise ValueError("Legacy RL metadata backfill requires data.train_split.")
    dataset = load_dataset(config.data.dataset_path)
    train_frame, eval_frame = split_train_eval(dataset, config.data.train_split)
    metadata_path = Path("artifacts/legacy_rl") / config.app.market / config.app.experiment_name / "metadata.json"
    metadata = _read_json(metadata_path)
    metadata.update(
        {
            "ticker": config.data.ticker,
            "market": config.app.market,
            "algo": config.rl.algo,
            "train_rows": len(train_frame),
            "eval_rows": len(eval_frame),
            "train_coverage": summarize_dataset_coverage(train_frame),
            "eval_coverage": summarize_dataset_coverage(eval_frame),
            "pipeline": "legacy_single_asset",
        }
    )
    _write_json(metadata_path, metadata)
    return {"metadata_path": metadata_path}


def _read_json(path: Path) -> dict:
    if not path.exists():
        return {}
    return json.loads(path.read_text(encoding="utf-8"))


def _write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
