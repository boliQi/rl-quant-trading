"""Cache daily CSI 300 inputs separately from the legacy static snapshot."""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import re
from pathlib import Path
import sys
import threading
import time

import pandas as pd
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from rl_quant_trading.common.data import normalize_symbol

REVISION = "c85b24f1f6ed69e8b615ebbe42f7e66b29b4c830"
INTERVALS = (
    "https://raw.githubusercontent.com/dongzhaohe321418-lab/csi300-spmo-index/"
    f"{REVISION}/data/processed/csi300_membership_intervals.csv"
)
INDEX = "https://www.csindex.com.cn/csindex-home/perf/index-perf"
QUOTES = "https://web.ifzq.gtimg.cn/appstock/app/fqkline/get"
_local = threading.local()


def cached(path, url, params=None):
    if path.exists():
        return path.read_bytes()
    if not hasattr(_local, "session"):
        _local.session = requests.Session()
    for attempt in range(3):
        try:
            time.sleep(0.3)
            response = _local.session.get(url, params=params, timeout=25)
            response.raise_for_status()
            if params is not None:
                record = response.json()
                if str(record["code"]) not in ("0", "200") or not record.get("data"):
                    raise ValueError(f"Empty response for {path.name}")
            elif not response.content.decode("utf-8-sig").startswith("code,name,start_date,end_date"):
                raise ValueError("Unexpected membership schema")
            tmp = path.with_suffix(".part")
            tmp.write_bytes(response.content)
            tmp.replace(path)
            return response.content
        except (ValueError, requests.RequestException):
            if attempt == 2:
                raise
            time.sleep(2 ** attempt)


def alternate_quotes(ticker, path):
    """Get unadjusted daily bars and cash/stock distributions via AkShare."""
    import akshare as ak

    code = ticker[2:]
    if ticker == "sh601989":
        # A delisted security no longer returned by some live feeds.
        url = ("https://raw.githubusercontent.com/AndyLongest/HistoricalIndexPrices/"
               "bdb5c01084b314a94edfad155547d9373d0d8191/data/csi300/constituents/"
               "SH601989/prices_daily.csv")
        frame = pd.read_csv(url)
        frame.columns = [col.title() for col in frame]
        for column in ("Open", "High", "Low", "Close"):
            frame[column] = frame[column].round(2)
    else:
        frame = _ak_bars(ak, code, ticker)
    frame = frame[["Date", "Open", "High", "Low", "Close", "Volume"]].copy()
    frame["Date"] = pd.to_datetime(frame.Date)
    frame["Dividend"] = 0.0
    frame["ShareFactor"] = 1.0
    actions = ak.stock_history_dividend_detail(symbol=code, indicator="分红")
    if not actions.empty:
        for _, event in actions[actions["进度"] == "实施"].iterrows():
            mask = frame.Date == pd.Timestamp(event["除权除息日"])
            frame.loc[mask, "Dividend"] = float(event["派息"]) / 10
            frame.loc[mask, "ShareFactor"] = 1 + (float(event["送股"]) + float(event["转增"])) / 10
    if frame.empty:
        raise ValueError(f"No alternate quotes for {ticker}")
    frame.to_csv(path, index=False)


def _ak_bars(ak, code, ticker):
    try:
        frame = ak.stock_zh_a_hist(symbol=code, start_date="20180101", end_date="20260819",
                                   timeout=15)
        frame = frame.rename(columns={"日期": "Date", "开盘": "Open", "收盘": "Close",
                                      "最高": "High", "最低": "Low", "成交量": "Volume"})
        frame["Volume"] *= 100
    except (ValueError, KeyError, requests.RequestException, TypeError):
        # Sina's JS runtime must only run in the main thread.
        frame = ak.stock_zh_a_daily(symbol=ticker, start_date="20180101", end_date="20260819")
        frame.columns = [col.title() for col in frame]
    return frame


def download(root, workers, cache_only=False):
    cache = root / "raw"
    cache.mkdir(parents=True, exist_ok=True)
    cached(cache / "intervals.csv", INTERVALS)
    members = pd.read_csv(cache / "intervals.csv", dtype=str)
    members = members[(members.end_date.fillna("2099") > "2018-01-01")
                      & (members.start_date <= "2026-08-19")].copy()
    members["Symbol"] = members.code.map(lambda s: normalize_symbol(s, "cn"))
    # 600485 was suspended throughout its remaining membership (through June 2018).
    members["suspended"] = members.Symbol.eq("600485.SH")
    members[["Symbol", "start_date", "end_date", "suspended"]].to_csv(root / "members.csv", index=False)
    cached(cache / "index.json", INDEX,
           {"indexCode": "000300", "startDate": "20180101", "endDate": "20260819"})
    cached(cache / "total_return.json", INDEX,
           {"indexCode": "H00300", "startDate": "20180101", "endDate": "20260819"})
    pause_primary = threading.Event()
    jobs = []
    for symbol, group in members.groupby("Symbol"):
        ticker = symbol[-2:].lower() + symbol[:6]
        start = max(pd.Timestamp("2018-01-01"), pd.Timestamp(group.start_date.min()) - pd.Timedelta(days=130))
        # Keep executable prices for holdings after the index drops a security.
        end = min(pd.Timestamp("2026-08-19"),
                  pd.Timestamp(group.end_date.fillna("2026-08-19").max()) + pd.Timedelta(days=120))
        while start <= end:
            stop = min(start + pd.Timedelta(days=849), end)
            jobs.append((ticker, str(start.date()), str(stop.date())))
            start = stop + pd.Timedelta(days=1)

    def fetch(job):
        ticker, start, end = job
        path = cache / f"{ticker}_{start}_{end}.json"
        if not path.exists() and (cache_only or pause_primary.is_set() or (cache / f"{ticker}.csv").exists()):
            return None
        try:
            content = cached(path, QUOTES, {"param": f"{ticker},day,{start},{end},640,"})
            if not json.loads(content)["data"][ticker].get("day"):
                raise ValueError("No daily bars")
            return path
        except (ValueError, KeyError, requests.RequestException) as exc:
            if isinstance(exc, requests.HTTPError) and exc.response.status_code in (403, 429, 501):
                pause_primary.set()
            print("Missing", job, exc, flush=True)

    files = []
    with ThreadPoolExecutor(max_workers=workers) as executor:
        for i, path in enumerate(executor.map(fetch, jobs), 1):
            if path:
                files.append(path)
            if i % 100 == 0:
                print(f"{i}/{len(jobs)} blocks checked", flush=True)
    print(f"Fetched {len(files)}/{len(jobs)} blocks for {members.Symbol.nunique()} symbols")
    ready = {p.stem for p in files}
    missing = sorted({sym for sym, start, stop in jobs if f"{sym}_{start}_{stop}" not in ready})
    for i, ticker in enumerate(missing):
        path = cache / f"{ticker}.csv"
        if ticker == "sh600485":
            continue
        if not path.exists():
            try:
                time.sleep(0.35)
                alternate_quotes(ticker, path)
            except Exception as exc:
                print(ticker, type(exc).__name__, str(exc)[:140], flush=True)
            if i % 10 == 0:
                print(f"Alternate quotes {i+1}/{len(missing)}", flush=True)
    return files, missing


def prepare_benchmarks(root, dates):
    """Use the price index calendar, then align the total return series to it."""
    sources = (("000300", "000300.SH", "index.json"), ("H00300", "H00300", "total_return.json"))
    result = []
    for code, symbol, filename in sources:
        raw = json.loads((root / "raw" / filename).read_bytes())
        index = pd.DataFrame(raw["data"])
        index["Date"] = pd.to_datetime(index.tradeDate, format="%Y%m%d")
        index["Symbol"] = symbol
        index["Close"] = pd.to_numeric(index.close)
        index = index[index.Date.between("2018-01-02", "2026-08-19")]
        # The total return feed includes a value for the 2018-06-18 exchange holiday.
        if code == "H00300":
            index = index[index.Date.isin(dates)]
        if (not index.indexCode.eq(code).all() or index.Date.duplicated().any()
                or not index.Close.gt(0).all() or set(index.Date) != dates):
            raise ValueError(f"Index {code} and quote calendars disagree")
        result.append(index[["Date", "Symbol", "Close"]].sort_values("Date"))
    pd.concat(result).to_csv(root / "benchmark.csv", index=False)


def assemble(root, files, missing):
    from rl_quant_trading.common.data import build_features
    from rl_quant_trading.common.point_in_time import apply_membership
    from rl_quant_trading.common.config import load_config

    cache = root / "raw"
    missing = set(missing)
    rows = []
    unclassified_actions = []
    for path in files:
        ticker = path.stem.split("_")[0]
        if ticker in missing:
            continue
        symbol = ticker[2:] + "." + ticker[:2].upper()
        for bar in json.loads(path.read_bytes())["data"][ticker]["day"]:
            dt, op, close, high, low, lots = bar[:6]
            dividend, factor = 0.0, 1.0
            for event in bar[6:]:
                if not isinstance(event, dict):
                    continue
                content = event.get("FHcontent", "")
                if not content:
                    unclassified_actions.append([symbol, dt])
                dividend += float(event.get("fh_sh") or 0) / 10
                factor += sum(float(n) for n in re.findall(r"[送转]([\d.]+)股", content)) / 10
            rows.append((dt, symbol, float(op), float(high), float(low), float(close),
                         float(lots) * 100, dividend, factor))
    columns = ["Date", "Symbol", "Open", "High", "Low", "Close", "Volume", "Dividend", "ShareFactor"]
    frames = [pd.DataFrame(rows, columns=columns)]
    del rows
    for ticker in sorted(missing):
        if ticker == "sh600485":
            continue
        path = cache / f"{ticker}.csv"
        if not path.exists():
            raise ValueError(f"Missing quotes for {ticker}. Re-run to resume the download.")
        frame = pd.read_csv(path)
        frame["Symbol"] = ticker[2:] + "." + ticker[:2].upper()
        frames.append(frame[columns])

    bars = pd.concat(frames, ignore_index=True)
    bars["Date"] = pd.to_datetime(bars.Date)
    bars = bars[bars.Date.between("2018-01-01", "2026-08-19") & bars.Volume.gt(0)].copy()
    prepare_benchmarks(root, set(bars.Date))
    cfg = load_config(Path(__file__).resolve().parents[1] / "configs/portfolio/cn_csi300_daily_expanded_ppo.yaml")
    cfg.data.membership_path = str(root / "members.csv")
    bars = apply_membership(bars, cfg)
    counts = bars.groupby("Date").is_member.sum()
    growth = bars.Symbol.str.startswith("30") & bars.Date.ge("2020-08-24")
    bars["LimitUpBps"] = 1000
    bars.loc[growth | bars.Symbol.str.startswith("688"), "LimitUpBps"] = 2000
    bars["LimitDownBps"] = bars.LimitUpBps
    # Chain total returns forward for features only. Matching always uses
    # raw opens and marks, plus the actual ex-date cash and share events.
    bars = bars.sort_values(["Symbol", "Date"]).reset_index(drop=True)
    previous = bars.groupby("Symbol").Close.shift()
    growth = (bars.Close * bars.ShareFactor + bars.Dividend) / previous
    factor = growth.fillna(1).groupby(bars.Symbol).cumprod() / bars.Close
    bars["Amount"] = bars.Close * bars.Volume
    prices = ["Open", "High", "Low", "Close"]
    signal_prices = bars.copy()
    signal_prices[prices] = bars[prices].mul(factor, axis=0)
    dataset = build_features(signal_prices, "alpha158")
    raw = bars.sort_values(["Date", "Symbol"]).reset_index(drop=True)
    dataset[prices] = raw[prices]
    dataset.to_csv(root / "daily.csv", index=False)
    counts.rename("quoted_members").to_csv(root / "coverage.csv")
    report = {
        "interval_source": INTERVALS, "index_source": INDEX, "index_codes": ["000300", "H00300"],
        "quote_source": QUOTES, "alternate_symbols": sorted(missing - {"sh600485"}),
        "fully_suspended": ["600485.SH"], "unclassified_actions": unclassified_actions,
        "quoted_symbols": int(dataset.Symbol.nunique()), "dates": len(counts), "rows": len(dataset),
        "quoted_members_min": int(counts.min()), "quoted_members_max": int(counts.max()),
        "missing_member_bars": int((300 - counts).sum()),
    }
    (root / "manifest.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print({k: v for k, v in report.items() if isinstance(v, int)})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path("data/csi300_history"))
    parser.add_argument("--workers", type=int, choices=range(1, 5), default=3)
    parser.add_argument("--use-cached-blocks", action="store_true")
    args = parser.parse_args()
    assemble(args.root, *download(args.root, args.workers, args.use_cached_blocks))
