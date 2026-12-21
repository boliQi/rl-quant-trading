"""Replay the saved holdout without fitting a model or requesting market data."""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from rl_quant_trading.common.config import load_config
from rl_quant_trading.common.data import filter_by_date_range, get_feature_columns
from rl_quant_trading.common.point_in_time import apply_membership, visible_bars
from rl_quant_trading.portfolio.env import build_candidate_panel
from rl_quant_trading.portfolio.pipeline import evaluate_baselines, evaluate_rl_policy


def _compare_history(expected: pd.DataFrame, saved: pd.DataFrame) -> None:
    for name in ("signal_date", "Date"):
        if not pd.DatetimeIndex(expected[name]).equals(pd.DatetimeIndex(saved[name])):
            raise ValueError(f"Calendar mismatch in {name}")
    if not (saved.signal_date < saved.Date).all():
        raise ValueError("Execution must follow the signal")
    for name in expected.columns.difference(["signal_date", "Date"]):
        if not np.isfinite(saved[name]).all() or not np.allclose(
            expected[name], saved[name], rtol=1e-10, atol=1e-12
        ):
            raise ValueError(f"Replay mismatch in {name}")


def audit_portfolio_run(config_path: str | Path) -> dict:
    """Only open trusted local model files produced by the training command."""
    from stable_baselines3 import PPO

    config = load_config(config_path)
    root = Path("artifacts/portfolio") / config.app.market / config.app.experiment_name

    def read_json(name):
        return json.loads((root / name).read_text(encoding="utf-8"))

    def history(name):
        return pd.read_csv(root / name, parse_dates=["Date", "signal_date"], float_precision="round_trip")

    meta = read_json("workflow_metadata.json")
    if meta.get("evaluation") != "holdout" or meta["rl"]["status"] != "trained":
        raise ValueError("Audit requires a trained run with a separate test period")
    windows = meta["score_backend"]["scoring_windows"]
    for window in windows:
        if pd.Timestamp(window["last_label"]) >= pd.Timestamp(window["first_prediction"]):
            raise ValueError("Training label reaches the prediction window")
    if (meta["benchmark"]["symbol"] != config.workflow.benchmark
            or meta["benchmark"]["price_reference"] != config.workflow.price_benchmark):
        raise ValueError("Benchmark changed since training")

    test = []
    for chunk in pd.read_csv(root / "scores.csv", parse_dates=["Date"],
                             float_precision="round_trip", chunksize=100_000):
        test.append(filter_by_date_range(chunk, *config.workflow.segments()["test"]))
    frame = pd.concat(test, ignore_index=True)
    if len(visible_bars(frame, meta["as_of"], config)) != len(frame):
        raise ValueError("Test observations after the requested cutoff")
    if config.data.membership_path:
        current = apply_membership(frame, config)
        if not current.is_member.equals(frame.is_member):
            raise ValueError("Membership mismatch")
    baselines, summary = evaluate_baselines(frame, config)
    _compare_history(baselines, history("baseline_returns.csv"))
    panel = build_candidate_panel(
        frame, feature_columns=get_feature_columns(config.features.feature_set),
        candidate_count=config.rl.candidate_count, market_config=config.market,
    )
    model = PPO.load(root / "portfolio_model.zip", device="cpu")
    ppo, trades = evaluate_rl_policy(model, panel, config)
    saved = history("rl_test_returns.csv")
    _compare_history(trades, saved)
    equity = config.env.initial_cash * (1.0 + saved.strategy_return).cumprod()
    if not np.allclose(equity, saved.portfolio_value, rtol=1e-10, atol=1e-6):
        raise ValueError("Daily returns do not reconcile to portfolio values")
    saved_summaries = read_json("baseline_summary.json")
    saved_summaries["ppo"] = read_json("rl_summary.json")["test"]
    summary["ppo"] = ppo
    for name, metrics in summary.items():
        for key, value in metrics.items():
            if not np.isclose(value, saved_summaries[name][key], rtol=1e-10, atol=1e-12):
                raise ValueError(f"Summary mismatch in {name}.{key}")
    return {
        "status": "passed", "as_of": meta["as_of"], "benchmark": config.workflow.benchmark,
        "price_benchmark": config.workflow.price_benchmark,
        "first_signal": saved.signal_date.iloc[0].isoformat(),
        "last_valuation": saved.Date.iloc[-1].isoformat(),
        "return_periods": len(saved), "scoring_windows": len(windows),
        "max_equity_error": float((equity - saved.portfolio_value).abs().max()),
        "ppo_minus_zero_residual": ppo["total_return"] - summary["zero_residual"]["total_return"],
        "metrics": summary,
    }
