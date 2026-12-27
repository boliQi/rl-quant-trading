"""Non-overlapping sector windows on the quote snapshot's own market calendar.

Compute endpoints and completeness once, while the adjusted panel is in RAM.
Keep a small binary return matrix for each horizon so browsing never has to
read or rebuild thousands of price series. Today's sector labels are not PIT.
"""

from __future__ import annotations

import base64
import numpy as np

from .markets import iso

SPANS = (1, 5, 20, 63)
COLUMNS = 12
MINIMUM = 0.85


def prepare(p):
    rows = len(p.dates)
    frames = {}
    for n in SPANS:
        count = min(COLUMNS, (rows - 1) // n)
        if count < 1:
            continue
        edges = rows - 1 - n * np.arange(count, -1, -1)
        end = p.closes[edges].astype(float)
        # Count sessions after the starting close. Missing endpoint prices
        # never receive an estimate. Closed markets use their own calendars.
        block = p.closes[edges[0] + 1 :]
        present = np.isfinite(block).reshape(count, n, len(p.symbols)).sum(axis=1)
        usable = (present >= n * MINIMUM) & (end[1:] > 0) & (end[:-1] > 0)
        usable &= np.isfinite(end[1:]) & np.isfinite(end[:-1])
        change = np.full(usable.shape, np.nan, dtype="<f4")
        change[usable] = end[1:][usable] / end[:-1][usable] - 1
        index = p.index[edges, 4].astype(float)
        if not np.all(np.isfinite(index) & (index > 0)):
            continue
        frames[str(n)] = {
            "dates": [iso(d) for d in p.dates[edges]],
            "benchmark": np.round(index[1:] / index[:-1] - 1, 7).tolist(),
            "matrix": base64.b64encode(change.T.tobytes()).decode("ascii"),
        }
    return {"symbols": p.symbols, "frames": frames}


def read(state, span):
    if type(span) is not int or span not in SPANS:
        raise ValueError("请选择有效的轮动周期")
    bag = state.get("rotation") or {}
    frame = bag.get("frames", {}).get(str(span))
    if not frame:
        return {"id": state["id"], "data": None}
    count = len(frame["dates"]) - 1
    symbols = bag["symbols"]
    if (
        not 1 <= count <= COLUMNS
        or frame["dates"][-1] != state["asOf"]
        or len(frame["benchmark"]) != count
    ):
        raise ValueError("历史窗口未与行情对齐")
    values = np.frombuffer(base64.b64decode(frame["matrix"], validate=True), dtype="<f4").reshape(
        len(symbols), count
    )
    ret = np.round(values.astype(float), 7).astype(object)
    ret[~np.isfinite(values)] = None
    return {
        "id": state["id"],
        "data": {
            "span": span,
            "dates": frame["dates"],
            "benchmark": frame["benchmark"],
            "minimum": MINIMUM,
            "changes": dict(zip(symbols, ret.tolist())),
        },
    }
