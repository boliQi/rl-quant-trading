"""Loopback-only desktop API. A separate opt-in reader can serve one public brief."""

from __future__ import annotations

import gzip
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import logging
from pathlib import Path
import secrets
from shutil import disk_usage
import threading
import time
from urllib.parse import parse_qs, unquote, urlsplit

from .jobs import Jobs
from .intraday import Reader
from . import handoff, opening_review, pocket
from .analyst import Reviews
from .markets import MARKETS
from .store import Store, dump
from .views import Workspace, calendar_for, events_for

logger = logging.getLogger(__name__)
MIME = {
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".html": "text/html; charset=utf-8",
    ".svg": "image/svg+xml",
    ".woff2": "font/woff2",
    ".ico": "image/x-icon",
    ".png": "image/png",
}


class Service(ThreadingHTTPServer):
    allow_reuse_address = False
    daemon_threads = True

    def __init__(self, db: Store, dist: Path, port=0):
        super().__init__(("127.0.0.1", port), Handler)
        self.dist = dist.resolve()
        self.url = f"http://127.0.0.1:{self.server_port}"
        self.secret = secrets.token_urlsafe(24)
        self.view = Workspace(db)
        self.jobs = Jobs(self.view)
        self.intraday = Reader(self.view)
        self.openings = opening_review.Reader(self.view)
        self.delivery = handoff.Delivery()
        self.reviews = Reviews(self.view)
        self.last_active = time.monotonic()
        self.payloads = {}
        self.lock = threading.RLock()

    def dispatch_get(self, route, data):
        m = data.get("m", "")
        view = self.view
        if route == "session":
            return {"token": self.secret, "app": "zhiheng", "server": 1}
        if route == "report_shelf":
            from .report_shelf import shelf

            return shelf(view.db.root)
        if route == "status":
            return {
                "job": self.jobs.status(),
                "versions": {key: view.db.latest(key, version_only=True) for key in MARKETS},
                "revision": view.revision,
            }
        if route == "home":
            home = view.home()
            try:
                home["freeMiB"] = disk_usage(view.db.root).free // (1024**2)
            except OSError:
                home["freeMiB"] = None
            return home
        if route == "opening_review":
            return self.openings.read(
                m, int(data.get("h", "0")), int(data.get("version", "0")), data.get("day", "")
            )
        if route == "pressure":
            return view.pressure(data)
        if route == "library":
            from .library import inventory

            return inventory(view.db, view.state(m))
        if route == "replay_catalog":
            from .replay_archive import catalog

            return catalog(view.db, view.state(m))
        if route == "replay":
            from .replay import read

            return read(view.db, view.state(m), data)
        if route == "pocket":
            return {
                "report": pocket.snapshot(view),
                "hosts": handoff.interfaces(),
                **self.delivery.status(),
            }
        if route == "pocket_status":
            return self.delivery.status()
        if route == "review":
            return self.reviews.request(
                "status", m, data.get("symbol"), int(data.get("h", 0)), int(data.get("version", 0))
            )
        if route == "stocks":
            return view.listing(m)
        if route == "rotation":
            from .rotation import read

            return read(view.state(m), int(data.get("span", "0")))
        if route == "indices":
            from .indices import quotes

            return quotes(view.db, view.state(m), data.get("symbol", ""))
        if route == "search":
            return view.search(data.get("q", ""), m)
        if route == "stock":
            return view.detail(m, data.get("symbol", ""))
        if route == "issuers":
            from .issuers import directory

            return directory(view)
        if route == "issuer":
            from .issuers import timeline

            return timeline(view, m, data.get("symbol", ""))
        if route == "rate_study":
            from .rate_study import read

            return read(view.db, view.state(m), data)
        if route == "windows":
            from .holding_windows import read
            from .net import FeedError

            if any(data.get(flag, "0") not in ("0", "1") for flag in ("band", "similar")):
                raise ValueError("请核对历史对照选项")
            try:
                return read(
                    view.db,
                    view.state(m),
                    data.get("symbol", ""),
                    int(data.get("h", "0")),
                    int(data.get("years", "0")),
                    data.get("band") == "1",
                    data.get("similar") == "1",
                )
            except FeedError as exc:
                raise ValueError(str(exc)) from exc
        if route == "preview_closes":
            from .views import preview_closes

            return preview_closes(view.db, view.state(m), data.get("symbols", "").split(","))
        if route == "daily_audit":
            from .daily_audit import read

            return read(view.db, view.state(m))
        if route == "overlay":
            from .views import overlay

            return overlay(view.db, view.state(m), data.get("symbols", "").split(","))
        if route == "financials":
            from .financial_history import timeline

            return timeline(view.db, view.state(m), data.get("symbol", ""))
        if route == "price_archive":
            from .price_archive import read

            return read(
                view.db, view.state(m), data.get("symbol", ""), int(data.get("version", "0"))
            )
        if route == "history":
            from .views import chart_bundle

            state = view.state(m)
            symbol = data.get("symbol", "")
            if symbol not in state["rows"]:
                raise ValueError("找不到证券")
            daily, source = chart_bundle(view.db, state, symbol, full=True)
            return {
                "id": state["id"],
                "chart": daily,
                "source": source or "日线",
            }
        if route == "journal":
            return view.journal()
        if route == "review_calendar":
            from .review_calendar import read

            return read(view)
        if route == "batch_path":
            from .batch_path import read

            return read(
                view.db,
                m,
                int(data.get("h", 0)),
                int(data.get("version", 0)),
                data.get("day", ""),
                int(data.get("edition", 0)),
            )
        if route == "forward":
            from .forward import track

            return track(view.db, m, int(data.get("h", 0)))
        if route == "sorting":
            from .experiments import read

            return {"report": read(view.db, view.state(m))}
        if route == "rank_stability":
            from .rank_stability import read

            return {"report": read(view.db, view.state(m))}
        if route == "sorting_reports":
            from .filing_experiment import read

            return {"report": read(view.db, view.state(m))}
        if route == "sorting_sessions":
            from .session_study import read

            return {"report": read(view.db, view.state(m))}
        if route == "sorting_outcomes":
            from .outcome_study import read

            return {"report": read(view.db, view.state(m))}
        if route == "candidate_activity":
            from .candidate_activity import read

            return read(
                view.db,
                view.state(m),
                data.get("symbols", "").split(","),
                int(data.get("h", "0")),
                int(data.get("version", "0")),
            )
        if route == "candidate_risk":
            from .candidate_risk import read

            return read(
                view.db,
                view.state(m),
                data.get("symbols", "").split(","),
                int(data.get("h", "0")),
                int(data.get("years", "0")),
                int(data.get("version", "0")),
            )
        if route == "session_moves":
            from .session_moves import read

            return read(
                view.db,
                view.state(m),
                data.get("symbols", "").split(","),
                int(data.get("version", "0")),
            )
        if route == "rank_changes":
            from .rank_changes import read

            return read(view.db, view.state(m), int(data.get("h", 0)), data.get("day", ""))
        if route == "rank_groups":
            from .rank_groups import track

            state = view.state(m)
            return {
                "id": state["id"],
                "report": track(view.db, state, int(data.get("h", 0)), data.get("day", "")),
            }
        if route == "sorting_log":
            from .prospective import track

            return {
                "report": track(
                    view.db,
                    view.state(m),
                    int(data.get("h", 0)),
                    data.get("day", ""),
                    stages=data.get("stages") == "1",
                    holding=int(data["holding"]) if data.get("holding") else None,
                )
            }
        if route == "study":
            studies = {h: dict(study) for h, study in view.state(m)["studies"].items()}
            control = view.db.get("membership_check", m)
            monthly = view.db.get("monthly_check", m)
            for h, study in studies.items():
                if control:
                    study["control"] = {
                        **control["studies"][h],
                        "through": control["through"],
                        "quotedMin": control["quotedMin"],
                        "quotedMax": control["quotedMax"],
                    }
                if monthly:
                    study["monthly"] = {
                        **{k: v for k, v in monthly.items() if k != "studies"},
                        **monthly["studies"][h],
                    }
            return studies
        if route == "long_study":
            if m not in MARKETS:
                raise ValueError("请选择有效市场")
            return {"report": view.db.get("long_study", m)}
        if route == "joint":
            from .joint import KEY

            if m not in MARKETS:
                raise ValueError("请选择有效市场")
            return {"report": view.db.get(KEY, m)}
        if route == "period":
            from .periods import read

            return read(view.db, m, data)
        if route == "samples":
            from .periods import compare

            return compare(view.db, m, data)
        if route == "filing_path":
            from .notice_path import read

            return read(view.db, view.state(m), data.get("symbol", ""), data.get("number", ""))
        if route == "filing_study":
            from .notice_study import read

            return read(view.db, view.state(m))
        if route == "filing_history":
            from .notice_history import search

            return search(view.db, view.state(m), data)
        if route == "feed":
            state = view.state(m)
            return {"id": state["id"], "items": events_for(state)}
        if route == "calendar":
            state = view.state(m)
            return {"id": state["id"], "items": calendar_for(state)}
        if route == "disclosures":
            from .disclosures import read

            return read(
                view.db, view.state(m), symbol=data.get("symbol", ""), day=data.get("day", "")
            )
        if route == "event_study":
            from .event_study import KEY

            snapshot = view.state(m)
            result = view.db.get(KEY, m)
            if result and result["asOf"] > snapshot["asOf"]:
                result = None
            return {"id": snapshot["id"], "report": result}
        if route == "activity":
            from .activity import read

            return read(
                view.db,
                view.state(m),
                symbol=data.get("symbol", ""),
                day=data.get("day", ""),
                archived=data.get("archive") == "1",
            )
        raise ValueError("读取请求无效")

    def dispatch_post(self, route, data):
        if route == "local_report":
            from .report_shelf import action

            return action(self.view.db.root, data)
        if route in ("opening_quote", "opening_verify"):
            return self.openings.read(
                data.get("market"),
                data.get("h"),
                data.get("version"),
                data.get("day", ""),
                refresh=route == "opening_quote",
                verify=route == "opening_verify",
                busy=self.jobs.status()["running"],
            )
        if route == "watch_preview":
            from .watchlists import preview

            return preview(self.view, data.get("codes"))
        if route == "pocket_open":
            return self.delivery.start(data.get("host"), self.view, self.dist)
        if route == "pocket_close":
            self.delivery.close()
            return self.delivery.status()
        if route == "intraday":
            return self.intraday.read(
                data.get("market"),
                data.get("symbol"),
                data.get("days"),
                data.get("version"),
                busy=self.jobs.status()["running"],
            )
        if route == "review":
            return self.reviews.request(
                data.get("action"),
                data.get("market"),
                data.get("symbol"),
                data.get("h"),
                data.get("version"),
            )
        if route == "check_open":
            return self.jobs.check_open()
        if route == "maintain":
            return self.jobs.maintain(
                data.get("market"), data.get("action"), data.get("span"), data.get("version")
            )
        if route == "refresh":
            return self.jobs.start(data.get("market"), data.get("mode"), data.get("symbol", ""))
        if route == "cancel":
            return self.jobs.cancel()
        return self.view.mutate(route, data)

    def server_close(self):
        if hasattr(self, "delivery"):
            self.delivery.close()
        if hasattr(self, "reviews"):
            self.reviews.close()
        super().server_close()


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "Zhiheng"
    sys_version = ""
    timeout = 12
    server: Service

    def log_message(self, *args):
        pass  # Keep typed stock names and notes out of local logs.

    def handle_one_request(self):
        # The desktop can close an idle keep-alive before an HTTP method is read.
        try:
            super().handle_one_request()
        except (ConnectionResetError, ConnectionAbortedError, BrokenPipeError):
            self.close_connection = True

    def _send(self, status, body=b"", mime="application/json; charset=utf-8", *, compressed=False):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(body)))
        self.send_header(
            "Cache-Control", "no-store" if self.path.startswith("/api/") else "no-cache"
        )
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; "
            "style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; "
            "connect-src 'self'; font-src 'self'; frame-ancestors 'none'; "
            "form-action 'none'; base-uri 'none'; object-src 'none'",
        )
        if compressed:
            self.send_header("Content-Encoding", "gzip")
            self.send_header("Vary", "Accept-Encoding")
        if status >= 400:
            self.close_connection = True
            self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, data, code=200):
        body = dump(data)
        compress = len(body) >= 1024 and "gzip" in self.headers.get("Accept-Encoding", "")
        self._send(
            code, gzip.compress(body, compresslevel=3) if compress else body, compressed=compress
        )

    def _reject(self, status):
        """Finish a rejected local request without parsing or dispatching its body."""
        if status == 403:
            self._json({"error": "仅允许本机应用访问"}, status)
        else:
            self._send(status)
        # Closing a socket with unread bytes can reset the connection on Windows,
        # hiding the rejection from the UI. Send the error first, then discard
        # only a short, unambiguous body with a tight timeout before closing.
        if self.command != "POST" or "Transfer-Encoding" in self.headers:
            return
        lengths = self.headers.get_all("Content-Length") or []
        if len(lengths) != 1 or len(lengths[0]) > 5 or not lengths[0].isdecimal():
            return
        length = int(lengths[0])
        if 0 < length <= 65_536:
            self.wfile.flush()
            self.connection.settimeout(0.25)
            try:
                self.rfile.read1(length)
            except OSError:
                pass  # The response has already been sent, and the socket will close.

    def _allowed(self, *, api=False):
        if self.headers.get("Host") != f"127.0.0.1:{self.server.server_port}":
            return False
        if self.headers.get("Origin", self.server.url) != self.server.url:
            return False
        if not api:
            return True
        if self.headers.get("X-Zhiheng") != "1":
            return False
        if self.command != "POST":
            return True
        return (
            self.headers.get("Origin") == self.server.url
            and self.headers.get_content_type() == "application/json"
            and secrets.compare_digest(
                self.headers.get("X-Session", "").encode(), self.server.secret.encode()
            )
        )

    def _static(self, path):
        dist = self.server.dist
        rel = unquote(path[1:]) if path != "/" else "index.html"
        if any(t in rel for t in ("..", "\\", ":", "\0")) or rel.startswith("/"):
            return self._send(404)
        file = (dist / rel).resolve()
        if not file.is_relative_to(dist) or file.suffix not in MIME or not file.is_file():
            return self._send(404)
        self._send(200, file.read_bytes(), MIME[file.suffix])

    def _handle(self):
        if len(self.path) > 2048:
            return self._reject(414)
        split = urlsplit(self.path)
        api = split.path.startswith("/api/")
        if split.scheme or split.netloc or not self._allowed(api=api):
            return self._reject(403)
        if not api:
            return self._static(split.path) if self.command == "GET" else self._reject(405)
        route = split.path[5:]
        srv = self.server
        srv.last_active = time.monotonic()
        if self.command == "POST":
            if (
                self.headers.get("Transfer-Encoding")
                or len(self.headers.get_all("Content-Length") or []) != 1
            ):
                return self._send(400)
            length = int(self.headers["Content-Length"])
            if not 0 < length <= 24000:
                return self._reject(413)
            payload = json.loads(self.rfile.read(length))
            if not isinstance(payload, dict):
                raise ValueError("无效请求")
            return self._json(srv.dispatch_post(route, payload))
        query = {k: values[-1] for k, values in parse_qs(split.query, max_num_fields=8).items()}
        market = query.get("m")
        if (
            route in {"stocks", "feed", "study", "calendar"}
            and market in MARKETS
            and "gzip" in self.headers.get("Accept-Encoding", "")
        ):
            key = (route, market)
            with srv.lock:
                version = srv.view.db.latest(market, version_only=True)
                if route == "study":
                    version = (
                        version,
                        srv.view.db.updated("monthly_check", market),
                        srv.view.db.updated("membership_check", market),
                        srv.view.revision,
                    )
                cached = srv.payloads.get(key)
                if not cached or cached[0] != version:
                    packed = gzip.compress(dump(srv.dispatch_get(route, query)), compresslevel=3)
                    srv.payloads[key] = (version, packed)
                body = srv.payloads[key][1]
            return self._send(200, body, compressed=True)
        return self._json(srv.dispatch_get(route, query))

    def do_GET(self):
        try:
            self._handle()
        except (ConnectionError, TimeoutError):
            self.close_connection = True
        except (ValueError, KeyError, TypeError, RecursionError) as exc:
            msg = (
                str(exc)
                if isinstance(exc, ValueError) and not isinstance(exc, json.JSONDecodeError)
                else "请检查请求参数"
            )
            self._json({"error": msg[:200]}, 400)
        except Exception:
            logger.exception("Desktop request failed")
            self._json({"error": "读取失败，请查看本地日志"}, 500)

    do_POST = do_GET
