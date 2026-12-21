from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from rl_quant_trading.rl.single_asset_sweep import run_single_asset_q_learning_sweep


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run Q-learning over each symbol in a multi-stock dataset.")
    parser.add_argument("--config", default="configs/rl/cn_a_share_q_learning_sweep.yaml")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    outputs = run_single_asset_q_learning_sweep(args.config)
    for name, path in outputs.items():
        print(f"{name}: {path}")


if __name__ == "__main__":
    main()
