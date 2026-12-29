"""Keep verified shortened sessions when a later daily feed drops a zero-volume row.

Only a real, positive-volume bar attested by the saved end-of-day quote can
be recovered. An existing provider observation always wins. Never carry
forward a close or derive turnover from a change in prices.
"""

from __future__ import annotations

from datetime import date

import numpy as np

from .markets import date_id, iso
from .prices import LIMIT, _point

KEY = "short_sessions_v1"
OVERLAP = 20


def witness(day, quote, bars):
    """Bind the stored OHLCV and adjustment factor to the recent price path."""
    if (
        quote.get("date") != str(day)
        or not (quote.get("amount") or 0) > 0
        or bars is None
        or len(bars) <= OVERLAP
        or bars[-1, 0] != date_id(day)
    ):
        return None
    point = _point(quote)
    if point is None or not np.all(np.isfinite(point)):
        return None
    if not np.allclose(bars[-1, 1:5], point[1:5], rtol=0.00025, atol=0.00005):
        return None
    if not np.isclose(bars[-1, 5], point[5], rtol=0.001, atol=2):
        return None
    prior = bars[-OVERLAP - 1 : -1, [0, 4, 6]]
    if not (np.isfinite(prior) & (prior > 0)).all():
        return None
    return {"bar": bars[-1].tolist(), "prior": prior.tolist()}


def capture(db, market, day, rows, histories):
    """Record a compact per-market sheet. Omit missing, ambiguous and non-trading lines."""
    if market.code != "hk" or not market.shortened(day) or not market.session(day):
        return 0
    proofs = {}
    for code, bars in histories.items():
        if code in rows:
            proof = witness(day, rows[code]["quote"], bars)
            if proof:
                proofs[code] = proof
    if proofs:
        existing = db.get(KEY, market.code, default={})
        existing.setdefault(str(day), {}).update(proofs)
        db.put(KEY, market.code, existing)
    return len(proofs)


def lookup(db, market, through):
    if market.code != "hk":
        return {}
    result = {}
    for stamp, entries in db.get(KEY, market.code, default={}).items():
        day = date.fromisoformat(stamp)
        if day < through and market.shortened(day) and market.session(day):
            for code, proof in entries.items():
                result.setdefault(code, {})[date_id(day)] = proof
    return result


def restore(bars, proofs, *, full=False):
    """Require compatible raw closes and a stable adjustment across the entire overlap."""
    if not proofs or bars is None or len(bars) <= OVERLAP:
        return bars
    for stamp, proof in sorted(proofs.items()):
        i = int(np.searchsorted(bars[:, 0], stamp))
        if i < OVERLAP or i >= len(bars) or bars[i, 0] == stamp:
            continue
        if (
            date.fromisoformat(iso(bars[i, 0])) - date.fromisoformat(iso(bars[i - 1, 0]))
        ).days > 16:
            continue
        extra = np.array(proof["bar"], dtype=float)
        witness = np.asarray(proof["prior"], dtype=float)
        if (
            extra.shape != (7,)
            or witness.shape != (OVERLAP, 3)
            or extra[0] != stamp
            or not np.all(np.isfinite(extra) & (extra > 0))
            or not np.all(np.isfinite(witness) & (witness > 0))
            or extra[2] < max(extra[1], extra[4])
            or extra[3] > min(extra[1], extra[4])
        ):
            continue
        ref = bars[i - OVERLAP : i]
        if not np.array_equal(ref[:, 0], witness[:, 0]) or not np.allclose(
            ref[:, 4], witness[:, 1], rtol=0.00025, atol=0.00005
        ):
            continue
        ratio = ref[:, 6] / witness[:, 2]
        if not np.allclose(ratio, ratio[-1], rtol=0.00008, atol=0):
            continue
        extra[6] *= float(np.median(ratio))
        moves = extra[6] / bars[i - 1, 6], bars[i, 6] / extra[6]
        if not all(np.isfinite(x) and abs(x - 1) <= 0.35 for x in moves):
            continue
        bars = np.insert(bars, i, extra, axis=0)
    return bars if full else bars[-LIMIT:]
