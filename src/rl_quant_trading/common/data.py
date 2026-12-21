from __future__ import annotations

import json
import re
from pathlib import Path

import numpy as np
import pandas as pd

LEGACY_FEATURE_COLUMNS = [
    "return_1d",
    "return_5d",
    "ma_fast_ratio",
    "ma_slow_ratio",
    "volume_zscore",
]

ALPHA158_STYLE_COLUMNS = [
    "return_1d",
    "return_5d",
    "return_20d",
    "ma_5_ratio",
    "ma_10_ratio",
    "ma_20_ratio",
    "ma_60_ratio",
    "std_5",
    "std_20",
    "volume_ratio_5",
    "volume_ratio_20",
    "volume_zscore",
    "high_low_spread",
    "open_close_ratio",
    "momentum_20",
    "liquidity_score",
    "signal_score",
]

FEATURE_SETS = {
    "legacy_basic": LEGACY_FEATURE_COLUMNS,
    "alpha158": ALPHA158_STYLE_COLUMNS,
}

FEATURE_COLUMNS = LEGACY_FEATURE_COLUMNS

FALLBACK_CSI300_SYMBOLS = [
    "000001.SZ",
    "000333.SZ",
    "000651.SZ",
    "000858.SZ",
    "002415.SZ",
    "002594.SZ",
    "300750.SZ",
    "600000.SH",
    "600036.SH",
    "600276.SH",
    "600519.SH",
    "601012.SH",
    "601318.SH",
    "601398.SH",
    "601899.SH",
    "603288.SH",
]

INTERVAL_ALIASES = {
    "daily": "1d",
    "day": "1d",
    "d": "1d",
    "1day": "1d",
    "30min": "30m",
    "30mins": "30m",
    "30minute": "30m",
    "30minutes": "30m",
    "half_hour": "30m",
    "half-hour": "30m",
    "60m": "1h",
    "60min": "1h",
    "1hour": "1h",
    "hour": "1h",
    "hourly": "1h",
}
SUPPORTED_INTERVALS = {"1d", "1h", "30m", "15m", "5m", "1m"}
AKSHARE_MINUTE_PERIODS = {"1m": "1", "5m": "5", "15m": "15", "30m": "30", "1h": "60"}


def _flatten_columns(frame: pd.DataFrame) -> pd.DataFrame:
    if isinstance(frame.columns, pd.MultiIndex):
        frame.columns = [
            "_".join(str(part) for part in column if part).strip("_") for column in frame.columns
        ]
    return frame


def normalize_datetime_values(values) -> pd.Series | pd.DatetimeIndex:
    datetimes = pd.to_datetime(values)
    if isinstance(datetimes, pd.Series):
        if datetimes.dt.tz is not None:
            return datetimes.dt.tz_localize(None)
        return datetimes
    if getattr(datetimes, "tz", None) is not None:
        return datetimes.tz_localize(None)
    return datetimes


def normalize_interval(interval: str | None) -> str:
    value = (interval or "1d").strip().lower()
    value = INTERVAL_ALIASES.get(value, value)
    if value not in SUPPORTED_INTERVALS:
        raise ValueError(f"Unsupported interval: {interval}. Supported intervals: {sorted(SUPPORTED_INTERVALS)}")
    return value


def is_daily_interval(interval: str | None) -> bool:
    return normalize_interval(interval) == "1d"


def _yfinance_interval(interval: str | None) -> str:
    normalized = normalize_interval(interval)
    return "60m" if normalized == "1h" else normalized


def _akshare_minute_period(interval: str | None) -> str:
    normalized = normalize_interval(interval)
    if normalized == "1d":
        raise ValueError("AkShare minute period is not defined for daily data.")
    return AKSHARE_MINUTE_PERIODS[normalized]


def _akshare_minute_datetime(raw_date: str, *, end_of_day: bool) -> str:
    timestamp = pd.Timestamp(raw_date)
    if timestamp.time() == pd.Timestamp("00:00:00").time():
        time_part = "15:00:00" if end_of_day else "09:30:00"
        return f"{timestamp.strftime('%Y-%m-%d')} {time_part}"
    return timestamp.strftime("%Y-%m-%d %H:%M:%S")


def _standardize_ohlcv_frame(frame: pd.DataFrame, symbol: str) -> pd.DataFrame:
    dataset = _flatten_columns(frame.copy()).reset_index(drop=False)
    rename_map = {
        "Datetime": "Date",
        "datetime": "Date",
        "date": "Date",
        "\u65e5\u671f": "Date",
        "\u65f6\u95f4": "Date",
        "\u5f00\u76d8": "Open",
        "\u6536\u76d8": "Close",
        "\u6700\u9ad8": "High",
        "\u6700\u4f4e": "Low",
        "\u6210\u4ea4\u91cf": "Volume",
        "\u6210\u4ea4\u989d": "Amount",
    }
    dataset = dataset.rename(
        columns={column: rename_map.get(str(column), str(column).split("_")[0]) for column in dataset.columns}
    )
    required = ["Date", "Open", "High", "Low", "Close", "Volume"]
    validate_columns(dataset, required)
    optional = ["Amount"] if "Amount" in dataset.columns else []
    normalized = dataset[required + optional].copy()
    normalized["Date"] = normalize_datetime_values(normalized["Date"])
    normalized["Symbol"] = symbol
    return ensure_amount_column(normalized)


def validate_columns(frame: pd.DataFrame, required: list[str]) -> None:
    missing = [column for column in required if column not in frame.columns]
    if missing:
        raise ValueError(f"Dataset is missing required columns: {missing}")


def ensure_amount_column(frame: pd.DataFrame) -> pd.DataFrame:
    dataset = frame.copy()
    validate_columns(dataset, ["Close"])
    if "Volume" not in dataset.columns:
        dataset["Volume"] = 0.0
    if "Amount" not in dataset.columns:
        dataset["Amount"] = dataset["Close"].astype(float) * dataset["Volume"].astype(float)
    dataset["Amount"] = pd.to_numeric(dataset["Amount"], errors="coerce").fillna(0.0)
    return dataset


def add_market_microstructure_columns(
    frame: pd.DataFrame,
    *,
    limit_up_bps: float = 0.0,
    limit_down_bps: float = 0.0,
    limit_tolerance_bps: float = 5.0,
) -> pd.DataFrame:
    validate_columns(frame, ["Date", "Symbol", "Close"])
    dataset = ensure_amount_column(frame)
    dataset["Date"] = normalize_datetime_values(dataset["Date"])
    dataset = dataset.sort_values(["Symbol", "Date"]).reset_index(drop=True)
    dataset["_session_date"] = dataset["Date"].dt.normalize()
    session_close = (
        dataset.groupby(["Symbol", "_session_date"], as_index=False)["Close"]
        .last()
        .rename(columns={"Close": "_session_close"})
    )
    session_close["prev_close"] = session_close.groupby("Symbol")["_session_close"].shift(1)
    dataset = dataset.merge(
        session_close[["Symbol", "_session_date", "prev_close"]],
        on=["Symbol", "_session_date"],
        how="left",
    )

    tolerance = max(float(limit_tolerance_bps), 0.0) / 10_000
    dataset["is_limit_up"] = False
    dataset["is_limit_down"] = False

    if limit_up_bps > 0:
        limit_up_rate = float(limit_up_bps) / 10_000
        limit_up_price = dataset["prev_close"] * (1.0 + limit_up_rate)
        dataset["is_limit_up"] = dataset["prev_close"].notna() & (
            dataset["Close"] >= limit_up_price * (1.0 - tolerance)
        )

    if limit_down_bps > 0:
        limit_down_rate = float(limit_down_bps) / 10_000
        limit_down_price = dataset["prev_close"] * max(0.0, 1.0 - limit_down_rate)
        dataset["is_limit_down"] = dataset["prev_close"].notna() & (
            dataset["Close"] <= limit_down_price * (1.0 + tolerance)
        )

    return dataset.drop(columns=["_session_date"]).sort_values(["Date", "Symbol"]).reset_index(drop=True)


def get_feature_columns(feature_set: str) -> list[str]:
    if feature_set not in FEATURE_SETS:
        raise ValueError(f"Unsupported feature set: {feature_set}")
    return FEATURE_SETS[feature_set]


def normalize_symbol(symbol: str, market: str) -> str:
    raw = symbol.strip().upper()
    if market != "cn":
        return raw
    if raw.endswith(".SS"):
        return raw[:-3] + ".SH"
    if raw.endswith(".SZ") or raw.endswith(".SH"):
        return raw
    if raw.startswith(("6", "9")):
        return f"{raw}.SH"
    return f"{raw}.SZ"


def normalize_yfinance_symbol(symbol: str, market: str) -> str:
    ticker = normalize_symbol(symbol, market)
    if market == "cn" and ticker.endswith(".SH"):
        return ticker[:-3] + ".SS"
    return ticker


def resolve_universe_symbols(universe: str, provider: str, explicit_symbols: list[str] | None = None) -> list[str]:
    symbols = [symbol for symbol in (explicit_symbols or []) if symbol]
    if symbols:
        return symbols
    if universe == "single_asset":
        return []
    if universe.lower() == "csi300":
        return _resolve_csi300_symbols_from_akshare() or FALLBACK_CSI300_SYMBOLS.copy()
    raise ValueError(f"Unsupported universe: {universe}")


def _resolve_csi300_symbols_from_akshare() -> list[str]:
    try:
        import akshare as ak
    except ImportError:
        return []
    try:
        frame = ak.index_stock_cons_csindex(symbol="000300")
    except Exception:
        return []
    if frame.empty:
        return []

    best_symbols: list[str] = []
    best_unique_count = 0
    for column in frame.columns:
        symbols = [_extract_cn_stock_symbol(value) for value in frame[column].astype(str).tolist()]
        symbols = [symbol for symbol in symbols if symbol]
        unique_count = len(set(symbols))
        if unique_count > best_unique_count:
            best_symbols = symbols
            best_unique_count = unique_count
    return list(dict.fromkeys(best_symbols))


def _extract_cn_stock_symbol(value: str) -> str:
    match = re.search(r"(\d{6})(?:\.(SH|SZ|SS))?", str(value).strip().upper())
    if not match:
        return ""
    suffix = match.group(2)
    code = match.group(1)
    if suffix:
        return normalize_symbol(f"{code}.{suffix}", "cn")
    return normalize_symbol(code, "cn")


def download_ohlcv(
    ticker: str,
    start_date: str,
    end_date: str,
    *,
    provider: str = "yfinance",
    market: str = "us",
    interval: str = "1d",
) -> pd.DataFrame:
    return download_symbol_data(
        provider=provider,
        symbol=ticker,
        start_date=start_date,
        end_date=end_date,
        market=market,
        interval=interval,
    )


def download_symbol_data(
    *,
    provider: str,
    symbol: str,
    start_date: str,
    end_date: str,
    market: str,
    interval: str = "1d",
) -> pd.DataFrame:
    if provider == "yfinance":
        return _download_from_yfinance(symbol, start_date, end_date, market, interval)
    if provider == "akshare":
        return _download_from_akshare(symbol, start_date, end_date, interval)
    raise ValueError(f"Unsupported data provider: {provider}")


def download_universe_data(
    *,
    provider: str,
    universe: str,
    start_date: str,
    end_date: str,
    market: str,
    symbols: list[str] | None = None,
    interval: str = "1d",
) -> pd.DataFrame:
    resolved_symbols = resolve_universe_symbols(universe, provider, symbols)
    if not resolved_symbols:
        raise ValueError(f"No symbols resolved for universe={universe}.")

    frames = []
    for symbol in resolved_symbols:
        frame = download_symbol_data(
            provider=provider,
            symbol=symbol,
            start_date=start_date,
            end_date=end_date,
            market=market,
            interval=interval,
        )
        frames.append(frame)

    combined = pd.concat(frames, ignore_index=True)
    return combined.sort_values(["Date", "Symbol"]).reset_index(drop=True)


def _download_from_yfinance(symbol: str, start_date: str, end_date: str, market: str, interval: str) -> pd.DataFrame:
    try:
        import yfinance as yf
    except ImportError as exc:
        raise ImportError("yfinance is required for provider='yfinance'.") from exc

    ticker = normalize_yfinance_symbol(symbol, market)
    normalized_symbol = normalize_symbol(symbol, market)
    frame = yf.download(
        tickers=ticker,
        start=start_date,
        end=end_date,
        interval=_yfinance_interval(interval),
        auto_adjust=False,
        progress=False,
    )
    if frame.empty:
        raise ValueError(f"No market data returned for {ticker}.")

    return _standardize_ohlcv_frame(frame, normalized_symbol)


def _download_from_akshare(symbol: str, start_date: str, end_date: str, interval: str) -> pd.DataFrame:
    try:
        import akshare as ak
    except ImportError as exc:
        raise ImportError("akshare is required for provider='akshare'.") from exc

    normalized_symbol = normalize_symbol(symbol, "cn")
    code = normalized_symbol.split(".")[0]
    if is_daily_interval(interval):
        start = start_date.replace("-", "")
        end = end_date.replace("-", "")
        frame = ak.stock_zh_a_hist(symbol=code, period="daily", start_date=start, end_date=end, adjust="")
    else:
        frame = ak.stock_zh_a_hist_min_em(
            symbol=code,
            start_date=_akshare_minute_datetime(start_date, end_of_day=False),
            end_date=_akshare_minute_datetime(end_date, end_of_day=True),
            period=_akshare_minute_period(interval),
            adjust="",
        )
    if frame.empty:
        raise ValueError(f"No market data returned for {normalized_symbol}.")

    return _standardize_ohlcv_frame(frame, normalized_symbol)


def build_features(frame: pd.DataFrame, feature_set: str = "legacy_basic") -> pd.DataFrame:
    validate_columns(frame, ["Date", "Close"])
    dataset = frame.copy()
    dataset["Date"] = normalize_datetime_values(dataset["Date"])
    if "Symbol" not in dataset.columns:
        dataset["Symbol"] = "SINGLE_ASSET"
    if "Volume" not in dataset.columns:
        dataset["Volume"] = 0.0
    dataset = ensure_amount_column(dataset)
    if "Open" not in dataset.columns:
        dataset["Open"] = dataset["Close"]
    if "High" not in dataset.columns:
        dataset["High"] = dataset["Close"]
    if "Low" not in dataset.columns:
        dataset["Low"] = dataset["Close"]

    dataset = dataset.sort_values(["Symbol", "Date"]).reset_index(drop=True)
    grouped = dataset.groupby("Symbol", group_keys=False)
    dataset["return_1d"] = grouped["Close"].pct_change().fillna(0.0)
    dataset["return_5d"] = grouped["Close"].pct_change(5).fillna(0.0)
    dataset["volume_zscore"] = grouped["Volume"].transform(_rolling_zscore)

    if feature_set == "legacy_basic":
        dataset["ma_fast_ratio"] = grouped["Close"].transform(lambda s: (s / s.rolling(5).mean()).fillna(1.0))
        dataset["ma_slow_ratio"] = grouped["Close"].transform(lambda s: (s / s.rolling(20).mean()).fillna(1.0))
        return dataset.sort_values(["Date", "Symbol"]).reset_index(drop=True)

    if feature_set != "alpha158":
        raise ValueError(f"Unsupported feature set: {feature_set}")

    dataset["return_20d"] = grouped["Close"].pct_change(20).fillna(0.0)
    dataset["ma_5_ratio"] = grouped["Close"].transform(lambda s: (s / s.rolling(5).mean()).fillna(1.0))
    dataset["ma_10_ratio"] = grouped["Close"].transform(lambda s: (s / s.rolling(10).mean()).fillna(1.0))
    dataset["ma_20_ratio"] = grouped["Close"].transform(lambda s: (s / s.rolling(20).mean()).fillna(1.0))
    dataset["ma_60_ratio"] = grouped["Close"].transform(lambda s: (s / s.rolling(60).mean()).fillna(1.0))
    grouped_returns = dataset.groupby("Symbol")["return_1d"]
    dataset["std_5"] = grouped_returns.transform(lambda s: s.rolling(5).std()).fillna(0.0)
    dataset["std_20"] = grouped_returns.transform(lambda s: s.rolling(20).std()).fillna(0.0)
    dataset["volume_ratio_5"] = grouped["Volume"].transform(
        lambda s: (s / s.rolling(5).mean()).replace([np.inf, -np.inf], np.nan).fillna(1.0)
    )
    dataset["volume_ratio_20"] = grouped["Volume"].transform(
        lambda s: (s / s.rolling(20).mean()).replace([np.inf, -np.inf], np.nan).fillna(1.0)
    )
    dataset["high_low_spread"] = ((dataset["High"] - dataset["Low"]) / dataset["Close"]).replace(
        [np.inf, -np.inf], 0.0
    ).fillna(0.0)
    dataset["open_close_ratio"] = (dataset["Open"] / dataset["Close"]).replace(
        [np.inf, -np.inf], 1.0
    ).fillna(1.0)
    dataset["momentum_20"] = grouped["Close"].transform(lambda s: (s / s.shift(20) - 1.0)).fillna(0.0)
    dataset["liquidity_score"] = np.log1p(dataset["Amount"].clip(lower=0)).astype(float)
    dataset["signal_score"] = (
        0.35 * dataset["return_20d"]
        + 0.25 * (dataset["ma_20_ratio"] - 1.0)
        + 0.15 * (dataset["ma_5_ratio"] - 1.0)
        + 0.15 * dataset["volume_zscore"]
        - 0.10 * dataset["std_20"]
    )
    return dataset.sort_values(["Date", "Symbol"]).reset_index(drop=True)


def _rolling_zscore(series: pd.Series, window: int = 20) -> pd.Series:
    mean = series.rolling(window).mean()
    std = series.rolling(window).std().replace(0, 1.0)
    return ((series - mean) / std).replace([np.inf, -np.inf], 0.0).fillna(0.0)


def filter_by_date_range(frame: pd.DataFrame, start_date: str, end_date: str) -> pd.DataFrame:
    dataset = frame.copy()
    dataset["Date"] = normalize_datetime_values(dataset["Date"])
    start = pd.Timestamp(start_date)
    end = pd.Timestamp(end_date)
    if len(str(end_date).strip()) <= 10:
        end = end + pd.Timedelta(days=1) - pd.Timedelta(nanoseconds=1)
    mask = (dataset["Date"] >= start) & (dataset["Date"] <= end)
    sort_columns = ["Date", "Symbol"] if "Symbol" in dataset.columns else ["Date"]
    return dataset.loc[mask].copy().sort_values(sort_columns).reset_index(drop=True)


def save_dataset(frame: pd.DataFrame, output_path: str | Path) -> None:
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    frame.to_csv(path, index=False)


def load_dataset(path: str | Path, *, market: str | None = None) -> pd.DataFrame:
    frame = pd.read_csv(path, parse_dates=["Date"])
    validate_columns(frame, ["Date", "Close"])
    if market and isinstance(frame.Date.dtype, pd.DatetimeTZDtype):
        zone = "Asia/Shanghai" if market == "cn" else "America/New_York"
        frame["Date"] = frame.Date.dt.tz_convert(zone)
    frame["Date"] = normalize_datetime_values(frame["Date"])
    sort_columns = ["Date", "Symbol"] if "Symbol" in frame.columns else ["Date"]
    return frame.sort_values(sort_columns).reset_index(drop=True)


def summarize_dataset_coverage(frame: pd.DataFrame) -> dict[str, object]:
    validate_columns(frame, ["Date"])
    if frame.empty:
        return {
            "row_count": 0,
            "symbol_count": 0,
            "calendar_count": 0,
            "start_date": "",
            "end_date": "",
            "expected_symbol_date_rows": 0,
            "observed_symbol_date_rows": 0,
            "coverage_ratio": 0.0,
            "min_rows_per_symbol": 0,
            "median_rows_per_symbol": 0.0,
            "max_rows_per_symbol": 0,
        }

    dataset = frame.copy()
    dataset["Date"] = normalize_datetime_values(dataset["Date"])
    if "Symbol" not in dataset.columns:
        dataset["Symbol"] = "SINGLE_ASSET"
    dataset = dataset.dropna(subset=["Date", "Symbol"]).copy()
    if dataset.empty:
        return {
            "row_count": 0,
            "symbol_count": 0,
            "calendar_count": 0,
            "start_date": "",
            "end_date": "",
            "expected_symbol_date_rows": 0,
            "observed_symbol_date_rows": 0,
            "coverage_ratio": 0.0,
            "min_rows_per_symbol": 0,
            "median_rows_per_symbol": 0.0,
            "max_rows_per_symbol": 0,
        }

    calendar_count = int(dataset["Date"].nunique())
    symbol_count = int(dataset["Symbol"].nunique())
    observed_rows = int(dataset.drop_duplicates(["Date", "Symbol"]).shape[0])
    expected_rows = int(calendar_count * symbol_count)
    rows_per_symbol = dataset.groupby("Symbol")["Date"].nunique()
    start_date = pd.Timestamp(dataset["Date"].min())
    end_date = pd.Timestamp(dataset["Date"].max())
    return {
        "row_count": int(len(dataset)),
        "symbol_count": symbol_count,
        "calendar_count": calendar_count,
        "start_date": _format_timestamp(start_date),
        "end_date": _format_timestamp(end_date),
        "expected_symbol_date_rows": expected_rows,
        "observed_symbol_date_rows": observed_rows,
        "coverage_ratio": float(observed_rows / expected_rows) if expected_rows else 0.0,
        "min_rows_per_symbol": int(rows_per_symbol.min()) if not rows_per_symbol.empty else 0,
        "median_rows_per_symbol": float(rows_per_symbol.median()) if not rows_per_symbol.empty else 0.0,
        "max_rows_per_symbol": int(rows_per_symbol.max()) if not rows_per_symbol.empty else 0,
    }


def _format_timestamp(timestamp: pd.Timestamp) -> str:
    if timestamp.time() == pd.Timestamp("00:00:00").time():
        return timestamp.strftime("%Y-%m-%d")
    return timestamp.strftime("%Y-%m-%d %H:%M:%S")


def export_qlib_bundle(frame: pd.DataFrame, output_dir: str | Path, *, universe: str, feature_set: str) -> Path:
    dataset = frame.copy()
    validate_columns(dataset, ["Date", "Symbol", "Close"])
    output_path = Path(output_dir)
    instruments_dir = output_path / "instruments"
    features_dir = output_path / "features"
    output_path.mkdir(parents=True, exist_ok=True)
    instruments_dir.mkdir(parents=True, exist_ok=True)
    features_dir.mkdir(parents=True, exist_ok=True)

    dataset["Date"] = normalize_datetime_values(dataset["Date"])
    calendar_path = output_path / "calendar.csv"
    has_intraday_times = bool((dataset["Date"].dt.time != pd.Timestamp("00:00:00").time()).any())
    date_format = "%Y-%m-%d %H:%M:%S" if has_intraday_times else "%Y-%m-%d"
    pd.Series(sorted(dataset["Date"].dt.strftime(date_format).unique())).to_csv(
        calendar_path, index=False, header=["date"]
    )

    active = dataset
    groups = ["Symbol"]
    if "is_member" in dataset:
        active = dataset.loc[dataset.is_member].sort_values(["Symbol", "Date"]).copy()
        ordinals = pd.DatetimeIndex(dataset.Date.unique()).sort_values().get_indexer(active.Date)
        active["_span"] = pd.Series(ordinals, index=active.index).groupby(active.Symbol).diff().ne(1).cumsum()
        groups.append("_span")
    instruments = (
        active.groupby(groups)["Date"].agg(["min", "max"]).reset_index()
        .rename(columns={"Symbol": "instrument", "min": "start", "max": "end"})
        [["instrument", "start", "end"]]
    )
    instruments["start"] = instruments["start"].dt.strftime(date_format)
    instruments["end"] = instruments["end"].dt.strftime(date_format)
    instruments.to_csv(instruments_dir / f"{universe}.csv", index=False)

    for symbol, symbol_frame in dataset.groupby("Symbol"):
        symbol_frame.sort_values("Date").to_csv(
            features_dir / f"{symbol.replace('.', '_')}.csv",
            index=False,
        )

    metadata = {
        "universe": universe,
        "feature_set": feature_set,
        "rows": int(len(dataset)),
        "symbols": int(dataset["Symbol"].nunique()),
        "coverage": summarize_dataset_coverage(dataset),
    }
    (output_path / "metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    return output_path
