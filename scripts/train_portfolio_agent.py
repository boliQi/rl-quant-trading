from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from rl_quant_trading.portfolio.pipeline import run_portfolio_research


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Train and evaluate the portfolio research pipeline.")
    parser.add_argument("--config", default="configs/portfolio/cn_csi300_daily_expanded_ppo.yaml")
    parser.add_argument("--as-of", help="Last visible session or ISO timestamp in exchange time")
    parser.add_argument("--baselines-only", action="store_true", help="Skip PPO and compare baselines")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    outputs = run_portfolio_research(args.config, as_of=args.as_of, baselines_only=args.baselines_only)
    for name, path in outputs.items():
        print(f"{name}: {path}")


if __name__ == "__main__":
    main()
