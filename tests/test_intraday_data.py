import sys
from types import SimpleNamespace

import pandas as pd

from rl_quant_trading.common.data import (
    add_market_microstructure_columns,
    download_ohlcv,
    filter_by_date_range,
    normalize_interval,
    normalize_yfinance_symbol,
    resolve_universe_symbols,
)


def test_normalize_interval_aliases() -> None:
    assert normalize_interval("30min") == "30m"
    assert normalize_interval("hourly") == "1h"
    assert normalize_interval("daily") == "1d"


def test_normalize_yfinance_symbol_uses_shanghai_suffix() -> None:
    assert normalize_yfinance_symbol("600519.SH", "cn") == "600519.SS"
    assert normalize_yfinance_symbol("000001.SZ", "cn") == "000001.SZ"


def test_resolve_csi300_uses_akshare_constituents_for_any_provider(monkeypatch) -> None:
    fake_akshare = SimpleNamespace(
        index_stock_cons_csindex=lambda symbol: pd.DataFrame(
            {
                "name": ["AAA", "BBB", "CCC"],
                "code": ["000001", "600519", "300750"],
            }
        )
    )
    monkeypatch.setitem(sys.modules, "akshare", fake_akshare)

    assert resolve_universe_symbols("csi300", "yfinance") == ["000001.SZ", "600519.SH", "300750.SZ"]


def test_akshare_intraday_download_uses_minute_endpoint(monkeypatch) -> None:
    calls = {}

    def fake_stock_zh_a_hist_min_em(symbol, start_date, end_date, period, adjust):
        calls.update(
            {
                "symbol": symbol,
                "start_date": start_date,
                "end_date": end_date,
                "period": period,
                "adjust": adjust,
            }
        )
        return pd.DataFrame(
            {
                "时间": ["2024-01-02 10:00:00", "2024-01-02 10:30:00"],
                "开盘": [10.0, 10.1],
                "收盘": [10.1, 10.2],
                "最高": [10.2, 10.3],
                "最低": [9.9, 10.0],
                "成交量": [1000, 1200],
                "成交额": [10100, 12240],
            }
        )

    fake_akshare = SimpleNamespace(stock_zh_a_hist_min_em=fake_stock_zh_a_hist_min_em)
    monkeypatch.setitem(sys.modules, "akshare", fake_akshare)

    frame = download_ohlcv(
        "000001.SZ",
        "2024-01-02",
        "2024-01-02",
        provider="akshare",
        market="cn",
        interval="30m",
    )

    assert calls["symbol"] == "000001"
    assert calls["period"] == "30"
    assert calls["start_date"] == "2024-01-02 09:30:00"
    assert calls["end_date"] == "2024-01-02 15:00:00"
    assert frame["Symbol"].iloc[0] == "000001.SZ"
    assert frame["Date"].dt.hour.tolist() == [10, 10]
    assert frame["Amount"].tolist() == [10100, 12240]


def test_yfinance_hourly_download_maps_interval(monkeypatch) -> None:
    calls = {}

    def fake_download(**kwargs):
        calls.update(kwargs)
        return pd.DataFrame(
            {
                "Open": [100.0],
                "High": [101.0],
                "Low": [99.0],
                "Close": [100.5],
                "Volume": [1000],
            },
            index=pd.DatetimeIndex(["2024-01-02 10:00:00"], name="Datetime"),
        )

    fake_yfinance = SimpleNamespace(download=fake_download)
    monkeypatch.setitem(sys.modules, "yfinance", fake_yfinance)

    frame = download_ohlcv(
        "AAPL",
        "2024-01-02",
        "2024-01-03",
        provider="yfinance",
        market="us",
        interval="1h",
    )

    assert calls["interval"] == "60m"
    assert frame["Date"].iloc[0] == pd.Timestamp("2024-01-02 10:00:00")
    assert frame["Symbol"].iloc[0] == "AAPL"


def test_intraday_limit_flags_use_previous_session_close() -> None:
    frame = pd.DataFrame(
        [
            {"Date": "2024-01-01 14:30:00", "Symbol": "AAA", "Close": 10.0, "Volume": 1000},
            {"Date": "2024-01-02 10:00:00", "Symbol": "AAA", "Close": 10.2, "Volume": 1000},
            {"Date": "2024-01-02 10:30:00", "Symbol": "AAA", "Close": 11.0, "Volume": 1000},
        ]
    )

    marked = add_market_microstructure_columns(frame, limit_up_bps=1000, limit_down_bps=1000)

    second_bar = marked.loc[marked["Date"] == pd.Timestamp("2024-01-02 10:30:00")].iloc[0]
    assert second_bar["prev_close"] == 10.0
    assert bool(second_bar["is_limit_up"])


def test_filter_by_date_range_includes_full_intraday_end_date() -> None:
    frame = pd.DataFrame(
        {
            "Date": pd.to_datetime(["2024-01-02 10:00:00", "2024-01-02 14:30:00", "2024-01-03 10:00:00"]),
            "Symbol": ["AAA", "AAA", "AAA"],
            "Close": [10.0, 10.2, 10.3],
        }
    )

    filtered = filter_by_date_range(frame, "2024-01-02", "2024-01-02")

    assert len(filtered) == 2
