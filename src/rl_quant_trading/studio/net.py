"""Bounded HTTP reads for public research sources. No broker or account access."""

from __future__ import annotations

from collections import Counter
import json
import os
import threading
import time
from urllib.parse import urlparse


def restricted_hkex(url: str) -> bool:
    """HKEX websites require express permission for programmatic access."""
    host = (urlparse(url).hostname or "").rstrip(".")
    return os.getenv("ZHIHENG_HKEX_AUTHORIZED") != "1" and any(
        host == domain or host.endswith("." + domain) for domain in ("hkex.com.hk", "hkexnews.hk")
    )


class FeedError(RuntimeError):
    """Unusable, incomplete, or unavailable data."""


class Cancelled(RuntimeError):
    pass


def _research_session():
    # Keep the network stack out of an offline desktop startup.
    import requests

    class ResearchSession(requests.Session):
        def send(self, request, **kwargs):
            # requests follows redirects internally. Check each prepared URL before I/O.
            if urlparse(request.url).scheme != "https":
                raise FeedError("数据源连接已降级")
            if restricted_hkex(request.url):
                raise FeedError("港交所页面仅供手动核对")
            return super().send(request, **kwargs)

    return ResearchSession()


def parse_html(document, parser="html.parser"):
    """Load the HTML parser only for online data providers."""
    from bs4 import BeautifulSoup

    return BeautifulSoup(document, parser)


class Client:
    """Each refresh owns a rate limiter, a small failure circuit and a stop flag."""

    def __init__(self, stop: threading.Event | None = None, report=None):
        self.stop = stop or threading.Event()
        self.lock = threading.Lock()
        self.sessions = threading.local()
        self.next_request: dict[str, float] = {}
        self.failures = Counter()
        self.blocked: set[str] = set()
        self.stats = Counter()
        self.report = report or (lambda *args, **kwargs: None)

    def check(self):
        if self.stop.is_set():
            raise Cancelled("更新已取消，保留上一次完整结果")

    def _throttle(self, host: str, gap: float):
        self.check()
        with self.lock:
            if host in self.blocked:
                raise FeedError(f"{host} 暂停访问")
            now = time.monotonic()
            when = max(now, self.next_request.get(host, 0))
            self.next_request[host] = when + gap
        if self.stop.wait(when - now):
            self.check()
        with self.lock:
            if host in self.blocked:
                raise FeedError(f"{host} 暂停访问")

    def get(
        self,
        url: str,
        *,
        params=None,
        gap=0.48,
        timeout=10,
        headers=None,
        form=None,
        max_bytes=8_000_000,
    ) -> bytes:
        import requests

        parts = urlparse(url)
        if parts.scheme != "https" or not parts.hostname:
            raise ValueError("Only fixed HTTPS sources are supported")
        if restricted_hkex(url):
            raise FeedError("港交所页面仅供手动核对")
        host = parts.hostname
        self._throttle(host, gap)
        session = getattr(self.sessions, "session", None)
        if not session:
            session = _research_session()
            session.headers.update(
                {
                    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) LocalMarketResearch/1.0",
                    "Accept": "*/*",
                }
            )
            self.sessions.session = session
        started = time.monotonic()
        status = None
        try:
            # Only the public CNInfo search service uses a form POST.
            if form is not None and url != "https://www.cninfo.com.cn/new/hisAnnouncement/query":
                raise ValueError("Unknown read-only form")
            with session.request(
                "POST" if form is not None else "GET",
                url,
                params=params,
                data=form,
                headers=headers,
                timeout=(5, timeout),
                stream=True,
            ) as r:
                status = r.status_code
                r.raise_for_status()
                if not r.url.startswith("https://"):
                    raise FeedError(f"{host} 连接已降级")
                buf = bytearray()
                for piece in r.iter_content(65536):
                    self.check()
                    buf.extend(piece)
                    if len(buf) > max_bytes or time.monotonic() - started > max(20, timeout * 3):
                        raise FeedError(f"{host} 响应超出上限")
                if not buf:
                    raise FeedError(f"{host} 返回空数据")
        except (requests.RequestException, FeedError) as exc:
            with self.lock:
                self.failures[host] += 1
                self.stats["failed"] += 1
                if status in (401, 403, 429, 501) or self.failures[host] >= 5:
                    self.blocked.add(host)
            raise FeedError(f"{host} {status or type(exc).__name__}") from exc
        with self.lock:
            self.failures[host] = 0
            self.stats["requests"] += 1
            self.stats["bytes"] += len(buf)
        return bytes(buf)

    def json(self, url: str, **kwargs):
        try:
            return json.loads(self.get(url, **kwargs))
        except (ValueError, UnicodeError) as exc:
            raise FeedError(f"{urlparse(url).hostname} 返回格式异常") from exc
