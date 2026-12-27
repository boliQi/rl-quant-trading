"""Local, versioned daily economic series for descriptive historical comparisons.

The archive is deliberately separate from ranking inputs and frozen editions.
No claim is made that the latest vintage was published on its observation date.
"""

from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from io import BytesIO, TextIOWrapper
import math
from pathlib import Path
from xml.etree import ElementTree
from zipfile import BadZipFile, ZipFile
from zlib import error as CompressionError

from . import macro
from .markets import SHANGHAI, UTC, date_id, stamp
from .net import Cancelled, Client, FeedError
from .store import Store

KEY = "economic_archive_v1"
STATUS = "economic_check_v1"
BIS_ZIP = "https://data.bis.org/static/bulk/WS_CBPOL_csv_col.zip"
BIS_DOC = "https://www.bis.org/pages/statistics/cbpol-doc.pdf"
ECB_ZIP = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-hist.zip"
TREASURY = "https://home.treasury.gov/system/files/276/"
CURVES = (
    ("bill", "yield-curve-rates-1990-2024.csv", "daily_treasury_yield_curve"),
    ("real", "par-real-yield-curve-rates-2003-2024.csv", "daily_treasury_real_yield_curve"),
)
AREAS = {"CN": "china", "HK": "hongkong", "US": "fed"}
CREDIT = "国际清算银行（BIS）整理，中文说明为本软件译述，未经 BIS 官方翻译。"
ECB = "欧洲央行 · 欧元参考汇率"
YIELD = "美国财政部 · 每日国债收益率曲线"
REAL = "美国财政部 · 通胀保值国债收益率曲线"
NOMINAL = {"2 Yr": "us2", "10 Yr": "us10"}
RATES = {"BC_2YEAR": "us2", "BC_10YEAR": "us10"}


@dataclass(frozen=True)
class Metric:
    name: str
    source: str
    url: str
    rule: str
    threshold: float
    note: str
    split: int = 0


def _fx(name, threshold=1):
    return Metric(
        name,
        ECB,
        macro.ECB_PAGE,
        "fx",
        threshold,
        "每单位前一种货币对应的后一种货币数量。按同日欧元参考汇率换算，仅供参考。",
    )


METRICS = {
    "china": Metric(
        "中国一年期贷款利率",
        "BIS · 中国人民银行",
        BIS_DOC,
        "rate",
        1,
        "2019-08-20 起为一年期 LPR，此前为一年期贷款基准利率。" + CREDIT,
        20190820,
    ),
    "hongkong": Metric(
        "香港基本利率", "BIS · 香港金融管理局", BIS_DOC, "rate", 1, "香港金管局基本利率。" + CREDIT
    ),
    "fed": Metric(
        "美国联邦基金利率",
        "BIS · 美国联邦储备系统",
        BIS_DOC,
        "rate",
        1,
        "1985-12-19 起取目标利率或区间中点，此前取有效利率。" + CREDIT,
        19851219,
    ),
    "us2": Metric(
        "美国 2 年期国债",
        YIELD,
        macro.UST,
        "rate",
        25,
        "名义收益率。不同期限对利率变化的反应可能不同。",
    ),
    "us10": Metric(
        "美国 10 年期国债",
        YIELD,
        macro.UST,
        "rate",
        25,
        "名义收益率。按固定期限的美国财政部曲线统计。",
    ),
    "slope": Metric(
        "美债 10 年与 2 年利差",
        YIELD,
        macro.UST,
        "slope",
        0,
        "取同日 10 年期减 2 年期，按利差水平分组，不按其变化方向分组。",
    ),
    "real10": Metric(
        "美国 10 年实际利率",
        REAL,
        macro.UST.replace("treasury_yield", "treasury_real_yield"),
        "rate",
        25,
        "按通胀保值国债曲线记录。与名义利率分开核对。",
    ),
    "dollar": _fx("美元 / 人民币"),
    "peg": _fx("美元 / 港元", 0.1),
    "yuan": _fx("人民币 / 港元"),
    "euro": _fx("欧元 / 美元"),
    "yen": _fx("美元 / 日元"),
}
DEFAULT = {"cn": "china", "hk": "hongkong", "us": "fed"}


def _csv(blob, name, limit):
    try:
        with ZipFile(BytesIO(blob)) as archive:
            files = archive.infolist()
            if len(files) != 1 or files[0].filename != name or not 0 < files[0].file_size <= limit:
                raise FeedError("宏观资料文件不符合来源格式")
            with (
                archive.open(files[0]) as raw,
                TextIOWrapper(raw, encoding="utf-8-sig", newline="") as rows,
            ):
                yield from csv.reader(rows)
    except FeedError:
        raise
    except (UnicodeError, csv.Error, BadZipFile, EOFError, RuntimeError, CompressionError) as exc:
        raise FeedError("宏观资料压缩包损坏") from exc


def _add(series, day, raw, through, *, positive=False):
    if raw is None or raw in ("", "N/A", "NA", ".") or day > through:
        return
    try:
        value = float(raw)
    except (ValueError, TypeError) as exc:
        raise FeedError("宏观读数无效") from exc
    if not math.isfinite(value) or not (-20 < value < 1000) or (positive and value <= 0):
        raise FeedError("宏观读数超出范围")
    n = date_id(day)
    if n in series and series[n] != value:
        raise FeedError("同日宏观读数存在冲突")
    series[n] = value


def policy_rates(blob, through):
    rows = _csv(blob, "WS_CBPOL_csv_col.csv", 20_000_000)
    header = next(rows, [])
    if header[:3] != ["FREQ", "Frequency", "REF_AREA"] or header[12:13] != ["Series"]:
        raise FeedError("BIS 利率字段已变化")
    days = [
        (i, date.fromisoformat(k))
        for i, k in enumerate(header)
        if len(k) == 10 and k[4] == "-" and k[7] == "-"
    ]
    result = {}
    for row in rows:
        if len(row) < 3 or row[0] != "D" or row[2] not in AREAS:
            continue
        tag = AREAS[row[2]]
        if len(row) != len(header) or row[12] != "D:" + row[2] or tag in result:
            raise FeedError("BIS 利率系列不唯一")
        series = result[tag] = {}
        for i, day in days:
            if row[i] == "NaN":
                continue
            _add(series, day, row[i], through)
    if set(result) != set(AREAS.values()):
        raise FeedError("缺少三地利率系列")
    return result


def exchange_rates(blob, through):
    rows = _csv(blob, "eurofxref-hist.csv", 8_000_000)
    header = next(rows, [])
    required = ("Date", "USD", "CNY", "HKD", "JPY")
    if any(header.count(k) != 1 for k in required):
        raise FeedError("欧洲央行汇率字段已变化")
    positions = {k: header.index(k) for k in required}
    out = {k: {} for k in ("dollar", "peg", "yuan", "euro", "yen")}
    for row in rows:
        if not row:
            continue
        if len(row) <= max(positions.values()):
            raise FeedError("汇率文件截断")
        day = date.fromisoformat(row[positions["Date"]])
        if day > through:
            continue
        rates = {}
        for field in required[1:]:
            raw = row[positions[field]]
            if raw in ("N/A", ""):
                continue
            value = float(raw)
            if not math.isfinite(value) or value <= 0:
                raise FeedError("欧元参考汇率无效")
            rates[field] = value
        for key, quote, base in (
            ("dollar", "CNY", "USD"),
            ("peg", "HKD", "USD"),
            ("yuan", "HKD", "CNY"),
            ("euro", "USD", None),
            ("yen", "JPY", "USD"),
        ):
            if quote in rates and (base is None or base in rates):
                _add(
                    out[key],
                    day,
                    round(rates[quote] / (rates[base] if base else 1), 8),
                    through,
                    positive=True,
                )
    return out


def curve_history(blob, through, *, real=False):
    fields = {"10 YR": "real10"} if real else NOMINAL
    rows = csv.DictReader(blob.decode("utf-8-sig").splitlines())
    if not rows.fieldnames or any(rows.fieldnames.count(k) != 1 for k in ("Date", *fields)):
        raise FeedError("国债历史列名变化")
    result = {k: {} for k in fields.values()}
    for r in rows:
        d = datetime.strptime(r["Date"], "%m/%d/%y").date()
        if not (1990 <= d.year <= 2024):
            raise FeedError("国债历史分段日期异常")
        for col, name in fields.items():
            _add(result[name], d, r[col], through)
    return result


def append_curve(result, blob, year, through, *, real=False):
    if b"<!ENTITY" in blob.upper() or b"<!DOCTYPE" in blob.upper() or b"\x00" in blob:
        raise FeedError("不支持的利率文件格式")
    doc = ElementTree.fromstring(blob)
    fields = {"TC_10YEAR": "real10"} if real else RATES
    for row in doc.findall(".//{*}properties"):
        values = {}
        for item in row:
            key = item.tag.split("}")[-1]
            if key not in fields and key != "NEW_DATE":
                continue
            if key in values:
                raise FeedError("收益率曲线字段重复")
            values[key] = item.text
        day = date.fromisoformat(values["NEW_DATE"][:10])
        if day.year != year:
            raise FeedError("收益率曲线返回年份不符")
        for field, key in fields.items():
            _add(result[key], day, values.get(field), through)


def _collect(client, through, progress):
    calls = 4 + 2 * max(0, through.year - 2024)
    step = 0

    def read(label, url, **kwargs):
        nonlocal step
        client.check()
        if progress:
            progress(label, step, calls)
        step += 1
        return client.get(url, gap=1.2, timeout=22, max_bytes=4_000_000, **kwargs)

    result = policy_rates(read("三地利率", BIS_ZIP), through)
    result.update(exchange_rates(read("欧洲央行参考汇率", ECB_ZIP), through))
    for kind, filename, feed in CURVES:
        real = kind == "real"
        name = "美国实际利率" if real else "美国国债收益率"
        rates = curve_history(read(name + "历史", TREASURY + filename), through, real=real)
        for year in range(2025, through.year + 1):
            append_curve(
                rates,
                read(
                    name + " " + str(year),
                    macro.YIELDS,
                    params={"data": feed, "field_tdr_date_value": year},
                ),
                year,
                through,
                real=real,
            )
        result.update(rates)
    result["slope"] = {
        d: round((result["us10"][d] - result["us2"][d]) * 100, 6)
        for d in result["us10"]
        if d in result["us2"]
    }
    client.check()
    _verify_span(result, through)
    return result


def _verify_span(values, through):
    """Do not accept a recent-only file or a missing year on the first installation."""
    start_year = {
        "china": 1996,
        "hongkong": 1998,
        "fed": 1954,
        "dollar": 2005,
        "peg": 1999,
        "yuan": 2005,
        "euro": 1999,
        "yen": 1999,
        "us2": 1990,
        "us10": 1990,
        "real10": 2003,
        "slope": 1990,
    }
    for name, first in start_year.items():
        # Allow the same reporting lag as build() over the new year.
        required = set(range(first, (through - timedelta(days=24)).year + 1))
        if required.difference(day // 10000 for day in values.get(name, ())):
            raise FeedError(METRICS[name].name + " 缺少整年历史")


def build(values, through, previous=None):
    """Require the complete set and its old dates before replacing the single sealed record."""
    if set(values) != set(METRICS):
        raise FeedError("宏观历史缺少系列")
    data = {}
    for name, series in values.items():
        days = sorted(series)
        if (
            len(days) < 1000
            or days[-1] < date_id(through - timedelta(days=24))
            or days[-1] > date_id(through)
        ):
            raise FeedError(METRICS[name].name + " 缺少长历史或近期读数")
        if previous and any(day not in series for day, _ in previous["points"].get(name, ())):
            raise FeedError(METRICS[name].name + " 缺少已有观测，已保留旧版本")
        data[name] = [[k, series[k]] for k in days]
    return {"through": str(through), "fetched": stamp(), "points": data}


def refresh(db, client, *, now=None, progress=None, manual=True):
    now = now or datetime.now(UTC)
    today = now.astimezone(SHANGHAI).date()
    last = db.get(STATUS, "global", default={})
    # Daily scans share an archive across markets. The first download is an
    # explicit library action. Skip opt-outs, same-day checks and offline reads.
    if not manual and (not last or last.get("attempt", "") >= str(today)):
        return
    prior = db.get(KEY, "global")
    if not manual and not prior:
        return
    try:
        result = build(_collect(client, today, progress), today, prior)
    except Cancelled:
        raise
    except (
        FeedError,
        ValueError,
        KeyError,
        TypeError,
        UnicodeError,
        csv.Error,
        ElementTree.ParseError,
        OSError,
    ) as exc:
        client.check()
        db.put(STATUS, "global", {**last, "attempt": str(today), "failure": True})
        if manual:
            if isinstance(exc, FeedError):
                raise
            raise FeedError("宏观来源格式变化，保留上次有效版本") from exc
        return False
    client.check()
    db.put(KEY, "global", result)
    db.put(
        STATUS,
        "global",
        {
            "attempt": str(today),
            "failure": False,
            "fetched": result["fetched"],
            "count": len(result["points"]),
            "total": sum(map(len, result["points"].values())),
        },
    )
    return True


def main():
    parser = argparse.ArgumentParser(description="下载三地共用的利率和汇率长历史")
    parser.add_argument("--root", type=Path, default=Path("data/studio"))
    args = parser.parse_args()
    db = Store(args.root)
    refresh(db, Client(), progress=print)
    print(db.get(STATUS, "global"))


if __name__ == "__main__":
    main()
