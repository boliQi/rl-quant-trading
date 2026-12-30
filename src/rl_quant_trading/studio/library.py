"""On-demand history maintenance using the same single writer as daily updates."""

from __future__ import annotations

from contextlib import closing
from datetime import date, datetime, timedelta
from shutil import disk_usage
import sqlite3

import numpy as np

from . import activity, indices, notice_history, rate_archive
from .markets import MARKETS, SHANGHAI, UTC, date_id, iso
from .net import FeedError
from .prices import _agrees
from .store import Store

ACTIONS = {
    "notices": (30, 90, 180, 365),
    "rates": (0,),
    "archive": (0,),
    "archive_local": (0,),
    "indices": (0,),
    "activity": (20, 60, 120, 260, 750),
    "study": (0,),
    "joint": (0,),
    "events": (0,),
    "filing_study": (0,),
    "sorting": (0,),
    "sorting_reports": (0,),
    "sorting_sessions": (0,),
    "sorting_outcomes": (0,),
    "rank_stability": (0,),
}


def validate(m, action, span):
    if (
        not isinstance(m, str)
        or m not in MARKETS
        or not isinstance(action, str)
        or action not in ACTIONS
        or type(span) is not int
        or span not in ACTIONS[action]
    ):
        raise ValueError("请选择单一市场和有效的资料任务")


def active(state):
    for s, row in state["rows"].items():
        q = row["quote"]
        if q.get("date") == state["asOf"] and q.get("amount") and q.get("change") is not None:
            yield s


def inventory(db, state):
    """A read never creates an empty long archive or exposes account details."""
    from . import notice_study

    m = state["market"]
    day = date.fromisoformat(state["asOf"])
    today = date_id(day)
    selected = set(active(state))
    root = db.root / "history" / "workspace.db"
    tape = {}
    keys = {MARKETS[m].benchmark}
    if m == "cn":
        keys.add("000001.SH")
    if root.exists():
        with closing(sqlite3.connect(root.as_uri() + "?mode=ro", uri=True, timeout=10)) as con:
            tape = {
                (market, s): (last, n)
                for market, s, last, n in con.execute(
                    "SELECT market,symbol,last_day,count FROM bars WHERE market IN (?,?)",
                    (m, "bench_" + m),
                )
            }
    recorded = [tape[m, s] for s in selected if (m, s) in tape]
    fresh = [n for last, n in recorded if last == today]
    bench = [tape.get(("bench_" + m, s), (0,))[0] for s in keys]
    files = activity.catalog(db, m, day)
    index_records = db.bar_info(indices.key(m))
    with db.db() as con:
        total = con.execute("SELECT COUNT(*) FROM filing_header WHERE market=?", (m,)).fetchone()[0]
    reports = {}
    for name, kind in (
        ("study", "long_study"),
        ("joint", "joint_study_v1"),
        ("events", "disclosure_study_v1"),
    ):
        data = db.get(kind, m) or {}
        reports[name] = {"asOf": data.get("asOf"), "created": data.get("created")}
    study = notice_study.read(db, state)
    report = study["report"] or {}
    reports["filing_study"] = {
        "asOf": report.get("asOf"),
        "created": report.get("created"),
        "stale": study["stale"],
    }
    return {
        "market": m,
        "id": state["id"],
        "asOf": state["asOf"],
        "filings": notice_history.status(db, m),
        "rates": db.get(rate_archive.STATUS, "global"),
        "indexed": total,
        "activity": {
            "count": len(files),
            "from": files[-1]["day"] if files else None,
            "breaks": activity.gaps(m, files),
            "partial": sum(not activity.complete(m, f) for f in files),
            "through": files[0]["day"] if files else None,
        },
        "indices": {
            "count": sum(
                index_records.get(s.key, {}).get("last_day") == today for s in indices.BOOK[m]
            ),
            "total": len(indices.BOOK[m]),
        },
        "archive": {
            "total": len(selected),
            "recorded": len(recorded),
            "recordedBars": sum(n for _, n in recorded),
            "current": len(fresh),
            "bars": sum(fresh),
            "through": iso(min(bench)) if all(bench) else None,
            "aligned": all(d == today for d in bench),
            "available": bool(tape),
            "provisional": bool(state.get("coverage", {}).get("provisional")),
        },
        "reports": reports,
        "free": disk_usage(db.root).free,
    }


def rollover(prior, origin, current, source, quote, through):
    """Extend a known archive only when all common dates and adjusted returns agree."""
    if (
        prior is None
        or current is None
        or not origin
        or not source
        or origin.split("+")[0] != source.split("+")[0]
        or not len(prior)
        or not len(current)
        or prior[-1, 0] >= through
        or current[-1, 0] != through
        or not _agrees(current[-1, 4], quote.get("price"))
        or not np.all(current[:, 6] > 0)
        or not np.all(prior[:, 6] > 0)
    ):
        return None
    start = max(prior[0, 0], current[0, 0])
    a = prior[prior[:, 0] >= start]
    b = current[(current[:, 0] >= start) & (current[:, 0] <= prior[-1, 0])]
    if len(a) < 20 or not np.array_equal(a[:, 0], b[:, 0]):
        return None
    ratios = b[:, 6] / a[:, 6]
    if not np.allclose(ratios, ratios[-1], rtol=0.002, atol=0):
        return None
    earlier = prior[prior[:, 0] < start].copy()
    earlier[:, 6] *= ratios[-1]
    return np.vstack((earlier, current))


def advance(db, tape, state, client, notify, *, append_only=False):
    from .tail_verify import extend

    m = state["market"]
    day = int(state["asOf"].replace("-", ""))
    long = tape.bar_info(m)
    short = db.bar_info(m)
    symbols = sorted(
        s
        for s in active(state)
        if 0 < long.get(s, {}).get("last_day", 0) < day and short.get(s, {}).get("last_day") == day
    )
    count = 0
    for i in range(0, len(symbols), 96):
        client.check()
        keys = set(symbols[i : i + 96])
        current = db.read_market(m, keys)
        prior = tape.read_market(m, keys)
        updates = []
        for s in keys:
            source = short[s]["source"]
            args = (
                prior.get(s),
                long[s]["source"],
                current.get(s),
                source,
                state["rows"][s]["quote"],
                day,
            )
            if append_only:
                # Preserve old OHLC, volume and adjustment scale, even on a revised feed.
                tail = extend(*args)
                if tail is not None:
                    updates.append((s, source, tail))
                continue
            result = rollover(*args)
            if result is not None:
                updates.append((s, source.split("+")[0], result))
            else:
                extra = extend(*args)
                if extra is not None:
                    updates.append((s, source, extra))
        client.check()
        if append_only and db.latest(m, version_only=True) != state["id"]:
            raise FeedError("行情版本已变化，已停止接续")
        tape.write_bars_many(m, updates)
        count += len(updates)
        notify(i + len(keys), len(symbols))
    return count


def _index_extension(market, original, cached, through):
    """A local benchmark must reproduce every archived row and add complete sessions."""
    if (
        original is None
        or cached is None
        or not len(original)
        or len(cached) <= len(original)
        or cached[-1, 0] != through
        or not np.array_equal(original, cached[: len(original)])
    ):
        return False
    tail = cached[len(original) :]
    if (
        not np.isfinite(tail).all()
        or np.any(tail[:, 1:5] <= 0)
        or np.any(tail[:, 5] < 0)
        or not np.allclose(tail[:, 4], tail[:, 6], atol=0, rtol=1e-6)
        or np.any(tail[:, 3] > np.minimum(tail[:, 1], tail[:, 4]))
        or np.any(tail[:, 2] < np.maximum(tail[:, 1], tail[:, 4]))
    ):
        return False
    day = date.fromisoformat(iso(original[-1, 0]))
    for value in tail[:, 0]:
        day = market.shift(day, 1)
        if value != date_id(day):
            return False
    return True


def _hsi_append_only(prior, bars, daily):
    """Verify late HSI volume reports without replacing any archived observation."""
    if prior is None or bars is None or daily is None or not len(prior) or len(bars) <= len(prior):
        return None
    overlap = bars[: len(prior)]
    changed = np.flatnonzero(prior[:, 5] != overlap[:, 5])
    if not len(changed):
        return bars
    # Yahoo can report zero at the close and fill in volume the following day.
    # Every date and price must still match. Non-zero volume revisions are not eligible.
    if (
        not np.array_equal(prior[:, :5], overlap[:, :5])
        or not np.array_equal(prior[:, 6], overlap[:, 6])
        or np.any(prior[changed, 5] != 0)
        or not np.isfinite(overlap[changed, 5]).all()
        or np.any(overlap[changed, 5] <= 0)
    ):
        return None
    # Cross-check both the late reports and each new session against the daily cache.
    verify = np.concatenate((overlap[changed], bars[len(prior) :]))
    matches = daily[np.isin(daily[:, 0], verify[:, 0])]
    if not np.array_equal(matches, verify):
        return None
    return np.concatenate((prior, bars[len(prior) :]))


def reuse_indices(db, tape, state, client):
    """Reuse already validated index-board data without seeding a new archive."""
    m = state["market"]
    market = MARKETS[m]
    day = int(state["asOf"].replace("-", ""))
    bucket = "bench_" + m
    old, local = tape.bar_info(bucket), db.bar_info(indices.key(m))
    updates = []
    for spec in indices.BOOK[m]:
        key = spec.key
        before, now = old.get(key), local.get(key)
        if (
            not before
            or not now
            or before["source"] != spec.source
            or now["source"] != spec.source
            or before["last_day"] >= day
            or now["last_day"] != day
        ):
            continue
        client.check()
        prior = tape.series(bucket, key, expected=before)
        bars = db.series(indices.key(m), key, expected=now)
        reference = None
        if key == market.benchmark:
            if m == "hk" and key == "^HSI" and spec.source == "yahoo":
                daily = db.bar_info(m).get(key)
                if not daily or daily["source"] != spec.source or daily["last_day"] != day:
                    continue
                reference = db.series(m, key, expected=daily)
                bars = _hsi_append_only(prior, bars, reference)
            else:
                reference = db.series(m, key)
        if not _index_extension(market, prior, bars, day):
            continue
        if key == market.benchmark:
            if (
                reference is None
                or not len(reference)
                or reference[-1, 0] != day
                or not _agrees(bars[-1, 4], reference[-1, 4], 0.0005)
            ):
                continue
        updates.append((key, spec.source, bars))
    client.check()
    if db.latest(m, version_only=True) != state["id"]:
        raise FeedError("行情版本已变化，已停止接续")
    tape.write_bars_many(bucket, updates)
    return len(updates)


def local_archive(db, state, client, tick):
    """No source requests, new archive, constituent changes or rewritten observations."""
    root = db.root / "history"
    if not (root / "workspace.db").is_file():
        raise FeedError("请先联网建立个股长历史，再用本机行情接续")
    tape = Store(root)
    tick("核对本机历史基准", 0, 1, 2)
    count = reuse_indices(db, tape, state, client)
    added = advance(
        db,
        tape,
        state,
        client,
        lambda i, n: tick("核对同源行情并接续日线", i, n, 5 + 93 * i / n),
        append_only=True,
    )
    return {"indices": count, "stocks": added}


def update_archive(db, tape, state, client, tick):
    from . import history

    m = state["market"]
    day = date.fromisoformat(state["asOf"])
    tick("更新历史基准", 0, 1, 2)
    reuse_indices(db, tape, state, client)
    history.indexes(tape, client, m, day, incremental=True)
    tick("核对历史成分", 0, 1, 6)
    history.fetch_members(db, tape, client, m, incremental=True)
    tick("核对日线重合区间", 0, 1, 10)
    advance(
        db, tape, state, client, lambda a, b: tick("接续本机日线", a, b, 10 + 25 * a / max(b, 1))
    )
    tick("检查缺少的长历史", 0, 1, 35)
    missed = history.fetch_stocks(
        db,
        tape,
        client,
        m,
        notify=lambda a, b: tick("补充个股长历史", a, b, 35 + 63 * a / max(b, 1)),
        protect=True,
    )
    if missed:
        raise FeedError(f"仍有 {missed} 只长历史待补。旧资料已保留，稍后可继续。")


def notices(db, m, days, client, tick):
    today = datetime.now(SHANGHAI).date()
    first = str(today - timedelta(days=days - 1))
    client.report = lambda market, stage, a, b: tick("按日核对市场公告", a, b, 1 + 87 * a / b)
    stats = notice_history.capture(
        db, db, client, [m], today, days, retry=True, report=lambda *args, **kw: None
    )
    client.check()
    tick("更新公告检索索引", days, days, 90)
    notice_history.sync_index(db, m, since=first, check=client.check)
    with db.db() as con:
        n, partial = con.execute(
            "SELECT COUNT(*),COALESCE(SUM(partial),0) FROM filing_sheet WHERE market=? AND notice_day BETWEEN ? AND ?",
            (m, first, str(today)),
        ).fetchone()
    if n < days or partial or stats.get("error"):
        raise FeedError(
            f"已索引 {n} / {days} 日，其中 {partial} 日不完整，本次有 {stats.get('error', 0)} 日更新失败，可继续补查。"
        )


def research(db, tape, state, action, client, tick):
    from . import event_study, history, joint, notice_study

    m = state["market"]
    if action == "filing_study":
        tick("合并同股同一收盘窗口的公告", 0, 1, 2)
        notice_study.compute(
            db,
            tape,
            m,
            check=client.check,
            notify=lambda a, b: tick("核对个股收盘与公告展示时间", a, b, 15 + 80 * a / max(b, 1)),
        )
        return
    if action == "events":
        tick("匹配交易披露与个股日期", 0, 1, 2)
        event_study.compute(
            db,
            tape,
            m,
            report=lambda *args: client.check(),
            check=client.check,
            notify=lambda a, b: tick("比较披露后 5 日与 63 日", a, b, 10 + 88 * a / max(b, 1)),
        )
        return
    modes = history.cohorts(tape, m)
    if action == "joint":
        modes = ["members"] + (["usplus"] if "usplus" in modes else [])
        if "usplus" not in modes and (db.get(joint.KEY, m) or {}).get("expanded"):
            raise FeedError("缺少上一版使用的美股扩展档案，未替换已有报告")
    else:
        old = (db.get("long_study", m) or {}).get("cohorts", {})
        if set(old) - set(modes):
            raise FeedError("缺少上一版用过的历史档案，请先恢复资料再重算")
    if any(
        tape.bar_info("bench_" + m).get(key, {}).get("last_day")
        != int(state["asOf"].replace("-", ""))
        for key in [MARKETS[m].benchmark] + (["000001.SH"] if m == "cn" else [])
    ):
        raise FeedError("长历史基准与收盘日尚未对齐，请先更新长历史")
    label = ""
    i = lo = hi = 0

    def report(market, key, stage, *args):
        nonlocal i, label, lo, hi
        client.check()
        if isinstance(stage, dict):
            i = modes.index(key)
            lo, hi = int(args[0][:4]), int(args[1][:4])
            label = stage.get("name", key)
            detail = "整理 " + label
            part = 0.04
        elif stage == "训练":
            year = int(args[0])
            detail = f"{label} · 训练至 {year} 年"
            part = 0.04 + 0.46 * (year - lo + 1) / max(1, hi - lo + 1)
        elif action == "joint":
            if key not in joint.BAND:
                return
            step = joint.BAND.index(key) + 1
            detail = f"双周期资金分配 · 第 {step} 组"
            part = 0.5 + 0.36 * step / len(joint.BAND)
            if args and args[0] == "netting":
                detail = "比较合并订单与换手成本"
                part = 0.93
        else:
            detail = f"{label} · 已检验 {stage} 日"
            part = 0.69 if stage == 5 else 0.98
        tick(detail, i + 1, len(modes), 2 + 96 * (i + part) / len(modes))

    tick("读取历史样本", 0, len(modes), 1)
    if action == "joint":
        joint.build(db, tape, m, report=report, check=client.check)
    else:
        history.build_report(db, tape, m, modes, report=report, check=client.check)


def run(db, state, action, span, client, tick):
    m = state["market"]
    validate(m, action, span)
    client.check()
    if state["id"] != db.latest(m, version_only=True):
        raise FeedError("行情版本已变化，请重新打开数据中心")
    today = min(date.fromisoformat(state["asOf"]), MARKETS[m].completed(datetime.now(UTC)))
    if action == "notices":
        notices(db, m, span, client, tick)
    elif action == "sorting":
        from .experiments import build

        build(db, state, client, tick)
    elif action == "rank_stability":
        from .rank_stability import build

        build(db, state, client, tick)
    elif action == "sorting_reports":
        from .filing_experiment import build

        build(db, state, client, tick)
    elif action == "sorting_sessions":
        from .session_study import build

        build(db, state, client, tick)
    elif action == "sorting_outcomes":
        from .outcome_study import build

        build(db, state, client, tick)
    elif action == "rates":
        rate_archive.refresh(
            db, client, progress=lambda label, i, n: tick(label, i, n, 2 + 96 * i / n)
        )
    elif action == "activity":
        tick("核对交易统计", 0, span, 2)
        _, missed = activity.refresh_files(
            db,
            client,
            m,
            state["rows"],
            today,
            count=span,
            force=True,
            progress=lambda _day, a, b, _n: tick("补充交易统计", a, b, 2 + 96 * a / b),
        )
        if missed:
            raise FeedError(f"本次有 {len(missed)} 期交易统计未返回完整结果，可稍后续查")
    elif action == "indices":
        n = len(indices.BOOK[m])
        done = 0

        def index_progress(*args):
            nonlocal done
            done += 1
            tick("核对指数长历史", done, n, 1 + 97 * done / n)

        tick("核对指数长历史", 0, n, 1)
        result = indices.refresh(db, client, m, today, full=True, report=index_progress)
        if result["issues"]:
            raise FeedError(f"有 {len(result['issues'])} 个指数仍有缺项，已保留可用版本")
    elif action == "archive_local":
        if state.get("coverage", {}).get("provisional") or today.isoformat() != state["asOf"]:
            raise FeedError("请先核对完整收盘行情")
        return local_archive(db, state, client, tick)
    elif action == "archive":
        tick("准备历史资料", 0, 1, 1)
        client.report = lambda *args: client.check()
        update_archive(db, Store(db.root / "history"), state, client, tick)
    else:
        if not (db.root / "history" / "workspace.db").is_file():
            raise FeedError("本机暂无历史档案，请先更新长历史")
        research(db, Store(db.root / "history"), state, action, client, tick)
