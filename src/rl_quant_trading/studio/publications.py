"""Bounded, issuer-independent official releases. Context only, never historical signals."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from email.utils import parsedate_to_datetime
from urllib.parse import urljoin, urlsplit
from xml.etree import ElementTree

from bs4 import BeautifulSoup

from .events import dedup, evidence
from .markets import SHANGHAI
from .net import Client, FeedError


@dataclass(frozen=True, slots=True)
class Agency:
    name: str
    subject: str
    url: str
    format: str
    markets: tuple[str, ...]
    limit: int = 12
    topic: str = ""
    link_host: str = ""


MAINLAND = ("cn", "hk")
US = ("us",)
HK = ("hk",)
US_HK = ("us", "hk")
ALL = ("cn", "hk", "us")
LABOR = "https://www.bls.gov/feed/"
SFC = "https://www.sfc.hk/TC/RSS-Feeds/"

FEEDS = (
    Agency(
        "国家发展改革委", "产业政策", "https://www.ndrc.gov.cn/xwdt/xwfb/", "list", MAINLAND, 18
    ),
    Agency(
        "财政部 · 国库司", "财政收支", "https://gks.mof.gov.cn/tongjishuju/", "list", MAINLAND, 8
    ),
    Agency(
        "香港政府统计处",
        "经济数据",
        "https://www.censtatd.gov.hk/data/sc/press_release/rss.xml",
        "date_rss",
        HK,
    ),
    Agency(
        "香港证监会 · 新闻",
        "金融监管",
        SFC + "Press-releases",
        "rss",
        HK,
        topic="金融",
        link_host="apps.sfc.hk",
    ),
    Agency(
        "香港证监会 · 通函",
        "金融监管",
        SFC + "Circulars",
        "rss",
        HK,
        topic="金融",
        link_host="apps.sfc.hk",
    ),
    Agency("美国经济分析局", "经济数据", "https://www.bea.gov/news/current-releases", "bea", US),
    Agency("美国劳工统计局 · 就业形势", "就业", LABOR + "empsit.rss", "atom", US_HK, 4),
    Agency("美国劳工统计局 · 职位空缺", "就业", LABOR + "jolts.rss", "atom", US, 4),
    Agency("美国劳工统计局 · 消费价格", "通胀", LABOR + "cpi.rss", "atom", US_HK, 4),
    Agency("美国劳工统计局 · 生产价格", "通胀", LABOR + "ppi.rss", "atom", US, 4),
    Agency(
        "美国能源信息署",
        "能源供需",
        "https://www.eia.gov/rss/todayinenergy.xml",
        "rss",
        ALL,
        12,
        "能源",
    ),
    Agency(
        "美国联邦贸易委员会",
        "竞争监管",
        "https://www.ftc.gov/feeds/press-release-competition.xml",
        "rss",
        US,
    ),
)
BY_NAME = {f.name: f for f in FEEDS}


def sources(market):
    return [f for f in FEEDS if market in f.markets]


def _list_page(body, source):
    page = BeautifulSoup(body.decode("utf-8-sig"), "html.parser")
    bea = source.format == "bea"
    for block in page.select("tr.release-row" if bea else "li"):
        link = block.select_one("a[href]")
        field = block.select_one("time[datetime]" if bea else "span")
        if link is None or field is None:
            continue
        try:
            if bea:
                when = datetime.fromisoformat(field["datetime"])
            else:
                # The publish date printed next to an item can differ from the URL's date.
                day = field.get_text(strip=True).replace("/", "-")
                when = datetime.strptime(day, "%Y-%m-%d").replace(tzinfo=SHANGHAI)
        except ValueError:
            continue
        title = link.get("title") or link.get_text(" ", strip=True)
        yield title, link["href"], when, "time" if bea else "date"


def _syndication(body, source):
    upper = body.upper()
    if b"<!ENTITY" in upper or b"<!DOCTYPE" in upper or b"\x00" in body:
        raise FeedError("不支持的机构订阅格式")
    try:
        root = ElementTree.fromstring(body)
    except ElementTree.ParseError as error:
        raise FeedError("机构订阅内容无法解析") from error
    atom = source.format == "atom"
    for item in root.findall(".//{*}entry" if atom else ".//{*}item"):
        title = item.findtext("{*}title")
        link = item.find("{*}link")
        if not title or link is None:
            continue
        try:
            if atom:
                published = datetime.fromisoformat(item.findtext("{*}published", ""))
                changed = item.findtext("{*}updated")
                when = max(published, datetime.fromisoformat(changed)) if changed else published
                url = link.get("href")
            else:
                when = parsedate_to_datetime(item.findtext("{*}pubDate", ""))
                url = link.text
        except (ValueError, TypeError, OverflowError):
            continue
        # Monthly releases can be revised and some feeds use midnight placeholders.
        precision = "date" if source.format in ("date_rss", "atom") else "time"
        yield title, url, when, precision


def publications(client: Client, source: Agency, now: datetime):
    body = client.get(source.url, gap=0.85, max_bytes=1_500_000)
    read = _list_page if source.format in ("list", "bea") else _syndication
    host = source.link_host or urlsplit(source.url).hostname
    cutoff = now - timedelta(days=160)
    result = []
    for title, href, when, precision in read(body, source):
        if not href or not when.tzinfo or not cutoff <= when <= now:
            continue
        try:
            url = urljoin(source.url, href.strip())
            target = urlsplit(url)
            if target.scheme != "https" or target.netloc != host or not target.path.strip("/"):
                continue
            note = evidence(title, url, when, source.name, "policy", now, precision=precision)
        except (ValueError, TypeError):
            continue
        if note:
            note["subject"] = source.subject
            if source.subject in {"经济数据", "财政收支", "就业", "通胀"}:
                note["topics"].append("宏观经济")
            if source.topic and source.topic not in note["topics"]:
                note["topics"].append(source.topic)
            result.append(note)
    return dedup(result, limit=source.limit)
