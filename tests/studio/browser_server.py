"""Use synthetic quotes for Playwright. Only run from studio-ui after a production build."""

from pathlib import Path
import os
import sys
import tempfile
from datetime import datetime, date, timedelta
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))


def main():
    from fixtures_market import NOW, histories, seed
    import numpy as np
    from rl_quant_trading.studio import (
        financial_history,
        intraday,
        long_range,
        joint,
        evidence_archive,
        long_reports,
        index_policy,
        history,
        indices,
        disclosures,
        notice_history,
        notice_study,
        rate_archive,
        replay_archive,
    )
    from rl_quant_trading.studio.factors import panel
    from rl_quant_trading.studio import activity, close_archive
    from rl_quant_trading.studio.engine import calculate
    from rl_quant_trading.studio.forward import freeze
    from rl_quant_trading.studio.events import evidence
    from rl_quant_trading.studio.agenda import item
    from rl_quant_trading.studio.industry import sources
    from rl_quant_trading.studio.markets import MARKETS, date_id, iso
    from rl_quant_trading.studio.net import Client
    from rl_quant_trading.studio.plans import defaults, allocate
    from rl_quant_trading.studio.server import Service
    from rl_quant_trading.studio.store import Store

    def forbid(*args, **kwargs):
        raise AssertionError("Remote feeds disabled for isolated browser tests")

    Client.get = forbid

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return NOW.astimezone(tz) if tz else NOW.replace(tzinfo=None)

    with (
        tempfile.TemporaryDirectory(prefix="studio-browser-") as folder,
        patch("rl_quant_trading.studio.store.stamp", return_value=NOW.isoformat()),
        patch("rl_quant_trading.studio.views.datetime", Clock),
        patch("rl_quant_trading.studio.engine.datetime", Clock),
        patch("rl_quant_trading.studio.issuers.datetime", Clock),
        patch("rl_quant_trading.studio.events.stamp", return_value=NOW.isoformat()),
        patch("rl_quant_trading.studio.agenda.stamp", return_value=NOW.isoformat()),
        patch("rl_quant_trading.studio.notice_history.datetime", Clock),
        patch("rl_quant_trading.studio.notice_study.datetime", Clock),
        patch("rl_quant_trading.studio.intraday.datetime", Clock),
        patch("rl_quant_trading.studio.opening_review.datetime", Clock),
        patch("rl_quant_trading.studio.pocket.datetime", Clock),
        patch("rl_quant_trading.studio.handoff.interfaces", return_value=["127.0.0.1"]),
        patch("rl_quant_trading.studio.handoff.private", side_effect=lambda ip: ip == "127.0.0.1"),
        patch("rl_quant_trading.studio.forward.datetime", Clock),
        patch("rl_quant_trading.studio.review_calendar.datetime", Clock),
    ):
        db = Store(folder)
        tape = Store(db.root / "history")
        sample = {
            "key": "copper",
            "name": "示例铜价",
            "caption": "电解铜（模拟）",
            "group": "工业金属",
            "unit": "美元/吨",
            "frequency": "月",
            "period": "2026-11",
            "day": "2026-11-30",
            "source": "模拟来源",
            "observed": NOW.isoformat(),
            "published": "",
            "url": "https://example.com/data",
            "value": 110,
            "delta": 10,
            "change": 0.1,
            "history": [["2026-10-31", 100], ["2026-11-30", 110]],
        }
        db.put(
            "industry",
            "global",
            {"fetched": NOW.isoformat(), "data": [sample]},
            sources("cn")[0][0],
        )
        readings = {
            date_id(NOW.date() - timedelta(days=i)): 2 + (i // 75) % 3 * 0.5 for i in range(5200)
        }
        fixture = rate_archive.build({s: readings for s in rate_archive.METRICS}, NOW.date())
        db.put(rate_archive.KEY, "global", fixture)
        db.put(
            rate_archive.STATUS,
            "global",
            {
                "attempt": str(NOW.date()),
                "failure": False,
                "count": len(fixture["points"]),
                "total": sum(map(len, fixture["points"].values())),
                "fetched": fixture["fetched"],
            },
        )
        for market in MARKETS:
            seed(db, market, count=24, sessions=600)
            bench_daily = db.series(market, MARKETS[market].benchmark)
            if market == "cn":
                # Same ticker, separate listing. The archive must not inherit the live name.
                tape.write_bars("retired_cn", "600000.SH", "baostock", bench_daily[:-150])
                tape.write_bars("retired_cn", "600999.SH", "baostock", bench_daily[:60])
            if market == "us":
                old = bench_daily[:180].copy()
                old[:, 0] = [date_id(date(1998, 1, 2) + timedelta(days=i)) for i in range(180)]
                tape.write_bars("wiki_us", "OLD", "wiki", old)
            replay_archive.prepare(tape, market)
            for sample in indices.BOOK[market][:4]:
                index_bars = bench_daily
                if market == "cn" and sample.key == "000001.SH":
                    before = date.fromisoformat(iso(bench_daily[0, 0]))
                    synthetic = [before - timedelta(days=i) for i in range(3600, 0, -1)]
                    ds = [date_id(d) for d in synthetic if d.weekday() < 5]
                    x = np.arange(len(ds), dtype=float)
                    values = bench_daily[0, 4] * (1 + 0.05 * np.sin(x / 53) + 0.01 * np.cos(x / 7))
                    index_bars = np.vstack(
                        [
                            np.column_stack([ds, *([values] * 4), np.ones(len(ds)), values]),
                            bench_daily,
                        ]
                    )
                db.write_bars(indices.key(market), sample.key, "mock", index_bars)
            catalog = db.get("listings", market)
            for stock in catalog["instruments"].values():
                if stock["sector"] == "行业0":
                    stock["sector"] = "电池"
            db.put("listings", market, catalog)
            data = calculate(db, Client(), market, mode="cached", publish=False, now=NOW)
            for topic, source, key in (
                ("模拟经济数据", "统计机构示例", "macro"),
                ("模拟监管通报", "监管机构示例", "regulation"),
            ):
                data["context"]["policy"].append(
                    evidence(
                        topic,
                        "https://example.com/" + key,
                        NOW,
                        source,
                        "policy",
                        NOW,
                        precision="date",
                    )
                )
            first = next(iter(data["rows"].values()))
            first["issuerKey"] = "em:11111111"
            symbol = first["symbol"]
            records = [
                dict(
                    period=f"{year}-12-31",
                    published="2025-02-28" if year == 2024 else f"{year + 1}-03-02",
                    effective=f"{year + 1}-03-03",
                    quarters=4,
                    kind="年报",
                    ccy="USD",
                    salesYoY=1.5,
                    profitYoY=-2.4,
                    roe=12,
                    url=f"https://example.com/filing/{year}",
                )
                for year in range(2016, 2025)
            ]
            evidence_archive.save(tape, market, {symbol: records}, source="模拟披露档案")
            if market == "us":
                trades = [
                    dict(
                        period="2024-04-05",
                        published="2024-04-08",
                        side="S" if i % 2 else "P",
                        shares=100 + i,
                        url=f"https://example.com/form4/{i}",
                    )
                    for i in range(38)
                ]
                evidence_archive.save(
                    tape,
                    market,
                    {symbol: trades},
                    kind=evidence_archive.OWNERSHIP,
                    source="模拟 Form 4",
                )
            first["company"] = {"business": "模拟主营资料", "fullName": "用于测试的模拟企业"}
            db.put(
                financial_history.INDEX,
                market,
                [
                    dict(
                        period=f"{year}-12-31",
                        kind="年报",
                        ccy="USD",
                        sales=100 * year,
                        cashPerShare=year - 2020,
                        profit=2.5 * year,
                        published=f"{year + 1}-03-25",
                    )
                    for year in range(2010, 2026)
                ],
                symbol,
            )
            data["evidence"].setdefault(symbol, {"items": []})["items"].append(
                evidence(
                    "回购股份（测试）",
                    "https://example.com/disclosure",
                    MARKETS[market].close(date.fromisoformat(data["asOf"])),
                    "模拟来源",
                    "filing",
                    NOW,
                    code=symbol,
                )
            )
            data["evidence"][symbol]["items"].append(
                evidence(
                    "行业供应链关联（测试）",
                    "https://example.com/wire",
                    NOW,
                    "媒体来源",
                    "wire",
                    NOW,
                    code=symbol,
                )
            )
            data["schedule"][symbol] = [
                item(
                    NOW.date().replace(day=31),
                    "财报测试日程",
                    "模拟来源",
                    "https://example.com/agenda",
                    symbol=symbol,
                ),
                {
                    **item(
                        NOW.date().replace(day=29),
                        "测试除息日",
                        "模拟来源",
                        "https://example.com/dividend",
                        symbol=symbol,
                    ),
                    "kind": "exDate",
                },
            ]
            if market == "cn":
                data["schedule"][symbol].append(
                    {
                        **item(
                            NOW.date().replace(day=30),
                            "限售股解禁预告 · 预计占总股本 2.35%",
                            "模拟来源",
                            "https://example.com/unlock",
                            symbol=symbol,
                        ),
                        "kind": "unlock",
                        "estimated": True,
                        "shares": 2350000,
                        "fraction": 0.0235,
                    }
                )
            plans = allocate(data, defaults(), NOW)
            target = date.fromisoformat(data["asOf"])
            mk = MARKETS[market]
            for stock, row in data["rows"].items():
                series = db.series(market, stock)
                prices = {int(r[0]): float(r[4]) for r in series[-15:]}
                for count, step in intraday.MINUTES.items():
                    days = []
                    for d in intraday.sessions(mk, target, count):
                        px = prices[date_id(d)]
                        times = list(intraday.trading_minutes(mk, d, step))
                        points = [
                            [
                                f"{t // 60:02d}:{t % 60:02d}",
                                px * (1 + (t - times[-1]) * 0.00004),
                                5000,
                            ]
                            for t in times
                        ]
                        points[2][1:] = [None, None]
                        days.append(
                            dict(day=str(d), points=points, close=px, samples=len(points) - 1)
                        )
                    db.put(
                        intraday.KEY,
                        market,
                        dict(
                            symbol=stock,
                            market=market,
                            day=str(target),
                            step=step,
                            source="模拟分时",
                            fetched=NOW.isoformat(),
                            zone=mk.timezone,
                            base=row["quote"]["prev"],
                            baseLabel="前收" if count == 1 else "首日前收",
                            days=days,
                            official=row["quote"]["price"],
                            complete=True,
                        ),
                        f"{stock}:{count}",
                    )
            for i in range(14):
                observed = target - timedelta(weeks=i) if market == "hk" else mk.shift(target, -i)
                numbers = {
                    code: {
                        "cn": [1e8 + k * 1e5 - i * 2e5, 5e5 + i, 3e5 + i, 2e5, 1.1, 10000, 1e5],
                        "hk": [10000 + 100 * k - 50 * i, 2e5 + 2000 * k - 1000 * i],
                        "us": [500 - 10 * i, 50, 1000, 50 - i],
                    }[market]
                    for k, code in enumerate(data["rows"])
                }
                activity.save(db, market, observed, "https://example.com/volume", numbers)
            data["activity"] = activity.catalog(db, market, target)
            if market == "us":
                # Added after publication. Only the separate archive view should see it.
                activity.save(db, market, date(2025, 12, 31), "https://example.com/volume", numbers)
            reports = {}
            for i in range(3):
                filed = mk.shift(target, -i)
                docs = {}
                for j, (code, r) in enumerate(data["rows"].items()):
                    if market == "cn":
                        filing = {
                            "buy": 2100000,
                            "sell": 1000000,
                            "net": 1100000,
                            "name": r["name"],
                            "reason": "样本上榜原因",
                        }
                    elif market == "hk":
                        filing = {
                            "shares": 10000 + j,
                            "ratio": 0.107,
                            "delta": -100 + i,
                            "name": r["name"],
                        }
                    else:
                        filing = [
                            str(filed),
                            "S" if j % 2 else "P",
                            5000 - j,
                            "0000012345-26-000001",
                            r.get("cik") or "0000012345",
                            r.get("issuerKey") or r.get("english") or r["name"],
                        ]
                    docs[code] = [filing]
                reports[str(filed)] = docs
            disclosures.write(db, market, reports)
            data["disclosures"] = disclosures.describe(db, market, target)
            db.publish(data, [], editions=freeze(data, plans))
            if market == "cn":
                notices = [
                    {
                        "symbol": "600000.SH",
                        "kind": "filing",
                        "observed": NOW.isoformat(),
                        "published": "2026-12-22T16:12:00+08:00",
                        "securityId": "sample",
                        "issuerName": "模拟公司",
                        "category": "上市公司公告",
                        "title": "立案调查测试" if i == 1 else "模拟公司回购报告 " + str(i),
                        "url": f"https://data.eastmoney.com/notices/detail/600000/AN202612210{i}.html",
                    }
                    for i in range(43)
                ]
                notice_history.save_day(
                    db,
                    "cn",
                    "2026-12-21",
                    dict(fetched=NOW.isoformat(), data=notices, raw=43, total=43, truncated=False),
                )
                notice_study.compute(db, tape, market, now=NOW)
            if market == "us":
                mock = histories("us", 24, sessions=600)
                bench = mock[MARKETS["us"].benchmark]
                p = panel(MARKETS["us"], bench, mock)
                forecasts = long_range.Signals.empty(len(p.dates))
                forecasts.atr = {k: np.full(v.shape, 0.02) for k, v in forecasts.top.items()}
                forecasts.ready[200:] = True
                forecasts.count[200:] = 24
                for bucket in forecasts.top.values():
                    bucket[:] = np.arange(long_range.PICKS)
                daily = {h: {} for h in (5, 63)}
                study = {
                    str(h): long_range.evaluate(p, forecasts, h, path_out=daily[h]) for h in (5, 63)
                }
                sample_quotes = np.tile(p.closes.astype(float), (1, 15))
                closing = close_archive.evaluate(
                    p.dates,
                    sample_quotes,
                    np.isfinite(sample_quotes),
                    list(range(sample_quotes.shape[1])),
                )
                pair = long_reports.PairedReports(
                    p, [(symbol, r) for r in records], source="模拟对照"
                )
                pair.coverage[200:] = 0.8
                for h in (5, 63):
                    pair.top[h][200:] = np.arange(1, 1 + long_range.PICKS)
                    study[str(h)]["finance"] = pair.compare(p, forecasts, h)
                combined = joint.evaluate(
                    p,
                    np.isfinite(p.closes),
                    np.full(len(p.dates), 24),
                    {"name": "模拟市场"},
                    {h: forecasts for h in joint.H},
                    pair,
                    report=lambda *_: None,
                    styles=("blend", "budget", "control", "reports"),
                )
                augmented = {
                    **combined,
                    "styles": {k: v for k, v in combined["styles"].items() if k != "reports"},
                    "financial": None,
                }
                db.put(joint.KEY, market, {**combined, "expanded": augmented})
                cohorts = {
                    u: {
                        "meta": dict(
                            name="模拟市场",
                            mode=u,
                            active=24,
                            desired=24,
                            symbols=24,
                            former=0,
                            wiki=0,
                            ambiguous=0,
                        ),
                        "study": study,
                    }
                    for u in ("members", "broad", "vintage", "usplus")
                }
                cohorts["usplus"]["meta"]["independent"] = {"FINSABER": 3, "WIKI": 2, "added": 40}
                cohorts["usplus"]["study"] = {
                    h: {k: v for k, v in values.items() if k != "finance"}
                    for h, values in study.items()
                }
                history.publish(
                    db,
                    {
                        "market": market,
                        "revision": long_range.VERSION,
                        "asOf": data["asOf"],
                        "created": NOW.isoformat(),
                        "index": {
                            **long_range.index_background(bench, "模拟指数", "合成数据"),
                            "policy": index_policy.compare(bench, MARKETS[market]),
                        },
                        "closes": closing,
                        "cohorts": cohorts,
                    },
                    paths={
                        **{f"{u}_{h}": daily[h] for u in cohorts for h in daily},
                        "index": {
                            "dates": bench[:, 0].astype(int).tolist(),
                            "series": {"hold": bench[:, 4].tolist()},
                        },
                    },
                )
        dist = Path(os.environ.get("STUDIO_TEST_DIST", ROOT / "studio-ui" / "dist"))
        with Service(db, dist, port=18769) as service:
            print(service.url, flush=True)
            service.serve_forever()


if __name__ == "__main__":
    main()
