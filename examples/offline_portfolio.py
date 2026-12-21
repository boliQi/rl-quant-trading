"""Compare portfolio baselines on synthetic prices without downloads or account data."""
from pathlib import Path

import numpy as np
import pandas as pd

from rl_quant_trading.common.config import load_config
from rl_quant_trading.common.data import build_features
from rl_quant_trading.portfolio.pipeline import evaluate_baselines


def main() -> None:
    config = load_config(Path(__file__).resolve().parents[1] / "configs/portfolio/cn_csi300_ppo.yaml")
    config.workflow.benchmark = "universe_mean"
    rng = np.random.default_rng(42)
    dates = pd.bdate_range("2024-01-02", periods=120)
    symbols = [f"DEMO{i:02d}" for i in range(30)]
    prices = 20 * np.exp(rng.normal(0, 0.015, (len(dates), len(symbols))).cumsum(axis=0))
    frame = pd.DataFrame({
        "Date": dates.repeat(len(symbols)),
        "Symbol": np.tile(symbols, len(dates)),
        "Close": prices.ravel(),
        "Volume": rng.integers(100_000, 500_000, prices.size),
    })
    features = build_features(frame, config.features.feature_set)
    features["model_score"] = features["signal_score"]
    # Allow the 60-bar indicators to warm up before comparing portfolios.
    _, summaries = evaluate_baselines(features[features["Date"] >= dates[60]], config)
    labels = {
        "benchmark": "Universe mean",
        "equal_weight": "Top 20 equal weight",
        "signal_ranked": "Top 20 score weighted",
    }
    print("Synthetic data | 30 symbols | 60 evaluation dates | no model training")
    print(f"{'Portfolio':<24} {'Return':>10} {'Max drawdown':>14}")
    for key, label in labels.items():
        result = summaries[key]
        print(f"{label:<24} {result['total_return']:>10.2%} {result['max_drawdown']:>14.2%}")


if __name__ == "__main__":
    main()
