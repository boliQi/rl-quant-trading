from __future__ import annotations

import argparse
from pathlib import Path

from rl_quant_trading.common.config import load_config
from rl_quant_trading.common.data import (
    build_features,
    download_ohlcv,
    download_universe_data,
    export_qlib_bundle,
    save_dataset,
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Download and prepare market data.")
    parser.add_argument("--config", default="")
    parser.add_argument("--ticker", default="AAPL")
    parser.add_argument("--start-date", default="2018-01-01")
    parser.add_argument("--end-date", default="2024-12-31")
    parser.add_argument("--provider", default="yfinance")
    parser.add_argument("--market", default="us")
    parser.add_argument("--interval", default="1d")
    parser.add_argument("--feature-set", default="legacy_basic")
    parser.add_argument("--output", default="")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if args.config:
        config = load_config(args.config)
        output = Path(args.output) if args.output else Path(config.data.dataset_path)
        if config.data.universe != "single_asset":
            frame = download_universe_data(
                provider=config.data.provider,
                universe=config.data.universe,
                start_date=config.data.start_date,
                end_date=config.data.end_date,
                market=config.app.market,
                symbols=config.data.symbols,
                interval=config.data.interval,
            )
        else:
            frame = download_ohlcv(
                config.data.ticker,
                config.data.start_date,
                config.data.end_date,
                provider=config.data.provider,
                market=config.app.market,
                interval=config.data.interval,
            )
        dataset = build_features(frame, config.features.feature_set)
        save_dataset(dataset, output)
        if config.app.mode == "portfolio":
            export_qlib_bundle(
                dataset,
                config.data.qlib_data_dir,
                universe=config.data.universe,
                feature_set=config.features.feature_set,
            )
    else:
        interval_suffix = "daily" if args.interval == "1d" else args.interval
        output = Path(args.output) if args.output else Path("data/processed") / f"{args.ticker}_{interval_suffix}.csv"
        frame = download_ohlcv(
            args.ticker,
            args.start_date,
            args.end_date,
            provider=args.provider,
            market=args.market,
            interval=args.interval,
        )
        dataset = build_features(frame, args.feature_set)
        save_dataset(dataset, output)

    print(f"Saved dataset to {output.resolve()}")


if __name__ == "__main__":
    main()
