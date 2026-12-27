"""Opt-in, single-use transfer of a frozen public market brief over a trusted LAN.

The listener has immutable public assets and a projected report in memory. It
has no access to the desktop API, database, keys, filesystem or user portfolio.
Local HTTP is not confidential. Never put account data in this transfer.
"""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler
import ipaddress
from pathlib import Path
import re
import secrets
import socket
from socketserver import TCPServer, ThreadingMixIn
import threading
import time

from .pocket import snapshot
from .store import dump

LIFETIME = 300
NETWORKS = tuple(ipaddress.ip_network(x) for x in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))
ASSET = re.compile(r'(?:href|src)="(/assets/[a-zA-Z0-9_.-]+\.(?:css|js))"')
HTML = "text/html; charset=utf-8"
JSON = "application/json; charset=utf-8"


def private(ip):
    return any(ipaddress.IPv4Address(ip) in net for net in NETWORKS)


def interfaces():
    try:
        hosts = socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET, socket.SOCK_STREAM)
    except OSError:
        return []
    return sorted({item[4][0] for item in hosts if private(item[4][0])})


def assets(dist: Path):
    """Use only the files referenced by the separately built, public reader."""
    try:
        page = (dist / "pocket.html").read_bytes()
        files = {"/": (HTML, page)}
        urls = ASSET.findall(page.decode("utf-8"))
        if not urls or not any(u.endswith(".js") for u in urls):
            raise ValueError("需要更新手机版资源")
        for name in urls:
            path = (dist / name[1:]).resolve()
            if path.parent != dist.resolve() / "assets":
                raise ValueError("手机版资源路径无效")
            files[name] = (
                "text/javascript" if name.endswith(".js") else "text/css",
                path.read_bytes(),
            )
        return files
    except OSError as exc:
        raise ValueError("手机版资源未安装，请重新构建桌面界面") from exc


class ReadOnce(ThreadingMixIn, TCPServer):
    allow_reuse_address = False
    daemon_threads = True
    request_queue_size = 10

    def __init__(self, ip, files, payload):
        self.files = files
        self.payload = payload
        self.key = secrets.token_urlsafe(24)
        self.expiry = time.monotonic() + LIFETIME
        self.state = "active"
        self.lock = threading.Lock()
        self.slots = threading.BoundedSemaphore(8)
        self.end = threading.Event()
        super().__init__((ip, 0), Reader)
        self.timeout = 0.25
        self.host = f"{ip}:{self.server_address[1]}"
        self.origin = "http://" + self.host

    def verify_request(self, request, client_address):
        return (
            private(client_address[0])
            and not self.end.is_set()
            and self.slots.acquire(blocking=False)
        )

    def process_request_thread(self, request, client_address):
        request.settimeout(4)
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()

    def handle_error(self, request, client_address):
        pass

    def status(self):
        with self.lock:
            remain = self.expiry - time.monotonic()
            if remain <= 0 and self.state == "active":
                self._end("expired")
            active = self.state == "active"
            return {"state": self.state, "remaining": max(0, int(remain)) if active else 0}

    def claim(self, key):
        with self.lock:
            if (
                self.state != "active"
                or time.monotonic() >= self.expiry
                or not secrets.compare_digest(self.key.encode(), key)
            ):
                return None
            payload = self.payload
            self._end("claimed")
            return payload

    def _end(self, state):
        self.key = ""
        self.payload = b""
        self.state = state
        self.end.set()

    def cancel(self):
        with self.lock:
            if self.state == "active":
                self._end("closed")

    def run(self):
        with self:
            while not self.end.is_set() and self.status()["state"] == "active":
                self.handle_request()


class Reader(BaseHTTPRequestHandler):
    server_version = "Reader"
    sys_version = ""

    def log_message(self, *args):
        pass

    def send_error(self, code, message=None, explain=None):
        self.respond(code)

    def respond(self, code=403, content_type="text/plain", body=b""):
        self.close_connection = True
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
            "img-src data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
        )
        self.end_headers()
        if body:
            self.wfile.write(body)

    def check(self):
        return (
            len(self.path) < 160
            and self.headers.get_all("Host") == [self.server.host]
            and not self.headers.get_all("Transfer-Encoding")
            and not self.server.end.is_set()
        )

    def do_GET(self):
        if not self.check():
            return self.respond()
        page = self.server.files.get(self.path)
        if not page:
            return self.respond(404)
        self.respond(200, *page)

    def do_POST(self):
        if not (
            self.check()
            and self.path == "/receive"
            and self.headers.get_all("Origin") == [self.server.origin]
            and self.headers.get_all("Content-Length") == ["32"]
            and self.headers.get_all("Content-Type") == ["application/octet-stream"]
        ):
            return self.respond()
        report = self.server.claim(self.rfile.read(32))
        if report is None:
            return self.respond()
        self.respond(200, JSON, report)


class Delivery:
    def __init__(self):
        self.server = None
        self.thread = None
        self.guard = threading.RLock()

    def status(self):
        with self.guard:
            return self.server.status() if self.server else {"state": "idle", "remaining": 0}

    def close(self):
        with self.guard:
            if self.server:
                self.server.cancel()
                self.thread.join(timeout=1)
                self.server = self.thread = None

    def start(self, host, view, dist):
        with self.guard:
            if not isinstance(host, str) or host not in interfaces() or not private(host):
                raise ValueError("请选择这台电脑的局域网地址")
            if self.status()["state"] == "active":
                raise ValueError("已有待领取的简报，请先关闭原入口")
            self.close()
            report = snapshot(view)
            payload = dump(report)
            if len(payload) > 1_000_000:
                raise ValueError("简报过大，请通过打印保存为 PDF")
            try:
                server = ReadOnce(host, assets(dist), payload)
            except OSError as exc:
                raise ValueError("本机地址当前不可用，可改为保存 PDF") from exc
            url = server.origin + "/#" + server.key
            self.server = server
            self.thread = threading.Thread(target=server.run, daemon=True, name="brief-once")
            self.thread.start()
            return {"url": url, "report": report, **server.status()}
