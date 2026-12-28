"""GUI and console-worker boot entry for the signed-off local Windows bundle."""
from pathlib import Path
import sys


def worker(argv):
    # Command families are explicit. Never execute user-supplied Python code.
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        if stream is not None and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="strict")
    if argv[:1] in (["_intake-pdf-probe"], ["_public-zero-pdf-probe"]):
        if len(argv) != 2: return 2
        if argv[0] == "_intake-pdf-probe":
            from lztcore.intake import _PDF_PROGRAM as program
        else:
            from lztcore.public_zero import _PDF_PROGRAM as program
        sys.argv = [argv[0], argv[1]]
        exec(compile(program, "<fixed-pdf-probe>", "exec"), {"__name__":"__main__"})
        return 0
    if argv[:1] == ["_technical-extract-worker"]:
        if len(argv) != 1: return 2
        from lztcore.technical_review import worker_extract
        return worker_extract()
    # Existing real CLI; source argument syntax and error gates unchanged.
    from lztcore.__main__ import main
    return main(argv)


def launch(argv):
    if Path(sys.executable).name.lower() == "lzt-worker.exe":
        return worker(argv)
    # Double click enters real workbench. No shell, console or local log of error data.
    if len(argv)>1 or (argv and argv[0].startswith("-")): return 2
    try:
        from lztcore.runtime_process import worker_path
        worker_path() # If extraction is incomplete, show a useful message before startup.
        from lztcore.desktop import main
        return main(argv)
    except Exception:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, "无法启动。请完整解压软件目录，并确保重复打开时未占用该目录。若仍失败，请联系维护者。", "非诉网核助手", 0x10)
        return 2


if __name__ == "__main__":
    sys.exit(launch(sys.argv[1:]))
