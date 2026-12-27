"""Optional, strictly local Qwen review. Only this installer accesses the network."""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import zipfile
from pathlib import Path
from functools import lru_cache

MODEL = "Qwen3-4B-Q4_K_M.gguf"
NAME = "Qwen3 4B · Q4_K_M"
SIZE = 2497280256
MODEL_HASH = "7485fe6f11af29433bc51cab58009521f205840f5b4ae3a32fa7f92e8534fdf5"
RELEASE = "b13721"
# Official Windows packages from ggml-org/llama.cpp and a deterministic digest
# of the executable subset. No HTTP server, RPC binaries, or tool-use executables.
PACKAGES = {
    "vulkan": (
        31191694,
        "3f70ff3e095674ff18579206c09eaf1a19f662b59fdea535fca6d7a589bdc2f5",
        "3dfa562b9475bcc6f4e5b1a816b0f3728bbec626bb68b457f04422a8b9e4ca76",
    ),
    "cpu": (
        27791359,
        "70a96c31253011ed1950834ecb530e59a69054539a57d09ac87f83ca1ceea9a4",
        "6299b42672a67eeb61c7b2a1c8552673ef49c5ff0b116ebdbdd9da9ac8302763",
    ),
}
BASE = Path(__file__).resolve().parents[3] / "data" / "studio"


def allowed(name):
    return name in {
        "llama-completion.exe",
        "llama-completion-impl.dll",
        "ggml.dll",
        "ggml-base.dll",
        "libomp.dll",
        "llama-common.dll",
        "llama.dll",
        "mtmd.dll",
        "ggml-vulkan.dll",
        "LICENSE-LLVM-OpenMP",
    } or bool(re.fullmatch(r"ggml-cpu-[a-z0-9-]+\.dll", name))


def sum_bundle(path):
    items = [f for f in path.iterdir() if f.is_file() and f.suffix.lower() in (".dll", ".exe")]
    h = hashlib.sha256()
    for f in sorted(items):
        h.update(f.name.encode())
        with f.open("rb") as src:
            h.update(hashlib.file_digest(src, "sha256").digest())
    return h.hexdigest()


class InferenceError(RuntimeError):
    pass


def runtime(root: Path, device: str) -> Path:
    return root / "models" / f"llama-{RELEASE}-{device}"


def device_for(root: Path):
    folder = root / "models"
    if not (folder / MODEL).is_file():
        return None
    for device in PACKAGES:
        if (runtime(root, device) / "llama-completion.exe").is_file():
            return device
    return None


@lru_cache(maxsize=3)
def _verify_file(path: Path, size: int, mtime: int, digest: str) -> bool:
    with path.open("rb") as src:
        return hashlib.file_digest(src, "sha256").hexdigest() == digest


def valid(path, expected_size=SIZE, digest=MODEL_HASH):
    if not path.is_file():
        return False
    meta = path.stat()
    return meta.st_size == expected_size and _verify_file(
        path, meta.st_size, meta.st_mtime_ns, digest
    )


def _download(urls, target, size, digest):
    import requests

    if valid(target, size, digest):
        return
    if target.exists():
        raise InferenceError("本机已有同名文件但校验不符，请先检查文件。")
    part = target.with_suffix(".part")
    for url in urls:
        start = part.stat().st_size if part.is_file() else 0
        if start >= size:
            start = 0
        try:
            with requests.get(
                url,
                stream=True,
                headers={"Range": f"bytes={start}-"} if start else {},
                timeout=(15, 90),
            ) as result:
                if not result.url.startswith("https://"):
                    continue
                if result.status_code == 200:
                    start = 0
                elif result.status_code != 206 or not result.headers.get(
                    "Content-Range", ""
                ).startswith(f"bytes {start}-"):
                    continue
                with part.open("ab" if start else "wb") as out:
                    for chunk in result.iter_content(1024 * 1024):
                        if out.tell() + len(chunk) > size:
                            break
                        out.write(chunk)
            if valid(part, size, digest):
                part.replace(target)
                return
        except requests.RequestException:
            continue
    raise InferenceError("下载失败或文件未通过 SHA-256 校验，可稍后重试。")


def install(root: Path, device="cpu", archive: Path | None = None):
    """Manual install only. Nothing runs or downloads during normal app startup."""
    if os.name != "nt":
        raise InferenceError("此安装器仅适用于 Windows x64。")
    models = root / "models"
    models.mkdir(parents=True, exist_ok=True)
    _download(
        [
            "https://huggingface.co/Qwen/Qwen3-4B-GGUF/resolve/bc640142c66e1fdd12af0bd68f40445458f3869b/"
            + MODEL,
            "https://modelscope.cn/models/Qwen/Qwen3-4B-GGUF/resolve/master/" + MODEL,
        ],
        models / MODEL,
        SIZE,
        MODEL_HASH,
    )
    size, digest, bundle_digest = PACKAGES[device]
    dest = runtime(root, device)
    if dest.exists():
        if sum_bundle(dest) != bundle_digest:
            raise InferenceError("推理程序已变动，请检查后重新安装。")
        return dest
    with tempfile.TemporaryDirectory(dir=models) as td:
        stage = Path(td)
        if archive is None:
            filename = f"llama-{RELEASE}-bin-win-{device}-x64.zip"
            archive = stage / filename
            _download(
                [f"https://github.com/ggml-org/llama.cpp/releases/download/{RELEASE}/{filename}"],
                archive,
                size,
                digest,
            )
        if not valid(archive, size, digest):
            raise InferenceError("推理包未通过完整性校验。")
        package = stage / "runtime"
        package.mkdir()
        with zipfile.ZipFile(archive) as z:
            for name in z.namelist():
                if allowed(name):
                    with z.open(name) as src, (package / name).open("xb") as dst:
                        shutil.copyfileobj(src, dst)
        if sum_bundle(package) != bundle_digest:
            raise InferenceError("推理文件与预期不符。")
        package.rename(dest)
    return dest


def execute(root: Path, prompt: str, grammar: str, cancel: threading.Event, *, timeout=180):
    device = device_for(root)
    if not device:
        raise InferenceError("尚未安装本机模型")
    model = root / "models" / MODEL
    folder = runtime(root, device)
    if sum_bundle(folder) != PACKAGES[device][2] or not valid(model):
        raise InferenceError("模型或推理程序未通过校验，已停止运行。")
    if cancel.is_set():
        raise InferenceError("已取消")
    with tempfile.TemporaryDirectory(prefix="local-review-") as td:
        temp = Path(td)
        text = temp / "input.txt"
        schema = temp / "schema.json"
        text.write_text(prompt, encoding="utf-8")
        schema.write_text(grammar, encoding="utf-8")
        args = [
            str(folder / "llama-completion.exe"),
            "-m",
            str(model),
            "-f",
            str(text),
            "-jf",
            str(schema),
            "-ngl",
            "99" if device == "vulkan" else "0",
            "-t",
            "4",
            "-tb",
            "5",
            "-n",
            "192",
            "-c",
            "4096",
            "--seed",
            "42",
            "--temp",
            "0",
            "--no-display-prompt",
            "--no-conversation",
            "--offline",
            "--no-warmup",
            "--no-escape",
            "--simple-io",
            "--color",
            "off",
            "--log-colors",
            "off",
        ]
        # Restrict environment as well as arguments: no credentials, model
        # variables, custom backends, network proxies or tool permissions.
        env = {
            k: v
            for k, v in os.environ.items()
            if k.upper()
            in {"SYSTEMROOT", "WINDIR", "TEMP", "TMP", "LOCALAPPDATA", "USERPROFILE", "APPDATA"}
        }
        env["PATH"] = (
            str(folder) + os.pathsep + str(Path(os.environ.get("SystemRoot", "")) / "System32")
        )
        with subprocess.Popen(
            args,
            cwd=folder,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            env=env,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ) as process:
            deadline = time.monotonic() + timeout
            try:
                while True:
                    if cancel.is_set():
                        raise InferenceError("已取消")
                    if time.monotonic() >= deadline:
                        raise InferenceError("本机推理超时，请稍后重试。")
                    try:
                        output, _ = process.communicate(timeout=0.4)
                        break
                    except subprocess.TimeoutExpired:
                        continue
            finally:
                if process.poll() is None:
                    process.kill()
                    process.communicate()
        if process.returncode != 0 or not output or len(output) > 8192:
            raise InferenceError("模型未能完成，请检查本机内存和安装文件。")
        return output.decode("utf-8", errors="replace").strip()


def main():
    parser = argparse.ArgumentParser(description="为知衡投研安装可选的本机模型（Windows x64）")
    parser.add_argument("--device", choices=tuple(PACKAGES), default="cpu")
    parser.add_argument("--root", type=Path, default=BASE)
    parser.add_argument("--archive", type=Path, help="已下载的官方 llama.cpp 压缩包")
    args = parser.parse_args()
    print("下载并校验 Qwen3 4B 与 llama.cpp，约 2.53 GB。重试时将尝试断点续传。")
    print("已就绪", install(args.root, args.device, args.archive))


if __name__ == "__main__":
    main()
