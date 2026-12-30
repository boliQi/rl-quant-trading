"""One cancellable refresh per workspace. Readers continue using published snapshots."""

from __future__ import annotations

from collections import deque
from copy import deepcopy
from math import ceil
from time import monotonic
from datetime import datetime
import logging
import threading

from . import freshness
from .markets import MARKETS, stamp
from .net import Cancelled, Client, FeedError

log = logging.getLogger(__name__)
STAGES = {
    "archive": (1, 45, "核对历史财报日期"),
    "monthly": (46, 28, "核对月度成分名单"),
    "replicate": (74, 26, "复核历史对照"),
    "directory": (2, 4, "核对证券名录"),
    "quotes": (6, 14, "同步收盘报价"),
    "reports": (20, 3, "读取财务数据"),
    "bars": (23, 40, "校验历史日线"),
    "matrix": (63, 2, "对齐交易日"),
    "factors": (65, 5, "计算因子"),
    "validation": (70, 12, "分期验证"),
    "macro": (82, 1, "读取市场环境"),
    "bulletins": (83, 2, "核对近七日市场公告"),
    "evidence": (85, 13, "核对公告与新闻"),
    "compose": (98, 2, "保存研究结果"),
}


class Jobs:
    def __init__(self, workspace):
        self.workspace = workspace
        self.lock = threading.RLock()
        self.stop = threading.Event()
        self.current = {"id": 0, "running": False, "progress": 0, "errors": {}, "done": []}
        self.thread = None
        self.history = deque(maxlen=26)

    def status(self):
        with self.lock:
            return deepcopy(self.current)

    def check_open(self, now=None):
        with self.lock:
            if self.current["running"]:
                return self.status()
            policy = freshness.summary(self.workspace, now)
            due = {m: v for m, v in policy["markets"].items() if v["state"] == "pending"}
            if not policy["enabled"] or not due:
                return self.status()
            return self.start("all", "daily", due=due, scope=policy["scope"])

    def maintain(self, market, action, span, version):
        from .library import validate

        validate(market, action, span)
        if type(version) is not int or version != self.workspace.state(market)["id"]:
            raise ValueError("行情版本已变化，请刷新后重试")
        return self.start(market, "library", library=(action, span, version))

    def start(
        self, market: str, mode: str, focus: str = "", *, due=None, scope="focus", library=None
    ):
        if (mode == "library") != (library is not None) or library and (due or market == "all"):
            raise ValueError("资料任务参数无效")
        if market not in (*MARKETS, "all") or mode not in (
            "library",
            "daily",
            "expand",
            "cached",
            "inspect",
            "rebuild",
            "replicate",
            "research",
            "news",
            "scan",
        ):
            raise ValueError("更新参数无效")
        if mode == "inspect":
            if market == "all" or not focus or focus not in self.workspace.state(market)["rows"]:
                raise ValueError("需要有效的证券代码")
        elif focus:
            raise ValueError("更新市场不需要股票代码")
        with self.lock:
            if self.current["running"]:
                raise ValueError("已有更新在运行")
            selected = list(due) if due else (list(MARKETS) if market == "all" else [market])
            self.stop = threading.Event()
            self.history.clear()
            self.current = {
                "id": self.current["id"] + 1,
                "running": True,
                "cancelled": False,
                "progress": 0,
                "targets": selected,
                "stage": "准备更新",
                "mode": mode,
                "action": library[0] if library else None,
                "automatic": bool(due),
                "scope": scope,
                "supplement": False,
                "errors": {},
                "done": [],
                "started": stamp(),
                "market": selected[0],
                "finished": None,
                "focus": focus,
                "completed": 0,
                "total": 0,
            }
            self.thread = threading.Thread(
                target=self._run,
                args=(selected, mode, focus, due, library),
                daemon=True,
                name="local-refresh",
            )
            self.thread.start()
            return self.status()

    def cancel(self):
        with self.lock:
            if self.current["running"]:
                self.current["stage"] = "正在安全停止"
                self.stop.set()
            return self.status()

    def _report(self, m, stage, completed, total):
        with self.lock:
            if self.stop.is_set():
                return
            start, portion, name = STAGES[stage]
            if self.current.get("mode") == "scan":
                if stage == "evidence":
                    start, portion = 7, 91
                    name = (
                        "补查全部成交股新闻"
                        if self.current.get("scope") == "active"
                        else "补查全名录新闻"
                    )
                elif stage != "compose":
                    start, portion = start * 0.075, portion * 0.075
            targets = self.current["targets"]
            progress = start + portion * completed / max(1, total)
            whole = min(99, int((targets.index(m) * 100 + progress) / len(targets)))
            if self.current.get("automatic") and self.current.get("scope") in (
                "batch",
                "active",
                "directory",
            ):
                share = 0.65 if self.current["scope"] == "batch" else 0.2
                if self.current["supplement"]:
                    whole = min(99, int(100 * share + whole * (1 - share)))
                else:
                    whole = int(whole * share)
            remaining = None
            if (
                (stage == "bars" and self.current["mode"] in ("expand", "rebuild"))
                or (stage == "evidence" and self.current["mode"] == "scan")
            ) and total > completed:
                tick = monotonic()
                self.history.append((tick, completed))
                elapsed, count = tick - self.history[0][0], completed - self.history[0][1]
                # Ignore initial cache hits and the rapid batched incremental append.
                if elapsed >= 10 and count == len(self.history) - 1 and count >= 6:
                    remaining = ceil((total - completed) * elapsed / count / 60)
            else:
                self.history.clear()
            self.current.update(
                market=m,
                stage=name,
                completed=completed,
                total=total,
                barsMinutes=remaining,
                progress=max(whole, self.current["progress"]),
            )

    def _maintain(self, m, client, options):
        from .library import run

        action, span, version = options
        state = self.workspace.state(m)
        if state["id"] != version:
            raise FeedError("行情版本已变化，请刷新后重试")

        def tick(label, completed, total, percent):
            with self.lock:
                client.check()
                self.current.update(
                    stage=label,
                    completed=completed,
                    total=total,
                    progress=max(self.current["progress"], min(99, int(percent))),
                )

        try:
            result = run(self.workspace.db, state, action, span, client, tick)
            if action == "archive_local" and result is not None:
                with self.lock:
                    self.current["archiveUpdate"] = result
        finally:
            # Partial transfers are resumable. Readers can re-open completed
            # partitions even if a later step failed or the user stopped.
            with self.workspace.lock:
                self.workspace.revision += 1
        return state

    def _run(self, selected, mode, focus, due=None, library=None):
        client = Client(self.stop, self._report)
        try:
            from .engine import calculate

            for m in selected:
                client.check()
                try:
                    if due:
                        mode = due[m]["mode"]
                        freshness.mark(self.workspace.db, m, due[m]["cycle"], "attempted")
                    if mode == "library":
                        state = self._maintain(m, client, library)
                    elif mode == "replicate":
                        from .replication import check
                        from .report_archive import capture

                        state = self.workspace.state(m)
                        if m != "hk":
                            today = datetime.now(MARKETS[m].tz).date()
                            for _ in capture(self.workspace.db, client, m, today):
                                client.check()
                        check(self.workspace.db, client, m)
                        with self.workspace.lock:
                            self.workspace.revision += 1
                    else:
                        state = calculate(self.workspace.db, client, m, mode=mode, focus=focus)
                    with self.lock:
                        self.current["done"].append({"market": m, "id": state["id"]})
                    del state
                except Cancelled:
                    raise
                except FeedError as exc:
                    with self.lock:
                        self.current["errors"][m] = str(exc)[:240]
                except Exception:
                    log.exception("Failed refresh in %s", m)
                    with self.lock:
                        self.current["errors"][m] = (
                            "本次未能生成完整研究，已保留上一份结果。详见本地日志。"
                        )
            # Publish all due market closes before optional, slow issuer scans.
            # A stopped second pass cannot invalidate the just-published analysis.
            if due and self.current.get("scope") in ("batch", "active", "directory"):
                mode = "news" if self.current["scope"] == "batch" else "scan"
                with self.lock:
                    self.current.update(supplement=True, mode=mode)
                    done = list(self.current["done"])
                for entry in done:
                    client.check()
                    m = entry["market"]
                    try:
                        state = calculate(
                            self.workspace.db,
                            client,
                            m,
                            mode=mode,
                            daily_scan=mode == "scan",
                            scan_directory=self.current["scope"] == "directory",
                        )
                        with self.lock:
                            entry["id"] = state["id"]
                        del state
                    except Cancelled:
                        raise
                    except Exception:
                        log.exception("Supplemental issuer refresh in %s", m)
                        with self.lock:
                            self.current["errors"][m] = (
                                "本期行情已更新，逐股新闻补查未完成，可在数据中心续查。"
                            )
        except Cancelled:
            pass
        except Exception:
            log.exception("Refresh initialization")
            with self.lock:
                self.current["errors"]["all"] = "更新组件未能启动，请检查本机环境"
        finally:
            if due:
                for m, entry in due.items():
                    status = (
                        "updated"
                        if any(d["market"] == m for d in self.current["done"])
                        else ("cancelled" if self.stop.is_set() else "failed")
                    )
                    try:
                        freshness.mark(self.workspace.db, m, entry["cycle"], status)
                    except Exception:
                        log.exception("Could not record refresh state")
                with self.workspace.lock:
                    self.workspace.revision += 1
            with self.lock:
                stage = (
                    "已取消"
                    if self.stop.is_set()
                    else "更新有缺项"
                    if self.current["errors"]
                    else "更新完成"
                )
                self.current.update(
                    stage=stage,
                    cancelled=self.stop.is_set(),
                    running=False,
                    finished=stamp(),
                    progress=self.current["progress"] if self.stop.is_set() else 100,
                )
