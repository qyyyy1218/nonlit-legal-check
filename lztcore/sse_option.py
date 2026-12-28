"""Explicit subordinate SSE regulator query (never closes broad matrix task)."""
from pathlib import Path
from datetime import datetime,timezone
from uuid import uuid4
import hashlib,json,re
from . import quick_import as matrix
from .mcp_adapter import path_check
from . import sse_candidate as sse, matrix_auto

CHANNELS={"上海证券交易所","上交所","上交所监管措施","上海证券交易所监管措施"}
def eligible(task,subject,channel,doc):
    return not any(word in str(subject.get("role","")) for word in ("董事","监事","高级管理","高管","自然人","个人","实际控制人")) and task in doc["tasks"] and subject in doc["subjects"] and channel in doc["channels"] and task["subject"]==subject["id"] and task["channel"]==channel["id"] and task["status"]==matrix.STATUS_PENDING and matrix.canon(channel["name"]) in CHANNELS
def approve(task,subject,channel,doc,code,start,end,confirmed):
    sse.need(confirmed is True and eligible(task,subject,channel,doc),"须选待核上交所事项，并本人确认上市公司证券代码")
    sse.scope(code,start,end)
    return {"task_id":task["id"],"subject_id":subject["id"],"issuer":subject["name"],"channel":channel["name"],"stock_code":code,"start":start,"end":end,"project_source_sha256":doc["source_sha256"],"project_doc_sha256":matrix.snapshot_hash(doc),"scope":"上交所监管措施首屏","confirmed":True}
def run(root,task,subject,channel,doc,ticket,stop=lambda:False):
    root=Path(root).absolute();path_check(root,directory=True)
    sse.need(matrix.is_pinned(root) and matrix.load(root)==doc,"清单已变动")
    expected=approve(task,subject,channel,doc,ticket["stock_code"],ticket["start"],ticket["end"],ticket["confirmed"])
    sse.need(expected==ticket and not stop(),"确认票据不匹配或已停止")
    sse.need(re.fullmatch(r"R\d{5}-C\d{1,3}",task["id"]) is not None,"任务编号异常")
    lock=root/"matrix-auto.running"
    with lock.open("x",encoding="ascii") as f:f.write("SSE:"+task["id"])
    try:
        base=root/"证据";base.mkdir(exist_ok=True);path_check(base,directory=True)
        target=base/task["id"];target.mkdir(exist_ok=True);path_check(target,directory=True)
        folder=target/("sse-"+uuid4().hex);folder.mkdir();path_check(folder,directory=True)
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            b=p.chromium.launch(channel="msedge",headless=True)
            try:
                with b.new_context(locale="zh-CN",timezone_id="Asia/Shanghai",viewport={"width":1280,"height":850},accept_downloads=False) as c:
                    result=sse.capture_sse(c,ticket["stock_code"],ticket["start"],ticket["end"],folder,max_docs=0,stop=stop)
            finally:b.close()
        sse.need(result["status"] in (sse.PARTIAL,sse.STOPPED) and result["downloaded"]==0 and result["legal_conclusion"] is None,"候选结果状态不符")
        validate_capture(result,folder,ticket)
        receipt={"schema":"matrix-sse-supplement-1","ticket":ticket,"result":result,"created_at":datetime.now(timezone.utc).isoformat(),"broad_task_remains_pending":True}
        with (folder/"sse-supplement.json").open("x",encoding="utf-8") as f:json.dump(receipt,f,ensure_ascii=False,indent=2)
        return receipt,folder
    finally:
        if lock.is_file() and lock.read_text(encoding="ascii")=="SSE:"+task["id"]:lock.unlink()
def validate_capture(result,folder,ticket):
    """Independently recheck stored PDFs and source binding before registration."""
    need=sse.need
    need(result.get("status") in (sse.PARTIAL,sse.STOPPED) and result.get("downloaded")==0 and result.get("legal_conclusion") is None,"未知或非部分取证状态")
    if result["status"]==sse.STOPPED:
        need(result.get("artifacts")==[],"暂停结果含未验证证据");return
    scope=result.get("scope")
    need(isinstance(scope,dict) and scope.get("route")=="上交所监管措施" and scope.get("stock_code")==ticket["stock_code"] and scope.get("legal_conclusion") is None,"查询范围不符")
    need(all(scope.get(f"{k}_{d}")==ticket[d] for k in ("observed","requested") for d in ("start","end")),"期间不符")
    need(scope.get("page")==1 and scope.get("page_size")==25 and type(scope.get("visible_count")) is int and 1<=scope["visible_count"]<=25,"页码或记录数不符")
    obs=result.get("query_observation",{})
    need(obs.get("official_entry")==sse.ENTRY and obs.get("response_status")==200 and sse.request_matches(obs.get("response_url",""),obs.get("method"),ticket["stock_code"],ticket["start"],ticket["end"]),"官网响应不符")
    items=result.get("artifacts",[])
    need(len(items)==1 and items[0].get("kind")=="监管查询页" and items[0].get("file")=="01-query.pdf","仅允许查询页PDF")
    item=items[0];p=folder/"01-query.pdf";path_check(p.absolute())
    meta=matrix_auto.pdf_info(p)
    need(all(item.get(k)==meta[k] for k in ("file","sha256","bytes","pages")) and item.get("url")==sse.ENTRY,"证据哈希或源URL不符")
    matrix_auto.verify_print_stamp(p,item["captured_at"],sse.ENTRY)
    from pypdf import PdfReader
    text="".join(sse.clean(x.extract_text() or "") for x in PdfReader(p).pages)
    need(all(sse.clean(v) in text for v in (ticket["stock_code"],ticket["start"],ticket["end"],*sse.HEADERS)),"PDF缺少查询范围或表头")
    shot=obs.get("screenshot",{});png=folder/"01-query.png";need(shot.get("file")==png.name,"截图路径异常");path_check(png.absolute())
    need(0<png.stat().st_size<=30*1024*1024,"截图大小异常");raw=png.read_bytes();need(raw.startswith(b"\x89PNG\r\n\x1a\n") and shot.get("bytes")==len(raw) and shot.get("sha256")==hashlib.sha256(raw).hexdigest(),"截图证明不符")

def recent(root,task,subject,channel,doc):
    if not eligible(task,subject,channel,doc) or not matrix.is_pinned(root) or matrix.load(root)!=doc:return None
    parent=Path(root).absolute()/"证据"/task["id"]
    if not parent.is_dir():return None
    path_check(parent,directory=True)
    found=[]
    for folder in parent.glob("sse-*"):
        try:
            path_check(folder,directory=True);file=folder/"sse-supplement.json";path_check(file)
            if not 0<file.stat().st_size<=256*1024:continue
            r=json.loads(file.read_text(encoding="utf-8"));ticket=r["ticket"]
            if r.get("schema")!="matrix-sse-supplement-1" or r.get("broad_task_remains_pending") is not True:continue
            # Historical receipts can be read later: validate the same pinned project
            # and exact prior approval without requiring its dates to be this month.
            expected={"task_id":task["id"],"subject_id":subject["id"],"issuer":subject["name"],"channel":channel["name"],"stock_code":ticket["stock_code"],"start":ticket["start"],"end":ticket["end"],"project_source_sha256":doc["source_sha256"],"project_doc_sha256":matrix.snapshot_hash(doc),"scope":"上交所监管措施首屏","confirmed":True}
            if expected!=ticket or not re.fullmatch(r"\d{6}",ticket["stock_code"]):continue
            if sse.iso(ticket["start"])>sse.iso(ticket["end"]):continue
            validate_capture(r["result"],folder,ticket)
            found.append((r["created_at"],r,folder))
        except Exception:continue
    return max(found,key=lambda x:x[0])[1:] if found else None