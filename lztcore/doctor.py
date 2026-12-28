"""Offline first-run diagnostics. No network, optional package imports or model loads."""
from __future__ import annotations
import argparse
import importlib.metadata as metadata
import importlib.util as import_util
import json
import re
import sys

# Constraints mirror public-core pyproject.toml.
DEPENDENCIES={
    "openpyxl":("openpyxl","openpyxl",(3,1),(4,)),
    "defusedxml":("defusedxml","defusedxml",(0,7,1),(1,)),
    "pypdf":("pypdf","pypdf",(5,),None),
    "Pillow":("PIL","Pillow",(10,),None),
    "python-docx":("docx","python-docx",(1,2),(2,)),
    "mcp":("mcp","mcp",(1,27,2),(2,)),
    "playwright":("playwright","playwright",(1,50),(2,)),
    "PyMuPDF":("pymupdf","PyMuPDF",(1,24),None),
}
FEATURES={
    "cli":("基础 CSV/拟查、队列、清单、MD/CSV 底稿",()),
    "gui":("本地桌面（需 Tk）",()),
    "xlsx-import":("多表 XLSX 导入",("openpyxl",)),
    "excel-report":("Excel 工作底稿",("openpyxl",)),
    "word-report":("Word 工作底稿",("python-docx",)),
    "wide-excel":("通用及核准历史四表（Excel）",("openpyxl",)),
    "wide-template":("用户自选四表 XLSX 模板解析",("openpyxl","defusedxml")),
    "wide-pdf":("四表归档含 PDF",("openpyxl","pypdf")),
    "wide-image":("四表归档含 PNG/JPEG",("openpyxl","Pillow")),
    "pdf-text":("原 PDF 嵌入文本 / 页数检测",("pypdf",)),
    "image-technical":("图片字段核验",("Pillow",)),
    "print-audit":("Advanced print audit not included",()),
    "coverage-review":("Advanced coverage review not included",()),
    "ocr":("OCR not included",()),
    "mcp":("可选本机 MCP SDK 入口",("mcp",)),
    "manual-pdf-candidate":("可选人工 PDF 候选解析（源码版，不证明官方证据）",("PyMuPDF",)),
    "matrix-auto":("已导入清单的限定自动核查（需系统 Edge）",("playwright","pypdf","openpyxl")),
}
NOT_INCLUDED=frozenset(("ocr","print-audit","coverage-review"))

def version_tuple(value):
    # A conservative stable-release subset, not a general PEP 440 resolver.
    if not isinstance(value,str) or not re.fullmatch(r"[0-9]+(?:\.[0-9]+)*(?:\.post[0-9]+)?(?:\+[A-Za-z0-9._-]+)?",value):
        return None
    parts=re.match(r"[0-9]+(?:\.[0-9]+)*",value)[0].split(".")
    if len(parts)>8 or any(len(p)>8 for p in parts):return None
    return tuple(map(int,parts))

def compare(a,b):
    size=max(len(a),len(b));a=a+(0,)*(size-len(a));b=b+(0,)*(size-len(b))
    return (a>b)-(a<b)

def package_status(module,dist,lower,upper):
    # Top-level find_spec does not load the optional package; metadata reads its installed
    # distribution information only. A spec is not proof of a functional native stack.
    try:present=import_util.find_spec(module) is not None
    except Exception:present=False
    try:raw=metadata.version(dist)
    except Exception:raw=None
    version=raw if isinstance(raw,str) and re.fullmatch(r"[A-Za-z0-9.!+_-]{1,80}",raw) else None
    if not present:state="MODULE_NOT_FOUND"
    elif version is None:state="VERSION_UNAVAILABLE"
    elif lower or upper:
        parsed=version_tuple(version)
        if parsed is None:state="VERSION_UNCERTAIN"
        elif (lower and compare(parsed,lower)<0) or (upper and compare(parsed,upper)>=0):state="VERSION_OUT_OF_RANGE"
        elif module == "mcp":
            from .mcp_adapter import sdk_compatible
            state = "PRESENT_VERSION_OK_UNTESTED" if sdk_compatible(version) else "VERSION_UNCERTAIN"
        else:state="PRESENT_VERSION_OK_UNTESTED"
    else:state="PRESENT_VERSION_UNPINNED_UNTESTED"
    constraint=(", ".join(x for x in (">="+".".join(map(str,lower)) if lower else "","<"+".".join(map(str,upper)) if upper else "") if x) or None)
    return dict(state=state,version=version,constraint=constraint,present=present)

def tk_status():
    try:
        import tkinter
        # Tcl interpreter only; do not open a window or require a display.
        interpreter=tkinter.Tcl()
        patch=str(interpreter.eval("info patchlevel"))
        if not re.fullmatch(r"[0-9]+(?:\.[0-9]+)*",patch):patch=None
        tk=str(tkinter.TkVersion)
        return dict(state="PRESENT_UNTESTED_DISPLAY",tk_version=tk,tcl_version=patch)
    except Exception:
        return dict(state="TK_UNAVAILABLE",tk_version=None,tcl_version=None)

def report(checked_version=None,*,cli_only=False,required=()):
    version=tuple(sys.version_info[:3] if checked_version is None else checked_version)
    supported=version[:2]>=(3,11)
    tk=tk_status() if supported else dict(state="NOT_CHECKED_UNSUPPORTED_PYTHON",tk_version=None,tcl_version=None)
    packages={key:package_status(*data) for key,data in DEPENDENCIES.items()} if supported else {}
    models={} # compatibility field; public-core never checks or loads models
    features={}
    for key,(label,needs) in FEATURES.items():
        missing=[]
        if not supported:missing.append("Python >=3.11")
        if key=="gui" and tk["state"]!="PRESENT_UNTESTED_DISPLAY":missing.append("Tkinter/Tcl")
        for dep in needs:
            if dep not in packages or not packages[dep]["state"].startswith("PRESENT_VERSION_"):missing.append(dep)
        if key in NOT_INCLUDED:
            missing.append("PUBLIC_CORE_FEATURE_NOT_INCLUDED")
            state="NOT_INCLUDED_IN_EDITION"
        elif missing:state="UNAVAILABLE_OR_UNCERTAIN"
        elif key=="cli":state="BASE_SUPPORTED_STATIC"
        else:state="PRESENT_UNTESTED"
        features[key]=dict(label=label,state=state,missing=missing)
    base_ok=supported and (cli_only or not features["gui"]["missing"])
    needed=list(dict.fromkeys(required))
    unavailable=[key for key in needed if features[key]["missing"]]
    exit_code=2 if not base_ok else 3 if unavailable else 0
    return dict(schema="local-doctor-1",python=dict(version=".".join(map(str,version)),minimum="3.11",
        state="SUPPORTED_RANGE" if supported else "UNSUPPORTED",virtual_env=sys.prefix!=getattr(sys,"base_prefix",sys.prefix)),
        tkinter=tk,packages=packages,ocr_model_presence=models,features=features,required=needed,
        unavailable_requirements=unavailable,base_mode="cli" if cli_only else "gui",exit_code=exit_code,
        notice="本地静态诊断：未导入第三方运行库、未启动 GUI/OCR/MCP、未联网、未安装；版本或文件存在不代表功能实际可用。")

STATE_LABELS={
    "NOT_INCLUDED_IN_EDITION":"本版不包含（不能通过安装依赖启用）",
    "MODULE_NOT_FOUND":"缺少模块","VERSION_UNAVAILABLE":"版本无法确认","VERSION_UNCERTAIN":"版本格式待核",
    "VERSION_OUT_OF_RANGE":"版本超出项目声明范围","PRESENT_VERSION_OK_UNTESTED":"存在，版本符合声明（运行未验）",
    "PRESENT_VERSION_UNPINNED_UNTESTED":"存在，未声明版本范围（运行未验）",
    "NONEMPTY_PRESENT_UNTESTED":"非空文件存在（未校验模型）","NOT_VALID_LOCAL_FILE":"本机文件异常/空文件",
    "MISSING":"缺失","UNKNOWN":"未知","PRESENT_UNTESTED_DISPLAY":"Tk/Tcl 可导入（未启动窗口）",
    "TK_UNAVAILABLE":"Tk/Tcl 不可用","NOT_CHECKED_UNSUPPORTED_PYTHON":"Python 版本不符，未检查 Tk",
    "BASE_SUPPORTED_STATIC":"基础静态检查通过","PRESENT_UNTESTED":"组件存在（未实测）","UNAVAILABLE_OR_UNCERTAIN":"缺失或不确定，可保留待核",
}
def human(data,brief=False):
    lines=["非诉网核助手｜离线环境诊断",
           "Python "+data["python"]["version"]+"（要求 3.11+）"+
           ("；独立虚拟环境" if data["python"]["virtual_env"] else "；当前不是虚拟环境"),
           "Tk："+STATE_LABELS[data["tkinter"]["state"]]]
    if data["exit_code"]==2:
        lines.append("基础入口未就绪：请使用可信 Python 3.11+ 并安装其 Tk 组件；命令行模式可另用 --cli-only。")
    if not brief:
        lines.append("\n可选组件：")
        for key,d in data["packages"].items():
            lines.append(f"  {key} {d['version'] or '—'}：{STATE_LABELS[d['state']]}"+(f"；声明 {d['constraint']}" if d["constraint"] else ""))
        lines.append("\n入口：")
        for key,d in data["features"].items():
            lines.append(f"  {key} / {d['label']}：{STATE_LABELS[d['state']]}"+("；待补 "+", ".join(d["missing"]) if d["missing"] else ""))
        lines.extend(["\n需要可选功能时，可先创建本项目独立 venv（本人明确运行）：",
            "  python -m venv .venv",
            '  .\\.venv\\Scripts\\python.exe -m pip install ".[office,workpaper,template,mcp]"',
            "只选择需要的 extras（office / excel / workpaper / template / mcp）；安装可能联网，本诊断不会执行。",
            "本版不包含OCR、独立高级打印审阅和局部覆盖审阅；扫描件须人工核对。"] )
    missing=[k for k,d in data["features"].items() if d["missing"] and k not in ("gui","cli") and k not in NOT_INCLUDED]
    if brief:lines.append("可选入口缺失/不确定："+("、".join(missing) if missing else "无已知缺项（仍未实测）")+"；完整诊断：start-local.cmd --doctor")
    if brief:lines.append("本版不含OCR及独立高级打印/覆盖审阅。")
    if data["unavailable_requirements"]:lines.append("显式要求未满足："+", ".join(data["unavailable_requirements"]))
    lines.extend([data["notice"],"退出码："+str(data["exit_code"])])
    return "\n".join(lines)

def main(argv=None):
    parser=argparse.ArgumentParser(prog="lzt-review doctor",description="离线静态环境诊断，不安装、不联网")
    group=parser.add_mutually_exclusive_group()
    group.add_argument("--json",action="store_true");group.add_argument("--brief",action="store_true")
    parser.add_argument("--cli-only",action="store_true",help="只要求基础命令行，不要求 Tk")
    parser.add_argument("--require",choices=tuple(FEATURES),action="append",default=[],help="显式要求的入口可重复；缺失返回 3")
    args=parser.parse_args(argv)
    data=report(cli_only=args.cli_only,required=args.require)
    print(json.dumps(data,ensure_ascii=False,indent=2) if args.json else human(data,args.brief))
    return data["exit_code"]

if __name__=="__main__":sys.exit(main())
