"""Joint short/long paper portfolios on point-in-time index membership.

Run the Cartesian product of timing offsets on a common calendar. Each pair
starts with a single unit of wealth split into two independent cash reserves.
No margin or periodic transfers. Separate settlement sensitivities credit
identified cash proceeds only after a dated delay. The same
security cannot be opened twice. The two single-horizon controls are separate
accounts, so a zero-sized reserve cannot block another portfolio's orders.

The timing groups overlap. They describe sensitivity, not independent tests.
Portfolio weights are fixed *at inception* and then drift. Consequently the
fills and equity relative to each reserve can be computed once and recombined
for any strictly interior initial split. Orders use fractional shares.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np

from . import cash_exits, netting
from .long_range import TradingBands, PICKS, VOL_TARGET, risk_budget, annual, calendar_days
from .markets import MARKETS, iso, stamp
from .net import FeedError
from .report_check import REQUIRED
from .store import Store
from .timing import STRESS, in_opening_window

KEY = "joint_study_v1"
H = (5, 63)
MIXED = H[0] * H[1]
BAND = ("rule", "blend", "budget", "window", "control", "reports")
WEIGHTS = tuple(range(0, 101, 5))
# Mixed portfolios, then short-only controls, then long-only controls.
OFFSETS = np.array(
    [(s, long) for s in range(H[0]) for long in range(H[1])]
    + [(s, -1) for s in range(H[0])]
    + [(-1, long) for long in range(H[1])],
    dtype=np.int32,
)
SCHEDULE = tuple(
    tuple(np.flatnonzero(OFFSETS[:, k] == i) for i in range(h)) for k, h in enumerate(H)
)


class Accounts:
    """Parallel cash/holding ledgers. A delayed sale continues to occupy its slot."""

    def __init__(self, cost):
        self.fees = np.array([cost, cost + STRESS], float) * 0.5
        shape = (len(OFFSETS), 2, PICKS)
        self.asset = np.full(shape, -1, dtype=np.int32)
        self.due = np.zeros(shape, dtype=np.int32)
        self.mark = np.zeros(shape, dtype=float)
        self.units = np.zeros((*shape, 2), dtype=float)
        self.cash = np.ones((len(OFFSETS), 2, 2), dtype=float)
        self.equity = self.cash.copy()
        self.fills = np.zeros(shape[:2], np.int32)
        self.conflicts = np.zeros_like(self.fills)
        self.other = np.zeros_like(self.fills)
        self.unfunded = np.zeros_like(self.fills)
        self.attempts = np.zeros_like(self.fills)
        self.received = np.zeros_like(self.fills)
        self.full = np.zeros_like(self.fills)
        self.delayed = np.zeros_like(self.fills)
        self.blocked = np.zeros_like(self.fills)
        self.stale = np.zeros_like(self.fills)
        self.skips = np.zeros_like(self.fills)

    def open(self, p, bands, first, t, k, symbols, exposure, *, atr=None):
        """Signal at t. The only market data accessed after t are from next open."""
        h = H[k]
        scheduled = SCHEDULE[k][(t - first) % h]
        if symbols is None or exposure <= 0:
            self.skips[scheduled, k] += 1
            return
        if (
            len(symbols) != PICKS
            or np.any(symbols < 0)
            or np.any(symbols >= len(p.symbols))
            or len(np.unique(symbols)) != PICKS
        ):
            raise ValueError("模拟名单无效")
        self.attempts[scheduled, k] += PICKS
        prices = p.opens[t + 1, symbols].astype(float)
        market_ok = bands.entry(p, t + 1, symbols) & (prices > 0)
        if atr is not None:
            relative = prices / p.closes[t, symbols] - 1
            market_ok &= in_opening_window(relative, atr.astype(float), h)
        self.blocked[scheduled, k] += int((~market_ok).sum())
        if not market_ok.any():
            return
        owned = (self.asset[scheduled, :, :, None] == symbols[None, None, None, :]).any(axis=2)
        conflict = owned[:, 0] | owned[:, 1]
        self.other[scheduled, k] += (
            (owned[:, 1 - k] & market_ok[None, :]).sum(axis=1).astype(np.int32)
        )
        good = market_ok[None, :] & ~conflict
        self.conflicts[scheduled, k] += (conflict & market_ok[None, :]).sum(axis=1).astype(np.int32)
        free = self.asset[scheduled, k] < 0
        capacity = free.sum(axis=1)
        valid = good & (good.cumsum(axis=1) <= capacity[:, None])
        self.full[scheduled, k] += (good & ~valid).sum(axis=1).astype(np.int32)
        amount = (
            np.minimum(
                self.cash[scheduled, k],
                np.maximum(
                    0.0, self.cash[scheduled, k] - (1 - exposure) * self.equity[scheduled, k]
                ),
            )
            / PICKS
        )
        # Costs do not change security eligibility. With full capital locked, no
        # position is added. Each skipped order keeps its earmarked cash.
        # Ignore floating point dust on a fully invested reserve. A
        # pressure-only difference must not create a phantom position.
        funded = amount[:, 0, None] > self.equity[scheduled, k, 0, None] * 1e-14
        self.unfunded[scheduled, k] += (valid & ~funded).sum(axis=1).astype(np.int32)
        valid &= funded
        counts = valid.sum(axis=1)
        if not counts.any():
            return
        rows, rank = np.nonzero(valid)
        slots = np.nonzero(free & (free.cumsum(axis=1) <= counts[:, None]))[1]
        ids = scheduled[rows]
        self.asset[ids, k, slots] = symbols[rank]
        self.mark[ids, k, slots] = prices[rank]
        self.due[ids, k, slots] = t + h
        self.units[ids, k, slots] = amount[rows] / ((1 + self.fees) * prices[rank, None])
        self.cash[scheduled, k] -= amount * counts[:, None]
        self.cash[scheduled, k] = np.maximum(self.cash[scheduled, k], 0)
        self.fills[scheduled, k] += counts.astype(np.int32)

    def close(self, p, bands, d, receipts=()):
        holders = self.asset >= 0
        quotes = p.closes[d, self.asset]
        priced = np.isfinite(quotes) & (quotes > 0)
        self.stale += (holders & ~priced).sum(axis=2).astype(np.int32)
        np.copyto(self.mark, quotes, where=holders & priced)
        pending = holders & (self.due <= d)
        sell = pending & priced
        if pending.any():
            with np.errstate(invalid="ignore", divide="ignore"):
                sell[pending] &= bands.exit(p, d, self.asset[pending])
            self.delayed += (pending & ~sell & (self.due == d)).sum(axis=2).astype(np.int32)
        if sell.any():
            # A close sale cannot finance an earlier opening on this session.
            x, k, j = np.nonzero(sell)
            proceeds = self.units[x, k, j] * self.mark[x, k, j, None] * (1 - self.fees)
            np.add.at(self.cash, (x, k), proceeds)
            self.asset[sell] = -1
            self.mark[sell] = 0
            self.units[sell] = 0
        for receipt in receipts:
            if receipt.day != d or receipt.column < 0 or receipt.column >= len(p.symbols):
                raise ValueError("结算日或证券标识异常")
            x, k, j = np.nonzero(self.asset == receipt.column)
            if not len(x):
                continue
            # The cash consideration is per adjusted unit held, with no exchange
            # sale or fresh buy. Credit after all openings, even before maturity.
            np.add.at(self.cash, (x, k), self.units[x, k, j] * receipt.adjusted)
            np.add.at(self.received, (x, k), 1)
            self.asset[x, k, j] = -1
            self.mark[x, k, j] = 0
            self.units[x, k, j] = 0
        self.equity = self.cash + np.einsum("ijk,ijkl->ijl", self.mark, self.units)
        if not np.all(np.isfinite(self.equity) & (self.equity > 0)) or np.any(self.cash < 0):
            raise ValueError("双周期模拟资产异常")


def schedule(signals, paired, style):
    if style not in BAND:
        raise ValueError("请选择有效的检验方法")
    use_books = style in ("control", "reports")
    if use_books and paired is None:
        return None
    usable = {h: signals[h].ready.copy() for h in H}
    if use_books:
        for h in H:
            usable[h] &= paired.coverage >= REQUIRED
    common = np.flatnonzero(usable[5] & usable[63])
    if not len(common):
        return None
    return int(common[0]), usable


def simulate(p, signals, paired, style, *, check=None, receipts=None):
    setup = schedule(signals, paired, style)
    if not setup:
        return None
    first, available = setup
    method = "rule" if style in ("control", "rule") else "blend"
    n = len(p.dates)
    dates = p.dates[first:]
    if len(dates) <= max(H) or calendar_days(dates[0], dates[-1]) < 365:
        return None
    if style in ("control", "reports") and any(available[h].sum() < 252 for h in H):
        return None
    ref_open = p.index[first + 1, 1]
    if not np.isfinite(ref_open) or ref_open <= 0:
        raise ValueError("基准没有有效开盘价")
    benchmark = np.r_[1.0, p.index[first + 1 :, 4] / ref_open]
    if not np.all(np.isfinite(benchmark) & (benchmark > 0)):
        raise ValueError("指数估值异常")
    bands = TradingBands(p)
    books = Accounts(p.market.cost_bps / 10000)
    credits = {}
    for event in (receipts or {}).values():
        credits.setdefault(event.day, []).append(event)
    path = np.ones((len(dates), len(OFFSETS), 2), dtype=float)
    for t in range(first, n - 1):
        if check and t % 128 == 0:
            check()
        for k in (1, 0):
            h = H[k]
            if t + h >= n:
                continue
            if not available[h][t]:
                books.open(p, bands, first, t, k, None, 0)
                continue
            symbols = paired.top[h][t] if style == "reports" else signals[h].top[method][t]
            weight = risk_budget(p, t, symbols) if style in ("budget", "window") else 1.0
            atr = signals[h].atr[method][t] if style == "window" else None
            books.open(p, bands, first, t, k, symbols, weight, atr=atr)
        books.close(p, bands, t + 1, credits.get(t + 1, ()))
        path[t - first + 1] = books.equity[:, :, 0]
    return dates, path, books, benchmark


def _paths(path, weight):
    if weight == 0:
        return path[..., MIXED + H[0] :, 1]
    if weight == 1:
        return path[..., MIXED : MIXED + H[0], 0]
    return path[..., :MIXED, 0] * weight + path[..., :MIXED, 1] * (1 - weight)


def _stable(x):
    return round(float(x), 8)


def _execution(books):
    """Every eligible order is assigned one outcome. Do not sum medians."""

    def totals(index, k):
        fields = (
            "attempts",
            "fills",
            "blocked",
            "conflicts",
            "other",
            "full",
            "unfunded",
            "received",
        )
        counts = {name: int(getattr(books, name)[index, k].sum()) for name in fields}
        if (
            counts["attempts"]
            != sum(counts[k] for k in ("fills", "blocked", "conflicts", "full", "unfunded"))
            or counts["other"] > counts["conflicts"]
        ):
            raise ValueError("双周期订单统计不平")
        return counts

    return {
        "mixedShort": totals(slice(None, MIXED), 0),
        "mixedLong": totals(slice(None, MIXED), 1),
        "onlyShort": totals(slice(MIXED, MIXED + H[0]), 0),
        "onlyLong": totals(slice(MIXED + H[0], None), 1),
    }


def scenario(dates, path, books, benchmark, *, ratios=WEIGHTS):
    days = calendar_days(dates[0], dates[-1])
    years = 365.2425 / days
    baseline = annual(benchmark[-1], days)
    result = {}
    for value in ratios:
        share = value / 100
        values = _paths(path, share)
        terminal = values[-1]
        stressed = _paths(books.cash[:, :, 1], share)
        growth = terminal**years - 1
        hard = stressed**years - 1
        worst = (values / np.maximum.accumulate(values, axis=0) - 1).min(axis=0)
        short_weight = (
            path[-1, :MIXED, 0] * share / terminal if 0 < share < 1 else np.array([share])
        )
        result[str(value)] = {
            "phases": len(growth),
            "annual": _stable(np.median(growth)),
            "low": _stable(growth.min()),
            "high": _stable(growth.max()),
            "pressure": _stable(np.median(hard)),
            "positive": int((hard > 0).sum()),
            "beat": int((growth > baseline).sum()),
            "stressBeat": int((hard > baseline).sum()),
            "draw": _stable(np.median(worst)),
            "worst": _stable(worst.min()),
            "endWeight": _stable(np.median(short_weight)),
            "unreleased": _stable(np.median(1 - _paths(books.cash[:, :, 0], share) / terminal)),
            "firstNet": _stable(terminal[0] - 1),
            "firstDraw": _stable(worst[0]),
            "firstHard": _stable(stressed[0] - 1),
        }
    # First group chart only. All statistics above always use full daily marks.
    offsets = np.unique(np.linspace(0, len(dates) - 1, min(700, len(dates)), dtype=int))
    annuals = np.r_[np.flatnonzero(np.diff(dates // 10000) != 0), len(dates) - 1]

    def trace(i):
        return [
            iso(dates[i]),
            *map(
                _stable,
                (
                    path[i, 0, 0],
                    path[i, 0, 1],
                    path[i, MIXED, 0],
                    path[i, MIXED + H[0], 1],
                    benchmark[i],
                ),
            ),
        ]

    def diagnostics(k):
        values = {
            label: int(np.median(getattr(books, label)[:MIXED, k]))
            for label in ["fills", "conflicts", "full", "blocked", "delayed", "skips", "stale"]
        }
        values["locked"] = int((books.asset[:MIXED, k] >= 0).sum(axis=-1).max())
        return values

    return {
        "start": iso(dates[0]),
        "end": iso(dates[-1]),
        "sessions": len(dates) - 1,
        "hold": _stable(baseline),
        "indexDraw": _stable(np.min(benchmark / np.maximum.accumulate(benchmark) - 1)),
        "splits": result,
        "execution": _execution(books),
        "short": diagnostics(0),
        "long": diagnostics(1),
        "chart": [trace(i) for i in offsets],
        "years": [trace(i) for i in annuals],
    }


def evaluate(p, member, expected, meta, signals, paired, report=print, *, styles=BAND, check=None):
    arms = {}
    cash = member if meta.get("mode") == "usplus" else None
    schedules = {}
    if cash is not None:
        for lag in cash_exits.LAGS:
            receipts, _ = cash_exits.schedule(p, cash, lag)
            if receipts:
                schedules[str(lag)] = receipts
    for key in styles:
        outcome = simulate(p, signals, paired, key, check=check)
        if outcome is None:
            report(p.market.code, key, "有效样本不足")
            continue
        data = scenario(*outcome)
        del outcome
        for lag, receipts in schedules.items():
            alternative = simulate(p, signals, paired, key, check=check, receipts=receipts)
            compare = scenario(*alternative)
            del alternative
            if any(compare[field] != data[field] for field in ("start", "end", "sessions", "hold")):
                raise ValueError("结算对照与组合区间不一致")
            data.setdefault("settlements", {})[lag] = {
                "matched": len(receipts),
                "execution": compare["execution"],
                "splits": compare["splits"],
            }
        first = int(np.searchsorted(p.dates, int(data["start"].replace("-", ""))))
        if member is not None and expected is not None:
            use = (expected > 0) & (np.arange(len(expected)) >= first)
            if use.any():
                valid = (np.isfinite(p.closes) & member).sum(axis=1)[use] / expected[use]
                data["coverage"] = {
                    "from": iso(p.dates[use][0]),
                    "median": _stable(np.median(valid)),
                    "low": int((valid < 0.8).sum()),
                    "unknown": int(len(expected) - first - use.sum()),
                }
        report(p.market.code, key, data["start"], data["end"], data["splits"]["35"])
        arms[key] = data
    if not arms:
        raise FeedError("当前档案没有足够的双周期样本")
    return {
        "market": p.market.code,
        "name": meta["name"],
        "asOf": iso(p.dates[-1]),
        "created": stamp(),
        "cost": p.market.cost_bps,
        "stress": round(STRESS * 10000),
        "slots": PICKS,
        "budget": VOL_TARGET,
        "required": REQUIRED,
        "financial": paired.source if paired is not None else None,
        "styles": arms,
        "orders": netting.study(
            p,
            signals,
            report,
            cash_members=cash,
            check=check,
        ),
    }


def publish(db, result):
    m = result["market"]
    if (db.latest(m) or {}).get("asOf") != result["asOf"]:
        raise FeedError("行情版本已变化，请重新检验")
    db.put(KEY, m, result)


def build(db, tape, m, *, report=None, check=None):
    from .history import progress, train_universe

    version = db.latest(m, version_only=True)
    notify = report or progress
    result = evaluate(
        *train_universe(db, tape, m, "members", report=notify), report=notify, check=check
    )
    if m == "us" and tape.get("sp_ohlcv_v1", "us"):
        result["expanded"] = evaluate(
            *train_universe(db, tape, m, "usplus", report=notify), report=notify, check=check
        )
    if db.latest(m, version_only=True) != version:
        raise FeedError("工作区已更新，请重试")
    if check:
        check()
    publish(db, result)
    return result


def main():
    parser = argparse.ArgumentParser(description="在历史成分上检验短期与长期共用本金的组合")
    parser.add_argument("--root", type=Path, default=Path("data/studio"))
    parser.add_argument("--market", choices=["all", *MARKETS], default="all")
    arguments = parser.parse_args()
    db = Store(arguments.root)
    tape = Store(db.root / "history")
    for m in MARKETS if arguments.market == "all" else [arguments.market]:
        build(db, tape, m)


if __name__ == "__main__":
    main()
