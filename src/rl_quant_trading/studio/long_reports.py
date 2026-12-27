"""Independent, paired test of date-filtered reports on historical index constituents.

This measures sensitivity to today's archive with dated releases. Restatements may
remain, especially for US filings. No news, current company score or LLM output
enters a past decision. The comparison never changes the live choice of model.
"""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np

from .factors import ranks
from .long_range import PICKS, Signals, TradingBands, _leaders, distribution, run_phase
from .markets import HORIZONS, iso
from .ranking import WEIGHTS
from .report_check import MAX_AGE, REQUIRED, cross_section, dated_panel, reports


def eligible_records(db, m, symbols):
    """A dated report must belong to the time span and company when these are known."""
    if m not in {"us", "cn"}:
        return
    latest = db.latest(m)
    if not latest:
        return
    rows = latest["rows"]
    today = latest["asOf"]
    for s, r in reports(db, m, set(symbols)):
        row = rows.get(s) or {}
        issuer = row.get("issuerKey")
        if issuer and r.get("orgCode") and issuer != "em:" + str(r["orgCode"]):
            continue
        published = r.get("published")
        period = r.get("period")
        if (
            not published
            or not period
            or not (row.get("listed") or "") <= period <= published <= today
        ):
            continue
        # A revision is never treated as visible on the earlier reporting date.
        use = max(published, r.get("effective") or "", r.get("updated") or "")
        try:
            end = date.fromisoformat(period)
            age = (date.fromisoformat(use) - end).days
            first_announced = (date.fromisoformat(published) - end).days
        except (TypeError, ValueError):
            continue
        # Several old vendor batches share the first day of the next
        # calendar quarter as a placeholder. Do not trade on that timestamp.
        if m == "us" and first_announced <= 1:
            continue
        if 0 <= age < MAX_AGE and use < today:
            yield s, r


def _series(values):
    return distribution(np.asarray(values, float))


class PairedReports:
    """Observe the same eligible cross sections as the fixed-rule strategy."""

    def __init__(self, p, archive, *, source="东方财富 · 含披露日期的财务指标"):
        self.source = source
        self.records = sorted(archive, key=lambda r: r[1]["period"])
        self.periods = np.array([r[1]["period"] for r in self.records], dtype="U10")
        n = len(p.dates)
        self.coverage = np.zeros(n, float)
        self.top = {h: np.full((n, PICKS), -1, np.int32) for h in HORIZONS}

    def capture(self, sub, cols, factors, days, first, signals):
        if not self.records:
            return
        mask = (days >= first) & np.logical_or.reduce([s.ready[days] for s in signals.values()])
        rows = np.flatnonzero(mask)
        if not len(rows):
            return
        where = days[rows]
        dates = sub.dates[factors.days[rows]]
        oldest = date.fromisoformat(iso(dates[0])) - timedelta(days=MAX_AGE)
        lo, hi = np.searchsorted(self.periods, [str(oldest), iso(dates[-1])])
        if lo >= hi:
            return
        valid = factors.valid[rows]
        table = dated_panel(dates, sub.symbols, self.records[lo:hi])
        usable, quality, growth = cross_section(table, valid)
        self.coverage[where] = usable.sum(axis=1) / np.maximum(1, valid.sum(axis=1))
        for h, signal in signals.items():
            ok = signal.ready[where] & (self.coverage[where] >= REQUIRED)
            if not ok.any():
                continue
            weight = WEIGHTS[h]
            q = weight["quality"] / 100
            g = weight["growth"] / 100
            allowed = valid[ok]
            baseline = ranks(factors.rule[h][rows[ok]], allowed)
            combined = (1 - q - g) * baseline + q * quality[ok] + g * growth[ok]
            self.top[h][where[ok]] = cols[_leaders(combined, allowed)]

    def compare(self, p, original, h):
        valid = original.ready
        selected = valid & (self.coverage >= REQUIRED)
        starts = np.flatnonzero(selected)
        meta = {
            "records": len(self.records),
            "source": self.source,
            "minimum": max(4, 252 // h),
            "first": iso(p.dates[starts[0]]) if len(starts) else None,
            "last": iso(p.dates[starts[-1]]) if len(starts) else None,
            "age": MAX_AGE,
            "required": REQUIRED,
            "seen": int(valid.sum()),
            "samples": len(starts),
            "coverage": float(self.coverage[valid].mean()) if valid.any() else None,
            "includedCoverage": float(self.coverage[selected].mean()) if len(starts) else None,
            "quality": WEIGHTS[h]["quality"],
            "growth": WEIGHTS[h]["growth"],
            "phases": [],
        }
        if not len(starts):
            return meta
        if np.any(self.top[h][selected] < 0):
            raise ValueError("财报对照缺少排名")
        paired = Signals(
            original.count, selected, {"rule": original.top["rule"], "reports": self.top[h]}, []
        )
        bands = TradingBands(p)
        phases = []
        for offset in range(h):
            result = run_phase(
                p, paired, h, starts[0] + offset, None, bands, arms=("rule", "reports")
            )
            if result is None:
                continue
            stats = result["stats"]
            a, b = stats["rule"], stats["reports"]
            invested = result["cycles"] - result["cashOnly"]
            if result["days"] < 365 or invested < meta["minimum"]:
                continue
            phases.append(
                {
                    "offset": offset,
                    "start": result["start"],
                    "end": result["end"],
                    "cycles": result["cycles"],
                    "active": invested,
                    "rule": a["annual"],
                    "reports": b["annual"],
                    "change": b["annual"] - a["annual"],
                    "ruleStress": a["hardAnnual"],
                    "reportsStress": b["hardAnnual"],
                    "ruleDrawdown": a["drawdown"],
                    "reportsDrawdown": b["drawdown"],
                }
            )
        if not phases:
            return meta
        return {
            **meta,
            "start": phases[0]["start"],
            "end": phases[-1]["end"],
            "phases": phases,
            "baseline": _series([x["rule"] for x in phases]),
            "adjusted": _series([x["reports"] for x in phases]),
            "change": _series([x["change"] for x in phases]),
            "stressChange": _series([x["reportsStress"] - x["ruleStress"] for x in phases]),
        }
