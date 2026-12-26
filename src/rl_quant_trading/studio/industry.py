"""External industry observations. No price series here is used as a trading label."""

from __future__ import annotations

import calendar
from collections import defaultdict
from datetime import date, datetime
from io import BytesIO
import re
from urllib.parse import urljoin, urlsplit
from zipfile import ZipFile

from bs4 import BeautifulSoup
import pandas as pd

from .events import NBS
from .fundamentals import number
from .markets import SHANGHAI, stamp
from .net import Cancelled, FeedError

BANK = "https://www.worldbank.org/en/research/commodity-markets"
FED = "https://www.newyorkfed.org/research/policy/gscpi"
FED_DATA = (
    "https://www.newyorkfed.org/medialibrary/research/interactives/gscpi/downloads/gscpi_data.xlsx"
)
BULLETIN = re.compile(r"(\d{4})年(\d{1,2})月([上中下])旬流通领域重要生产资料市场价格变动情况")
# Name and unit have to agree. The workbook can add columns, rename series or change order.
WORLD = {
    ("Crude oil, Brent", "($/bbl)"): ("brent", "布伦特原油", "美元/桶", "能源"),
    ("Crude oil, WTI", "($/bbl)"): ("wti", "WTI 原油", "美元/桶", "能源"),
    ("Coal, Australian", "($/mt)"): ("coal", "澳大利亚煤炭", "美元/吨", "能源"),
    ("Natural gas, US", "($/mmbtu)"): ("gas", "美国天然气", "美元/百万英热", "能源"),
    ("Liquefied natural gas, Japan", "($/mmbtu)"): (
        "lng",
        "日本液化天然气",
        "美元/百万英热",
        "能源",
    ),
    ("Copper", "($/mt)"): ("copper", "铜", "美元/吨", "工业金属"),
    ("Aluminum", "($/mt)"): ("aluminum", "铝", "美元/吨", "工业金属"),
    ("Zinc", "($/mt)"): ("zinc", "锌", "美元/吨", "工业金属"),
    ("Nickel", "($/mt)"): ("nickel", "镍", "美元/吨", "工业金属"),
    ("Tin", "($/mt)"): ("tin", "锡", "美元/吨", "工业金属"),
    ("Gold", "($/troy oz)"): ("gold", "黄金", "美元/金衡盎司", "贵金属"),
    ("Silver", "($/troy oz)"): ("silver", "白银", "美元/金衡盎司", "贵金属"),
    ("Platinum", "($/troy oz)"): ("platinum", "铂", "美元/金衡盎司", "贵金属"),
    ("Soybeans", "($/mt)"): ("soy", "大豆", "美元/吨", "农产品"),
    ("Maize", "($/mt)"): ("maize", "玉米", "美元/吨", "农产品"),
    ("Sugar, world", "($/kg)"): ("sugar", "原糖", "美元/千克", "农产品"),
    ("Cocoa", "($/kg)"): ("cocoa", "可可", "美元/千克", "农产品"),
    ("Coffee, Arabica", "($/kg)"): ("coffee", "阿拉比卡咖啡", "美元/千克", "农产品"),
    ("Cotton, A Index", "($/kg)"): ("cotton", "棉花 A 指数", "美元/千克", "农产品"),
    ("Rubber, RSS3", "($/kg)"): ("rubber", "天然橡胶 RSS3", "美元/千克", "工业原料"),
    ("Urea", "($/mt)"): ("urea", "尿素", "美元/吨", "工业原料"),
}


def _trusted_link(base, href, host, pattern):
    link = urljoin(base, href)
    parts = urlsplit(link)
    if parts.scheme == "https" and parts.netloc == host and re.fullmatch(pattern, parts.path):
        if not (parts.query or parts.fragment or ".." in parts.path):
            return link
    return ""


def _safe_book(body, sheet):
    if body.startswith(b"PK"):
        with ZipFile(BytesIO(body)) as book:
            if sum(v.file_size for v in book.infolist()) > 48_000_000:
                raise FeedError("工作簿展开后过大")
    return pd.read_excel(BytesIO(body), sheet_name=sheet, header=None, nrows=1400)


def _series(
    descriptor,
    points,
    source,
    url,
    *,
    frequency="月",
    period="",
    published="",
    caption="",
    index=False,
):
    key, name, unit, group = descriptor
    dates = sorted(points)[-18:]
    current = points[dates[-1]]
    previous = points[dates[-2]] if len(dates) > 1 else None
    # A missing month is a gap, not a one-month change.
    if previous is not None and frequency == "月":
        a, b = (date.fromisoformat(d) for d in dates[-2:])
        if (b.year - a.year) * 12 + b.month - a.month != 1:
            previous = None
    difference = current - previous if previous is not None else None
    return {
        "key": key,
        "name": name,
        "unit": unit,
        "group": group,
        "day": dates[-1],
        "period": period or dates[-1][:7],
        "frequency": frequency,
        "value": round(current, 5),
        "delta": round(difference, 5) if difference is not None else None,
        "change": round(current / previous - 1, 6)
        if previous and previous > 0 and not index
        else None,
        "history": [[dt, round(points[dt], 5)] for dt in dates],
        "published": published,
        "caption": caption or name,
        "source": source,
        "url": url,
        "observed": stamp(),
    }


def world_prices(client, now):
    listing = BeautifulSoup(client.get(BANK).decode("utf8"), "lxml")
    url = next(
        (
            u
            for a in listing.select("a[href]")
            if (
                u := _trusted_link(
                    BANK,
                    a["href"],
                    "thedocs.worldbank.org",
                    r"/en/doc/[\w-]+/related/CMO-Historical-Data-Monthly\.xlsx",
                )
            )
        ),
        "",
    )
    if not url:
        raise FeedError("未找到世界银行月度商品价格工作表")
    df = _safe_book(client.get(url), "Monthly Prices")
    today = now.astimezone(SHANGHAI).date()
    data = {}
    headers = next(
        (i for i, v in enumerate(df.iloc[:14, 1]) if str(v).strip() == "Crude oil, average"), None
    )
    if headers is None:
        raise FeedError("世界银行表头不匹配")
    for i in range(max(headers + 2, len(df) - 30), len(df)):
        v = re.fullmatch(r"(\d{4})M(0[1-9]|1[0-2])", str(df.iat[i, 0]))
        if v:
            y, m = map(int, v.groups())
            end = date(y, m, calendar.monthrange(y, m)[1])
            if end < today:
                data[i] = str(end)
    out = []
    for col in range(1, len(df.columns)):
        info = tuple(str(df.iat[j, col]).strip() for j in (headers, headers + 1))
        if info not in WORLD:
            continue
        points = {
            dt: val
            for i, dt in data.items()
            if (val := number(df.iat[i, col])) is not None and val > 0
        }
        if points:
            out.append(_series(WORLD[info], points, "世界银行", url, caption=info[0]))
    if not out:
        raise FeedError("未读取到已结束月份的商品价格")
    return out


def supply_chain(client, now):
    df = _safe_book(client.get(FED_DATA), "GSCPI Monthly Data")
    if tuple(df.iloc[0, :2]) != ("Date", "GSCPI"):
        raise FeedError("供应链压力指数表头不匹配")
    today = now.astimezone(SHANGHAI).date()
    points = {}
    for label, value in df.iloc[-25:, :2].itertuples(index=False, name=None):
        if number(value) is None:
            continue
        dt = (
            label.date()
            if isinstance(label, datetime)
            else datetime.strptime(str(label), "%d-%b-%Y").date()
        )
        if dt < today and dt.day == calendar.monthrange(dt.year, dt.month)[1]:
            points[str(dt)] = float(value)
    if not points:
        raise FeedError("供应链压力指数无完整观测")
    return [
        _series(
            ("gscpi", "全球供应链压力指数", "标准差", "运输与供应链"),
            points,
            "纽约联储",
            FED,
            index=True,
            caption="GSCPI · 变化为指数差值，零附近为历史均值",
        )
    ]


def parse_domestic(page, url, now):
    html = BeautifulSoup(page.decode("utf8"), "lxml")
    published = html.select_one('meta[name="PubDate"]')
    match = BULLETIN.search(html.title.get_text()) if html.title else None
    if not published or not match:
        raise FeedError("缺少生产资料报告日期")
    release = datetime.strptime(published["content"], "%Y/%m/%d %H:%M").replace(tzinfo=SHANGHAI)
    y, m, k = int(match[1]), int(match[2]), match[3]
    dt = date(y, m, {"上": 10, "中": 20, "下": calendar.monthrange(y, m)[1]}[k])
    if release > now or release.date() < dt:
        raise FeedError("生产资料旬价尚未公布")
    group = ""
    out = {}
    table = next(
        (t for t in html.select("table") if "本期价格" in t.get_text("", strip=True)[:40]), None
    )
    if not table:
        raise FeedError("未找到生产资料价格表")
    for row in table.select("tr"):
        cells = [c.get_text("", strip=True) for c in row.select("td")]
        if not cells:
            continue
        if re.match(r"^[一二三四五六七八九十]+、", cells[0]):
            group = cells[0].split("、", 1)[1]
            continue
        if not group or len(cells) != 5 or not cells[1]:
            continue
        label = re.split("[（(]", cells[0], maxsplit=1)[0]
        value = number(cells[2])
        if not label or not value or value <= 0 or len(label) > 16:
            continue
        desc = ("cn:" + label, label, "元/" + cells[1], group)
        item = _series(
            desc,
            {str(dt): value},
            "国家统计局",
            url,
            frequency="旬",
            period=f"{y}-{m:02d} {k}旬",
            published=release.isoformat(),
            caption=cells[0],
        )
        # Use the published rounded percentage. It may differ from price arithmetic.
        pct = number(cells[4])
        item.update(change=pct / 100 if pct is not None else None, delta=number(cells[3]))
        out[desc[0]] = item
    if not out:
        raise FeedError("未读取到生产资料报价")
    return out


def domestic_prices(client, now):
    page = BeautifulSoup(client.get(NBS).decode("utf8"), "lxml")
    urls = dict.fromkeys(
        url
        for a in page.select("a[href]")
        if BULLETIN.search(a.get_text("", strip=True))
        and (
            url := _trusted_link(
                NBS, a["href"], "www.stats.gov.cn", r"/sj/(?:zxfb|zxfbhjd)/\d{6}/t\d{8}_\d+\.html"
            )
        )
    )
    latest, history = {}, defaultdict(dict)
    for url in list(urls)[:4]:
        try:
            records = parse_domestic(client.get(url, gap=1), url, now)
        except Cancelled:
            raise
        except (ValueError, KeyError, FeedError):
            continue
        if len(records) < 35:
            continue
        for key, item in records.items():
            if item["day"] > latest.get(key, {}).get("day", ""):
                latest[key] = item
            history[(key, item["caption"], item["unit"])][item["day"]] = item["value"]
    if not latest:
        raise FeedError("国家统计局近期旬价缺失")
    for key, rec in latest.items():
        rec["history"] = [
            list(x) for x in sorted(history[(key, rec["caption"], rec["unit"])].items())
        ]
    return list(latest.values())


def sources(m):
    common = [
        ("世界银行 · 大宗商品月价", BANK, world_prices),
        ("纽约联储 · 供应链压力", FED, supply_chain),
    ]
    if m != "us":
        common.append(("国家统计局 · 生产资料旬价", NBS, domestic_prices))
    return common


# Match the issuer's classified industry, never noisy words in its name or in news.
# Each row is a question to investigate, not an assumed direction or earnings forecast.
_LENSES = (
    (
        "医药|疫苗|医疗|制药|药|生物|健康|护理|保健|医院|生命科学",
        "BC_10YEAR hibor_fixing_1m 3M USDCNY gscpi",
        "重点核对审批节点、临床结果、支付政策及现金储备，资金和供应链指标只提供背景。",
    ),
    (
        "饰品|珠宝",
        "gold silver platinum USDCNY NATIONAL_SAME CUUR0000SA0",
        "核对贵金属原料库存、计价和套保，区分金价引起的收入变化与实际销量。",
    ),
    (
        "环境治理|环境与设施|环保|水务|污水|固废",
        "LPR5Y hibor_fixing_1m BC_10YEAR MAKE_INDEX gscpi",
        "核对项目投资、政府与企业客户回款周期、在建支出和运营合同价格。",
    ),
    (
        "贸易|经销商|货运",
        "gscpi USDCNY CNYHKD brent NMAKE_INDEX",
        "核对主要进出口市场、关税、应收账款、外汇套保及物流成本承担方式。",
    ),
    (
        "人力资源|专业服务|咨询服务|支援服务|工用支援|综合支持服务|教育",
        "NMAKE_INDEX LNS14000000 NATIONAL_SAME CUUR0000SA0",
        "核对客户招聘或外包预算、人员成本与续约率，确认客户集中度。",
    ),
    (
        "黄金|贵金属|贵重金属",
        "gold silver platinum BC_10YEAR USDCNY",
        "金属售价与产量、单位开采成本如何变化？核对套期保值和矿山所在地区。",
    ),
    (
        "银行|保险|信托|金融|经纪|证券|资产管理|资本市场|信贷|抵押|租赁|多元金融",
        "1W LPR1Y LPR5Y hibor_fixing_1m disc_win_base_rate spread BC_10YEAR sofr effr",
        "核对资产与负债重定价周期、利差和信用减值。不同金融业务的利率敏感性可能相反。",
    ),
    (
        "光伏|太阳能",
        "cn:多晶硅 silver cn:浮法平板玻璃 aluminum copper gscpi",
        "核对多晶硅、银浆和玻璃采购价，再看组件售价、产能利用率和库存减值。",
    ),
    (
        "电池|能源金属|储能",
        "cn:磷酸铁锂 nickel cn:电解铜 copper aluminum gscpi",
        "核对电池材料采购合约、库存计价和下游调价条款，区分材料供应商与电芯制造商。",
    ),
    (
        "电网|电机|电气|电源|电缆|电器|家电|风电|照明",
        "cn:电解铜 cn:铝锭 copper aluminum cn:热轧普通板卷 gscpi",
        "核对铜铝采购、在手订单及合同调价周期，确认材料成本能否向下游传导。",
    ),
    (
        "半导体|通信设备|元件|电子|科技器材|计算机设备|电脑硬件|光学|光模块|仪器",
        "gscpi cn:电解铜 tin copper gold USDCNY MAKE_INDEX",
        "核对备货和交付周期、库存周转、关键材料与汇率敞口。供应链缓解也可能伴随需求转弱。",
    ),
    (
        "航空运输|航空公司|机场|航运|物流|运输|公路|铁路|快递|港口|航空货运",
        "brent cn:柴油 gscpi wti USDCNY CNYHKD",
        "核对运量、运价、燃油附加费和套保比例。交付延迟对承运人与货主的影响不同。",
    ),
    (
        "汽车|汽車|轮胎|摩托车|车辆|商用车",
        "cn:热轧普通板卷 aluminum cn:天然橡胶 rubber nickel gscpi",
        "核对整车与零部件订单、折扣幅度、材料采购合同和库存天数。",
    ),
    (
        "公用事业|电力|燃气|发电|供热",
        "cn:山西优混 coal cn:液化天然气 gas lng BC_10YEAR",
        "先分清发电结构，再核对长协燃料成本、利用小时与终端价格调整机制。",
    ),
    (
        "石油|天然气|油气|油田|石化|炼化|能源|燃料",
        "brent wti cn:液化天然气 gas lng cn:柴油",
        "区分开采、炼化和销售业务，核对实际售价、库存周期、加工价差与对冲。",
    ),
    (
        "煤炭|钢铁|黑色金属|普钢|特钢|冶钢",
        "cn:焦煤 cn:焦炭 cn:螺纹钢 coal cn:山西优混 MAKE_INDEX gscpi",
        "同时核对原料成本与成品售价，关注库存天数、开工率和长协比例。",
    ),
    (
        "金属|矿业|采矿|原材料|铜|铝",
        "cn:电解铜 cn:铝锭 copper aluminum zinc nickel MAKE_INDEX",
        "按主要矿种和自给率核对售价、加工费、库存与套保，避免把冶炼与采矿混为一谈。",
    ),
    (
        "化学|化工|化纤|塑料|橡胶|化肥|农化|合成|涂料",
        "brent cn:甲醇 cn:纯苯 cn:聚乙烯 cn:尿素 urea gas BASE_SAME",
        "对照具体产品与原料价差、产能投放、环保约束和库存。",
    ),
    (
        "房地产|地产|建筑|建材|玻璃玻纤|水泥|基础建设|装饰|装修|物业|家居",
        "LPR5Y hibor_fixing_1m BC_10YEAR cn:螺纹钢 cn:普通硅酸盐水泥 cn:浮法平板玻璃 aluminum",
        "核对销售回款、融资成本、项目开工量与合同结算周期。",
    ),
    (
        "造纸|纸制|印刷|纸张",
        "cn:纸浆 cn:瓦楞纸 brent gscpi",
        "核对纸浆成本、库存计价、包装订单和产品提价进度。",
    ),
    (
        "服装|纺织|服饰|奢侈品|制鞋",
        "cn:棉花 cotton cn:涤纶长丝 gscpi USDCNY",
        "核对原料采购合同、出口订单、折扣率与渠道库存。",
    ),
    (
        "农产品|农业|饲料|养殖|畜牧|种植|渔业|肉类",
        "cn:生猪 cn:豆粕 cn:玉米 soy maize cn:尿素 urea",
        "区分种植、养殖和加工业务，核对出栏量、饲料成本及采购锁价。",
    ),
    (
        "调味|食品|食物|饮料|乳品|饮品|餐馆|餐饮|酿酒|白酒|啤酒",
        "cn:白糖 cn:生猪 cn:大豆 sugar coffee cocoa maize NATIONAL_SAME CUUR0000SA0",
        "核对主要食材成本、门店客流、平均售价与渠道库存。",
    ),
    (
        "消闲|服装零售|专卖店|化妆品|文娱用品|个护用品|消费|零售|旅游|酒店|娱乐|家用|消闲|个人护理|百货|免税",
        "NATIONAL_SAME NMAKE_INDEX CUUR0000SA0 LNS14000000 CNYHKD gscpi",
        "区分客流与客单价变化，核对库存、促销和可选消费需求。",
    ),
    (
        "机械|设备|工程|工业|制造|自动化|航空|国防|仪表|装备|船舶|轨交",
        "MAKE_INDEX gscpi cn:热轧普通板卷 cn:电解铜 copper aluminum USDCNY",
        "核对新订单、在手订单转化速度、交付与回款，确认材料成本的承担方。",
    ),
    (
        "软件|电信|出版|电视|影视|广播|互联网|科技|数据|信息|电讯|通信|传媒|媒体|游戏|广告|IT服务|网络",
        "BC_10YEAR hibor_fixing_1m 3M gscpi MAKE_INDEX USDCNY",
        "核对客户预算、续费与资本开支，区分利率引起的估值变化和实际订单变化。",
    ),
)
LENSES = tuple((re.compile(pattern), keys.split(), prompt) for pattern, keys, prompt in _LENSES)


def links(sector):
    if sector and sector != "未分类":
        for pattern, keys, prompt in LENSES:
            if pattern.search(sector):
                return {"keys": keys, "question": prompt}
    return {"keys": [], "question": ""}


def mark_freshness(drivers, today):
    out = []
    for record in drivers:
        limit = 28 if record["frequency"] == "旬" else 65
        age = (today - date.fromisoformat(record["day"])).days
        out.append({**record, "stale": not 0 <= age <= limit})
    return out


def evidence(sector, context):
    """Save the observed values with the plan. Reopening an old plan never re-queries them."""
    link = links(sector)
    universe = {r["key"]: r for r in context.get("drivers", ())}
    for r in context.get("macro", ()):
        if "key" not in r or "day" not in r:
            continue
        period = r["day"][:7] if r["monthly"] else r["day"]
        universe[r["key"]] = {
            **r,
            "period": period,
            "frequency": "月" if r["monthly"] else "日",
            "change": None,
            "delta": r["change"],
        }
    relevant = [universe[k] for k in link["keys"] if k in universe and not universe[k].get("stale")]
    return {
        "question": link["question"],
        "items": [{k: v for k, v in item.items() if k != "history"} for item in relevant[:4]],
    }
