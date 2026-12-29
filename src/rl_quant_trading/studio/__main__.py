"""Launch a Windows desktop window, run a local server, or refresh from the CLI."""

from __future__ import annotations

import argparse
from datetime import datetime
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import subprocess
import threading
import time
import urllib.request
import webbrowser

from .markets import MARKETS, UTC

ROOT = Path(__file__).resolve().parents[3]
DEFAULT_DATA = ROOT / "data" / "studio"
DEFAULT_DIST = ROOT / "studio-ui" / "dist"
NATIVE_HOST = ROOT / "build" / "windows" / "Zhiheng.exe"


def desktop_threads(env):
    """Keep small numerical jobs responsive on busy PCs. Respect explicit tuning."""
    if "OMP_WAIT_POLICY" not in env and "KMP_BLOCKTIME" not in env:
        env["OMP_WAIT_POLICY"] = "PASSIVE"
        env["KMP_BLOCKTIME"] = "0"
    if "OMP_NUM_THREADS" not in env and "OMP_THREAD_LIMIT" not in env:
        env["OMP_NUM_THREADS"] = "1"
        env["OMP_THREAD_LIMIT"] = "1"
        env.setdefault("OPENBLAS_NUM_THREADS", "1")
        env.setdefault("MKL_NUM_THREADS", "1")


def configure(root):
    root.mkdir(parents=True, exist_ok=True)
    log = RotatingFileHandler(
        root / "studio.log", maxBytes=1_000_000, backupCount=2, encoding="utf-8"
    )
    log.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    logging.basicConfig(level=logging.INFO, handlers=[log])


def _launch(cmd):
    return subprocess.Popen(
        cmd,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


def window(url, root):
    """Use the local WebView2 host when installed. Its data never shares the Edge user profile."""
    if os.name == "nt":
        if NATIVE_HOST.is_file():
            try:
                return _launch([str(NATIVE_HOST), url, str(root / "webview2")])
            except OSError:
                logging.warning("本机桌面窗口不可用，尝试浏览器窗口")
        for env in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA"):
            folder = os.getenv(env)
            if not folder:
                continue
            path = Path(folder) / "Microsoft" / "Edge" / "Application" / "msedge.exe"
            if path.is_file():
                cmd = [
                    str(path),
                    "--app=" + url,
                    "--user-data-dir=" + str(root / "browser"),
                    "--no-first-run",
                    "--no-default-browser-check",
                    "--disable-background-mode",
                    "--disable-extensions",
                    "--disable-features=msEdgeSidebarV2",
                    "--window-size=1490,960",
                ]
                try:
                    return _launch(cmd)
                except OSError:
                    logging.warning("专用浏览器窗口启动失败，尝试其他安装位置")
    if not webbrowser.open(url):
        raise OSError(f"请在本机浏览器打开 {url}")
    return None


def _native_window_open(port: int) -> bool:
    """A live WebView2 host owns this named event even when Chromium suspends its timers."""
    if os.name != "nt":
        return False
    import ctypes
    from ctypes import wintypes

    api = ctypes.WinDLL("kernel32", use_last_error=True)
    api.OpenEventW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
    api.OpenEventW.restype = wintypes.HANDLE
    api.CloseHandle.argtypes = [wintypes.HANDLE]
    api.CloseHandle.restype = wintypes.BOOL
    # Only inspect whether the event exists. Do not wake or focus the window.
    handle = api.OpenEventW(0x00100000, False, rf"Local\Zhiheng.Show.{port}")  # SYNCHRONIZE
    if not handle:
        return False
    api.CloseHandle(handle)
    return True


def previous(root):
    try:
        port = int((root / "desktop.port").read_text(encoding="ascii"))
        if not 1024 <= port <= 65535:
            return None
        url = f"http://127.0.0.1:{port}"
        request = urllib.request.Request(url + "/api/session", headers={"X-Zhiheng": "1"})
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(request, timeout=1.8) as response:
            if json.loads(response.read(600)).get("app") == "zhiheng":
                return url
    except (OSError, ValueError, AttributeError):
        pass
    return None


def serve(root: Path, dist: Path, *, desktop=True, port=0):
    root = root.resolve()
    configure(root)
    if desktop:
        active = previous(root)
        if active:
            window(active, root)
            return
    if desktop and not (dist / "index.html").is_file():
        raise FileNotFoundError("界面尚未构建。请进入 studio-ui 目录运行 npm ci 和 npm run build。")
    if desktop:
        desktop_threads(os.environ)
    # Reopening a running window needs no numerical libraries or data model.
    from .server import Service
    from .store import Store

    db = Store(root)
    if desktop and port == 0:
        try:
            listener = Service(db, dist, 18761)
        except OSError:
            listener = Service(db, dist, 0)
    else:
        listener = Service(db, dist, port)
    with listener as service:
        marker = root / "desktop.port"

        def idle_monitor():
            # Edge throttles hidden windows, so tolerate long gaps between heartbeats.
            while True:
                time.sleep(10)
                if service.jobs.status()["running"] or service.reviews.busy():
                    service.last_active = time.monotonic()
                elif time.monotonic() - service.last_active > 240:
                    if _native_window_open(service.server_port):
                        service.last_active = time.monotonic()
                        continue
                    service.shutdown()
                    return

        if desktop:
            marker.write_text(str(service.server_port), encoding="ascii")
            threading.Thread(target=idle_monitor, daemon=True).start()
            window(service.url, root)
        else:
            print(service.url, flush=True)
        try:
            service.serve_forever(poll_interval=0.4)
        except KeyboardInterrupt:
            pass
        finally:
            service.jobs.cancel()
            if (
                desktop
                and marker.exists()
                and marker.read_text(encoding="ascii") == str(service.server_port)
            ):
                marker.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description="知衡投研 · 本机研究工作台")
    parser.add_argument("--data", type=Path, default=DEFAULT_DATA)
    parser.add_argument("--dist", type=Path, default=DEFAULT_DIST)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--serve", action="store_true", help="启动本机服务，手动打开浏览器")
    group.add_argument("--refresh", choices=["all", *MARKETS])
    parser.add_argument(
        "--mode",
        choices=["daily", "research", "news", "scan", "expand", "cached", "rebuild"],
        default="daily",
    )
    parser.add_argument("--port", type=int, default=0)
    args = parser.parse_args()
    if not args.refresh:
        return serve(args.data, args.dist, desktop=not args.serve, port=args.port)
    configure(args.data)
    from .engine import calculate
    from .net import Client
    from .store import Store

    def progress(m, stage, i, n):
        if i == n or i % 50 == 0:
            print(datetime.now(UTC).isoformat(timespec="seconds"), m, stage, i, "/", n, flush=True)

    db, client = Store(args.data), Client(report=progress)
    failed = False
    for m in MARKETS if args.refresh == "all" else [args.refresh]:
        try:
            result = calculate(db, client, m, mode=args.mode)
            print(m, result["asOf"], result["coverage"]["rated"], flush=True)
        except Exception as exc:
            logging.exception("Refresh error")
            print(m, type(exc).__name__, str(exc)[:200], flush=True)
            failed = True
    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
