"""Optional research-only retrieval of dated financial indicators.

Publication times are recorded at day resolution, not full original filing vintages.
Current downloads can reflect revisions. Never describe this as an as-published archive.
"""

from __future__ import annotations

import argparse
from datetime import date, datetime, timedelta
from pathlib import Path

from .fundamentals import _cn, _other, _us_financials
from .markets import MARKETS, stamp
from .net import Client, FeedError
from .store import Store


def quarter_end(start: date) -> date:
    return date(start.year + int(start.month == 10), (start.month + 2) % 12 + 1, 1) - timedelta(
        days=1
    )


def batch(client, market, start, end, today):
    if market == "cn":
        yield from _cn(client, today, periods=[end])
    elif market == "us":
        after = end + timedelta(days=1)
        yield from _other(client, "us", today, start=start, end=after)
        yield from _us_financials(client, today, start=start, end=after)
    else:
        raise ValueError("缺少可核对的港股披露日，不做回填")


def capture(
    db: Store,
    client: Client,
    m: str,
    today: date,
    *,
    since=date(2023, 7, 1),
    force=False,
    skip_sparse=False,
):
    if since.month not in (1, 4, 7, 10) or since.day != 1 or m not in {"cn", "us"}:
        raise ValueError("请指定季度起点及可用市场")
    start = since
    total = (today.year - start.year) * 4 + (today.month - 1) // 3 - (start.month - 1) // 3
    done = 0
    while quarter_end(start) < today:
        client.check()
        client.report(m, "archive", done, total)
        end = quarter_end(start)
        key = str(end)
        old = db.get("dated_reports", m, key)
        if old and not force and ((today - end).days > 180 or old["observed"][:10] >= str(today)):
            data = old["data"]
        else:
            data = {}
            for code, r in batch(client, m, start, end, today):
                if not r.get("published") or not str(start) <= r["period"] <= str(end):
                    continue
                effective = max(r["published"], r.get("updated", ""))
                if not r["period"] <= r["published"] <= effective <= str(today):
                    continue
                # Retain releases from the same fiscal quarter once, prefer single
                # quarter vs. fiscal-year if both are returned on the same day.
                entry = {**r, "effective": effective}
                current = data.get(code)
                if not current or (r["period"], r["kind"] == "单季") > (
                    current["period"],
                    current["kind"] == "单季",
                ):
                    data[code] = entry
            if len(data) < 100 and (today - end).days < 90 and not old:
                break
            if skip_sparse and not old and len(data) < 100 and (today - end).days > 365:
                # Preserve gaps explicitly. Do not make a partial quarter available to scoring.
                yield key, 0
                done += 1
                start = end + timedelta(days=1)
                continue
            if len(data) < 100 or (old and len(data) < 0.7 * len(old["data"])):
                raise FeedError("历史财务覆盖缺口过大 " + key)
            db.put("dated_reports", m, {"observed": stamp(), "data": data}, key)
        yield key, len(data)
        done += 1
        start = end + timedelta(days=1)
    client.report(m, "archive", done, done)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--data", type=Path, default=Path("data/studio"))
    parser.add_argument("--market", choices=["cn", "us", "both"], default="both")
    parser.add_argument("--since", type=date.fromisoformat, default=date(2023, 7, 1))
    parser.add_argument("--force", action="store_true")
    parser.add_argument(
        "--skip-sparse", action="store_true", help="跳过超过一年且不足 100 家的空缺季度，输出 0"
    )
    args = parser.parse_args()
    db, client = Store(args.data), Client()
    for m in ("cn", "us") if args.market == "both" else [args.market]:
        today = datetime.now(MARKETS[m].tz).date()
        for end, n in capture(
            db, client, m, today, since=args.since, force=args.force, skip_sparse=args.skip_sparse
        ):
            print(stamp(), m, end, n, flush=True)


if __name__ == "__main__":
    main()
