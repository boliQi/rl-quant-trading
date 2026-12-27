"""Execution sensitivity for overlapping candidate lists, with paired opening auctions.

A signal frozen after close t determines target quantities at that close. Rebalance
at t+1 open, then at t+h+1 open. The full-rebuild and net-order legs share the same
targets as fractions of their own prior NAV and the same auction prices. Four
simulations run together: full/base, full/stress, net/base and net/stress.
This is a liquidity and turnover diagnostic, not the close-exit backtest.
"""

from __future__ import annotations

from collections import Counter, defaultdict

import numpy as np

from .long_range import PICKS, TradingBands, calendar_days, risk_budget
from .markets import iso
from .timing import STRESS


class Auction:
    def __init__(self, round_trip, stress=STRESS, *, receipts=None):
        self.half = np.array([round_trip, round_trip + stress] * 2) * 0.5
        self.nav = np.ones(4)
        self.cash = self.nav.copy()
        self.cols = np.empty(0, dtype=int)
        self.mark = np.empty(0)
        self.units = np.zeros((0, 4))
        self.halts = np.zeros(4, dtype=int)
        self.blocked = np.zeros(4, dtype=int)
        self.repeats = self.signals = 0
        self.last = None
        self.receipts = receipts
        self.credited = {"full": set(), "net": set()}

    def _credit(self, day, stop, cols, held, prices, values):
        """A fixed cash payment replaces the mark, never an opening sale.

        The schedule has no tradable prices following the final close through
        the credit. Cash is only reusable at a later rebalance. Keep the cash
        leg free of trading fees and out of reported trading volume.
        """
        for slot, col in enumerate(cols):
            r = self.receipts.get(int(col))
            if r is None or not day <= r.day < stop:
                continue
            if r.column != col or not np.isfinite(r.adjusted) or r.adjusted <= 0:
                raise ValueError("收购现金金额或证券不一致")
            i = r.day - day
            if held[slot, 0] > 0:
                self.credited["full"].add(int(col))
            if held[slot, 2] > 0:
                self.credited["net"].add(int(col))
            amount = r.adjusted * held[slot]
            values[i:] += amount - prices[i:, slot, None] * held[slot]
            self.cash += amount
            held[slot] = 0

    def cycle(self, p, bands, day, stop, selected, weight):
        """Mark closes on [day,stop). Release delayed exits only on a tradable open."""
        if day < 1 or not day < stop <= len(p.dates) or not 0 <= weight <= 1:
            raise ValueError("调仓窗口或目标权重错误")
        if selected is None or weight == 0:
            selected = np.empty(0, dtype=int)
        if len(selected):
            if (
                len(selected) != PICKS
                or np.unique(selected).size != PICKS
                or np.any(selected < 0)
                or np.any(selected >= len(p.symbols))
            ):
                raise ValueError("候选必须完整且不重复")
            self.signals += len(selected)
            if self.last is not None:
                self.repeats += np.isin(selected, self.last).sum()
        self.last = selected
        cols = np.union1d(self.cols, selected)
        if not len(cols):
            return np.broadcast_to(self.nav, (stop - day, 4)), np.zeros((stop - day, 4))

        # Prior quantities are fixed at the decision close. The open is used
        # solely for fills, marking residual positions and limiting cash spent.
        old = np.zeros((len(cols), 4))
        live = np.searchsorted(cols, self.cols)
        old[live] = self.units
        desired = np.zeros_like(old)
        if len(selected):
            basis = p.closes[day - 1, selected].astype(float)
            if not (np.isfinite(basis) & (basis > 0)).all():
                raise ValueError("信号日缺成交收盘")
            desired[np.searchsorted(cols, selected)] = self.nav * weight / (PICKS * basis[:, None])

        quote = p.opens[day, cols].astype(float)
        known = np.isfinite(quote) & (quote > 0)
        price = np.where(known, quote, 0)
        m = price.copy()
        m[live] = np.where(known[live], quote[live], self.mark)
        sell = old.copy()
        sell[:, 2:] = np.maximum(0, old[:, 2:] - desired[:, 2:])
        permitted = bands.sell_open(p, day, cols)
        pending = sell.copy()
        pending[permitted] = 0
        self.halts += (pending > 1e-13).sum(axis=0)
        sell[~permitted] = 0
        remaining = old - sell
        sold = price @ sell
        self.cash += sold * (1 - self.half)

        buy = np.maximum(0, desired - remaining)
        accept = known & bands.entry(p, day, cols)
        self.blocked += (buy[~accept] > 1e-13).sum(axis=0)
        buy[~accept] = 0
        # Never fund a purchase with locked value. Pro-rate all approved
        # purchases if the opening prices would exceed cash or the risk cap.
        max_spend = np.minimum(self.cash, np.maximum(0, self.nav * weight - m @ remaining))
        requested = (price @ buy) * (1 + self.half)
        scale = np.divide(max_spend, requested, out=np.ones(4), where=requested > 0)
        buy *= np.minimum(1, scale)
        bought = price @ buy
        self.cash -= bought * (1 + self.half)
        if (self.cash < -1e-10).any():
            raise ValueError("成交金额超过现金余额")
        self.cash = np.maximum(self.cash, 0)
        held = remaining + buy
        turnover = np.zeros((stop - day, 4))
        turnover[0] = (bought + sold) / self.nav
        active = np.any(held > 0, axis=1)
        cols = cols[active]
        held = held[active]
        m = m[active]
        pending = pending[active]
        prices = p.closes[day:stop, cols].astype(float)
        if not (np.isfinite(prices) & (prices > 0)).all():
            table = np.vstack([m, prices])
            valid = np.isfinite(table) & (table > 0)
            indices = np.maximum.accumulate(
                np.where(valid, np.arange(len(table))[:, None], 0), axis=0
            )
            prices = table[indices[1:], np.arange(len(cols))]
        # Between successful retries holdings are constant. Mark those
        # stretches together, including delistings with no later open.
        values = np.empty_like(turnover)
        start = 0
        ix = np.flatnonzero(np.any(pending > 0, axis=1))
        if len(ix):
            possible = np.isfinite(p.opens[day + 1 : stop, cols[ix]]).any(axis=1)
            for i in np.flatnonzero(possible) + 1:
                d = day + i
                allowed = bands.sell_open(p, d, cols[ix])
                sold_ids = ix[allowed]
                if len(sold_ids):
                    values[start:i] = self.cash + prices[start:i] @ held
                    start = i
                    released = p.opens[d, cols[sold_ids]].astype(float) @ pending[sold_ids]
                    self.cash += released * (1 - self.half)
                    turnover[i] = released
                    held[sold_ids] -= pending[sold_ids]
                    ix = ix[~allowed]
                    if not len(ix):
                        break
        values[start:] = self.cash + prices[start:] @ held
        if self.receipts:
            self._credit(day, stop, cols, held, prices, values)
        turnover[1:] /= values[:-1]
        active = np.any(held > 0, axis=1)
        self.cols = cols[active]
        self.units = held[active]
        self.mark = prices[-1, active]
        self.nav = values[-1]
        if not np.all(np.isfinite(values) & (values > 0)) or (self.units < 0).any():
            raise ValueError("净值或持仓数量异常")
        return values, turnover


def _med(x):
    return round(float(np.median(x)), 8)


def summarize(dates, paths, flow, hold, end_cash, halts, blocked, fee):
    years = calendar_days(dates[0], dates[-1]) / 365.2425
    if years < 1:
        return None
    end = paths[-1]
    rate = (end / paths[0]) ** (1 / years) - 1
    stress = (end_cash / paths[0]) ** (1 / years) - 1
    draws = (paths / np.maximum.accumulate(paths, axis=0) - 1).min(axis=0)
    traded = flow.sum(axis=0) / years
    benchmark = float(hold[-1] / hold[0]) ** (1 / years) - 1

    def side(j):
        return {
            "annual": _med(rate[:, j]),
            "pressure": _med(stress[:, j + 1]),
            "draw": _med(draws[:, j]),
            "worst": round(float(draws[:, j].min()), 8),
            "traded": _med(traded[:, j]),
            "fees": _med(traded[:, j] * fee / 2),
            "beat": int(np.sum(rate[:, j] > benchmark)),
            "stressBeat": int(np.sum(stress[:, j + 1] > benchmark)),
            "blocked": _med(blocked[:, j]),
            "delayed": _med(halts[:, j]),
            "unreleased": _med(1 - end_cash[:, j] / end[:, j]),
        }

    change = rate[:, 2] - rate[:, 0]
    return {
        "start": iso(dates[0]),
        "end": iso(dates[-1]),
        "baseline": round(benchmark, 8),
        "full": side(0),
        "net": side(2),
        "better": int((change > 1e-10).sum()),
        "delta": _med(change),
        "stressDelta": _med(stress[:, 3] - stress[:, 1]),
        "saved": _med(traded[:, 0] - traded[:, 2]),
        "phases": [
            [round(float(x), 8) for x in row]
            for row in np.column_stack(
                (
                    rate[:, 0],
                    rate[:, 2],
                    stress[:, 1],
                    stress[:, 3],
                    traded[:, 0],
                    traded[:, 2],
                    draws[:, 0],
                    draws[:, 2],
                )
            )
        ],
    }


def compare(p, signal, horizon, *, budget, receipts=None, check=None):
    """Run every start offset over the same dates. Idle reserves earn no interest."""
    n = len(p.dates)
    good = np.flatnonzero(signal.ready)
    if not len(good):
        return None
    first = int(good[0])
    dates = p.dates[first:]
    if len(dates) < horizon * 2 + 1 or calendar_days(dates[0], dates[-1]) < 366:
        return None
    fee = p.market.cost_bps / 10000
    bands = TradingBands(p)
    paths = np.ones((len(dates), horizon, 4))
    flow = np.zeros_like(paths)
    cash = np.empty((horizon, 4))
    halts = np.zeros_like(cash)
    blocked = np.zeros_like(cash)
    ratios = []
    residual = defaultdict(list)
    hits = {"net": Counter(), "full": Counter()}
    for offset in range(horizon):
        if check:
            check()
        book = Auction(fee, receipts=receipts)
        for day in range(first + 1 + offset, n, horizon):
            if check and (day - first - 1 - offset) // horizon % 128 == 0:
                check()
            stop = min(day + horizon, n)
            t = day - 1
            slots = signal.top["blend"][t] if day + horizon < n and signal.ready[t] else None
            risk = risk_budget(p, t, slots) if budget else 1.0
            current = slice(day - first, stop - first)
            paths[current, offset], flow[current, offset] = book.cycle(
                p, bands, day, stop, slots, risk
            )
        cash[offset] = book.cash
        halts[offset] = book.halts
        blocked[offset] = book.blocked
        if book.signals:
            ratios.append(book.repeats / book.signals)
        for k in hits:
            hits[k].update(book.credited[k])
        for j, units, mark in zip(book.cols, book.units, book.mark):
            residual[int(j)].append((units * mark / book.nav)[[0, 2]])
    hold = np.r_[1.0, p.index[first + 1 :, 4] / p.index[first + 1, 1]]
    if not np.all(np.isfinite(hold) & (hold > 0)):
        raise ValueError("指数开收盘缺失")
    all_days = summarize(dates, paths, flow, hold, cash, halts, blocked, fee)
    if all_days is None:
        return None
    all_days["shared"] = _med(ratios) if ratios else None
    all_days["residual"] = []
    for col, weights in residual.items():
        prices = np.flatnonzero(np.isfinite(p.closes[:, col]))
        values = np.asarray(weights)
        all_days["residual"].append(
            {
                "security": p.symbols[col],
                "last": iso(p.dates[prices[-1]]) if len(prices) else None,
                **{
                    key: {
                        "phases": int(np.count_nonzero(values[:, i] > 0)),
                        "weight": round(float(values[:, i].sum() / horizon), 10),
                    }
                    for i, key in enumerate(("full", "net"))
                },
            }
        )
    if receipts:
        all_days["credits"] = {p.symbols[col]: {k: hits[k][col] for k in hits} for col in receipts}
    return all_days


def study(p, signals, report=print, *, cash_members=None, check=None):
    result = {}
    settlements = {}
    if cash_members is not None:
        from . import cash_exits

        settlements = {lag: cash_exits.schedule(p, cash_members, lag) for lag in cash_exits.LAGS}
    for k in ("budget", "blend"):
        groups = {}
        for h in (5, 63):
            row = compare(p, signals[h], h, budget=k == "budget", check=check)
            if row:
                if settlements:
                    row["settlements"] = {}
                    for lag, (receipts, details) in settlements.items():
                        if not receipts:
                            continue
                        alternative = compare(
                            p, signals[h], h, budget=k == "budget", receipts=receipts, check=check
                        )
                        if not alternative or any(
                            row[field] != alternative[field]
                            for field in ("start", "end", "baseline")
                        ):
                            raise ValueError("收购对照与原换仓区间不一致")
                        alternative["deals"] = details
                        row["settlements"][str(lag)] = alternative
                report(
                    p.market.code, k, h, "netting", row["start"], row["net"]["annual"], row["delta"]
                )
                groups[str(h)] = row
        if groups:
            result[k] = groups
    return result
