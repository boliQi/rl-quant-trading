from __future__ import annotations

import argparse
from pathlib import Path

from rl_quant_trading.common.config import load_config
from rl_quant_trading.common.data import build_features, download_ohlcv, save_dataset


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Download and prepare daily OHLCV data.")
    parser.add_argument("--config", default="")
    parser.add_argument("--ticker", default="AAPL")
    parser.add_argument("--start-date", default="2018-01-01")
    parser.add_argument("--end-date", default="2024-12-31")
    parser.add_argument("--output", default="")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if args.config:
        config = load_config(args.config)
        ticker = config.data.ticker
        start_date = config.data.start_date
        end_date = config.data.end_date
        output = Path(args.output) if args.output else Path(config.data.dataset_path)
    else:
        ticker = args.ticker
        start_date = args.start_date
        end_date = args.end_date
        output = Path(args.output) if args.output else Path("data/processed") / f"{ticker}_daily.csv"

    frame = download_ohlcv(ticker, start_date, end_date)
    dataset = build_features(frame)
    save_dataset(dataset, output)
    print(f"Saved dataset to {output.resolve()}")


if __name__ == "__main__":
    main()
