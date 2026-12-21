from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from rl_quant_trading.portfolio.pipeline import run_portfolio_research


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Train and evaluate the portfolio research pipeline.")
    parser.add_argument("--config", default="configs/portfolio/cn_csi300_ppo.yaml")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    outputs = run_portfolio_research(args.config)
    for name, path in outputs.items():
        print(f"{name}: {path}")


if __name__ == "__main__":
    main()
