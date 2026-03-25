from __future__ import annotations

from pathlib import Path

import pandas as pd

FEATURE_COLUMNS = [
    "return_1d",
    "return_5d",
    "ma_fast_ratio",
    "ma_slow_ratio",
    "volume_zscore",
]


def _flatten_columns(frame: pd.DataFrame) -> pd.DataFrame:
    if isinstance(frame.columns, pd.MultiIndex):
        frame.columns = [
            "_".join(str(part) for part in column if part).strip("_") for column in frame.columns
        ]
    return frame


def validate_columns(frame: pd.DataFrame, required: list[str]) -> None:
    missing = [column for column in required if column not in frame.columns]
    if missing:
        raise ValueError(f"Dataset is missing required columns: {missing}")


def download_ohlcv(ticker: str, start_date: str, end_date: str) -> pd.DataFrame:
    import yfinance as yf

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
    validate_columns(frame, required)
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


def load_dataset(path: str | Path) -> pd.DataFrame:
    frame = pd.read_csv(path, parse_dates=["Date"])
    validate_columns(frame, ["Date", "Close"])
    return frame.sort_values("Date").reset_index(drop=True)