from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from rl_quant_trading.portfolio.experiments import run_reward_sweep


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run a reward sweep for the portfolio RL pipeline.")
    parser.add_argument("--config", default="configs/portfolio/cn_csi300_reward_sweep.yaml")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    outputs = run_reward_sweep(args.config)
    for name, path in outputs.items():
        print(f"{name}: {path}")


if __name__ == "__main__":
    main()
