from __future__ import annotations

import argparse

from rl_quant_trading.automation.daily_pipeline import run_daily_pipeline


PROFILE_FLAGS = {
    "pre_market": {"skip_download": False, "skip_training": True},
    "midday": {"skip_download": True, "skip_training": True},
    "after_close": {"skip_download": False, "skip_training": False},
}


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run one scheduled data, simulation, and rebalance cycle.")
    parser.add_argument("--config", default="configs/automation/cn_intraday_rebalance.yaml")
    parser.add_argument("--as-of-date", default="")
    parser.add_argument(
        "--profile",
        choices=sorted(PROFILE_FLAGS),
        default="",
        help="Optional schedule profile. Explicit --skip-* flags still take precedence.",
    )
    parser.add_argument("--skip-download", action="store_true")
    parser.add_argument("--skip-training", action="store_true")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    profile_flags = PROFILE_FLAGS.get(args.profile, {})
    outputs = run_daily_pipeline(
        args.config,
        as_of_date=args.as_of_date or None,
        skip_download=args.skip_download or bool(profile_flags.get("skip_download", False)),
        skip_training=args.skip_training or bool(profile_flags.get("skip_training", False)),
    )
    for name, path in outputs.items():
        print(f"{name}: {path}")


if __name__ == "__main__":
    main()
