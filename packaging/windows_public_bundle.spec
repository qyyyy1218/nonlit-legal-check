# -*- mode: python ; coding: utf-8 -*-
# Build from this candidate root, in the isolated pinned build environment.
from pathlib import Path
from PyInstaller.utils.hooks import copy_metadata
import playwright
DRIVER = Path(playwright.__file__).resolve().parent / "driver"
assert (DRIVER / "node.exe").is_file() and (DRIVER / "package/cli.js").is_file()
# The vendor hook collects only the bundled driver/package. Never embed a downloaded browser cache.
assert not (DRIVER / "package/.local-browsers").exists()
ROOT = Path(SPECPATH).resolve().parent
PACK = ROOT / "packaging"
assert (ROOT / "lztcore/scope.json").is_file()
metadata=[]
for project in ("openpyxl", "defusedxml", "pypdf", "Pillow", "playwright"):
    metadata += copy_metadata(project, recursive=True)
# Duplicate entries from shared dependency metadata are harmless but avoid repeats.
metadata=list(dict.fromkeys(metadata))
a = Analysis([str(PACK / "windows_entry.py")], pathex=[str(ROOT)],
    binaries=[], datas=[(str(ROOT / "lztcore/scope.json"),"lztcore"),(str(ROOT / "lztcore/site_catalog.json"),"lztcore"),*metadata],
    hiddenimports=["pypdf","PIL.Image","openpyxl","defusedxml","playwright.sync_api"],
    hookspath=[], runtime_hooks=[], excludes=["docx", "lxml", "mcp", "cryptography", "pydantic", "pydantic_core", "httpx", "httpcore", "win32", "pywin32_system32", "win32api", "win32com", "PIL._avif", "PIL.AvifImagePlugin", "pymupdf", "fitz"], noarchive=False)
# Windows 10/11 provides UCRT and APISet; users install official VC Redist if needed.
def system_runtime(entry):
    name = Path(entry[0]).name.lower()
    return name.startswith("_avif.") or name in {"ucrtbase.dll", "vcruntime140.dll", "vcruntime140_1.dll", "vcruntime140_threads.dll", "msvcp140.dll", "msvcp140_1.dll", "msvcp140_2.dll"} or name.startswith(("api-ms-win-", "ext-ms-win-"))
a.binaries = [entry for entry in a.binaries if not system_runtime(entry)]
# Refuse an accidentally embedded optional native dependency or browser cache.
for entry in [*a.binaries, *a.datas]:
    parts = {x.lower() for x in Path(entry[0]).parts}
    assert not parts.intersection({"lxml", "docx", "mcp", "cryptography", ".local-browsers"}), entry[0]
pyz = PYZ(a.pure)
gui = EXE(pyz, a.scripts, [], exclude_binaries=True, name="非诉网核助手", debug=False,
    bootloader_ignore_signals=False, strip=False, upx=False, console=False,
    disable_windowed_traceback=True, manifest=str(PACK / "windows.manifest"))
worker = EXE(pyz, a.scripts, [], exclude_binaries=True, name="lzt-worker", debug=False,
    bootloader_ignore_signals=False, strip=False, upx=False, console=True,
    manifest=str(PACK / "windows.manifest"))
coll = COLLECT(gui,worker,a.binaries,a.datas,strip=False,upx=False,name="nonlit-legal-check-win-x64")
