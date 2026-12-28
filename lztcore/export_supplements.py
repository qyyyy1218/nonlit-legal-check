"""Export strictly validated supplemental candidates separately from automatic results.
No upgrade of task status, prior receipt or source evidence. Local-only copies.
"""
from pathlib import Path
import json
from . import quick_import as matrix
from . import matrix_auto as a


def append_supplements(root,doc,out,wb):
    from . import matrix_handoff_link as handoff, sse_option as sse
    from openpyxl.styles import Font,PatternFill,Alignment
    from openpyxl.utils import get_column_letter
    from pypdf import PdfWriter,PdfReader
    subs={x["id"]:x for x in doc["subjects"]};sites={x["id"]:x for x in doc["channels"]}
    manual_root=handoff.candidate_root(root)
    manual_available=manual_root.is_dir()
    evidence_base=root/"证据"
    if not manual_available and not evidence_base.is_dir():return {"files":0,"pages":0}
    sheet=None;writer=PdfWriter();count=pages=0
    base=out/"辅助证据-待复核"
    def copy(task,subject,channel,artifact,receipt,src,ordinal,source,scope,claimed):
        nonlocal sheet,count,pages
        a.path_check(src.absolute());a.require(a.digest(src)==artifact["sha256"],"辅助证据变化，拒绝导出")
        dest=a.archive_target(base,task,subject,channel,receipt,artifact,ordinal)
        dest.parent.mkdir(parents=True,exist_ok=True)
        with dest.open("xb") as file:file.write(src.read_bytes())
        a.require(a.digest(dest)==artifact["sha256"],"辅助证据复制异常")
        if sheet is None:
            sheet=wb.create_sheet("辅助证据-待复核")
            sheet.append(["任务编号","查询对象","核查站点","证据类型","未核范围说明","来源（本人提供或官方记录）","实际留存时间","本人申报打印日期","文件","SHA-256","页数","状态"])
        page_count=artifact["pages"]
        sheet.append([matrix.protect(v) for v in [task["id"],subject["name"],channel["name"],artifact["kind"],scope,source,receipt["finished_at"],claimed,dest.relative_to(out).as_posix(),artifact["sha256"],page_count,"辅助证据·待复核；原任务不变"]])
        writer.append(str(dest),outline_item=f'{task["id"]} {artifact["kind"]}',import_outline=False,excluded_fields=["/Annots","/AA"])
        count+=1;pages+=page_count
    for task in doc["tasks"]:
        if task["status"]!=matrix.STATUS_PENDING:continue
        subject=subs[task["subject"]];channel=sites[task["channel"]];ordinal=0
        if manual_available:
            for folder,rec in handoff.valid_receipts(root,task["id"]):
                ordinal+=1
                raw=rec["artifact"];kind="人工查询页" if raw["kind"]=="USER_PRINTED_QUERY_PAGE" else "人工提供原件"
                item=dict(raw,kind=kind,pages=rec["mechanical_checks"]["pages"])
                scope="本人提交的候选；非自动核查/非官网原件来源验证；所报期间："+str(rec["actual_period_operator_reported"])
                copy(task,subject,channel,item,{"finished_at":raw["acquired_local_at"]},folder/raw["file"],ordinal,raw["source_url_operator_reported"],scope,raw["user_reported_print_or_download_date"])
        if sse.eligible(task,subject,channel,doc) and (evidence_base/task["id"]).is_dir():
            latest=sse.recent(root,task,subject,channel,doc)
            if latest:
                rec,folder=latest;ticket=rec["ticket"]
                for item in rec["result"]["artifacts"]:
                    ordinal+=1
                    scope=f'监管措施首屏；代码{ticket["stock_code"]}，{ticket["start"]}至{ticket["end"]}；非全站或法律查无'
                    copy(task,subject,channel,item,{"finished_at":rec["created_at"]},folder/item["file"],ordinal,item["url"],scope,"")
    if sheet is not None:
        sheet.freeze_panes="D2";sheet.auto_filter.ref=sheet.dimensions
        for i,width in enumerate([20,30,24,22,64,70,30,22,58,72,10,35],1):sheet.column_dimensions[get_column_letter(i)].width=width
        for cell in sheet[1]:cell.font=Font(name="Microsoft YaHei",bold=True,color="FFFFFF");cell.fill=PatternFill("solid",fgColor="2456A6")
        for row in sheet.iter_rows(min_row=2):
            for cell in row:cell.font=Font(name="Microsoft YaHei",size=10);cell.alignment=Alignment(vertical="top",wrap_text=True)
        with (out/"辅助证据卷宗-待复核.pdf").open("xb") as f:writer.write(f)
        a.require(len(PdfReader(out/"辅助证据卷宗-待复核.pdf").pages)==pages,"辅助卷宗页数异常")
    writer.close()
    return {"files":count,"pages":pages}
