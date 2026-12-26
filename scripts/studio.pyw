"""Windows double-click entry point. Run with pythonw in the project environment."""

import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
os.chdir(ROOT)
os.environ.setdefault("OMP_NUM_THREADS", "4")
try:
    from rl_quant_trading.studio.__main__ import DEFAULT_DATA, DEFAULT_DIST, serve

    serve(DEFAULT_DATA, DEFAULT_DIST)
except Exception as exc:
    if os.name == "nt":
        import ctypes

        ctypes.windll.user32.MessageBoxW(
            None, f"启动失败\n{exc}\n\n请检查 quant 环境及本地工作台日志。", "知衡投研", 0x10
        )
    raise
