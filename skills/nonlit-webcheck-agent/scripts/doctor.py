"""Read-only local capability check; never logs in or accesses external websites."""
import argparse, importlib.util, json, shutil, sys
from pathlib import Path

def main():
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument("--json", action="store_true")
    args=a.parse_args()
    root=Path(__file__).resolve().parents[1]
    required=["SKILL.md","references/sites.md","references/ledger.md","scripts/ledger.py","scripts/workpaper.py"]
    checks={
        "core_ready":sys.version_info >= (3,11) and all((root/f).is_file() for f in required),
        "python_version": ".".join(str(n) for n in sys.version_info[:3]),
        "missing_core_files":[f for f in required if not (root/f).is_file()],
        "pdf_footer_available":all(importlib.util.find_spec(m) is not None for m in ("pypdf","reportlab")),
        "optional_mcp_package_present":(root/"integrations/playwright-mcp/package-lock.json").is_file(),
        "node_on_path":bool(shutil.which("node")),
        "browser_status":"由宿主实际工具清单和正常页面确认，不能由本地文件推定",
        "next_steps":["核心就绪后直接交给Agent确认主体、栏目、期间并运行","PDF留痕可选依赖缺失时保留原件与证据索引","浏览器及登录权限仅在实际操作时验证"]
    }
    if args.json: print(json.dumps(checks,ensure_ascii=False))
    else:
        print("非诉网核本地体检：")
        for k,v in checks.items(): print(k, v)
    return 0 if checks["core_ready"] else 2

if __name__=="__main__": raise SystemExit(main())
