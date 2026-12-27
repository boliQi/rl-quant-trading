"""Evidence with source links and explicit observation times. No content is executed."""

from __future__ import annotations

from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime
import html
import json
import os
import re
import unicodedata
from urllib.parse import urljoin, urlparse
from xml.etree import ElementTree


from .markets import SHANGHAI, Market, stamp
from .net import Client, FeedError, parse_html
from .prices import yahoo_symbol


HKEX_RELEASES = "https://www1.hkexnews.hk/ncms/json/eds/lcisehk7relsdc_{}.json"
CNINFO = "https://www.cninfo.com.cn/new/hisAnnouncement/query"
ANNOUNCE = "https://np-anotice-stock.eastmoney.com/api/security/ann"
PBC = "https://www.pbc.gov.cn/goutongjiaoliu/113456/113469/index.html"
NBS = "https://www.stats.gov.cn/sj/zxfb/"
POLICY = "https://www.gov.cn/zhengce/zuixin/ZUIXINZHENGCE.json"
HKMA = "https://www.hkma.gov.hk/chi/news-and-media/press-releases/"
FED = "https://www.federalreserve.gov/feeds/press_monetary.xml"
FED_ALL = "https://www.federalreserve.gov/feeds/press_all.xml"
FINANCE_RSS = "https://feeds.finance.yahoo.com/rss/2.0/headline"
SEC = "https://data.sec.gov/submissions/CIK{}.json"
CSRC = "https://www.csrc.gov.cn/csrc/index.shtml"
HKEX = "https://www.hkex.com.hk/News/News-Release?sc_lang=zh-HK"
STRONG = re.compile(
    r"立案调查|立案調查|重大违法|退市风险|终止上市|取消上市|清盤呈請|破产重整|强制退市|"
    r"非标审计|无法表示意见|暂停交易|停牌公告|暂停上市|暫停買賣|going concern|delisting|"
    r"bankruptcy|non.reliance on previously issued|material impairment|未按期披露",
    re.I,
)
CAUTION = re.compile(
    r"减持|減持|解禁|质押|配售|折让|折讓|供股|發行新股|增发|诉讼|訴訟|处罚|警示|"
    r"预亏|预减|盈警|盈利警告|負面盈利|盈利預警|更正|调查|收购|回覆問詢|问询|复牌|"
    r"停牌|高管变动|亏损|proposed sale|offering|restatement|investigat|litigation|"
    r"share sale|resign|lawsuit|sanction|tax probe|downgrade|裁员|下调|下調|盈利下滑|"
    r"拟议出售证券|操纵市场|资金占用|违规担保",
    re.I,
)
SUBJECTS = (
    (
        "监管与纠纷",
        r"立案|调查|处罚|监管|监察|監管|核查|訴訟|诉讼|问询|問詢|仲裁|冻结|风险|litigation|lawsuit|sanction|investigation",
    ),
    (
        "业绩与财报",
        r"盈利|亏损|虧損|业绩|業績|季报|季度报告|年报|年度報告|年度报告|财务|財務|业绩预告|快报|10-Q|10-K|20-F|earnings|quarterly results|profit warning",
    ),
    ("回购与分红", r"分红|股息|分配|派息|派发|回购|回購|dividend|repurchas|buyback"),
    (
        "股东与持股",
        r"持股|股东|股東|股份变动|股份變動|增持|减持|減持|质押|質押|解禁|拟议出售|13[DFG]|beneficial ownership|stake|insider",
    ),
    (
        "融资与重组",
        r"融资|重组|重組|配售|发行|發行|配股|收购|收購|合并|供股|并购|转债|债券|債券|增发|offering|acquisition|merger|placement",
    ),
    (
        "经营与订单",
        r"合同|经营|开业|中标|签署|投资项目|采购|订单|产能|销量|出货|业务|業務|sales|investment|contract|product",
    ),
    (
        "人事与治理",
        r"高管|董事|辞职|人员|变更|變更|委任|激励|薪酬|辞任|appoint|director|resign|leadership",
    ),
)
SUBJECTS = tuple((label, re.compile(regex, re.I)) for label, regex in SUBJECTS)


def classify(item):
    """Re-run title rules when reading an old downloaded index. Preserve source timestamps."""
    text = item["title"] + " " + item.get("category", "")
    level = "info"
    if item.get("symbol") and item["kind"] != "wire":
        if STRONG.search(text):
            level = "hold" if item["kind"] == "filing" else "review"
        elif CAUTION.search(text):
            level = "review"
    subject = next((k for k, pattern in SUBJECTS if pattern.search(text)), "其他")
    return {**item, "level": level, "subject": subject}


TOPICS = (
    (
        "金融",
        r"利率|银行|銀行|保险|保險|证券|證券|存款|信贷|流动性|按揭|金融|货币政策|利息|bank|monetary|rate decision|FOMC|financial|\breits?\b",
    ),
    (
        "地产",
        r"地产|地產|房地|住房|住宅|置业|建材|建筑|建築|物业|物業|房貸|real estate|homebuilder",
    ),
    (
        "科技",
        r"人工智能|芯片|光模块|算力|半导体|半導體|软件|軟件|电子|電腦|信息技术|计算机|大数据|大數據|数字(?:化|经济|产业|货币|技术|平台|服务|媒体|科技|安全)|數(?:字|據)(?:化|技術|經濟|貨幣|中心|安全|服務|媒體|科技)|互联网|\bAI\b|semiconductor|chip|technology",
    ),
    (
        "消费",
        r"消费|消費|食品|零售|旅游|旅遊|餐饮|饮料|白酒|服饰|纺织|商贸|家电|家居|consumer|retail",
    ),
    ("汽车", r"汽车|汽車|车辆|新能源车|充电|智能驾驶|电池|车用|vehicle|automotive"),
    (
        "能源",
        r"光伏|风电|煤炭|原油|石化|石油|天然气|天然氣|能源|电力|電力|電池|成品油|汽油|柴油|energy|crude oil|natural gas|gasoline|electricity",
    ),
    ("医药", r"药|藥|医疗|醫療|医疗器械|生物科技|健康|医院|health|biotech|pharma|drug"),
    (
        "工业",
        r"制造|工程|机械|设备|工業|工业|机床|物流|交通|航空|航运|船舶|铁路|集装箱|基礎設施|基础设施|industrial|shipping|manufacturing",
    ),
    ("资源", r"金属|金屬|矿|礦|钢铁|銅|铜|黄金|锂|原材料|稀土|materials|metals|mining"),
    (
        "外贸",
        r"关税|贸易|国际收支|出口|进口|进出口|制裁|外汇|跨境|tariff|customs|\b(?:exports?|imports?)\b|foreign trade",
    ),
)
TOPICS = tuple((name, re.compile(pattern, re.I)) for name, pattern in TOPICS)


def tags(text: str) -> list[str]:
    return [name for name, pattern in TOPICS if pattern.search(text or "")]


def _plain(value: str) -> str:
    return " ".join(re.sub(r"<[^>]{1,160}>", "", html.unescape(value or "")).split())[:260]


def evidence(title, url, event_time, source, kind, now, *, code="", precision="time", extra=""):
    title = _plain(title)
    url = str(url or "").strip()
    location = urlparse(url)
    if (
        not title
        or location.scheme not in {"https", "http"}
        or not location.hostname
        or location.username
        or len(url) > 2400
        or any(c in url for c in "\r\n\t\\")
    ):
        return None
    if not event_time.tzinfo or not now.tzinfo or event_time > now:
        return None
    label = _plain(extra)
    text = title + " " + label
    return classify(
        {
            "title": title,
            "url": url,
            "published": event_time.isoformat(timespec="seconds"),
            "day": event_time.date().isoformat(),
            "precision": precision,
            "source": source,
            "kind": kind,
            "symbol": code,
            "topics": tags(text),
            "category": label,
            "observed": stamp(),
        }
    )


def dedup(events, *, limit=100):
    seen, out = set(), []
    for r in sorted(
        (r for r in events if r), key=lambda x: datetime.fromisoformat(x["published"]), reverse=True
    ):
        key = (r.get("symbol"), r["day"], re.sub(r"[\W_]", "", r["title"].lower()))
        if key in seen:
            continue
        seen.add(key)
        out.append(r)
        if limit is not None and len(out) >= limit:
            break
    return out


def policy_docs(client: Client, now: datetime):
    entries = client.json(POLICY)
    return dedup(
        (
            evidence(
                d["TITLE"],
                d["URL"],
                datetime.fromisoformat(d["DOCRELPUBTIME"][:10]).replace(tzinfo=SHANGHAI),
                "中国政府网",
                "policy",
                now,
                precision="date",
            )
            for d in entries[:60]
        ),
        limit=30,
    )


def html_feed(client: Client, url: str, name: str, now: datetime):
    soup = parse_html(client.get(url).decode("utf-8-sig"), "html.parser")
    results = []
    for a in soup.select("a[href][title]"):
        href = a["href"]
        match = re.search(r"(20\d{6})", href)
        if (
            not match
            or (url == PBC and "113469/" not in href)
            or (url == HKMA and "/press-releases/" not in href)
        ):
            continue
        dest = urljoin(url, href)
        if urlparse(dest).hostname != urlparse(url).hostname:
            continue
        try:
            when = datetime.strptime(match[1], "%Y%m%d").replace(tzinfo=SHANGHAI)
        except ValueError:
            continue
        results.append(evidence(a["title"], dest, when, name, "policy", now, precision="date"))
    return dedup(results, limit=25)


def rss(client: Client, url: str, name: str, now: datetime, *, params=None, code="", limit=12):
    body = client.get(url, params=params, gap=0.95, max_bytes=1_500_000)
    if b"<!ENTITY" in body.upper() or b"<!DOCTYPE" in body.upper():
        raise FeedError("不支持的订阅格式")
    try:
        doc = ElementTree.fromstring(body)
    except ElementTree.ParseError as exc:
        raise FeedError("订阅内容无法解析") from exc
    results = []
    for item in doc.findall(".//item"):
        try:
            dt = parsedate_to_datetime(item.findtext("pubDate", ""))
            if not dt.tzinfo or dt < now - timedelta(days=35 if code else 160):
                continue
        except (ValueError, TypeError, OverflowError):
            continue
        publisher = item.findtext("source") or name
        results.append(
            evidence(
                item.findtext("title"),
                item.findtext("link"),
                dt,
                publisher,
                "news" if code else "policy",
                now,
                code=code,
            )
        )
    return dedup(results, limit=limit)


def csrc(client, now):
    soup = parse_html(client.get(CSRC).decode("utf8"), "html.parser")
    out = []
    seen = set()
    for link in soup.select("a[href]"):
        path = link["href"]
        if not re.fullmatch(r"/csrc/c100028/c\d+/content\.shtml", path) or path in seen:
            continue
        seen.add(path)
        url = urljoin(CSRC, path)
        try:
            html_page = client.get(url, gap=1.0).decode("utf8")
            page = parse_html(html_page, "html.parser")
            # Home displays just month/day. Only the publication page gives an unambiguous year.
            t = page.select_one('meta[name="PubDate"]')
            if t:
                dt = datetime.fromisoformat(t["content"]).replace(tzinfo=SHANGHAI)
                out.append(
                    evidence(link.get_text(" ", strip=True), url, dt, "中国证监会", "policy", now)
                )
        except (FeedError, ValueError, KeyError):
            continue
        if len(seen) >= 10:
            break
    return dedup(out)


def hk_press(client, now):
    soup = parse_html(client.get(HKEX, timeout=15).decode("utf8"), "html.parser")
    out = []
    for link in soup.select("a[href]"):
        path = link["href"]
        dt = re.match(r"^/News/News-Release/(20\d\d)/(\d{6})news", path, re.I)
        if not dt or dt[1][-2:] != dt[2][:2]:
            continue
        try:
            when = datetime.strptime("20" + dt[2], "%Y%m%d").replace(tzinfo=SHANGHAI)
        except ValueError:
            continue
        if when >= now - timedelta(days=90):
            out.append(
                evidence(
                    link.get_text(" ", strip=True),
                    urljoin(HKEX, path),
                    when,
                    "香港交易所",
                    "policy",
                    now,
                    precision="date",
                )
            )
    return dedup(out, limit=24)


def market_feeds(market: str):
    if market == "cn":
        return [
            ("国务院 · 政策", POLICY, policy_docs),
            ("中国证监会", CSRC, csrc),
            ("中国人民银行", PBC, lambda c, t: html_feed(c, PBC, "中国人民银行", t)),
            ("国家统计局", NBS, lambda c, t: html_feed(c, NBS, "国家统计局", t)),
        ]
    if market == "hk":
        return [
            ("香港金管局", HKMA, lambda c, t: html_feed(c, HKMA, "香港金管局", t)),
            ("香港交易所 · 市场新闻", HKEX, hk_press),
            ("国务院 · 政策", POLICY, policy_docs),
            ("美联储", FED, lambda c, t: rss(c, FED, "美联储", t)),
        ]
    return [
        ("美联储 · 货币政策", FED, lambda c, t: rss(c, FED, "美联储", t)),
        ("美联储 · 监管与公告", FED_ALL, lambda c, t: rss(c, FED_ALL, "美联储", t, limit=25)),
    ]


def hkex(client: Client, now: datetime) -> dict[str, list]:
    output = {}
    for page in range(1, 9):
        data = client.json(HKEX_RELEASES.format(page), gap=0.85)
        for item in data["newsInfoLst"]:
            when = datetime.strptime(item["relTime"], "%d/%m/%Y %H:%M").replace(tzinfo=SHANGHAI)
            if not item.get("webPath", "").startswith("/listedco/"):
                continue
            url = "https://www1.hkexnews.hk" + item["webPath"]
            for stock in item.get("stock", []):
                code = str(stock["sc"]).zfill(5) + ".HK"
                record = evidence(
                    item["title"],
                    url,
                    when,
                    "港交所 · 披露易",
                    "filing",
                    now,
                    code=code,
                    extra=item.get("sTxt"),
                )
                if record:
                    output.setdefault(code, []).append(record)
        if int(data["maxNumOfFile"]) <= page:
            break
    return {code: dedup(records, limit=18) for code, records in output.items()}


def cninfo(client: Client, row: dict, now: datetime):
    if not row.get("org"):
        return []
    symbol = row["symbol"]
    code, board = symbol.split(".")
    today = now.astimezone(SHANGHAI).date()
    form = {
        "stock": f"{code},{row['org']}",
        "column": {"SH": "sse", "BJ": "bse"}.get(board, "szse"),
        "tabName": "fulltext",
        "pageSize": 20,
        "pageNum": 1,
        "seDate": f"{today - timedelta(days=60)}~{today}",
        "searchkey": "",
        "category": "",
        "sortName": "",
        "sortType": "",
        "plate": "",
        "isHLtitle": "true",
    }
    raw = client.json(
        CNINFO, headers={"Referer": "https://www.cninfo.com.cn/"}, form=form, gap=0.95
    )
    items = []
    for r in raw.get("announcements") or []:
        if r["secCode"] != code or not str(r.get("adjunctUrl")).startswith("finalpage/"):
            continue
        day = datetime.fromtimestamp(r["announcementTime"] / 1000, SHANGHAI)
        items.append(
            evidence(
                r["announcementTitle"],
                "https://static.cninfo.com.cn/" + r["adjunctUrl"],
                day,
                "巨潮资讯",
                "filing",
                now,
                code=symbol,
                precision="date",
            )
        )
    return dedup(items, limit=15)


def sec(client: Client, row: dict, now: datetime):
    cik = row.get("cik")
    user_agent = os.getenv("SEC_USER_AGENT", "").strip()
    if not cik or not user_agent or "@" not in user_agent or not re.fullmatch(r"\d{10}", str(cik)):
        return []
    data = client.json(SEC.format(cik), gap=1.2, headers={"User-Agent": user_agent})
    if int(data["cik"]) != int(cik):
        raise FeedError("SEC 公司代码不匹配")
    filings = data["filings"]["recent"]
    items = []
    for i, form in enumerate(filings["form"][:80]):
        if form not in {
            "10-K",
            "10-Q",
            "8-K",
            "6-K",
            "20-F",
            "40-F",
            "S-3",
            "S-1",
            "8-K/A",
            "10-K/A",
            "10-Q/A",
        }:
            continue
        when = datetime.fromisoformat(filings["acceptanceDateTime"][i])
        if when < now - timedelta(days=140):
            continue
        accession = filings["accessionNumber"][i].replace("-", "")
        path = filings["primaryDocument"][i]
        link = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{accession}/{path}"
        label = filings["primaryDocDescription"][i] or form
        items.append(
            evidence(
                f"{form} · {label}",
                link,
                when,
                "SEC EDGAR",
                "filing",
                now,
                code=row["symbol"],
                extra=form,
            )
        )
    return dedup(items, limit=12)


def announcements(client: Client, market: Market, symbols: list[str], now: datetime):
    kind = {"cn": "A", "us": "U", "hk": "H"}[market.code]
    mapping = {s.split(".")[0] if market.code != "us" else s: s for s in symbols}
    params = {
        "ann_type": kind,
        "sr": -1,
        "page_size": 100,
        "page_index": 1,
        "client_source": "web",
        "stock_list": ",".join(mapping),
    }
    raw = client.json(ANNOUNCE, params=params, gap=0.75)
    out = []
    for item in raw["data"]["list"]:
        if not re.fullmatch(r"AN\d+", str(item.get("art_code", ""))):
            continue
        try:
            when = datetime.fromisoformat(item["display_time"][:19]).replace(tzinfo=SHANGHAI)
        except (TypeError, ValueError):
            continue
        if when < now - timedelta(days=85):
            continue
        for company in item.get("codes") or []:
            key = company["stock_code"]
            if key not in mapping or kind not in company["ann_type"].split(","):
                continue
            link = f"https://data.eastmoney.com/notices/detail/{key}/{item['art_code']}.html"
            category = " ".join(x["column_name"] for x in item.get("columns") or [])
            out.append(
                evidence(
                    item.get("title_ch") or item["title"],
                    link,
                    when,
                    "东方财富 · 公告",
                    "filing",
                    now,
                    code=mapping[key],
                    extra=category,
                )
            )
    return dedup(out)


def stock_news(client: Client, market: Market, row: dict, now: datetime) -> list:
    symbol = row["symbol"]
    params = {
        "s": yahoo_symbol(market.code, symbol),
        "region": "US" if market.code == "us" else "HK",
        "lang": "en-US" if market.code == "us" else "zh-Hant-HK",
    }
    return rss(client, FINANCE_RSS, "Yahoo 财经", now, params=params, code=symbol, limit=8)


def company_term(name, m):
    """Normalize listing decorations for public issuer search, preserving Latin names."""
    value = unicodedata.normalize("NFKC", name).strip()
    if m == "cn":
        value = re.sub(r"\s+", "", value)
        value = re.sub(r"^(?:\*?ST|[NC])(?=[一-鿿])", "", value)
    if m == "hk":
        value = re.sub(r"-(?:SW|W|S|B|P|R|T)$", "", value)
    return value.strip()


def search_news(client: Client, market: Market, row: dict, now: datetime):
    symbol = row["symbol"]
    term = (
        f'"{company_term(row["name"], market.code)}"'
        if market.code != "us"
        else f'"{symbol}" stock'
    )
    region = {"cn": "CN", "us": "US", "hk": "HK"}[market.code]
    lang = {"cn": "zh-CN", "us": "en-US", "hk": "zh-HK"}[market.code]
    ceid = {"cn": "CN:zh-Hans", "us": "US:en", "hk": "HK:zh-Hant"}[market.code]
    params = {"q": f"{term} when:14d", "gl": region, "hl": lang, "ceid": ceid}
    return rss(
        client,
        "https://news.google.com/rss/search",
        "Google 资讯",
        now,
        params=params,
        code=symbol,
        limit=6,
    )


def market_news(client: Client, market: Market, row: dict, now: datetime):
    """Read titles matching the issuer from a public search index. Never evaluate JSONP."""
    term = company_term(row["name"], market.code)
    if not term or not re.search(r"[\u4e00-\u9fff]", term):
        return []
    key = "cmsArticleWebOld"
    query = {
        "keyword": term,
        "type": [key],
        "client": "web",
        "clientType": "web",
        "clientVersion": "curr",
        "param": {key: {"pageIndex": 1, "pageSize": 20, "searchScope": "default", "sort": "time"}},
    }
    body = (
        client.get(
            "https://search-api-web.eastmoney.com/search/jsonp",
            params={"param": json.dumps(query, ensure_ascii=False), "cb": "research"},
            gap=1.2,
            max_bytes=700_000,
        )
        .decode("utf-8-sig")
        .strip()
    )
    if not body.startswith("research(") or not body.endswith((")", " );", ");")):
        raise FeedError("资讯搜索响应格式异常")
    data = json.loads(body[len("research(") : body.rfind(")")])
    if data.get("code") != 0:
        raise FeedError("资讯查询失败")
    out = []
    for r in data["result"].get(key, []):
        code = str(r.get("code", ""))
        if not re.fullmatch(r"\d{10,22}", code):
            continue
        when = datetime.fromisoformat(r["date"]).replace(tzinfo=SHANGHAI)
        if when < now - timedelta(days=30):
            continue
        source = _plain(r.get("mediaName") or "东方财富")
        out.append(
            evidence(
                r.get("title"),
                "https://finance.eastmoney.com/a/" + code + ".html",
                when,
                source,
                "news",
                now,
                code=row["symbol"],
            )
        )
    return dedup(out, limit=16)
