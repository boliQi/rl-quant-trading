"""Build a separate, resumable long-range archive and manual research report.

Example: python -m rl_quant_trading.studio.history --market all --fetch --evaluate
"""

from __future__ import annotations

import argparse
from collections import Counter
from datetime import date
from pathlib import Path
import re

import numpy as np

from .history_sources import (
    MEMBERS,
    PIT_BASE,
    archive_stock,
    import_point,
    import_wiki,
    indexes,
    parse_members,
    point_map,
    read_inputs,
)
from .long_range import METHODS, VERSION, evaluate, forecast, index_background
from .long_reports import PairedReports, eligible_records
from . import cn_archive, evidence_archive
from .depth import covers
from .markets import MARKETS, HORIZONS, date_id, iso, stamp
from .net import Client, FeedError
from .prices import BSE_OPEN, IDLE_REF, LIMIT, _agrees, _tencent, archive_matches
from .store import Store, pack

DEFAULT = Path(__file__).resolve().parents[3] / "data" / "studio"


def progress(*words):
    print(stamp(), *words, flush=True)


def stock_jobs(workspace: Store, tape: Store, m, *, missing_first=True):
    data = workspace.latest(m)
    if not data:
        raise FeedError("请先更新桌面端行情")
    through = date.fromisoformat(data["asOf"])
    old = tape.bar_info(m)
    short = workspace.bar_info(m)
    jobs = []
    for s, r in data["rows"].items():
        q = r["quote"]
        if q.get("date") != data["asOf"] or not q.get("amount") or q.get("change") is None:
            continue
        if old.get(s, {}).get("last_day") == date_id(through):
            continue
        jobs.append((s, q, through))
    return sorted(jobs, key=lambda v: (int(missing_first and v[0] in short), -v[1]["amount"], v[0]))


def extend_tencent(client, market, symbol, quote, day, bars, *, since=BSE_OPEN, pages=3):
    """Join windows only if matching sessions agree on adjusted OHLC."""
    for _ in range(pages):
        if len(bars) < 25 or bars[0, 0] <= date_id(since):
            break
        first = date.fromisoformat(iso(bars[0, 0]))
        start = max(since, date(first.year - 2, first.month, min(28, first.day)))
        end = date.fromisoformat(iso(bars[24, 0]))
        try:
            part = _tencent(client, market, symbol, quote, day, window=(start, end))
        except (ValueError, TypeError, IndexError, KeyError, FeedError):
            break
        offset = np.searchsorted(part[:, 0], bars[0, 0])
        if (
            offset == 0
            or len(part) - offset != 25
            or not np.array_equal(part[offset:, 0], bars[:25, 0])
            or not np.allclose(part[offset:, 5], bars[:25, 5], rtol=0, atol=0.01)
            or not np.allclose(part[offset:, 1:5], bars[:25, 1:5], rtol=0.0002, atol=0.0001)
        ):
            break
        bars = np.vstack([part[:offset], bars])
    return bars


def issuer_floor(items, through, known=""):
    """Earliest linked US filing, never an inferred IPO date.

    The importer verifies the trading symbol *and* CIK on each Form 4. Stop
    at a gap over 30 months even for the same issuer, and reject ambiguity.
    """
    usable = [x for x in items if x.get("published") and x["published"] <= str(through)]
    ids = {x.get("cik") for x in usable}
    if len(ids) != 1 or not next(iter(ids)) or (known and str(known).zfill(10) not in ids):
        return None
    last = through
    start = None
    for value in sorted({x["published"] for x in usable}, reverse=True):
        day = date.fromisoformat(value)
        if (last - day).days > 915:
            break
        last = start = day
    return start


def deepen(workspace, tape, client, m, limit=None, report=progress):
    """Extend backup feeds within dated evidence. Require 25 overlapping prints."""
    snapshot = workspace.latest(m)
    day = date.fromisoformat(snapshot["asOf"])
    rows = snapshot["rows"]
    stats = Counter()
    mk = MARKETS[m]
    jobs = []
    cached = tape.bar_info(m)
    bounds = {}
    if m == "us":
        wanted = {
            s
            for s, v in cached.items()
            if s in rows and v["source"] == "tencent" and not rows[s].get("listed")
        }
        if wanted:
            for s, items in evidence_archive.collection(
                tape, m, wanted, kind=evidence_archive.OWNERSHIP
            ):
                if first := issuer_floor(items, day, rows[s].get("cik")):
                    bounds[s] = str(first)
    for s, v in sorted(cached.items()):
        if (
            s not in rows
            or v["last_day"] != date_id(day)
            or v["source"] != "tencent"
            or v["count"] < 25
        ):
            continue
        listed = rows[s].get("listed") or bounds.get(s)
        if not listed:
            continue
        since = max(date.fromisoformat(listed), BSE_OPEN if s.endswith(".BJ") else date(1990, 1, 1))
        bars = tape.series(m, s)
        if (date.fromisoformat(iso(bars[0, 0])) - since).days < 12:
            continue
        q = rows[s]["quote"]
        if (
            q.get("date") != str(day)
            or not q.get("amount")
            or not _agrees(q.get("price"), bars[-1, 4])
        ):
            continue
        jobs.append((s, since))
    report(m, "备用来源延长候选", len(jobs))
    for i, (s, since) in enumerate(jobs[:limit], 1):
        if client.blocked:
            break
        client.check()
        bars = tape.series(m, s)
        out = extend_tencent(client, mk, s, rows[s]["quote"], day, bars, since=since, pages=20)
        if s in bounds and len(out) > len(bars):
            prefix = out[: len(out) - len(bars) + 1]
            gaps = np.diff([date.fromisoformat(iso(t)).toordinal() for t in prefix[:, 0]])
            moves = prefix[1:, 6] / prefix[:-1, 6] - 1
            if np.max(gaps) > 35 or np.max(np.abs(moves)) > 0.50:
                stats["unverified"] += 1
                continue
        if len(out) > len(bars):
            tape.write_bars(m, s, "tencent", out)
            stats["extended"] += 1
            stats["bars"] += len(out) - len(bars)
        else:
            stats["retained"] += 1
        if i % 5 == 0 or i == 1:
            report(m, "分段核验", i, len(jobs), s, dict(stats))
    return dict(stats)


def fetch_stocks(workspace, tape, client, m, limit=None, *, notify=None, protect=False):
    from .gapfill import on_refresh

    jobs = stock_jobs(workspace, tape, m)[:limit]
    previous = tape.bar_info(m) if protect else {}
    mk = MARKETS[m]
    counts = Counter()
    for i, (s, q, day) in enumerate(jobs, 1):
        client.check()
        if notify:
            notify(i - 1, len(jobs))
        if "query1.finance.yahoo.com" in client.blocked:
            break
        src = "yahoo"
        try:
            if s.endswith(".BJ"):
                raise FeedError("切换北交所来源")
            bars = archive_stock(client, mk, s, q, day)
        except (ValueError, TypeError, IndexError, KeyError, FeedError, OverflowError):
            if "query1.finance.yahoo.com" in client.blocked:
                break
            try:
                src = "tencent"
                bars = _tencent(client, mk, s, q, day)
                if s.endswith(".BJ"):
                    bars = extend_tencent(client, mk, s, q, day, bars)
                if bars[-1, 0] != date_id(day) or not _agrees(bars[-1, 4], q.get("price")):
                    raise FeedError("备用日线收盘未通过核验")
            except (ValueError, TypeError, IndexError, KeyError, FeedError, OverflowError):
                counts["failed"] += 1
                continue
        series = on_refresh(tape, m, s, src, bars, full=True)
        if s in previous and not covers(tape.series(m, s), series):
            counts["shorter"] += 1
            continue
        client.check()
        tape.write_bars(m, s, src, series)
        counts[src] += 1
        if i % 48 == 0:
            if not notify:
                progress(m, i, len(jobs), dict(counts))
            client.stop.wait(2)
    remaining = len(stock_jobs(workspace, tape, m))
    if not notify:
        progress(m, "本轮历史", dict(counts), "剩余", remaining)
    return remaining


def supplement(workspace, tape, client, m, limit=None):
    """Try a second price feed for very short histories and inactive instruments.

    Inactive data live outside every scoring/backtest namespace. A zero-turnover
    quote has no synthetic bar and no new closing date.
    """
    snapshot = workspace.latest(m)
    day = date.fromisoformat(snapshot["asOf"])
    existing = {**workspace.bar_info(m), **tape.bar_info(m)}
    idle = tape.bar_info("idle_" + m)
    stats = Counter()
    tried = 0
    for s, row in snapshot["rows"].items():
        q = row["quote"]
        if not q.get("price") or not q.get("date") or q["date"] > str(day):
            continue
        live = q["date"] == str(day) and q.get("amount", 0) > 0
        previous = existing.get(s, {})
        if live:
            if previous.get("count", 0) >= 8 or (
                previous.get("source") == "tencent" and not s.endswith(".BJ")
            ):
                continue
        elif s in idle and archive_matches(
            tape.series("idle_" + m, s), q, tape.get(IDLE_REF, m, s)
        ):
            continue
        if limit is not None and tried >= limit:
            break
        client.check()
        tried += 1
        try:
            reference = {}
            seq = _tencent(
                client, MARKETS[m], s, q, day, idle_reference=reference if not live else None
            )
            if s.endswith(".BJ"):
                seq = extend_tencent(client, MARKETS[m], s, q, day, seq)
            if row.get("listed"):
                seq = seq[seq[:, 0] >= int(row["listed"].replace("-", ""))]
            if not archive_matches(seq, q, reference):
                raise FeedError("未通过最近成交核对")
            if live:
                if len(seq) > previous.get("count", 0) and seq[-1, 0] == date_id(day):
                    tape.write_bars(m, s, "tencent", seq)
                    stats["expanded"] += 1
            else:
                tape.write_bars("idle_" + m, s, "tencent", seq)
                if reference:
                    tape.put(IDLE_REF, m, reference, s)
                stats["archived"] += 1
        except (FeedError, KeyError, TypeError, ValueError, IndexError):
            stats["unmatched"] += 1
            if client.blocked:
                break
    return dict(stats)


def copy_missing(workspace, tape, m):
    """Only promote verified slices missing today or replacing a few isolated bars."""
    snapshot = workspace.latest(m)
    info = tape.bar_info(m)
    recent = workspace.bar_info(m)
    day = int(snapshot["asOf"].replace("-", ""))
    symbols = {
        s
        for s, v in info.items()
        if s in snapshot["rows"]
        and v["last_day"] == day
        and (
            recent.get(s, {}).get("last_day", 0) < day
            or (
                recent[s]["last_day"] == day
                and recent[s]["count"] < 8
                and v["count"] > recent[s]["count"]
            )
        )
    }
    keys = sorted(symbols)
    counts = Counter()
    for i in range(0, len(keys), 100):
        batch = []
        for s, bars in tape.read_market(m, set(keys[i : i + 100])).items():
            q = snapshot["rows"][s]["quote"]
            listed = snapshot["rows"][s].get("listed")
            if listed:
                bars = bars[bars[:, 0] >= int(listed.replace("-", ""))]
            if (
                not len(bars)
                or (recent.get(s, {}).get("last_day") == day and len(bars) <= recent[s]["count"])
                or q.get("date") != snapshot["asOf"]
                or not q.get("amount")
                or bars[-1, 0] != day
                or not _agrees(bars[-1, 4], q.get("price"))
                or not np.isfinite(bars).all()
                or np.any(np.diff(bars[:, 0]) <= 0)
            ):
                counts["rejected"] += 1
                continue
            src = info[s]["source"]
            batch.append((s, src, bars[-LIMIT:]))
            counts[src] += 1
        workspace.write_bars_many(m, batch)
    return dict(counts)


def fetch_members(workspace, tape, client, m, *, incremental=False):
    if m in MEMBERS and (not incremental or not tape.get("intervals", m)):
        raw = client.get(MEMBERS[m][0], timeout=30)
        tape.put("intervals", m, parse_members(m, raw))
    if m in ("cn", "hk"):
        from .monthly import capture

        start = date(2026, 7, 1) if m == "cn" else date(2023, 8, 1)
        tuple(capture(workspace, client, m, start, date.fromisoformat(workspace.latest(m)["asOf"])))
    tag = {"hk": "hsi", "cn": "csi300", "us": "sp500"}[m]
    names = tape.bar_info("former_" + m)
    if incremental and tape.get("member_fetch", m) == PIT_BASE and names:
        return
    rows = point_map(client.get(PIT_BASE + "/stock_company_map.csv", timeout=40))
    current = {s for s, r in workspace.latest(m)["rows"].items() if r["quote"].get("amount", 0) > 0}
    total = 0
    for row in rows:
        if row["index_folder"] != tag or row["mapping_confidence"] != "high":
            continue
        folder = row["folder_symbol"]
        if not re.fullmatch("[a-zA-Z0-9_.-]{1,21}", folder) or ".." in folder:
            raise FeedError("历史代码异常")
        symbol = folder[2:] + "." + folder[:2] if m == "cn" else folder.replace("-", ".")
        if m == "hk":
            symbol = "0" + folder[2:] + ".HK"
        if symbol in names or (m != "hk" and symbol in current):
            continue
        data = client.get(
            f"{PIT_BASE}/{tag}/constituents/{folder}/prices_daily.csv", timeout=24, gap=1.3
        )
        import_point(tape, m, row, data)
        total += 1
    tape.put("member_fetch", m, PIT_BASE)
    if not incremental:
        progress(m, "补充历史成分报价", total)


def background(tape, m, *, paths=None):
    from .index_policy import compare

    key = "000001.SH" if m == "cn" else MARKETS[m].benchmark
    series = tape.series("bench_" + m, key)
    if series is None:
        raise FeedError("缺少指数长历史")
    result = index_background(
        series,
        "上证综指" if m == "cn" else MARKETS[m].index_name,
        "腾讯证券" if m == "cn" else "Yahoo Finance",
    )
    result["policy"] = compare(series, MARKETS[m])
    if paths is not None:
        paths["index"] = {
            "dates": series[:, 0].astype(int).tolist(),
            "series": {"hold": series[:, 4].tolist()},
        }
    return result


def train_universe(workspace, tape, m, mode, report=progress, block=2):
    p, member, expected, meta = read_inputs(workspace, tape, m, mode)
    report(m, mode, meta, iso(p.dates[0]), iso(p.dates[-1]))
    paired = None
    if mode == "members" or mode in cn_archive.SUBSETS:
        info = tape.get(evidence_archive.BOOK, m)
        if info:
            state = workspace.latest(m)
            paired = PairedReports(
                p,
                evidence_archive.records(
                    tape, m, state["rows"], p.symbols, date.fromisoformat(iso(p.dates[-1]))
                ),
                source=info["source"],
            )
            del state
        elif m in {"cn", "us"}:
            paired = PairedReports(p, eligible_records(workspace, m, p.symbols))
    signals = forecast(
        p, member, lambda *values: report(m, mode, "训练", *values), block=block, observer=paired
    )
    return p, member, expected, meta, signals, paired


def evaluate_one(workspace, tape, m, mode, report=progress, block=2, *, paths=None, check=None):
    p, member, expected, meta, signals, paired = train_universe(
        workspace, tape, m, mode, report, block
    )
    results = {}
    for h in HORIZONS:
        daily = {} if paths is not None else None
        data = evaluate(p, signals[h], h, member, expected, path_out=daily, check=check)
        if not data:
            raise FeedError(f"{m} {h} 日没有足够的训练样本")
        report(m, mode, h, data["start"], data["end"], data["samples"])
        if paired is not None and paired.records:
            data["finance"] = paired.compare(p, signals[h], h)
        results[str(h)] = data
        if paths is not None:
            paths[f"{mode}_{h}"] = daily
    return {"meta": meta, "study": results}


def highlights(report):
    """Small read model for plan context. Never choose a strategy from this retrospective test."""
    primary = _summary(report, "members")
    if "usplus" in report["cohorts"]:
        expanded = _summary(report, "usplus")
        for h, methods in primary.items():
            for method, record in methods.items():
                if alt := expanded.get(h, {}).get(method):
                    record["expanded"] = alt
    return primary


def _summary(report, name):
    cohort = report["cohorts"].get(name)
    if not cohort:
        return {}
    summary = {}
    for h, data in cohort["study"].items():
        records = {}
        for key in METHODS:
            offsets = data["stats"].get(key, {}).get("offsets", {})
            control = data["stats"].get("hold", {}).get("offsets", {})
            if not offsets.get("annual") or not control.get("annual"):
                continue
            band = (data.get("entry") or {}).get("arms", {}).get(key)
            records[key] = {
                "method": key,
                "benchmark": cohort["meta"]["name"],
                "asOf": report["asOf"],
                "start": data["start"],
                "end": data["end"],
                "samples": data["samples"],
                "coverage": data.get("coverage"),
                "phases": data["phases"],
                "annual": offsets["annual"]["median"],
                "pressure": (offsets.get("hardAnnual") or {}).get("median"),
                "drawdown": offsets["drawdown"],
                "beat": round(offsets["beatHold"] * data["phases"]),
                "hold": control["annual"]["median"],
                "range": {k: band[k] for k in ("hard", "fill", "positive", "groups", "worst")}
                if band
                else None,
            }
        summary[h] = records
    return summary


def publish(workspace, data, *, paths=None):
    """Commit detail and its small summary together without slowing down each home page read."""
    from .periods import KEY

    if paths is not None:
        data["dailyPaths"] = sorted(paths)
    rows = [
        (k, data["market"], "", data["created"], pack(v))
        for k, v in (("long_study", data), ("long_highlights", highlights(data)))
    ]
    for name, payload in (paths or {}).items():
        rows.append(
            (
                KEY,
                data["market"],
                name,
                data["created"],
                pack({**payload, "created": data["created"]}),
            )
        )
    with workspace.db() as con:
        con.execute("DELETE FROM records WHERE kind=? AND market=?", (KEY, data["market"]))
        con.executemany("INSERT OR REPLACE INTO records VALUES(?,?,?,?,?)", rows)


def cohorts(tape, m):
    from . import hk_early

    modes = ["broad", "members"]
    if m == "hk" and tape.get(hk_early.BOOK, m):
        modes.extend(hk_early.MODES)
    if m == "us" and tape.bar_info("wiki_us"):
        modes.append("vintage")
    if m == "us" and tape.get("sp_ohlcv_v1", "us"):
        modes.append("usplus")
    if m == "cn" and tape.get(cn_archive.MEMBERS, m):
        modes.extend(cn_archive.SUBSETS)
    if m == "cn" and tape.get("retired_catalog_v1", m):
        modes.append("exits")
    return modes


def build_report(workspace, tape, m, modes, report=progress, *, check=None):
    from . import close_archive

    version = workspace.latest(m, version_only=True)
    paths = {}
    data = {
        "revision": VERSION,
        "market": m,
        "asOf": workspace.latest(m)["asOf"],
        "index": background(tape, m, paths=paths),
        "cohorts": {},
    }
    if data["index"]["end"] != data["asOf"]:
        raise FeedError("归档与当前行情日期不一致")
    if m == "us":
        closes = tape.get(close_archive.KEY, "us")
        if closes and closes["through"] <= data["asOf"]:
            data["closes"] = closes
    for mode in modes:
        if check:
            check()
        data["cohorts"][mode] = evaluate_one(
            workspace, tape, m, mode, report, paths=paths, check=check
        )
    if version != workspace.latest(m, version_only=True):
        raise FeedError("工作区已更新，请重新核对历史基准")
    data["created"] = stamp()
    if check:
        check()
    publish(workspace, data, paths=paths)
    return data


def main():
    parser = argparse.ArgumentParser(description="扩充本机长期档案并分市场检验")
    parser.add_argument("--root", type=Path, default=DEFAULT)
    parser.add_argument("--market", choices=["all", *MARKETS], default="all")
    parser.add_argument("--fetch", action="store_true", help="按需补齐个股、指数、历史成分")
    parser.add_argument(
        "--supplement", action="store_true", help="核对极短序列及当日无成交品种，后者仅供查看"
    )
    parser.add_argument(
        "--deepen",
        action="store_true",
        help="延长备用日线，限已确认的上市日期或同一发行人同代码的美股申报区间",
    )
    parser.add_argument("--limit", type=int, help="本次每个市场最多下载的在市个股数")
    parser.add_argument(
        "--promote", action="store_true", help="把已核验且日常研究库缺失的近期日线补入缓存"
    )
    parser.add_argument("--wiki", type=Path, help="可选的美股旧档案 ZIP")
    parser.add_argument("--evaluate", action="store_true", help="离线分期检验并发布至历史验证页")
    args = parser.parse_args()
    if not any(
        (args.fetch, args.supplement, args.deepen, args.promote, args.wiki, args.evaluate)
    ) or (args.limit is not None and args.limit < 0):
        parser.error("请指定有效的操作及非负数量")
    workspace = Store(args.root)
    tape = Store(args.root / "history")
    client = Client()
    if args.wiki:
        import_wiki(tape, args.wiki, progress)
    for m in MARKETS if args.market == "all" else [args.market]:
        if args.fetch:
            day = date.fromisoformat(workspace.latest(m)["asOf"])
            indexes(tape, client, m, day)
            fetch_members(workspace, tape, client, m)
            fetch_stocks(workspace, tape, client, m, args.limit)
        if args.supplement:
            progress(m, "补充核对", supplement(workspace, tape, client, m, args.limit))
        if args.deepen:
            progress(m, "归档加长", deepen(workspace, tape, client, m, args.limit))
        if args.promote:
            progress(m, "已补入近期日线", copy_missing(workspace, tape, m))
        if args.evaluate:
            build_report(workspace, tape, m, cohorts(tape, m))


if __name__ == "__main__":
    main()
