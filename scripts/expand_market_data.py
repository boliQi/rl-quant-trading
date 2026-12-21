from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from rl_quant_trading.data_expansion import expand_market_dataset


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Expand a market dataset across a broader/longer universe.")
    parser.add_argument("--config", default="configs/data/cn_csi300_daily_expansion.yaml")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    outputs = expand_market_dataset(args.config)
    for name, path in outputs.items():
        print(f"{name}: {path}")


if __name__ == "__main__":
    main()
