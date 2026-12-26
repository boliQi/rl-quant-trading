"""Offline examples for the source formats used by the official publication readers."""

from datetime import timedelta

import pytest

from fixtures_market import NOW
from rl_quant_trading.studio import context, publications
from rl_quant_trading.studio.events import tags
from rl_quant_trading.studio.markets import MARKETS
from rl_quant_trading.studio.net import Client, FeedError


class LocalSource:
    def __init__(self, data):
        self.data = data

    def get(self, url, **options):
        assert url.startswith("https://")
        assert options["max_bytes"] <= 1500000
        return self.data.encode()


def parse(name, text):
    return publications.publications(LocalSource(text), publications.BY_NAME[name], NOW)


def test_issuer_independent_policy_uses_display_date_and_same_host():
    data = """<ul>
      <li><a href="./202611/t20261119_1000.htm" title="财政收支情况完整标题">略</a><span>2026-11-20</span></li>
      <li><a href="../../data.pdf">月度财政统计</a><span>2026/12/23</span></li>
      <li><a href="https://invalid.example/other">无关站外链接</a><span>2026-12-22</span></li>
      <li><a href="https://user@gks.mof.gov.cn/a">错误地址</a><span>2026-12-22</span></li>
      <li><a href="/tomorrow">尚未发布</a><span>2026-12-27</span></li>
      <li><a href="/stale">过期条目</a><span>2025/01/09</span></li>
      <li><a href="/unknown">无日期</a></li>
    </ul>"""
    rows = parse("财政部 · 国库司", data)
    assert len(rows) == 2
    assert rows[0]["url"] == "https://gks.mof.gov.cn/data.pdf"
    assert rows[1]["title"] == "财政收支情况完整标题"
    assert rows[1]["day"] == "2026-11-20" and rows[1]["precision"] == "date"
    assert rows[1]["subject"] == "财政收支" and "宏观经济" in rows[1]["topics"]
    assert all(not r["symbol"] and r["level"] == "info" and r["kind"] == "policy" for r in rows)


def test_relative_rss_links_placeholders_and_authorised_agency_hosts():
    rss = """<rss><channel><item><title>本地零售统计数字</title>
    <link>/sc/press_release_detail.html?id=100&amp;r=rss</link>
    <pubDate>Wed, 23 Dec 2026 00:00:00 +0800</pubDate></item></channel></rss>"""
    row = parse("香港政府统计处", rss)[0]
    assert row["precision"] == "date"
    assert row["url"] == "https://www.censtatd.gov.hk/sc/press_release_detail.html?id=100&r=rss"
    assert "科技" not in row["topics"] and "消费" in row["topics"]
    assert "科技" in tags("人工智能与数字经济")
    assert not parse("香港证监会 · 通函", rss)
    release = rss.replace("/sc/press_release_detail.html", "https://apps.sfc.hk/circular")
    item = parse("香港证监会 · 通函", release)[0]
    assert item["subject"] == "金融监管" and "金融" in item["topics"]
    assert not parse("香港证监会 · 通函", release.replace("https", "http"))


def test_atom_cannot_show_a_future_revision_foreign_host_or_unzoned_item():
    atom = """<feed xmlns="http://www.w3.org/2005/Atom"><entry>
    <title>Employment changes</title><link href="https://www.bls.gov/news.release/archives/test.htm" />
    <published>2026-12-01T08:30:00-05:00</published>
    <updated>2026-12-05T09:20:10-05:00</updated></entry></feed>"""
    name = "美国劳工统计局 · 就业形势"
    row = parse(name, atom)[0]
    assert row["day"] == "2026-12-05" and row["subject"] == "就业"
    assert row["precision"] == "date"
    assert not parse(name, atom.replace("2026-12-05", "2026-12-27"))
    assert not parse(name, atom.replace("-05:00", ""))
    assert not parse(name, atom.replace("www.bls.gov", "www.bls.gov.example"))


def test_bea_requires_timestamp_with_offset_and_preserves_original_source():
    html = """<table><tr class="release-row">
      <td><a href="/news/test">Income and outlays</a></td>
      <td><time datetime="2026-12-23T08:30:00-05:00">Dec 23</time></td></tr></table>"""
    row = parse("美国经济分析局", html)[0]
    assert row["url"] == "https://www.bea.gov/news/test"
    assert row["published"] == "2026-12-23T08:30:00-05:00" and row["precision"] == "time"
    assert not parse("美国经济分析局", html.replace("-05:00", ""))


@pytest.mark.parametrize("malformed", ["<!DOCTYPE x><rss></rss>", "<rss><channel>", "\x00<rss/>"])
def test_rejects_unsupported_feeds(malformed):
    with pytest.raises(FeedError):
        parse("美国能源信息署", malformed)


def test_each_market_gets_the_right_shared_sources():
    feeds = {m: {f.name for f in publications.sources(m)} for m in MARKETS}
    assert set.intersection(*feeds.values()) == {"美国能源信息署"}
    assert "国家发展改革委" in feeds["hk"] & feeds["cn"] and "财政部 · 国库司" not in feeds["us"]
    assert "香港政府统计处" in feeds["hk"] - feeds["cn"] - feeds["us"]
    assert "美国经济分析局" in feeds["us"] - feeds["hk"]
    assert len(publications.BY_NAME) == len(publications.FEEDS)


def test_shared_cache_in_offline_mode_honors_expiry_and_does_not_truncate_long_lists(store):
    name = "国家发展改革委"
    html = """<li><a href="/detail1.html">国内成品油价格</a><span>2026-12-25</span></li>"""
    example = parse(name, html)[0]
    assert "能源" in example["topics"]
    for f in publications.sources("hk"):
        data = [{**example, "title": f.name + str(i), "source": f.name} for i in range(f.limit)]
        store.put("policy", "global", {"fetched": NOW.isoformat(), "data": data}, f.name)
    # A pre-existing local policy feed and each agency must all survive merging.
    label = context.events.market_feeds("hk")[0][0]
    other = [{**example, "title": f"原有政策{i}", "source": label} for i in range(40)]
    store.put("policy", "hk", {"fetched": NOW.isoformat(), "data": other}, label)
    actual = context.environment(store, Client(), MARKETS["hk"], NOW, offline=True)[0]
    assert len(actual["policy"]) == sum(f.limit for f in publications.sources("hk")) + 40 > 100
    cn = context.environment(store, Client(), MARKETS["cn"], NOW, offline=True)[0]
    assert any(v["source"] == name for v in cn["policy"])
    stale = context.environment(
        store, Client(), MARKETS["cn"], NOW + timedelta(hours=73), offline=True
    )[0]
    assert not any(v["source"] == name for v in stale["policy"])
    assert any(x["name"] == name and x["state"] == "expired" for x in stale["sources"])
