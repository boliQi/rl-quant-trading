from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from rl_quant_trading.metadata import backfill_experiment_metadata


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Backfill coverage metadata for an existing RL experiment.")
    parser.add_argument("--config", required=True)
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    outputs = backfill_experiment_metadata(args.config)
    for name, path in outputs.items():
        print(f"{name}: {path}")


if __name__ == "__main__":
    main()
