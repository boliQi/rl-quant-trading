from __future__ import annotations

import argparse

from rl_quant_trading.rule_based.pipeline import run_from_config


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run a rule-based quant strategy.")
    parser.add_argument("--config", default="configs/rule_based/us_sma_crossover.yaml")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    outputs = run_from_config(args.config)
    print(f"Saved rule-based signals to {outputs['signals_path'].resolve()}")
    print(f"Saved rule-based summary to {outputs['summary_path'].resolve()}")


if __name__ == "__main__":
    main()
