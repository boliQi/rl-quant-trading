"""Match price-only trials to one passive, distribution-adjusted fund per market."""

from __future__ import annotations

import argparse
from dataclasses import replace
from datetime import date, datetime
import json
from pathlib import Path
from statistics import median

import numpy as np

from . import experiments, prices
from .long_range import annual, calendar_days
from .markets import MARKETS, UTC, date_id, iso
from .net import Client, FeedError
from .timing import STRESS

FUNDS = {"cn": "510300.SH", "hk": "02800.HK", "us": "SPY"}
COMMON = 20160101
# Keep several months of observations before the earliest possible purchase.
SINCE = date(2015, 1, 1)
TOLERANCE = 0.0003


def checked_fund(raw, market, through):
    """Reject unexplained adjustment jumps and distributions inconsistent with prices."""
    bars = prices.parse_chart(raw, market, FUNDS[market.code], {}, through, since=SINCE)
    events = raw["chart"]["result"][0].get("events", {})
    if events.get("splits") or events.get("capitalGains"):
        raise FeedError("基金有拆分或其他分派，需另核复权口径")
    dividends = {}
    for item in events.get("dividends", {}).values():
        day = datetime.fromtimestamp(int(item["date"]), UTC).astimezone(market.tz).date()
        if not SINCE <= day <= through:
            continue
        amount = float(item["amount"])
        d = date_id(day)
        if not np.isfinite(amount) or amount <= 0 or d in dividends:
            raise FeedError("基金分红金额无效或日期重复")
        dividends[d] = amount
    if not dividends or not set(dividends).issubset(bars[1:, 0]):
        raise FeedError("无法将基金分红与交易日对应")
    factor = bars[:, 6] / bars[:, 4]
    changes = 1 - factor[:-1] / factor[1:]
    cash = np.array([dividends.get(int(d), 0) for d in bars[1:, 0]])
    if np.any(np.abs(changes - cash / bars[:-1, 4]) > TOLERANCE):
        raise FeedError("基金复权变化与分红不符")
    return bars, sorted(map(iso, dividends))


def annualized_fund(first, last, days, cost):
    """One round trip. Ex-date buyers do not receive the entry day's distribution."""
    raw = last[4] / first[1]
    adjusted = last[6] / (first[1] * (first[6] / first[4]))

    def result(ratio, fee):
        half = fee / 2
        return annual(ratio * (1 - half) / (1 + half), days)

    return {
        "raw": result(raw, cost),
        "adjusted": result(adjusted, cost),
        "free": result(adjusted, 0),
        "stress": result(adjusted, cost + STRESS),
    }


def compare(dates, phases, bars, cost):
    """Use exactly the same matched rows for every method, including cash-only starts."""
    calendar = {iso(d): i for i, d in enumerate(dates)}
    funds = {iso(row[0]): row for row in bars}
    pairs, excluded = [], []
    for k, trial in enumerate(phases):
        signal, exit_day = trial["start"], trial["end"]
        first = calendar[signal] + 1
        end = calendar[exit_day]
        days = trial["days"]
        if first > end or days != calendar_days(dates[first - 1], dates[end]):
            raise ValueError("配对日期不一致")
        entry = iso(dates[first])
        row = {"offset": k, "signal": signal, "entry": entry, "end": exit_day}
        absent = sorted({entry, exit_day} - funds.keys())
        if absent or days < 365:
            excluded.append({**row, "missing": absent, "short": days < 365})
            continue

        stats = trial["stats"]
        fund = annualized_fund(funds[entry], funds[exit_day], days, cost)
        methods = {}
        for name, rec in stats.items():
            if name in ("index", "hold"):
                continue
            methods[name] = {
                "annual": rec["annual"],
                "stress": rec["stressAnnual"],
                "hard": rec["hardAnnual"],
                "edge": rec["stressAnnual"] - fund["stress"],
                "edgeHard": rec["hardAnnual"] - fund["stress"],
            }
        pairs.append(
            {
                **row,
                "days": days,
                "cycles": trial["cycles"],
                "hold": stats["hold"]["annual"],
                "fund": fund,
                "methods": methods,
            }
        )

    result = {"pairs": pairs, "excluded": excluded, "total": len(phases)}
    if not pairs:
        return result
    summary = {}
    for name in pairs[0]["methods"]:
        rows = [x["methods"][name] for x in pairs]
        summary[name] = {
            **{k: median(row[k] for row in rows) for k in rows[0]},
            "worst": min(row["edge"] for row in rows),
            "beats": sum(int(row["edge"] > 0) for row in rows),
            "beatsHard": sum(int(row["edgeHard"] > 0) for row in rows),
            "beatsFree": sum(
                int(row["stress"] > p["fund"]["free"]) for row, p in zip(rows, pairs, strict=True)
            ),
        }
    result.update(
        hold=median(item["hold"] for item in pairs),
        fund={key: median(item["fund"][key] for item in pairs) for key in pairs[0]["fund"]},
        methods=summary,
    )
    return result


def match(p, raw, trials, scope):
    through = date.fromisoformat(iso(p.dates[-1]))
    bars, dividends = checked_fund(raw, p.market, through)
    first = COMMON if scope == "full" else experiments.SCOPES[scope]
    dates = p.dates[p.dates >= first]
    if not len(dates):
        raise ValueError("指定区间没有可用交易日")
    return {
        "market": p.market.code,
        "symbol": FUNDS[p.market.code],
        "from": iso(dates[0]),
        "through": str(through),
        "costBps": p.market.cost_bps,
        "extraBps": round(STRESS * 10000),
        "dividends": [d for d in dividends if d >= iso(dates[0])],
        "missing": [iso(d) for d in np.setdiff1d(dates, bars[:, 0])],
        "trials": {
            h: {
                case: compare(dates, phases, bars, p.market.cost_bps / 10000)
                for case, phases in cases.items()
            }
            for h, cases in trials.items()
        },
    }


def replay(p, signals, raw, scopes):
    forecasts = {h: replace(s, ready=s.ready & (p.dates >= COMMON)) for h, s in signals.items()}
    return {key: match(p, raw, experiments.replay(p, forecasts, key, print), key) for key in scopes}


def main():
    from .history_sources import read_inputs
    from .long_range import forecast
    from .store import Store

    parser = argparse.ArgumentParser(description="复核与同日持有指数基金的差距")
    parser.add_argument("--market", choices=MARKETS, required=True)
    parser.add_argument("--wide", action="store_true")
    parser.add_argument("--root", type=Path, default=Path("data/studio"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--chart", type=Path, help="使用本机保存的 Yahoo 日线和分红 JSON")
    args = parser.parse_args()
    code = args.market
    db = Store(args.root)
    if args.wide:
        state = db.latest(code)
        if not state or state["coverage"].get("provisional"):
            raise ValueError("请先核对收盘数据")
        p = experiments.current_panel(db, state)
    else:
        mode = "usplus" if code == "us" else "members"
        p, mask, _, _ = read_inputs(db, Store(db.root / "history"), code, mode)
    through = date.fromisoformat(iso(p.dates[-1]))
    raw = (
        json.loads(args.chart.read_text(encoding="utf8"))
        if args.chart
        else prices.yahoo_chart(Client(), p.market, FUNDS[code], through, since=SINCE)
    )
    # Fail fast before a long training run.
    checked_fund(raw, p.market, through)
    if args.wide:
        signals = experiments.current_signals(p)
        keys = ("wide",)
    else:
        signals = forecast(p, mask, print, alternatives=True)
        keys = ("full", "recent")
    data = replay(p, signals, raw, keys)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False), encoding="utf8")


if __name__ == "__main__":
    main()
