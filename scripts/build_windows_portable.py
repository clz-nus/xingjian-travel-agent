"""Build the Windows x64 zip from audited runtime downloads and a Vite build."""
from argparse import ArgumentParser
from hashlib import file_digest
from pathlib import Path
from shutil import copy, copytree, ignore_patterns, make_archive
import subprocess
import sys
import tempfile
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[1]
PYTHON_ARCHIVE = "python-3.13.17-embed-amd64.zip"
PYTHON_SHA = "9e35319bffedab8b36ad44d8f377cb4f1733bcec257a0b6d04d94f01486ddb38"
NODE_ARCHIVE = "node-v22.23.5-win-x64.zip"
NODE_SHA = "4a191082e9706866830379d577d2cc8a50c776fcd9436a8d061b063ed0d9a0e3"
IGNORE = ignore_patterns("__pycache__", "*.pyc", ".env*", "*.db", "*.log", ".vite", ".vite-temp")
LAUNCHER = r"""@echo off
setlocal
cd /d "%~dp0"
set PYTHONUTF8=1
"runtime\python\python.exe" "scripts\portable_entry.py" %*
if errorlevel 1 pause
"""
GUIDE = """行间 Windows 64 位便携测试版

1. 把整个 ZIP 解压到可写目录，例如下载目录下的 Xingjian。双击 Start-Xingjian.cmd。
2. 保持启动窗口打开。浏览器会自动打开本地页面，窗口也会打印地址。
3. 第一次可直接用演示模式。要接入真实服务，在「我的」设置中填写自己的 OpenAI Key、高德 Web 服务 Key、网页 JS API Key 和 JS 安全密钥，保存后刷新。需要时再填 Tavily 或航班服务的 Key。
4. 如果高德网页 Key 设置了域名限制，请将本地访问地址对应的主机加入允许列表。
5. 按 Ctrl+C 或关闭启动窗口结束。行程、收藏保存在解压目录的 data 文件夹，网页配置保存在同目录的 .env.local。不要把用过的整个解压目录再转发给其他人。请分享原 ZIP。

包含 Python 和 Node.js，启动时无需安装依赖。真实地图、模型、天气和票务服务需联网。其他操作系统不适用。
"""


def download_checked(url, destination, expected):
    if not destination.exists():
        partial = destination.with_suffix(".download")
        subprocess.run(["curl.exe", "-fLsS", "--retry", "1", "--max-time", "90", url,
                        "-o", str(partial)], check=True)
        partial.replace(destination)
    with destination.open("rb") as file:
        if file_digest(file, "sha256").hexdigest() != expected:
            raise ValueError(f"Checksum mismatch: {destination.name}")
    return destination


def assemble(cache, out):
    cache.mkdir(parents=True, exist_ok=True)
    out.mkdir(parents=True, exist_ok=True)
    python_zip = download_checked("https://www.python.org/ftp/python/3.13.17/" + PYTHON_ARCHIVE,
                                  cache / PYTHON_ARCHIVE, PYTHON_SHA)
    node_zip = download_checked("https://nodejs.org/dist/v22.23.5/" + NODE_ARCHIVE,
                                cache / NODE_ARCHIVE, NODE_SHA)
    version = __import__("json").loads((ROOT / "frontend/package.json").read_text(encoding="utf-8"))["version"]
    name = "Xingjian-" + version + "-Windows-x64"
    with tempfile.TemporaryDirectory(prefix="xingjian-build-") as scratch:
        stage = Path(scratch) / name
        python = stage / "runtime" / "python"
        node = stage / "runtime" / "node"
        python.mkdir(parents=True)
        node.mkdir(parents=True)
        with ZipFile(python_zip) as archive:
            archive.extractall(python)
        (python / "python313._pth").write_text(
            "python313.zip\n.\nsite-packages\nsite-packages/win32\nsite-packages/win32/lib\n..\\..\n", encoding="ascii"
        )
        with ZipFile(node_zip) as archive:
            prefix = NODE_ARCHIVE.removesuffix(".zip") + "/"
            for member in ("node.exe", "LICENSE"):
                (node / member).write_bytes(archive.read(prefix + member))
        deps = python / "site-packages"
        subprocess.run([sys.executable, "-m", "pip", "--disable-pip-version-check", "install",
                        "--target", str(deps), "--platform", "win_amd64", "--python-version", "3.13",
                        "--implementation", "cp", "--only-binary=:all:", "--no-compile",
                        "-c", str(ROOT / "requirements.lock.txt"), "fastapi", "uvicorn", "httpx",
                        "pydantic", "python-dotenv", "langgraph", "reportlab", "mcp"], check=True)
        # Embedded Python keeps .pth processing disabled. Load the wheel DLLs beside python.exe.
        for dll in (deps / "pywin32_system32").glob("*.dll"):
            copy(dll, python / dll.name)
        for folder in ("backend/app", "backend/resources", "frontend/dist", "services/rail", "services/flyai"):
            copytree(ROOT / folder, stage / folder, ignore=IGNORE)
        (stage / "scripts").mkdir()
        copy(ROOT / "scripts/portable_entry.py", stage / "scripts/portable_entry.py")
        (stage / "Start-Xingjian.cmd").write_text(LAUNCHER, encoding="ascii")
        (stage / "README.txt").write_text(GUIDE, encoding="utf-8-sig")
        return Path(make_archive(str(out / name), "zip", root_dir=scratch, base_dir=name))


if __name__ == "__main__":
    arguments = ArgumentParser()
    arguments.add_argument("--cache", type=Path, default=Path(tempfile.gettempdir()) / "travel-portable-v028")
    arguments.add_argument("--out", type=Path, default=ROOT / "release")
    opts = arguments.parse_args()
    print(assemble(opts.cache, opts.out))
