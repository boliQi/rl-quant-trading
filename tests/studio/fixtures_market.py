"""Deterministic, entirely synthetic data for offline integration and browser tests."""

from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd

from rl_quant_trading.studio.markets import MARKETS, date_id
from rl_quant_trading.studio.store import Store

NOW = datetime(2026, 12, 26, 8, tzinfo=timezone.utc)


def histories(m="cn", count=30, sessions=800, now=NOW):
    mk = MARKETS[m]
    day = mk.completed(now)
    days = pd.bdate_range(end=day, periods=sessions + 110)
    dt = np.array([date_id(t.date()) for t in days if mk.session(t.date())][-sessions:])
    generator = np.random.default_rng(723)
    out = {}
    for i in range(count + 1):
        symbol = {"cn": f"{600000 + i:06d}.SH", "hk": f"{700 + i:05d}.HK", "us": f"SIM{i}"}[m]
        if i == count:
            symbol = mk.benchmark
        growth = 0.0006 * (1 + i % 3)
        close = 8.0 * (1 + generator.normal(growth, 0.009, len(dt))).cumprod()
        op = np.r_[close[0], close[:-1]] * (1 + generator.normal(0, 0.002, len(dt)))
        out[symbol] = np.column_stack(
            (
                dt,
                op,
                np.maximum(op, close) * 1.006,
                np.minimum(op, close) * 0.994,
                close,
                generator.integers(26_000_000, 85_000_000, len(dt)),
                close,
            )
        )
    return out


def seed(db: Store, m="cn", count=30, sessions=800, now=NOW):
    mk = MARKETS[m]
    day = mk.completed(now)
    listing, quotes, profiles, reports = {}, {}, {}, {}
    observed = (now - timedelta(minutes=5)).isoformat(timespec="seconds")
    for i, (symbol, bars) in enumerate(histories(m, count, sessions, now).items()):
        db.write_bars(m, symbol, "fixture", bars)
        if symbol == mk.benchmark:
            continue
        lot = 1 if m == "us" else 100
        name = f"模拟企业{i:02d}"
        sector = f"行业{i % 6}"
        listing[symbol] = {
            "name": name,
            "board": "SH" if m == "cn" else "HKEX" if m == "hk" else "NASDAQ",
            "lot": lot,
            "pinyin": f"mnqy{i:02d}",
            "sector": sector,
        }
        profiles[symbol] = {"sector": sector, "tradeLot": lot}
        op, hi, lo, last, shares, _ = bars[-1, 1:].tolist()
        prev = float(bars[-2, 4])
        quotes[symbol] = {
            "name": name,
            "date": str(day),
            "price": last,
            "prev": prev,
            "change": round((last / prev - 1) * 100, 2),
            "amount": last * shares,
            "shares": shares,
            "cap": 1.2e10 + i * 4e8,
            "pe": 10 + i % 12,
            "open": op,
            "high": hi,
            "low": lo,
        }
        reports[symbol] = {
            "period": str(day - timedelta(days=80)),
            "published": str(day - timedelta(days=42)),
            "kind": "累计",
            "roe": 12 + i / 5,
            "profit": 1e8 + i,
            "sales": 3e9 + i,
            "salesYoY": 3 + i % 16,
            "profitYoY": 15 + (i % 15),
            "observed": observed,
        }
        for key in ("filings", "search_news", "stock_news"):
            db.put(key, m, {"fetched": observed, "data": []}, symbol)
    db.put("listings", m, {"day": str(day), "instruments": listing, "logs": []})
    db.put("quotes", m, quotes)
    db.put("reports", m, reports)
    db.put("profiles", m, profiles)
    return listing
