"""Exercise the shortcut's launch paths without opening a real browser or using a real profile."""

from types import SimpleNamespace

import pytest

from rl_quant_trading.studio import __main__ as desktop

URL = "http://127.0.0.1:18761"


def fake_windows(monkeypatch, folder):
    host = folder / "build" / "windows" / "Zhiheng.exe"
    host.parent.mkdir(parents=True)
    host.touch()
    env = {"PROGRAMFILES(X86)": str(folder)}
    monkeypatch.setattr(desktop, "os", SimpleNamespace(name="nt", getenv=env.get))
    monkeypatch.setattr(desktop, "NATIVE_HOST", host)
    return host


def test_native_window_uses_the_workspace_specific_profile(monkeypatch, tmp_path):
    host = fake_windows(monkeypatch, tmp_path)
    root = tmp_path / "临时 数据"
    monkeypatch.setattr(desktop, "_launch", lambda cmd: cmd)
    assert desktop.window(URL, root) == [str(host), URL, str(root / "webview2")]


def test_missing_or_blocked_native_host_uses_an_isolated_browser(monkeypatch, tmp_path):
    host = fake_windows(monkeypatch, tmp_path)
    browser = tmp_path / "Microsoft" / "Edge" / "Application" / "msedge.exe"
    browser.parent.mkdir(parents=True)
    browser.touch()

    def attempt(cmd):
        if cmd[0] == str(host):
            raise PermissionError("blocked")
        return cmd

    monkeypatch.setattr(desktop, "_launch", attempt)
    cmd = desktop.window(URL, tmp_path)
    assert cmd[0] == str(browser)
    assert "--app=" + URL in cmd
    assert "--user-data-dir=" + str(tmp_path / "browser") in cmd
    assert "--disable-extensions" in cmd
    host.unlink()
    assert desktop.window(URL, tmp_path) == cmd


def test_fallback_reports_the_local_url_if_no_browser_can_open(monkeypatch, tmp_path):
    fake_windows(monkeypatch, tmp_path).unlink()
    opened = []

    def open_browser(url):
        opened.append(url)
        return True

    monkeypatch.setattr(desktop.webbrowser, "open", open_browser)
    assert desktop.window(URL, tmp_path) is None
    assert opened == [URL]
    monkeypatch.setattr(desktop.webbrowser, "open", lambda url: False)
    with pytest.raises(OSError, match="127[.]0[.]0[.]1:18761"):
        desktop.window(URL, tmp_path)


def test_launch_preserves_argument_boundaries_without_a_shell(monkeypatch, tmp_path):
    cmd = [str(tmp_path / "本地 研究" / "Zhiheng.exe"), URL, str(tmp_path / "资料 1")]
    monkeypatch.setattr(desktop.subprocess, "Popen", lambda args, **kw: (args, kw))
    args, kwargs = desktop._launch(cmd)
    assert args == cmd
    assert not kwargs.get("shell")
    assert kwargs["stdin"] == kwargs["stdout"] == kwargs["stderr"] == desktop.subprocess.DEVNULL


@pytest.mark.skipif(desktop.os.name != "nt", reason="Windows event lifetime")
def test_minimized_host_keeps_server_alive_without_activating_the_window():
    import ctypes
    from ctypes import wintypes
    from uuid import uuid4

    api = ctypes.WinDLL("kernel32", use_last_error=True)
    api.CreateEventW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
    api.CreateEventW.restype = wintypes.HANDLE
    api.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    api.WaitForSingleObject.restype = wintypes.DWORD
    api.CloseHandle.argtypes = [wintypes.HANDLE]
    api.CloseHandle.restype = wintypes.BOOL
    key = uuid4().int
    name = rf"Local\Zhiheng.Show.{key}"
    assert not desktop._native_window_open(key)
    event = api.CreateEventW(None, False, False, name)
    assert event
    try:
        assert desktop._native_window_open(key)
        assert api.WaitForSingleObject(event, 0) == 258  # WAIT_TIMEOUT
    finally:
        api.CloseHandle(event)
    assert not desktop._native_window_open(key)
