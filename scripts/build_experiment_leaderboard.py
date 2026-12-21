from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from rl_quant_trading.leaderboard import build_experiment_leaderboard


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build a unified RL experiment leaderboard.")
    parser.add_argument("--artifacts-dir", default="artifacts")
    parser.add_argument("--output-dir", default="")
    parser.add_argument("--coverage-score-weight", type=float, default=0.01)
    parser.add_argument("--stability-score-weight", type=float, default=0.05)
    parser.add_argument("--walk-forward-score-weight", type=float, default=0.05)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    outputs = build_experiment_leaderboard(
        args.artifacts_dir,
        output_dir=args.output_dir or None,
        coverage_score_weight=args.coverage_score_weight,
        stability_score_weight=args.stability_score_weight,
        walk_forward_score_weight=args.walk_forward_score_weight,
    )
    for name, path in outputs.items():
        print(f"{name}: {path}")


if __name__ == "__main__":
    main()
