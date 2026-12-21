"""Cutoffs, membership and benchmark alignment shared by research and replay."""
from __future__ import annotations

from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

from rl_quant_trading.common.config import AppConfig
from rl_quant_trading.common.data import is_daily_interval, normalize_datetime_values, normalize_interval, validate_columns


def cutoff_time(value: str | date | pd.Timestamp, market: str = "cn") -> pd.Timestamp:
    ts = pd.Timestamp(value)
    if pd.isna(ts):
        raise ValueError("Invalid as-of timestamp")
    if ts.tzinfo is not None:
        zone = "Asia/Shanghai" if market == "cn" else "America/New_York"
        ts = ts.tz_convert(zone).tz_localize(None)
    if len(str(value).strip()) == 10:
        ts = ts.normalize() + pd.Timedelta(days=1) - pd.Timedelta(nanoseconds=1)
    return ts


def visible_bars(frame: pd.DataFrame, cutoff, config: AppConfig) -> pd.DataFrame:
    ts = cutoff_time(cutoff, config.app.market)
    dates = pd.to_datetime(frame["Date"])
    if dates.dt.tz is not None:
        zone = "Asia/Shanghai" if config.app.market == "cn" else "America/New_York"
        dates = dates.dt.tz_convert(zone).dt.tz_localize(None)
        frame = frame.assign(Date=dates)
    if is_daily_interval(config.data.interval):
        hour = 15 if config.app.market == "cn" else 16
        dates = dates.dt.normalize() + pd.Timedelta(hours=hour)
    elif config.data.provider == "yfinance":
        # These intraday timestamps refer to the start of a bar.
        interval = normalize_interval(config.data.interval)
        dates = dates + pd.Timedelta(interval.replace("m", "min"))
    visible = frame.loc[dates <= ts].copy()
    if visible.empty:
        raise ValueError(f"No completed bars as of {ts}")
    return visible


def apply_membership(frame: pd.DataFrame, config: AppConfig) -> pd.DataFrame:
    """Retain out-of-universe quotes for marking and liquidation, never for ranking."""
    data = config.data
    result = frame.copy()
    result["Date"] = normalize_datetime_values(result["Date"])
    if result.duplicated(["Date", "Symbol"]).any() or result[["Date", "Symbol"]].isna().any().any():
        raise ValueError("Expected one non-null row per Date and Symbol")
    if not data.membership_path:
        if data.expected_members:
            raise ValueError("A historical membership file is required")
        if "is_member" not in result:
            result["is_member"] = True
        return result

    path = Path(data.membership_path)
    intervals = pd.read_csv(path, dtype={"Symbol": str})
    validate_columns(intervals, ["Symbol", "start_date", "end_date"])
    intervals["start_date"] = pd.to_datetime(intervals["start_date"]).astype(result.Date.dtype)
    intervals["end_date"] = pd.to_datetime(intervals["end_date"]).fillna(pd.Timestamp("2262-04-10"))
    if intervals[["Symbol", "start_date"]].isna().any().any() or (
        intervals.start_date >= intervals.end_date
    ).any():
        raise ValueError("Invalid membership interval")
    intervals = intervals.sort_values(["Symbol", "start_date"])
    if (intervals.groupby("Symbol")["end_date"].shift() > intervals.start_date).any():
        raise ValueError("Overlapping membership intervals")
    dates = pd.DatetimeIndex(result.Date.dt.normalize().unique()).sort_values()
    if data.membership_valid_through and dates.max() > pd.Timestamp(data.membership_valid_through):
        raise ValueError("Membership data is stale for the requested dates")
    if data.expected_members:
        starts = intervals.start_date.sort_values().searchsorted(dates, side="right")
        ends = intervals.end_date.sort_values().searchsorted(dates, side="right")
        if np.any(starts - ends != data.expected_members):
            raise ValueError("Incomplete historical membership coverage")
        active = intervals[(intervals.start_date <= dates.max()) & (intervals.end_date > dates.min())]
        if "suspended" in active:
            active = active[~active.suspended]
        missing = sorted(set(active.Symbol) - set(result.Symbol))
        if missing:
            raise ValueError(f"Missing price histories for members: {missing[:10]}")
    # A symbol can exit and re-enter the index. End dates are exclusive.
    indexed = result[["Symbol", "Date"]].assign(row=np.arange(len(result)))
    joined = pd.merge_asof(indexed.sort_values("Date"), intervals.sort_values("start_date"),
                           by="Symbol", left_on="Date", right_on="start_date")
    eligible = joined.Date < joined.end_date
    if "suspended" in joined:
        eligible &= joined.suspended.eq(False)
    result["is_member"] = eligible.to_numpy()[np.argsort(joined.row.to_numpy())]
    if not result.groupby("Date").is_member.any().all():
        raise ValueError("No active constituents on one or more dates")
    return result


def benchmark_prices(frame: pd.DataFrame, config: AppConfig, *, symbol: str | None = None) -> pd.Series | None:
    """A named benchmark must exist for every evaluation bar, without forward filling."""
    symbol = symbol or config.workflow.benchmark
    if symbol == "universe_mean":
        return None
    path = config.data.benchmark_path
    raw = pd.read_csv(path, parse_dates=["Date"]) if path else frame
    validate_columns(raw, ["Date", "Symbol", "Close"])
    rows = raw[raw.Symbol == symbol]
    if rows.empty:
        raise ValueError(f"Benchmark {symbol} missing. Supply data.benchmark_path or explicitly "
                         "set workflow.benchmark to universe_mean for a synthetic comparison.")
    series = rows.set_index("Date").Close.astype(float)
    series.index = pd.DatetimeIndex(series.index)
    if not series.index.is_unique:
        raise ValueError(f"Duplicate benchmark dates for {symbol}")
    calendar = pd.DatetimeIndex(frame.Date.unique()).sort_values()
    if path and len(calendar):
        within = series.index[(series.index >= calendar.min()) & (series.index <= calendar.max())]
        if not within.difference(calendar).empty:
            raise ValueError(f"Benchmark {symbol} has trading dates absent from the portfolio")
    aligned = series.reindex(calendar)
    if not np.isfinite(aligned).all() or (aligned <= 0).any():
        raise ValueError(f"Benchmark {symbol} has missing or invalid closes")
    return aligned
