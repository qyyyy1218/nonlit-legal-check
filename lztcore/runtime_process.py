"""Trusted source CLI or sibling packaged worker. No arbitrary command mode."""
from pathlib import Path
import os, subprocess, sys


def is_frozen():
    return bool(getattr(sys, "frozen", False))


def worker_path():
    if not is_frozen():
        return sys.executable
    if sys.platform != "win32":
        raise RuntimeError("此打包版仅支持 Windows")
    worker = Path(sys.executable).resolve().with_name("lzt-worker.exe")
    if not worker.is_file():
        raise RuntimeError("打包文件不完整：缺少 lzt-worker.exe，请重新完整解压")
    return str(worker)


def cli_command(*args):
    prefix = [worker_path()] if is_frozen() else [sys.executable, "-B", "-X", "utf8", "-m", "lztcore"]
    return prefix + list(map(str, args))


def probe_command(mode, program, path):
    if mode not in ("_intake-pdf-probe", "_public-zero-pdf-probe"):
        raise ValueError("Unknown fixed parser mode")
    if is_frozen():
        return [worker_path(), mode, str(path)]
    return [sys.executable, "-I", "-X", "utf8", "-c", program, str(path)]


def extract_command(module_file):
    if is_frozen():
        return [worker_path(), "_technical-extract-worker"]
    return [sys.executable, "-B", "-X", "utf8", str(Path(module_file).resolve()), "_extract-worker"]


def process_options(env=None):
    # Suppress console creation only on the packaged Windows path. Retain the
    # caller's pipe/capture/timeout, explicit environment and Windows argument list.
    if is_frozen() and sys.platform == "win32":
        clean_env = dict(os.environ if env is None else env)
        clean_env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
        return {"creationflags": subprocess.CREATE_NO_WINDOW, "env": clean_env}
    return {} if env is None else {"env": env}


def mcp_host_example(*args):
    cmd = cli_command("mcp", "serve", *args)
    return {"command": cmd[0], "args": cmd[1:]}


def mcp_host_hint():
    return ("打包版：可信 Host 使用同目录 lzt-worker.exe；仅生成示例，不启动 Host。" if is_frozen()
            else "可信 Host 需使用已安装本包和 MCP 的解释器；仅源码时须将工作目录设为可信源码根目录。")
