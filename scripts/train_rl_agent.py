from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from rl_quant_trading.rl.training import train_from_config


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Train the legacy single-asset reinforcement learning agent.")
    parser.add_argument("--config", default="configs/rl/us_ppo.yaml")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    output_path = train_from_config(args.config)
    print(f"Saved legacy model artifact to {output_path.resolve()}")


if __name__ == "__main__":
    main()
