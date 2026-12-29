"""Independent long-run, all-start-day tests on dated and retrospective universes.

Price factors only. Do not use current company reports, media, ranks, account
data or model-generated text to reconstruct historical trades.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
import math

import numpy as np

from .challengers import challengers
from .cn_archive import (
    LIMIT_KNOWN,
    DOWN_AT_CLOSE,
    UP_AT_OPEN,
    RESTRICTED,
    OPEN_FLOOR_KNOWN,
    DOWN_AT_OPEN,
)
from .factors import Panel, factors, ranks
from .learning import LOOKBACK, rolling_scores
from .markets import HORIZONS, iso
from .validation import _predict, _train, labels, limits, PICKS
from .timing import OPEN_WINDOWS, STRESS, in_opening_window

POOL = 20
METHODS = ("rule", "momentum", "blend", "rolling")
ARMS = (*METHODS, "guard", "budget")
VERSION = 7
VOL_TARGET = 0.12
VOL_DAYS = 60
VOL_MIN = 48


def drawdown(nav):
    capital = np.r_[1.0, nav]
    return float(np.min(capital / np.maximum.accumulate(capital) - 1))


def annual(nav, days):
    return float(nav ** (365.2425 / days) - 1) if days >= 365 else None


def calendar_days(first, last):
    return (date.fromisoformat(iso(last)) - date.fromisoformat(iso(first))).days


def distribution(values):
    if not len(values):
        return None
    return {
        "n": len(values),
        "mean": float(np.mean(values)),
        "median": float(np.median(values)),
        "win": float(np.mean(values > 0)),
        "low": float(np.min(values)),
        "high": float(np.max(values)),
    }


def index_background(series, name, source):
    """Use closes only. Overlapping windows are distribution samples, not a portfolio."""
    dates = series[:, 0].astype(np.int32)
    prices = series[:, 4]
    if (
        not len(prices)
        or not np.all(np.isfinite(prices) & (prices > 0))
        or np.any(np.diff(dates) <= 0)
    ):
        raise ValueError("请提供连续、递增的有效指数收盘资料")
    spans = {h: prices[h:] / prices[:-h] - 1 for h in HORIZONS}
    years = []
    for y in np.unique(dates // 10000):
        lo, hi = np.searchsorted(dates, [y * 10000, (y + 1) * 10000])
        base = prices[max(0, lo - 1)]
        nav = prices[lo:hi] / base
        years.append(
            {
                "year": int(y),
                "start": iso(dates[lo]),
                "end": iso(dates[hi - 1]),
                "n": int(hi - lo),
                "net": float(nav[-1] - 1) if lo else None,
                "drawdown": drawdown(nav),
                "windows": {str(h): distribution(v[lo:hi]) for h, v in spans.items()},
            }
        )
    return {
        "name": name,
        "source": source,
        "start": iso(dates[0]),
        "end": iso(dates[-1]),
        "n": len(prices),
        "windows": {str(h): distribution(v) for h, v in spans.items()},
        "years": years,
    }


@dataclass
class Signals:
    count: np.ndarray
    ready: np.ndarray
    top: dict[str, np.ndarray]
    fits: list[dict]
    atr: dict[str, np.ndarray] | None = None
    reserve: np.ndarray | None = None

    @classmethod
    def empty(cls, n):
        return cls(
            np.zeros(n, np.int32),
            np.zeros(n, bool),
            {method: np.full((n, PICKS), -1, np.int32) for method in METHODS},
            [],
        )


def _training_target(p, f, horizon):
    if p.market.code != "cn":
        return labels(p, f, horizon)
    # Use the same dated execution tests in training and evaluation.
    bands = TradingBands(p)
    end = f.days + horizon
    target = np.full(f.valid.shape, np.nan, np.float32)
    for i in np.flatnonzero(end < len(p.dates)):
        start = f.days[i] + 1
        stop = end[i]
        gain = p.closes[stop] / p.opens[start] - 1
        ok = (
            f.valid[i]
            & np.isfinite(gain)
            & bands.entry(p, start, slice(None))
            & bands.exit(p, stop, slice(None))
        )
        target[i, ok] = gain[ok]
    return target, end


def _years(p):
    return np.unique(p.dates // 10000).astype(int).tolist()


def _leaders(totals, mask, count=PICKS):
    # Keep a deterministic symbol-order tie break.
    return np.argsort(-np.where(mask, totals, -np.inf), axis=1, kind="stable")[:, :count]


def fit_block(
    p: Panel, member, years, signals, *, observer=None, alternatives=False, observe_scores=None
):
    """Bound memory by chunking two test years and the necessary trailing observations.

    Sampling phases are fixed relative to the first calendar session in this
    panel. Neither deleting the right tail nor changing the chunk size can move
    the training grid. A split never uses a label exiting on or after it.
    """
    n = len(p.dates)
    first = int(np.searchsorted(p.dates, years[0] * 10000 + 101))
    last = int(np.searchsorted(p.dates, (years[-1] + 1) * 10000 + 101))
    previous = int(np.searchsorted(p.dates, (years[0] - 3) * 10000 + 101))
    start = max(0, min(first - LOOKBACK - max(HORIZONS), previous) - 130)
    stop = min(n, last + max(HORIZONS))
    span = slice(start, stop)
    test_start = max(126, first - start)
    if last - start <= test_start:
        return
    # Drop symbols completely absent from this block. They would be invalid
    # in every cross section and would contribute neither features nor labels.
    valid = np.isfinite(p.closes[span])
    if member is not None:
        valid &= member[span]
    cols = np.flatnonzero(np.any(valid, axis=0))
    if len(cols) < POOL:
        return
    sub = p.at(span)
    if len(cols) < len(p.symbols):
        sub.symbols = [p.symbols[i] for i in cols]
        for key in ("opens", "closes", "highs", "lows", "volume", "raw"):
            setattr(sub, key, np.ascontiguousarray(getattr(sub, key)[:, cols]))
        if sub.constraints is not None:
            sub.constraints = np.ascontiguousarray(sub.constraints[:, cols])
        if sub.turnover is not None:
            sub.turnover = np.ascontiguousarray(sub.turnover[:, cols])
    days = np.arange(126, last - start, dtype=np.int32)
    days = days[((days + start) % 5 == 0) | (days >= test_start)]
    flag = member[span][:, cols] if member is not None else None
    if sub.constraints is not None:
        tradable = (sub.constraints & RESTRICTED) == 0
        flag = tradable if flag is None else (flag & tradable)
    f = factors(sub, days, membership=flag)
    atr = f.raw["atr"]
    f.raw.clear()
    sample = f.valid.sum(axis=1)
    t = f.days + start
    for h in HORIZONS:
        out = signals[h]
        available = (t >= first) & (t + h < n) & (sample >= POOL)
        # Before true OHLC observations start, most historical index series
        # contain four identical values. Never treat those as executable opens.
        liquid = np.r_[0, np.cumsum(p.index[:, 2] > p.index[:, 3])]
        available &= (liquid[t + 1] - liquid[t - 19]) >= 19
        selected = np.flatnonzero(available)
        if not len(selected):
            continue
        out.count[t[selected]] = sample[selected]
        target, end = _training_target(sub, f, h)
        train_ok = np.zeros(len(selected), bool)
        rolling, _ = rolling_scores(
            sub, f, target, end, h, selected, since=0, anchor=-start, trained=train_ok
        )
        for y in years:
            split = y * 10000 + 101
            eligible = train_ok & (p.dates[t[selected]] // 10000 == y)
            rows = selected[eligible]
            if not len(rows):
                continue
            model, report = _train(
                sub, f, target, end, split, h, since=(y - 3) * 10000 + 101, anchor=-start
            )
            if model is None:
                continue
            if not report["lastLabel"] or report["lastLabel"] >= report["split"]:
                raise ValueError("训练数据超出可用日期")
            rule = f.rule[h][rows]
            valid = f.valid[rows]
            pred = _predict(model, f, rows)
            rule_rank = ranks(rule, valid)
            blend = 0.65 * rule_rank + 0.35 * pred
            extra = (
                challengers(f, rows, h, rule_rank, pred, rolling[eligible]) if alternatives else {}
            )
            positions = t[rows]
            if observe_scores is not None:
                observe_scores(h, positions, cols, valid, blend, atr[rows])
            out.ready[positions] = True
            out.fits.append(report)
            if out.atr is None:
                for name in extra:
                    out.top[name] = np.full_like(out.top["rule"], -1)
                out.atr = {
                    name: np.full_like(top, np.nan, dtype=np.float32)
                    for name, top in out.top.items()
                }
            for method, scores in (
                ("rule", rule),
                ("momentum", f.momentum[rows]),
                ("blend", blend),
                ("rolling", rolling[eligible]),
                *extra.items(),
            ):
                if not np.all(np.isfinite(scores[valid])):
                    raise ValueError("无效历史排序")
                if alternatives and method == "blend":
                    if out.reserve is None:
                        out.reserve = np.full_like(out.top["blend"], -1)
                    order = _leaders(scores, valid, 2 * PICKS)
                    chosen = order[:, :PICKS]
                    out.reserve[positions] = cols[order[:, PICKS:]]
                else:
                    chosen = _leaders(scores, valid)
                out.top[method][positions] = cols[chosen]
                out.atr[method][positions] = atr[rows[:, None], chosen]
    if observer is not None:
        observer.capture(sub, cols, f, t, first, signals)


def forecast(
    p,
    member=None,
    progress=None,
    block=2,
    *,
    observer=None,
    alternatives=False,
    observe_scores=None,
):
    if block < 1:
        raise ValueError("分段参数无效")
    if member is not None and (member.shape != p.closes.shape or member.dtype != bool):
        raise ValueError("成分记录与证券不匹配")
    signals = {h: Signals.empty(len(p.dates)) for h in HORIZONS}
    years = _years(p)
    for i in range(0, len(years), block):
        chunk = years[i : i + block]
        fit_block(
            p,
            member,
            chunk,
            signals,
            observer=observer,
            alternatives=alternatives,
            observe_scores=observe_scores,
        )
        if progress:
            progress(chunk[-1], *[int(np.count_nonzero(v.ready)) for v in signals.values()])
    return signals


class TradingBands:
    """Prefer documented limits. Use approximate board bands outside the dated archive."""

    def __init__(self, p):
        self.current = limits(p)
        self.prior = self.current.copy()
        self.dates = p.dates
        self.china = p.market.code == "cn"
        if self.china:
            self.prior[[s.startswith("30") for s in p.symbols]] = 0.099

    def at(self, t):
        return self.prior if self.dates[t] < 20200824 else self.current

    def entry(self, p, t, cols):
        move = p.opens[t, cols] / p.closes[t - 1, cols] - 1
        allowed = move < self.at(t)[cols]
        if p.constraints is not None:
            gate = p.constraints[t, cols]
            allowed = np.where(gate & LIMIT_KNOWN, (gate & UP_AT_OPEN) == 0, allowed)
            allowed = allowed & ((gate & RESTRICTED) == 0)
        return np.isfinite(p.opens[t, cols]) & allowed

    def exit(self, p, t, cols):
        close = p.closes[t, cols]
        if not self.china:
            return np.isfinite(close)
        allowed = close / p.closes[t - 1, cols] - 1 > -self.at(t)[cols]
        if p.constraints is not None:
            gate = p.constraints[t, cols]
            allowed = np.where(gate & LIMIT_KNOWN, (gate & DOWN_AT_CLOSE) == 0, allowed)
        return np.isfinite(close) & allowed

    def sell_open(self, p, t, cols):
        price = p.opens[t, cols]
        if not self.china:
            return np.isfinite(price) & (price > 0)
        allowed = price / p.closes[t - 1, cols] - 1 > -self.at(t)[cols]
        if p.constraints is not None:
            gate = p.constraints[t, cols]
            allowed = np.where(gate & OPEN_FLOOR_KNOWN, (gate & DOWN_AT_OPEN) == 0, allowed)
        return np.isfinite(price) & (price > 0) & allowed


def trend_scale(index):
    """A predeclared, defensive comparison using the index close at t."""
    c = index[:, 4].astype(float)
    total = np.r_[0.0, np.cumsum(c)]

    def mean(n):
        return np.r_[np.full(n - 1, np.nan), (total[n:] - total[:-n]) / n]

    return 1.0 - 0.5 * (c < mean(120)) - 0.5 * (mean(20) < mean(60))


def risk_budget(p, t, symbols):
    """Size the existing blend using only fully observed trailing basket returns.

    This is an exploratory, unlevered comparison, not an estimate of future risk.
    It deliberately leaves the capital in cash if a risk estimate is unavailable.
    """
    if symbols is None or t < VOL_DAYS:
        return 0.0
    prior = p.closes[t - VOL_DAYS : t + 1, symbols].astype(np.float64)
    with np.errstate(divide="ignore", invalid="ignore"):
        returns = prior[1:] / prior[:-1] - 1
    complete = np.isfinite(returns).all(axis=1)
    if np.count_nonzero(complete) < VOL_MIN:
        return 0.0
    basket = np.mean(returns[complete], axis=1)
    annual_risk = np.std(basket, ddof=1) * math.sqrt(252)
    return min(1.0, float(VOL_TARGET / annual_risk)) if annual_risk > 0 else 0.0


def windows(dates, nav, reference):
    """Daily trailing windows on one path, including cash and delayed exits.

    These observations overlap heavily. Use realized cumulative returns, without
    pretending they are independent estimates or converting them to annual rates.
    """
    levels = np.r_[1.0, nav]
    index = np.r_[1.0, reference]
    out = []
    for sessions in (252, 756, 1260):
        if len(nav) < sessions:
            continue
        returns = levels[sessions:] / levels[:-sessions] - 1
        hold = index[sessions:] / index[:-sessions] - 1
        worst = int(np.argmin(returns))
        out.append(
            {
                "sessions": sessions,
                "count": len(returns),
                "win": float(np.mean(returns > 0)),
                "beat": float(np.mean(returns > hold)),
                "median": float(np.median(returns)),
                "high": float(np.max(returns)),
                "low": float(returns[worst]),
                "start": iso(dates[worst]),
                "end": iso(dates[worst + sessions - 1]),
                "baseline": float(hold[worst]),
            }
        )
    return out


class Account:
    """Two parallel cost assumptions with the same fills.

    A blocked sale remains in the account. While locked, the position cannot
    fund a new purchase. When released, proceeds stay in cash until the next
    rebalance. Daily NAV uses the last available mark, never a made-up fill.
    """

    def __init__(self, cost):
        self.half = 0.5 * np.array([cost, cost + STRESS])
        self.cash = np.ones(2, dtype=float)
        self.nav = self.cash.copy()
        self.locked = {}
        self.entered = self.blocked = self.delayed = self.stale = 0

    def step(self, p, bands, t, h, slots, weight, *, atr=None, picks=PICKS, exit_rule=None):
        initial = self.nav
        end = t + h
        equity = np.full(h, self.cash[0], dtype=float)
        stressed = float(self.cash[1])
        carried = {}
        locked_value = np.zeros(2)
        for j, (qty, mark) in self.locked.items():
            # Long trading suspensions and incomplete delisting histories
            # can span years. A window without a single mark has no exit.
            if h >= 5 and not np.isfinite(p.closes[t + 1 : end + 1, j]).any():
                self.stale += h
                carried[j] = (qty, mark)
                value = qty * float(mark)
                equity += value[0]
                stressed += value[1]
                locked_value += value
                continue
            for d in range(t + 1, end + 1):
                quote = p.closes[d, j]
                if not np.isfinite(quote):
                    self.stale += 1
                else:
                    mark = quote
                    if bands.exit(p, d, j):
                        proceeds = qty * float(mark) * (1 - self.half)
                        equity[d - t - 1 :] += proceeds[0]
                        stressed += proceeds[1]
                        break
                equity[d - t - 1] += qty[0] * float(mark)
            else:
                carried[j] = (qty, mark)
                locked_value += qty * float(mark)
                stressed += qty[1] * float(mark)
        if slots is not None and len(slots) and weight > 0:
            if not 0 < picks <= PICKS or len(slots) > picks:
                raise ValueError("持仓名额设置无效")
            # Reserve one equal slot for each selected security; never refill failed orders.
            earmarked = (
                np.minimum(self.cash, np.maximum(0, initial * weight - (initial - self.cash)))
                / picks
            )
            if np.any(earmarked > 1e-14):
                op = p.opens[t + 1, slots]
                good = bands.entry(p, t + 1, slots)
                if atr is not None:
                    relative = op.astype(float) / p.closes[t, slots] - 1
                    good &= in_opening_window(relative, atr.astype(float), h)
                if self.locked:
                    good &= np.array([j not in self.locked for j in slots])
                self.blocked += int((~good).sum())
                chosen = slots[good]
                if len(chosen):
                    self.entered += len(chosen)
                    units = earmarked[:, None] / ((1 + self.half[:, None]) * op[good])
                    prices = p.closes[t + 1 : end + 1, chosen]
                    sale = bands.exit(p, end, chosen)
                    if exit_rule is not None:
                        # Only actual fills can be sold. Use gross opening proceeds
                        # as the cash mark, never refill an empty slot mid-cycle.
                        exits = exit_rule(p, bands, t, h, chosen, atr[good])
                        if exits:
                            prices = prices.copy()
                            for j, offset in exits.items():
                                if not 1 <= offset < h:
                                    raise ValueError("提前退出日期无效")
                                opened = p.opens[t + 1 + offset, chosen[j]]
                                if not np.isfinite(opened) or opened <= 0:
                                    raise ValueError("提前退出缺少开盘价")
                                prices[offset:, j] = opened
                                sale[j] = True
                                # All fees hit terminal NAV below. Recognize the
                                # early exit fee on earlier marks from this open.
                                equity[offset:-1] -= units[0, j] * float(opened) * self.half[0]
                    if np.isnan(prices).any():
                        prices = prices.copy()
                        missing = np.isnan(prices)
                        self.stale += int(missing.sum())
                        # If a valid fill has no first close, the fill is the
                        # last known mark. The original close still controls
                        # sale eligibility. Never backfill from a later quote.
                        if missing[0].any():
                            prices[0, missing[0]] = op[good][missing[0]]
                        ids = np.where(~missing, np.arange(h)[:, None], 0)
                        prices = prices[np.maximum.accumulate(ids, axis=0), np.arange(len(chosen))]
                    values = units * prices[-1]
                    # Costs paid on real fills only. Pending sales keep the full mark.
                    if not sale.all():
                        for i in np.flatnonzero(~sale):
                            carried[chosen[i]] = (units[:, i], prices[-1, i])
                            self.delayed += 1
                            locked_value += values[:, i]
                    fees = values[:, sale].sum(axis=1) * self.half
                    equity += prices @ units[0] - earmarked[0] * len(chosen)
                    equity[-1] -= fees[0]
                    stressed += values[1].sum() - earmarked[1] * len(chosen) - fees[1]
        self.locked = carried
        self.nav = np.array([equity[-1], stressed])
        self.cash = np.maximum(0, self.nav - locked_value)
        if (
            not np.all(np.isfinite(equity) & (equity > 0))
            or not math.isfinite(stressed)
            or stressed <= 0
        ):
            raise ValueError("模拟资产出现异常，请核对报价")
        return equity, stressed


def _aggregate(nav, cycles, stress, days, benchmark):
    n = len(cycles)
    return {
        "net": float(nav[-1] - 1),
        "annual": annual(nav[-1], days),
        "drawdown": drawdown(nav),
        "win": float(np.mean(cycles > 0)),
        "worst": float(cycles.min()),
        "best": float(cycles.max()),
        "beat": float(np.mean(cycles > benchmark)) if benchmark is not None else None,
        "stress": float(stress - 1) if stress is not None else None,
        "stressAnnual": annual(stress, days) if stress is not None else None,
        "cycles": n,
    }


def _summary(account):
    return {
        "entries": account.entered,
        "missed": account.blocked,
        "delayed": account.delayed,
        "stale": account.stale,
        "unresolved": len(account.locked),
        "lockedWeight": max(0.0, 1.0 - float(account.cash[0] / account.nav[0])),
        "zeroLocked": float(account.cash[0] - 1),
    }


def _yearly(dates, values):
    rows = []
    for year in np.unique(dates // 10000):
        lo, hi = np.searchsorted(dates, [year * 10000, (year + 1) * 10000])
        item = {
            "year": int(year),
            "days": int(hi - lo),
            "from": iso(dates[lo]),
            "through": iso(dates[hi - 1]),
        }
        for k, line in values.items():
            nav = line[lo:hi] / (line[lo - 1] if lo else 1.0)
            item[k] = {"net": float(nav[-1] - 1), "drawdown": drawdown(nav)}
        rows.append(item)
    return rows


def run_phase(
    p,
    forecasts,
    h,
    start,
    scales,
    bands,
    *,
    detail=False,
    arms=ARMS,
    conditional=False,
    path_out=None,
    picks=PICKS,
    exit_rules=None,
):
    if exit_rules and (not conditional or not set(exit_rules).issubset(arms)):
        raise ValueError("失效线检验必须匹配区间入场方案")
    if not 0 < picks <= PICKS or (picks != PICKS and ("guard" in arms or "budget" in arms)):
        raise ValueError("该持仓名额与测试方案不兼容")
    signals = np.arange(start, len(p.dates) - h, h, dtype=int)
    if not len(signals):
        return None
    first, last = signals[0], signals[-1] + h
    dates = p.dates[first + 1 : last + 1]
    days = calendar_days(p.dates[first], p.dates[last])
    books = {method: Account(p.market.cost_bps / 10_000) for method in arms}
    values = {method: np.empty(len(dates), float) for method in (*arms, "index")}
    # A synchronized reference skips each overnight rebalance gap. Also include
    # an uninterrupted price index from the first executable opening price.
    first_open = p.index[first + 1, 1]
    if not np.isfinite(first_open) or first_open <= 0:
        raise ValueError("缺少基准首次开盘价")
    values["hold"] = p.index[first + 1 : last + 1, 4] / first_open
    bench = 1.0
    selection = []
    for cycle, t in enumerate(signals):
        interval = slice(cycle * h, (cycle + 1) * h)
        live = forecasts.ready[t]
        if p.index[t + 1, 1] <= 0 or not np.isfinite(p.index[t + 1, 1]):
            raise ValueError("基准没有有效开盘价")
        line = bench * p.index[t + 1 : t + h + 1, 4] / p.index[t + 1, 1]
        values["index"][interval] = line
        bench = line[-1]
        budget = 0.0
        if live and "budget" in books:
            budget = risk_budget(p, t, forecasts.top["blend"][t])
        for method, book in books.items():
            src = {"guard": "rule", "budget": "blend"}.get(method, method)
            symbols = forecasts.top[src][t, :picks] if live else None
            exposure = budget if method == "budget" else scales[t] if method == "guard" else 1.0
            atr = forecasts.atr[src][t, :picks] if live and conditional else None
            if symbols is not None and len(symbols) and symbols[-1] < 0:
                # A smaller screened universe leaves trailing empty places. Never let
                # a -1 sentinel select the final column, or reallocate the idle cash.
                present = symbols >= 0
                symbols = symbols[present]
                if atr is not None:
                    atr = atr[present]
            path, _ = book.step(
                p,
                bands,
                t,
                h,
                symbols,
                exposure,
                atr=atr,
                picks=picks,
                exit_rule=exit_rules.get(method) if exit_rules else None,
            )
            values[method][interval] = path
        if detail:
            selection.append(
                {
                    "signal": iso(p.dates[t]),
                    "entry": iso(p.dates[t + 1]),
                    "end": iso(p.dates[t + h]),
                    "eligible": int(forecasts.count[t]) if live else 0,
                    "guardWeight": float(scales[t]) if live else 0,
                    "budgetWeight": budget,
                }
            )
    cycles = {
        method: np.diff(np.r_[1.0, nav[h - 1 :: h]]) / np.r_[1.0, nav[h - 1 : -h : h]]
        for method, nav in values.items()
    }
    stats = {}
    for method, nav in values.items():
        account = books.get(method)
        stats[method] = _aggregate(
            nav,
            cycles[method],
            account.nav[1] if account else None,
            days,
            cycles["index"] if account else None,
        )
        if account:
            stats[method].update(_summary(account))
            stats[method]["cashAnnual"] = annual(account.cash[0], days)
            stats[method]["hardAnnual"] = annual(account.cash[1], days)
        if detail:
            stats[method]["rolling"] = windows(dates, nav, values["hold"])
        for i, entry in enumerate(selection):
            entry[method] = float(cycles[method][i])
    result = {
        "start": iso(p.dates[first]),
        "end": iso(p.dates[last]),
        "days": days,
        "stats": stats,
        "cycles": len(signals),
        "cashOnly": int((~forecasts.ready[signals]).sum()),
    }
    if detail:
        if "budget" in books:
            weights = np.array([r["budgetWeight"] for r in selection if r["eligible"]])
            result["risk"] = {
                "target": VOL_TARGET,
                "lookback": VOL_DAYS,
                "minimum": VOL_MIN,
                "typical": float(np.median(weights)) if len(weights) else None,
                "missing": int((weights == 0).sum()),
            }
        result["years"] = _yearly(dates, values)
        result["trades"] = selection
        if path_out is not None:
            # A separate, versioned record. Do not inflate the normal overview
            # or derive custom-period risk from the downsampled display curve.
            path_out.update(
                dates=p.dates[first : last + 1].astype(int).tolist(),
                series={k: np.r_[1.0, line].tolist() for k, line in values.items()},
            )
        # Only chart display is sampled. Metrics above use every daily mark.
        indices = np.unique(np.linspace(0, len(dates) - 1, min(640, len(dates)), dtype=int))
        result["curve"] = [{"day": iso(p.dates[first]), **{k: 0 for k in values}}] + [
            {"day": iso(dates[i]), **{k: round(float(v[i] - 1), 8) for k, v in values.items()}}
            for i in indices
        ]
    return result


def entry_comparison(p, signals, h, start, bands, phases, *, check=None):
    """Pair each opening-window scenario with its own unfiltered timing group.

    This asks how often a watch condition held, with hypothetical fills at the
    auction price. It never selects or fits the ranking from a future opening.
    Unfilled slots are cash and locked positions survive across cycles.
    """
    paired = {k: [] for k in METHODS}
    for offset, reference in enumerate(phases):
        if check:
            check()
        trial = run_phase(
            p, signals, h, start + offset, None, bands, arms=METHODS, conditional=True
        )
        if trial["start"] != reference["start"] or trial["end"] != reference["end"]:
            raise ValueError("开盘对照起点不一致")
        total = PICKS * (trial["cycles"] - trial["cashOnly"])
        for key in METHODS:
            a, b = (x["stats"][key] for x in (reference, trial))
            if not total or a["annual"] is None:
                continue
            paired[key].append(
                {
                    "offset": offset,
                    "start": trial["start"],
                    "end": trial["end"],
                    "slots": total,
                    "entries": b["entries"],
                    "fill": b["entries"] / total,
                    "base": a["annual"],
                    "annual": b["annual"],
                    "change": b["annual"] - a["annual"],
                    "hard": b["hardAnnual"],
                    "baseHard": a["hardAnnual"],
                    "drawdown": b["drawdown"],
                    "baseDrawdown": a["drawdown"],
                    "unresolved": b["unresolved"],
                }
            )
    out = {}
    for key, rows in paired.items():
        if not rows:
            continue
        out[key] = {
            "groups": len(rows),
            "phases": rows,
            "positive": sum(x["hard"] > 0 for x in rows),
            "improved": sum(x["change"] > 0 for x in rows),
            "reduced": sum(x["drawdown"] > x["baseDrawdown"] for x in rows),
            "worst": min(x["drawdown"] for x in rows),
            **{
                k: float(np.median([x[k] for x in rows]))
                for k in ("base", "annual", "change", "hard", "baseHard", "fill")
            },
        }
    return {"low": OPEN_WINDOWS[h][0], "high": OPEN_WINDOWS[h][1], "arms": out} if out else None


def evaluate(p, signals, h, member=None, expected=None, *, path_out=None, check=None):
    if check:
        check()
    starts = np.flatnonzero(signals.ready)
    if not len(starts):
        return None
    bands = TradingBands(p)
    scales = trend_scale(p.index)
    base = run_phase(p, signals, h, starts[0], scales, bands, detail=True, path_out=path_out)
    phases = [base]
    for offset in range(1, h):
        if check:
            check()
        study = run_phase(p, signals, h, starts[0] + offset, scales, bands)
        if study:
            phases.append(study)
    if signals.atr is not None:
        base["entry"] = entry_comparison(p, signals, h, starts[0], bands, phases, check=check)
    eligible = signals.count[starts]
    base.update(
        {
            "horizon": h,
            "positions": PICKS,
            "cost": p.market.cost_bps,
            "extraCost": round(STRESS * 10000),
            "samples": len(starts),
            "total": sum(v["cycles"] for v in phases),
            "phases": len(phases),
            "fit": signals.fits,
            "min": int(eligible.min()),
            "max": int(eligible.max()),
            "median": int(np.median(eligible)),
        }
    )
    if member is not None and expected is not None:
        valid = (expected > 0) & (np.arange(len(expected)) >= starts[0])
        quoted = (np.isfinite(p.closes) & member).sum(axis=1)[valid]
        pct = quoted / expected[valid]
        if len(pct):
            days = p.dates[valid]
            base["coverage"] = {
                "min": float(pct.min()),
                "median": float(np.median(pct)),
                "low": int((pct < 0.8).sum()),
                "days": len(quoted),
                "from": iso(days[0]),
                "to": iso(days[-1]),
                "unverifiedDays": int(len(p.dates) - starts[0] - len(quoted)),
            }
    for k, item in base["stats"].items():
        tested = [v["stats"][k] for v in phases]
        item["offsets"] = {
            "net": distribution(np.array([v["net"] for v in tested])),
            "annual": distribution(
                np.array([v["annual"] for v in tested if v["annual"] is not None])
            ),
            "hardAnnual": distribution(
                np.array([v["hardAnnual"] for v in tested if v.get("hardAnnual") is not None])
            ),
            "excess": distribution(
                np.array(
                    [
                        v["stats"][k]["annual"] - v["stats"]["index"]["annual"]
                        for v in phases
                        if v["stats"]["index"]["annual"] is not None
                    ]
                )
            ),
            "beat": float(
                np.mean([v["stats"][k]["net"] > v["stats"]["index"]["net"] for v in phases])
            ),
            "beatHold": float(
                np.mean([v["stats"][k]["net"] > v["stats"]["hold"]["net"] for v in phases])
            ),
            "drawdown": float(min(q["drawdown"] for q in tested)),
            "stressPositive": float(np.mean([x["stress"] > 0 for x in tested]))
            if k in ARMS
            else None,
        }
    return base
