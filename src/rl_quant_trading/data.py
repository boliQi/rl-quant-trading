from __future__ import annotations

from pathlib import Path

import pandas as pd
import yfinance as yf


def _flatten_columns(frame: pd.DataFrame) -> pd.DataFrame:
    if isinstance(frame.columns, pd.MultiIndex):
        frame.columns = [
            "_".join(str(part) for part in column if part).strip("_") for column in frame.columns
        ]
    return frame


def download_ohlcv(ticker: str, start_date: str, end_date: str) -> pd.DataFrame:
    frame = yf.download(
        tickers=ticker,
        start=start_date,
        end=end_date,
        auto_adjust=False,
        progress=False,
    )
    if frame.empty:
        raise ValueError(f"No market data returned for {ticker}.")

    frame = _flatten_columns(frame).reset_index()
    rename_map = {column: column.split("_")[0] for column in frame.columns}
    frame = frame.rename(columns=rename_map)
    required = ["Date", "Open", "High", "Low", "Close", "Volume"]
    missing = [column for column in required if column not in frame.columns]
    if missing:
        raise ValueError(f"Missing required columns: {missing}")
    return frame[required].copy()


def build_features(frame: pd.DataFrame) -> pd.DataFrame:
    dataset = frame.copy().sort_values("Date").reset_index(drop=True)
    dataset["return_1d"] = dataset["Close"].pct_change().fillna(0.0)
    dataset["return_5d"] = dataset["Close"].pct_change(5).fillna(0.0)
    dataset["ma_fast_ratio"] = (dataset["Close"] / dataset["Close"].rolling(5).mean()).fillna(1.0)
    dataset["ma_slow_ratio"] = (dataset["Close"] / dataset["Close"].rolling(20).mean()).fillna(1.0)
    volume_mean = dataset["Volume"].rolling(20).mean()
    volume_std = dataset["Volume"].rolling(20).std().replace(0, 1.0)
    dataset["volume_zscore"] = ((dataset["Volume"] - volume_mean) / volume_std).fillna(0.0)
    return dataset


def save_dataset(frame: pd.DataFrame, output_path: str | Path) -> None:
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(path, index=False)

