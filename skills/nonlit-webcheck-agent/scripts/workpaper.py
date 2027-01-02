"""Export an auditable, local, printable candidate workpaper using the existing ledger."""
import argparse, html, os, sys
from collections import Counter
from datetime import datetime
from pathlib import Path
from urllib.parse import quote
import ledger

LABELS={"PENDING":"待查","RUNNING":"查询中","BLOCKED_LOGIN":"待登录","BLOCKED_CAPTCHA":"待验证","BLOCKED_AUTH":"待授权","BLOCKED_INPUT":"缺查询字段","BLOCKED_ACCESS":"访问受限","PARTIAL":"部分取证","CAPTURED":"候选证据","ERROR":"失败","EXCLUDED":"排除"}
def e(value): return html.escape(str(value or ""),quote=True)

def report(root, output):
    data=ledger.read(root)
    result=ledger.verify(root,data)
    if result["problems"]: raise ValueError("证据完整性校验失败，停止输出")
    path=ledger.path_in(root,output,exists=False)
    if path.suffix.lower()!=".html" or not path.parent.is_dir(): raise ValueError("需项目内既有目录的 .html 文件")
    counts=Counter(t["status"] for t in data["tasks"])
    cards="".join(f'<div><strong>{counts[k]}</strong><span>{e(LABELS[k])}</span></div>' for k in LABELS if counts[k])
    rows=[]
    for t in data["tasks"]:
        artifacts=[]
        for a in t.get("artifacts",[]):
            verified_path=ledger.path_in(root,a["path"])
            relative=os.path.relpath(verified_path,path.parent).replace(chr(92),"/")
            artifacts.append(f'<li><a href="{e(quote(relative,safe="/"))}">{e(a["path"])}</a><br><small>SHA-256 {e(a["sha256"])}</small></li>')
        cols=[t.get(k) for k in ("id","target","site","query")]
        period=f'{t.get("start","")} ~ {t.get("end","")}' if t.get("start") else "未指定期间（已确认）"
        cells="".join(f"<td>{e(v)}</td>" for v in cols)
        src=e(t.get("source")); at=e(t.get("at")); note=e(t.get("note"))
        rows.append(f'<tr>{cells}<td>{e(period)}</td><td class="status">{e(LABELS.get(t["status"],t["status"]))}<br>{e(t["status"])}</td><td>{note}<br><small>{src}<br>{at}</small></td><td><ul>{"".join(artifacts)}</ul></td><td>待经办律师复核</td></tr>')
    doc="""<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>非诉网络核查候选底稿</title><style>
body{font:14px/1.55 "Microsoft YaHei",Arial,sans-serif;color:#152b42;margin:32px auto;max-width:1500px;padding:0 24px}h1{font-size:28px;letter-spacing:1px;margin:0}header{border-bottom:3px solid #183b5a;padding-bottom:14px}p{margin:8px 0}section{display:flex;flex-wrap:wrap;gap:8px;margin:18px 0}section div{padding:8px 14px;border:1px solid #ccd7df;border-radius:3px;min-width:80px}section strong{display:block;font-size:24px}section span{font-size:12px}table{width:100%;table-layout:fixed;border-collapse:collapse}th{color:#fff;background:#183b5a;text-align:left}td,th{border:1px solid #b7c7d3;padding:7px;vertical-align:top;overflow-wrap:anywhere;word-break:break-word}tr:nth-child(even){background:#f4f7f9}ul{padding-left:15px;margin:0}small{font-size:10px}a{color:#154f75}.status{font-weight:600}.notice{border:1px solid #b9c6d0;padding:10px;background:#f6f8fa}footer{margin-top:18px;color:#58677a}@page{size:A4 landscape;margin:9mm}@media print{body{margin:0;padding:0;font-size:9px}h1{font-size:19px}section{margin:6px 0}section div{padding:3px 6px}section strong{font-size:14px}th,td{padding:3px}th{color:#152b42;background:#ebf0f3}thead{display:table-header-group}small{font-size:7px}}
</style></head><body><header><h1>非诉网络核查候选底稿</h1><p>查询记录、证据索引与待复核事项</p></header>"""
    doc+=f'<p>账本更新时间：{e(data.get("updated_at"))}；汇总生成：{e(datetime.now().astimezone().isoformat(timespec="seconds"))}</p><div class="notice">仅为候选底稿。已核验 {result["checked_files"]} 次登记文件完整性；不证明来源真实性、检索完整性或“查无”。未经经办律师复核，不得作为正式法律结论。</div><section>{cards}</section>'
    doc+="<table><thead><tr>"+"".join(f"<th>{e(c)}</th>" for c in ["编号","主体","官网入口","查询词／条件","期间","状态","实际反馈／来源／时间","证据及哈希","人工复核"])+"</tr></thead><tbody>"+"".join(rows)+"</tbody></table><footer>保留原始文件；所有状态按实际观察登记。</footer></body></html>"
    with path.open("x",encoding="utf-8",newline="\n") as out: out.write(doc)
    return path

def main():
    a=argparse.ArgumentParser(description=__doc__);a.add_argument("--project",required=True);a.add_argument("--output",required=True)
    args=a.parse_args()
    try: print(report(ledger.project(args.project),args.output));return 0
    except (ValueError,OSError,KeyError) as err: print(f"BLOCKED: {err}",file=sys.stderr);return 2

if __name__=="__main__": raise SystemExit(main())
