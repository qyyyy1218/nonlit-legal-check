"""Opt-in automatic public disclosure capture, never a legal clearance.
The CNINFO adapter submits the normal website form, verifies its observed
response, prints the query result and downloads original public PDF files.
No invented endpoints, credentials, CAPTCHA solving, or access-control bypass.
"""
from __future__ import annotations
from datetime import date,datetime,timezone,timedelta
import hashlib
import html
import io
import json
from pathlib import Path
import re
import time
from urllib.parse import parse_qs,urlsplit
from uuid import uuid4
from . import quick_import as matrix
from .mcp_adapter import path_check

ENTRY="https://www.cninfo.com.cn/new/commonUrl?url=disclosure%2Flist%2Fsearch"
FORM_RESPONSE="https://www.cninfo.com.cn/new/hisAnnouncement/query"
PDF_HOST="https://static.cninfo.com.cn/"
SZSE_ENTRY="https://www.szse.cn/disclosure/listed/notice/index.html"
ROUTE_NAMES={"巨潮资讯网":"CNINFO_TITLE","深圳证券交易所":"SZSE_TITLE","深交所":"SZSE_TITLE"}
MAX_PDF=30*1024*1024
MAX_DOCS=30
MAX_BATCH=60
STATUS_CAPTURED="已取证 · 待复核"
STATUS_PARTIAL="部分取证 · 待复核"
STATUS_STOPPED="暂停 · 待处理"
STATUS_EMPTY="已留存查询页 · 待复核"

class Stop(RuntimeError):pass
def require(ok,msg):
    if not ok:raise Stop(msg)
def utc():return datetime.now(timezone.utc).isoformat(timespec="seconds")
def supported(name):return ROUTE_NAMES.get(matrix.canon(name))
def clean_title(raw):return html.unescape(re.sub(r"<[^>]*>","",str(raw))).strip()
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def pdf_info(p):
    from pypdf import PdfReader
    require(p.stat().st_size<=MAX_PDF and p.stat().st_size>100,"PDF 文件大小超限或异常")
    with p.open("rb") as f:
        require(f.read(5)==b"%PDF-","返回内容不是 PDF")
        f.seek(max(0,p.stat().st_size-2048));require(b"%%EOF" in f.read(),"PDF 文件不完整")
    r=PdfReader(p,strict=False)
    require(not r.is_encrypted and 0<len(r.pages)<=1000,"PDF 加密或页数异常")
    return {"file":p.name,"sha256":digest(p),"bytes":p.stat().st_size,"pages":len(r.pages)}
def compact(text):
    return "".join(str(text).split())

# Presentation-only CSS, confined to the existing site's rendered table. No
# returned titles are inserted into the page; the actual DOM and PDF must agree.
CN_PRINT_CSS = """@media print {
  .el-table__body-wrapper, .el-table__header-wrapper, .el-table {overflow:visible !important; height:auto !important; max-height:none !important;}
  table.el-table__body, table.el-table__header {width:100% !important; table-layout:fixed !important;}
  table.el-table__body tr, table.el-table__header tr {break-inside:avoid !important; page-break-inside:avoid !important;}
  table.el-table__body td:nth-child(3), table.el-table__body td:nth-child(3) .cell,
  table.el-table__body td:nth-child(3) .ahover, table.el-table__body td:nth-child(3) a {
    white-space:normal !important; overflow:visible !important; text-overflow:clip !important;
    height:auto !important; max-height:none !important; max-width:none !important; width:auto !important;
    overflow-wrap:anywhere !important; word-break:break-word !important; -webkit-line-clamp:unset !important;
    display:block !important;
  }
}"""
SZ_PRINT_CSS = """@media print {
  table.table tr {break-inside:avoid !important; page-break-inside:avoid !important;}
  table.table td.text-title-td, table.table .text-title-box, table.table .annon-title-link,
  table.table td.text-title-td .title-text {
    white-space:normal !important; overflow:visible !important; text-overflow:clip !important;
    height:auto !important; max-height:none !important; max-width:none !important; width:auto !important;
    overflow-wrap:anywhere !important; word-break:break-word !important; -webkit-line-clamp:unset !important;
    display:block !important; float:none !important;
  }
}"""
SZ_EMPTY_TEXT="\u6ca1\u6709\u7b26\u5408\u6761\u4ef6\u7684\u516c\u544a\u3002"
CN_EMPTY_TEXT="\u6682\u65e0\u6570\u636e"

def response_titles(rows,key):
    titles=[clean_title(row.get(key,"")) for row in rows]
    require(all(compact(title) for title in titles),"\u516c\u544a\u6807\u9898\u4e3a\u7a7a")
    return titles

def bind_sz_title(full,name,shown):
    """SZSE's response prepends its company short name; UI uses two cells."""
    full,name,shown=map(compact,(full,name,shown))
    if name and full.startswith(name+"\uff1a") and full[len(name)+1:]==shown:return shown
    if name and full.startswith(name+":") and full[len(name)+1:]==shown:return shown
    if full==shown:return shown
    return None

def wait_rendered_titles(page,route,titles,timeout=12):
    """Bind every rendered row to the ordered response. Never use hidden API text."""
    deadline=time.monotonic()+timeout
    while time.monotonic()<deadline:
        if route=="cn":
            hits=page.locator("table.el-table__body:visible td:nth-child(3) .ahover a:visible").all_inner_texts()
            if len(hits)==len(titles) and all(compact(x)==compact(y) for x,y in zip(hits,titles)):
                return [compact(x) for x in hits]
        else:
            rows=page.locator("table.table:visible tr:has(td.text-title-td)")
            if rows.count()==len(titles):
                got=[]
                for i,full in enumerate(titles):
                    row=rows.nth(i);name=row.locator("td.title-name a:visible");title=row.locator("td.text-title-td .title-text:visible")
                    if name.count()!=1 or title.count()!=1:break
                    bound=bind_sz_title(full,name.inner_text(),title.inner_text())
                    if not bound:break
                    got.append(bound)
                if len(got)==len(titles):return got
        page.wait_for_timeout(200)
    raise Stop("\u5b98\u65b9\u9875\u9762\u516c\u544a\u884c\u4e0e\u8fd4\u56de\u8bb0\u5f55\u4e0d\u5b8c\u5168\u4e00\u81f4\uff0c\u505c\u6b62\u6253\u5370")

def wait_empty_state(page,route):
    label=CN_EMPTY_TEXT if route=="cn" else SZ_EMPTY_TEXT
    page.get_by_text(label,exact=True).first.wait_for(state="visible",timeout=12000)
    selector="table.el-table__body:visible td:nth-child(3) .ahover a:visible" if route=="cn" else "table.table:visible td.text-title-td .title-text:visible"
    require(page.locator(selector).count()==0,"\u7a7a\u7ed3\u679c\u9875\u9762\u4ecd\u6709\u516c\u544a\u884c")
    return label

def verify_printed_titles(text,titles):
    # Ordered consumption, including duplicates: one title occurrence cannot
    # substantiate multiple returned rows. No partial or fuzzy title matches.
    offset=0
    for title in titles:
        title=compact(title);idx=text.find(title,offset)
        require(bool(title) and idx>=0,"\u6253\u5370PDF\u672a\u5305\u542b\u5f53\u524d\u9875\u5168\u90e8\u8fd4\u56de\u516c\u544a\u6807\u9898")
        offset=idx+len(title)

def print_query_page(page,path,route=None):
    # Browser-rendered print, not reconstructed HTML. Timestamp and URL are
    # visibly repeated on every printed page; original downloads stay untouched.
    if route in ("cn","sz"):
        page.add_style_tag(content=CN_PRINT_CSS if route=="cn" else SZ_PRINT_CSS)
    stamp=datetime.now().astimezone().isoformat(sep=" ",timespec="seconds")
    url=page.url
    header=f'<div style="font:9px Arial,sans-serif;width:100%;padding:0 12px;color:#333">取证时间 / Captured: {html.escape(stamp)}</div>'
    footer=f'<div style="font:8px Arial,sans-serif;width:100%;padding:0 12px;color:#333;display:flex;justify-content:space-between"><span>来源 / Source: {html.escape(url)}</span><span><span class="pageNumber"></span>/<span class="totalPages"></span></span></div>'
    page.pdf(path=str(path),format="A4",print_background=True,display_header_footer=True,
             header_template=header,footer_template=footer,margin={"top":"15mm","bottom":"17mm","left":"6mm","right":"6mm"})
    verify_print_stamp(path,stamp,url)
    return stamp
def verify_print_stamp(path,stamp,url):
    from pypdf import PdfReader
    parsed=datetime.fromisoformat(stamp);require(parsed.tzinfo is not None,"打印取证时间缺时区")
    for page in PdfReader(path).pages:
        txt="".join((page.extract_text() or "").split())
        require("".join(stamp.split()) in txt and "".join(url.split()) in txt,"查询页PDF缺实际取证时间或来源网址")

def period(raw,anchor):
    anchor=date.fromisoformat(anchor) if isinstance(anchor,str) else anchor
    raw=str(raw).strip()
    years={"最近一年":1,"近一年":1,"最近1年":1,"最近三年":3,"近三年":3,"最近3年":3}
    if raw in years:
        try:start=anchor.replace(year=anchor.year-years[raw])
        except ValueError:start=anchor.replace(year=anchor.year-years[raw],day=28)
        return start.isoformat(),anchor.isoformat()
    pattern=r"(\d{4}(?:[-/.]\d{1,2}[-/.]\d{1,2}|年\d{1,2}月\d{1,2}日))\s*(?:至|~|～|—|–)\s*(\d{4}(?:[-/.]\d{1,2}[-/.]\d{1,2}|年\d{1,2}月\d{1,2}日))"
    m=re.fullmatch(pattern,raw) or re.fullmatch(r"始[：:]\s*(\d{4}[-/.]\d{1,2}[-/.]\d{1,2})\s*[；;]\s*止[：:]\s*(\d{4}[-/.]\d{1,2}[-/.]\d{1,2})",raw)
    require(m is not None,"核查期间缺失或含糊，需确认明确起止日期")
    def parse(v):
        nums=map(int,re.findall(r"\d+",v))
        return date(*nums)
    a,b=map(parse,m.groups());require(a<=b<=anchor,"核查期间倒置或晚于查询基准日")
    return a.isoformat(),b.isoformat()

def response_matches(resp,term,start,end):
    if resp.url!=FORM_RESPONSE or resp.request.method!="POST":return False
    q=parse_qs(resp.request.post_data or "")
    return q.get("searchkey")==[term] and q.get("seDate")==[start+"~"+end] and q.get("pageNum")==["1"]

def pdf_url(adjunct):
    require(isinstance(adjunct,str) and re.fullmatch(r"finalpage/\d{4}-\d{2}-\d{2}/\d+\.PDF",adjunct,re.I),"原件地址不是已验证的官方公告路径")
    return PDF_HOST+adjunct

def capture_cninfo(context,term,start,end,folder,max_docs=MAX_DOCS,stop=lambda:False):
    from pypdf import PdfReader
    p=context.new_page()
    artifacts=[];docs=[];notes=[]
    try:
        r=p.goto(ENTRY,wait_until="domcontentloaded",timeout=30000)
        require(r is not None and r.status==200 and urlsplit(p.url).hostname=="www.cninfo.com.cn","公告查询入口受限或不可用")
        keyword=p.get_by_placeholder("标题关键字",exact=True)
        keyword.wait_for(state="visible",timeout=12000)
        a=p.get_by_placeholder("开始日期",exact=True);z=p.get_by_placeholder("结束日期",exact=True)
        keyword.fill(term);a.fill(start);z.fill(end);z.press("Enter");keyword.click()
        require(a.input_value()==start and z.input_value()==end,"日期未正确填入，停止")
        with p.expect_response(lambda resp:response_matches(resp,term,start,end),timeout=25000) as observed:
            p.get_by_role("button",name="查询",exact=True).click()
        response=observed.value
        require(response.status==200,"查询受限或失败，停止，不判查无")
        data=response.json()
        rows=data.get("announcements")
        if rows is None and data.get("totalAnnouncement")==0:rows=[]
        total=data.get("totalAnnouncement")
        require(type(total) is int and total>=0 and isinstance(rows,list) and len(rows)<=30 and total>=len(rows) and bool(rows)==bool(total),"公告响应记录与数量矛盾或格式异常")
        titles=response_titles(rows,"announcementTitle")
        rendered=wait_rendered_titles(p,"cn",titles) if rows else []
        empty=wait_empty_state(p,"cn") if not rows else None
        require(a.input_value()==start and z.input_value()==end,"查询后期间变化")
        printed=folder/"01-查询结果页.pdf"
        stamp=print_query_page(p,printed,"cn")
        info=pdf_info(printed)
        rd=PdfReader(printed)
        txt="".join("".join((page.extract_text() or "").split()) for page in rd.pages)
        require("".join(term.split()) in txt and start in txt and end in txt,"打印PDF缺实际关键词/期间，不能登记")
        if rows:verify_printed_titles(txt,rendered)
        else:require(compact(empty) in txt,"打印PDF未保留空结果状态")
        info.update(kind="查询页",url=p.url,title="公告标题搜索结果（仅当前页）",captured_at=stamp)
        artifacts.append(info)
        if total>len(rows):notes.append(f"结果共{total}条，当前页{len(rows)}条；尚有未取证分页")
        for row in rows:
            if stop():notes.append("用户停止");break
            if len(docs)>=max_docs:notes.append("达到单次原件下载上限");break
            title=clean_title(row.get("announcementTitle",""))
            # Exact keyword only; fuzzy/mismatched titles remain unresolved.
            if "".join(term.split()) not in "".join(title.split()):
                notes.append("至少一条响应标题未包含完整查询词，未登记其原件");continue
            uid=str(row.get("announcementId",""));require(re.fullmatch(r"\d{5,20}",uid) is not None,"公告ID异常")
            url=pdf_url(row.get("adjunctUrl"))
            # This URL is a public PDF link returned by the normal form. Do
            # not follow redirects or try alternative paths after refusal.
            res=context.request.get(url,timeout=25000,max_redirects=0)
            try:
                require(res.status==200,"原件下载受限或失败，停止该站点任务")
                raw=res.body()
                require(100<len(raw)<=MAX_PDF and raw.startswith(b"%PDF-"),"原件不是符合限制的PDF")
                dest=folder/("原件-"+uid+".pdf")
                with dest.open("xb") as f:f.write(raw)
                meta=pdf_info(dest);meta.update(kind="公告原件",url=url,title=title,announcement_id=uid)
                docs.append(meta);artifacts.append(meta)
            finally:res.dispose()
            time.sleep(.25)
        status=STATUS_EMPTY if total==0 else STATUS_CAPTURED if not notes and len(docs)==total else STATUS_PARTIAL
        return {"status":status,"scope":"巨潮资讯网公告标题包含完整查询词；仅当前页，不等于正文全文、曾用名、其他网站或法律查无",
                "total":total,"downloaded":len(docs),"notes":notes,"artifacts":artifacts}
    except BaseException as e:
        if isinstance(e,(KeyboardInterrupt,SystemExit)):raise
        # Retain valid captured artifacts even when a later download stops.
        return {"status":STATUS_PARTIAL if artifacts else STATUS_STOPPED,
           "scope":"巨潮资讯网公告标题搜索（有限范围）","total":None,"downloaded":len(docs),
           "notes":[str(e) if isinstance(e,Stop) else "浏览器或官网操作未完成："+type(e).__name__],"artifacts":artifacts,"site_stop":True}
    finally:p.close()

def szse_matches(resp,term,start,end):
    u=urlsplit(resp.url)
    if u.scheme!="https" or u.netloc!="www.szse.cn" or u.path!="/api/disc/announcement/annList" or resp.request.method!="POST":return False
    try:params=json.loads(resp.request.post_data or "{}")
    except ValueError:return False
    return params.get("searchKey")==[term] and params.get("seDate")==[start,end] and params.get("pageNum")==1
def szse_pdf_url(path):
    require(isinstance(path,str) and re.fullmatch(r"/disc/disk\d{2}/finalpage/\d{4}-\d{2}-\d{2}/[0-9a-f-]{36}\.PDF",path,re.I),"原件地址不是已验证的深交所公告路径")
    return "https://disc.static.szse.cn"+path
def capture_szse(context,term,start,end,folder,max_docs=MAX_DOCS,stop=lambda:False):
    from pypdf import PdfReader
    p=context.new_page();artifacts=[];docs=[];notes=[];total=None
    scope="深圳证券交易所上市公司公告关键词查询；仅当前页，不代表纪律处分全量核查、正文全文、曾用名或法律查无"
    try:
        r=p.goto(SZSE_ENTRY,wait_until="domcontentloaded",timeout=30000)
        require(r is not None and r.status==200 and urlsplit(p.url).hostname=="www.szse.cn","深交所查询入口受限或不可用")
        keyword=p.locator("#input_code");keyword.wait_for(state="visible",timeout=12000)
        keyword.fill(term);a=p.locator(".input-left");z=p.locator(".input-right");a.fill(start);z.fill(end);z.press("Tab")
        require(a.input_value()==start and z.input_value()==end,"日期未正确填入")
        with p.expect_response(lambda r:szse_matches(r,term,start,end),timeout=25000) as observed:p.locator("#query-btn").click()
        response=observed.value;require(response.status==200,"深交所查询受限或失败")
        payload=response.json();total=payload.get("announceCount");rows=payload.get("data")
        if rows is None and total==0:rows=[]
        require(type(total) is int and total>=0 and isinstance(rows,list) and len(rows)<=50 and total>=len(rows) and bool(rows)==bool(total),"深交所公告响应记录与数量矛盾或格式异常")
        titles=response_titles(rows,"title")
        require(not rows or compact(term) in compact(titles[0]),"标题未包含实际查询词")
        rendered=wait_rendered_titles(p,"sz",titles) if rows else []
        empty=wait_empty_state(p,"sz") if not rows else None
        require(a.input_value()==start and z.input_value()==end,"查询后期间变化")
        printed=folder/"01-查询结果页.pdf";stamp=print_query_page(p,printed,"sz")
        info=pdf_info(printed);rd=PdfReader(printed);txt="".join("".join((page.extract_text() or "").split()) for page in rd.pages)
        require("".join(term.split()) in txt and start in txt and end in txt,"打印PDF缺实际关键词/日期，不能登记")
        if rows:verify_printed_titles(txt,rendered)
        else:require(compact(empty) in txt,"打印PDF未保留空结果状态")
        info.update(kind="查询页",url=p.url,title="深交所公告关键词搜索结果（仅当前页）",captured_at=stamp);artifacts.append(info)
        if total>len(rows):notes.append(f"结果共{total}条，当前页{len(rows)}条；尚有未取证分页")
        for row in rows:
            if stop():notes.append("用户停止");break
            if len(docs)>=max_docs:notes.append("达到单次原件下载上限");break
            title=clean_title(row.get("title",""))
            if "".join(term.split()) not in "".join(title.split()):notes.append("至少一条标题未包含完整查询词，未登记其原件");continue
            uid=str(row.get("annId",""));require(re.fullmatch(r"\d{5,20}",uid) is not None,"公告ID异常")
            url=szse_pdf_url(row.get("attachPath"));res=context.request.get(url,timeout=25000,max_redirects=0)
            try:
                require(res.status==200,"原件下载受限或失败")
                raw=res.body();require(100<len(raw)<=MAX_PDF and raw.startswith(b"%PDF-"),"原件不是符合限制的PDF")
                dest=folder/("原件-"+uid+".pdf")
                with dest.open("xb") as f:f.write(raw)
                meta=pdf_info(dest);meta.update(kind="公告原件",url=url,title=title,announcement_id=uid)
                docs.append(meta);artifacts.append(meta)
            finally:res.dispose()
            time.sleep(.25)
        status=STATUS_EMPTY if total==0 else STATUS_CAPTURED if not notes and len(docs)==total else STATUS_PARTIAL
        return {"status":status,"scope":scope,"total":total,"downloaded":len(docs),"notes":notes,"artifacts":artifacts}
    except Exception as e:
        return {"status":STATUS_PARTIAL if artifacts else STATUS_STOPPED,"scope":scope,"total":total,"downloaded":len(docs),
                "notes":[str(e) if isinstance(e,Stop) else "浏览器或官网操作未完成："+type(e).__name__],"artifacts":artifacts,"site_stop":True}
    finally:p.close()

def pending_for(doc):
    subjects={x["id"]:x for x in doc["subjects"]}
    sites={x["id"]:x for x in doc["channels"]}
    return [(t,subjects[t["subject"]],sites[t["channel"]]) for t in doc["tasks"] if t["status"]==matrix.STATUS_PENDING and supported(sites[t["channel"]]["name"])]
def run_once(root,task,subject,channel,anchor,context,stop=lambda:False,max_docs=MAX_DOCS,doc=None):
    root=Path(root).absolute();path_check(root,directory=True)
    require(re.fullmatch(r"R\d{5}-C\d{1,3}",task["id"]) is not None,"任务编号异常")
    if doc is None:
        doc=matrix.load(root);require(matrix.is_pinned(root),"旧清单请从原Excel重新导入后再自动核查")
        require(task in doc["tasks"] and subject in doc["subjects"] and channel in doc["channels"],"清单项目绑定不一致")
    require(not stop(),"用户已停止")
    require(task["subject"]==subject["id"] and task["channel"]==channel["id"],"清单任务绑定不一致")
    route=supported(channel["name"])
    require(task["status"]==matrix.STATUS_PENDING and route in ("CNINFO_TITLE","SZSE_TITLE"),"非已接入待核任务")
    parent=root/"证据"
    if not parent.exists():parent.mkdir(exist_ok=False)
    path_check(parent,directory=True)
    tdir=parent/task["id"];tdir.mkdir(exist_ok=True);path_check(tdir,directory=True)
    folder=tdir/("run-"+uuid4().hex);folder.mkdir(exist_ok=False)
    receipt={"schema":"matrix-capture-1","task_id":task["id"],"subject":subject["name"],"period_raw":subject["period"],
        "channel":channel["name"],"project_source_sha256":doc["source_sha256"],"project_doc_sha256":matrix.snapshot_hash(doc),"started_at":utc(),"source_row":task["row"],"source_column":task["column"],"anchor":anchor}
    try:
        start,end=period(subject["period"],anchor)
        receipt.update(start=start,end=end,query=subject["name"],source=ENTRY if route=="CNINFO_TITLE" else SZSE_ENTRY,search_mode="公告标题关键词" if route=="CNINFO_TITLE" else "上市公司公告关键词")
        require(isinstance(subject["name"],str) and 1<=len(subject["name"])<=120 and not any(ord(x)<32 for x in subject["name"]),"查询对象异常")
        if stop():raise Stop("用户停止")
        capture=capture_cninfo if route=="CNINFO_TITLE" else capture_szse
        result=capture(context,subject["name"],start,end,folder,max_docs,stop)
    except (Stop,ValueError) as e:
        result={"status":STATUS_STOPPED,"notes":[str(e)],"artifacts":[],"total":None,"downloaded":0,"scope":"未完成"}
    receipt.update(result);receipt["finished_at"]=utc()
    with (folder/"receipt.json").open("x",encoding="utf-8") as f:json.dump(receipt,f,ensure_ascii=False,indent=2)
    return receipt,folder

def check_receipt(r,folder,t,a,c,doc):
    require(r.get("project_source_sha256")==doc["source_sha256"] and r.get("project_doc_sha256")==matrix.snapshot_hash(doc) and
        r.get("subject")==a["name"] and r.get("period_raw")==a["period"] and r.get("channel")==c["name"] and
        r.get("source_row")==t["row"] and r.get("source_column")==t["column"],"证据与当前清单不一致")
    route=supported(c["name"]);require(route in ("CNINFO_TITLE","SZSE_TITLE"),"未接入渠道回执")
    expected=ENTRY if route=="CNINFO_TITLE" else SZSE_ENTRY
    status=r.get("status");items=r.get("artifacts")
    require(status in (STATUS_CAPTURED,STATUS_PARTIAL,STATUS_STOPPED,STATUS_EMPTY) and isinstance(items,list) and len(items)<=MAX_DOCS+1,"回执状态异常")
    require(isinstance(r.get("notes"),list) and type(r.get("downloaded")) is int and r["downloaded"]>=0,"回执数量异常")
    start_time=datetime.fromisoformat(r["started_at"]);finish_time=datetime.fromisoformat(r["finished_at"])
    require(start_time.tzinfo is not None and finish_time.tzinfo is not None and finish_time>=start_time,"回执时间异常")
    queries=0;docs=0;seen=set()
    if "query" in r:
        start,end=period(a["period"],r["anchor"])
        require(r["query"]==a["name"] and r.get("start")==start and r.get("end")==end and r.get("source")==expected,"回执查询条件异常")
    elif status!=STATUS_STOPPED:raise Stop("缺实际查询条件")
    for item in items:
        name=item["file"];require(Path(name).name==name and name not in seen,"文件重复或异常")
        seen.add(name);fp=folder/name;path_check(fp.absolute());meta=pdf_info(fp)
        require(all(meta[k]==item[k] for k in ("file","sha256","bytes","pages")),"证据文件或元数据变化")
        url=item["url"]
        if item["kind"]=="查询页":
            require(url==expected,"查询页来源异常");verify_print_stamp(fp,item["captured_at"],url);queries+=1
        elif item["kind"]=="公告原件":
            parsed=urlsplit(url)
            require(url==(pdf_url(parsed.path.lstrip("/")) if route=="CNINFO_TITLE" else szse_pdf_url(parsed.path)),"原件来源异常");docs+=1
        else:raise Stop("未知证据类型")
    total=r.get("total")
    require(docs==r["downloaded"] and (total is None or type(total) is int and total>=docs),"证据数量与公告响应不一致")
    if status==STATUS_CAPTURED:require(queries==1 and type(total) is int and total>0 and docs==total and not r["notes"],"完整取证状态不符")
    elif status==STATUS_PARTIAL:require(queries==1 and bool(items),"部分取证缺实际查询页")
    elif status==STATUS_EMPTY:require(queries==1 and docs==0 and total==0,"空态必须有实际查询页")
    else:require(not items and docs==0,"暂停状态不应登记为已取证")


def receipts(root,only_id=None):
    root=Path(root)
    result={}
    try:doc=matrix.load(root)
    except Exception:return result
    tasks={t["id"]:t for t in doc["tasks"]};subjects={s["id"]:s for s in doc["subjects"]};channels={s["id"]:s for s in doc["channels"]}
    parent=root/"证据"
    if not parent.is_dir():return result
    try:path_check(parent.absolute(),directory=True)
    except Exception:return result
    for taskdir in ((parent/only_id,) if only_id else parent.iterdir()):
        if not re.fullmatch(r"R\d{5}-C\d{1,3}",taskdir.name):continue
        try:path_check(taskdir.absolute(),directory=True)
        except Exception:continue
        for folder in taskdir.iterdir():
            f=folder/"receipt.json"
            try:
                path_check(folder.absolute(),directory=True);path_check(f.absolute())
                r=json.loads(f.read_text(encoding="utf-8"))
                require(r["schema"]=="matrix-capture-1" and r["task_id"]==taskdir.name and r["task_id"] in tasks,"invalid receipt")
                t=tasks[r["task_id"]];a=subjects[t["subject"]];c=channels[t["channel"]]
                check_receipt(r,folder,t,a,c,doc)
                old=result.get(r["task_id"])
                if old is None or r["finished_at"]>old[0]["finished_at"]:result[r["task_id"]]=(r,folder)
            except Exception:continue
    return result

# Explicitly retry only local print/visible-result validation failures. Never
# silently retry rejected authorization, login, site access or invalid dates.
RETRYABLE_LOCAL_NOTES=frozenset((
    "打印PDF未包含当前页全部返回公告标题",
    "打印PDF缺实际关键词/期间，不能登记",
    "打印PDF缺实际关键词/日期，不能登记",
    "打印PDF未包含明确空态",
    "空结果页面尚未确认",
    "查询页PDF缺实际取证时间或来源网址",
))
def retryable_stopped(receipt):
    return (receipt.get("status")==STATUS_STOPPED
            and receipt.get("downloaded")==0 and receipt.get("artifacts")==[]
            and "query" in receipt and bool(receipt.get("notes"))
            and all(n in RETRYABLE_LOCAL_NOTES for n in receipt["notes"]))

def batch_tasks(doc, existing, retry=False):
    return [v for v in pending_for(doc)
            if (retry and v[0]["id"] in existing and retryable_stopped(existing[v[0]["id"]][0]))
            or (not retry and v[0]["id"] not in existing)]

def _run_batch(root,doc,anchor,progress=lambda *_:None,stop=lambda:False,retry=False):
    from playwright.sync_api import sync_playwright
    from pypdf import PdfReader
    # Refuse a stale project snapshot instead of silently altering the scope.
    require(matrix.load(root)==doc and matrix.is_pinned(root),"本机清单已变更或旧项目未固定，重新从Excel导入")
    existing=receipts(root)
    tasks=batch_tasks(doc,existing,retry=retry)[:MAX_BATCH]
    if not tasks:return 0
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel="msedge",headless=True)
        context=browser.new_context(accept_downloads=True)
        try:
            halted=set();processed=0
            for i,(t,s,c) in enumerate(tasks,1):
                if stop():break
                if supported(c["name"]) in halted:continue
                progress(i,len(tasks),t["id"],"正在核查")
                r,_=run_once(root,t,s,c,anchor,context,stop,doc=doc)
                processed+=1;progress(i,len(tasks),t["id"],r["status"])
                if r.get("site_stop") or r["status"]==STATUS_STOPPED and "query" in r:halted.add(supported(c["name"]))
                time.sleep(.5)
            return processed
        finally:context.close();browser.close()

def run_batch(root,doc,anchor,progress=lambda *_:None,stop=lambda:False,retry=False):
    root=Path(root).absolute();path_check(root,directory=True)
    require(matrix.is_pinned(root),"旧清单请重新导入原Excel后再自动核查")
    lock=root/"matrix-auto.running"
    token=uuid4().hex
    try:
        with lock.open("x",encoding="ascii") as f:f.write(token)
    except FileExistsError:raise Stop("此项目已有运行中的核查，或上次未正常结束；请先确认没有其他进程") from None
    try:return _run_batch(root,doc,anchor,progress,stop,retry=retry)
    finally:
        if lock.is_file() and lock.read_text(encoding="ascii")==token:lock.unlink()


def archive_component(value, limit):
    """Local, human-readable Windows path component; source values remain in index."""
    value=re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", str(value)).strip(" .")
    result=""; used=0
    for char in value:
        size=len(char.encode("utf-16-le",errors="surrogatepass"))//2
        if used+size>limit:break
        result+=char;used+=size
    result=result.rstrip(" .") or "未命名"
    if re.fullmatch(r"(?i:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?",result):result="_"+result
    return result


def archive_date(artifact,receipt):
    # Actual printed time for query pages, receipt completion for other originals.
    value=artifact.get("captured_at") or receipt["finished_at"]
    dt=datetime.fromisoformat(value.replace("Z","+00:00"))
    require(dt.tzinfo is not None,"取证时间缺少时区，拒绝生成证据名称")
    return dt.astimezone(timezone(timedelta(hours=8))).strftime("%Y%m%d")


def archive_target(out,task,subject,channel,receipt,artifact,ordinal):
    """Sorted subject folders, stable task/sequence, site, evidence kind and real date.
    Shorten only display labels if a deep project location approaches Explorer limits.
    Original filenames and bytes remain untouched in the pinned evidence directory.
    """
    tid=archive_component(task["id"],32)
    sid=archive_component(subject["id"],24)
    kind=archive_component(artifact["kind"],10)
    stamp=archive_date(artifact,receipt)
    for nlen,slen in ((42,32),(26,24),(16,16),(8,8),(4,4)):
        dest=out/"证据原件"/(sid+"-"+archive_component(subject["name"],nlen))/(f"{tid}-{ordinal:02d}-"+archive_component(channel["name"],slen)+f"-{kind}-{stamp}.pdf")
        if len(str(dest.absolute()).encode("utf-16-le",errors="surrogatepass"))//2<=248:return dest
    # Deep custom locations still have an unambiguous short path, with full name/site/date in index.
    return out/"证据原件"/(f"{tid}-{ordinal:02d}-{kind}-{stamp}.pdf")


def export_workpaper(root,doc):
    from openpyxl import Workbook
    from openpyxl.styles import Font, Alignment, PatternFill
    from openpyxl.utils import get_column_letter
    from pypdf import PdfWriter
    root=Path(root).absolute();path_check(root,directory=True)
    require(matrix.load(root)==doc,"项目已变化，重新打开后导出")
    require(not (root/"matrix-auto.running").exists(),"正在核查，请结束本轮后导出")
    rr=receipts(root);out=root/("网核底稿-"+datetime.now().strftime("%Y%m%d-%H%M%S")+"-"+uuid4().hex[:6]);out.mkdir(exist_ok=False)
    wb=Workbook();mx=wb.active;mx.title="核查矩阵"
    dense=len(doc["subjects"])*len(doc["channels"])<=100000
    mx.append(["查询对象","身份/职务","原表核查期间",*[matrix.protect(x["name"]) for x in doc["channels"]]] if dense else ["规模较大的长表：请以核查清单及证据索引为准，未生成稠密矩阵。"])
    combos={}
    for task in doc["tasks"]:
        combos.setdefault((task["subject"],task["channel"]),[]).append(task)
    for subj in doc["subjects"] if dense else ():
        line=[subj["name"],subj["role"],subj["period"]]
        for site in doc["channels"]:
            cells=[]
            for task in combos.get((subj["id"],site["id"]),[]):
                observation=rr.get(task["id"])
                if observation:
                    rec,_=observation;cells.append(rec["status"]+f"（{len(rec['artifacts'])}份证据）")
                else:cells.append(matrix.display_status(task["status"]))
            line.append("；".join(cells) if cells else "原表未列")
        mx.append([matrix.protect(x) for x in line])
    ws=wb.create_sheet("核查清单")
    ws.append(["查询对象","身份/职务","原表核查期间","核查网站","核查进度","实际查询开始","实际查询结束","查询时间(UTC)","实际范围与限制","证据件数","源表行","源表列"])
    ei=wb.create_sheet("证据索引");ei.append(["任务编号","查询对象","网站","证据类型","公告/查询页标题","来源网址","证据文件","SHA-256","页数","证据时间(UTC)"])
    subs={x["id"]:x for x in doc["subjects"]};sites={x["id"]:x for x in doc["channels"]}
    merged=PdfWriter();count=0;page_total=0
    for t in doc["tasks"]:
        a=subs[t["subject"]];c=sites[t["channel"]];observed=rr.get(t["id"])
        if observed:
            r,folder=observed
            ws.append([matrix.protect(v) for v in [a["name"],a["role"],a["period"],c["name"],r["status"],r.get("start",""),r.get("end",""),r["finished_at"],r["scope"]+"；"+"；".join(r.get("notes",[])),len(r["artifacts"]),t["row"],t["column"]]])
            for ordinal,artifact in enumerate(r["artifacts"],1):
                dest=archive_target(out,t,a,c,r,artifact,ordinal);dest.parent.mkdir(parents=True,exist_ok=True)
                src=folder/artifact["file"];path_check(src.absolute());require(digest(src)==artifact["sha256"],"证据变化，拒绝导出")
                with dest.open("xb") as w:w.write(src.read_bytes())
                require(digest(dest)==artifact["sha256"],"证据复制异常")
                ei.append([matrix.protect(v) for v in [t["id"],a["name"],c["name"],artifact["kind"],artifact["title"],artifact["url"],dest.relative_to(out).as_posix(),artifact["sha256"],artifact["pages"],r["finished_at"]]])
                merged.append(str(dest),outline_item=f'{t["id"]} {artifact["kind"]} {artifact["title"][:48]}',import_outline=False,excluded_fields=["/Annots","/AA"])
                count+=1;page_total+=artifact["pages"]
        else:
            status=t["status"]
            reason={matrix.STATUS_NA:"本人确认无需核查（原表排除标记）",matrix.STATUS_MARKER:"原表排除标记待本人确认",matrix.STATUS_ANNOTATED:"原表已有记录，仍待复核"}.get(status,"尚未核查" if supported(c["name"]) else "站点自动适配尚未完成；仍待核查")
            ws.append([matrix.protect(v) for v in [a["name"],a["role"],a["period"],c["name"],matrix.display_status(status),"","","",reason,0,t["row"],t["column"]]])
    guide=wb.create_sheet("使用说明")
    guide.append(["核查底稿 · 仍需经办及复核律师确认"])
    guide.append(["公告搜索结果仅为已实际执行的有限范围，不能代替法律结论；空白、排除标记、登录或访问失败均不得作查无。"])
    guide.append(["证据原件按查询对象、任务编号、序号、站点、证据类型及取证日期归档；文件保持原始字节。合并卷宗用于阅读，见证据索引中逐文件哈希与来源。"])
    guide.append(["编制人","","复核人","","日期",""])
    for sh,widths in ((mx,[30,34,23,*[24 for _ in doc["channels"]]] if dense else [100]),(ws,[30,33,20,27,23,16,16,28,70,12,12,12]),(ei,[18,30,25,16,60,75,45,72,12,28]),(guide,[110,24,24,24,24,24])):
        sh.freeze_panes="D2" if sh is mx else "A2"
        if sh is not guide:sh.auto_filter.ref=sh.dimensions
        for i,width in enumerate(widths,1):sh.column_dimensions[get_column_letter(i)].width=width
        for cell in sh[1]:
            cell.font=Font(name="Microsoft YaHei",bold=True,color="FFFFFF");cell.fill=PatternFill("solid",fgColor="2456A6")
        for row in sh.iter_rows(min_row=2):
            for cell in row:
                cell.font=Font(name="Microsoft YaHei",size=10);cell.alignment=Alignment(vertical="top",wrap_text=True)
    from .export_supplements import append_supplements
    supplemental=append_supplements(root,doc,out,wb)
    if supplemental["files"]:
        guide.append(["另附辅助证据与独立卷宗：仍待复核，不计入自动取证数量；原核查任务状态不变。"])
    wb.save(out/"网络核查底稿.xlsx")
    if count:
        with (out/"核查证据卷宗.pdf").open("xb") as f:merged.write(f)
        from pypdf import PdfReader
        require(len(PdfReader(out/"核查证据卷宗.pdf").pages)==page_total,"卷宗合并页数异常")
    merged.close()
    with (out/"export-complete.json").open("x",encoding="utf-8") as f:
        json.dump({"completed_at":utc(),"evidence_files":count,"pdf_pages":page_total,"supplemental_files":supplemental["files"],"supplemental_pdf_pages":supplemental["pages"],
                   "files":{x.relative_to(out).as_posix():digest(x) for x in out.rglob("*") if x.is_file() and x.name!="export-complete.json"}},f,ensure_ascii=False,indent=2)
    return out,count


def main(argv=None):
    """Explicit local CLI equivalent for the existing imported matrix workflow."""
    import argparse,sys
    p=argparse.ArgumentParser(prog="lzt-review matrix-auto",allow_abbrev=False,description="已导入清单，按本人确认范围查询指定受支持官网；仅待人工复核。")
    sub=p.add_subparsers(dest="action",required=True)
    run=sub.add_parser("run",allow_abbrev=False);run.add_argument("project",type=Path);run.add_argument("--anchor",required=True);run.add_argument("--confirm",action="store_true")
    out=sub.add_parser("export",allow_abbrev=False);out.add_argument("project",type=Path);out.add_argument("--confirm",action="store_true")
    args=p.parse_args(argv)
    if not args.confirm:
        print("OPERATOR_CONFIRMATION_REQUIRED",file=sys.stderr);return 3
    try:
        root=args.project.absolute()
        if args.action=="run":
            anchor=date.fromisoformat(args.anchor)
            require(anchor<=date.today(),"查询基准日不得晚于当前日期")
            doc=matrix.load(root)
            count=run_batch(root,doc,args.anchor)
            seen=receipts(root)
            states={}
            for record,_ in seen.values(): states[record["status"]]=states.get(record["status"],0)+1
            print(json.dumps({"state":"MATRIX_RUN_REVIEW_REQUIRED","processed":count,"receipt_count":len(seen),"states":states,"verified":False,"legal_conclusion":None},ensure_ascii=False))
            return 3 if states.get(STATUS_STOPPED) else 0
        doc=matrix.load(root);folder,count=export_workpaper(root,doc)
        print(json.dumps({"state":"EXPORTED_PENDING_HUMAN_REVIEW","folder":str(folder),"evidence_count":count,"verified":False,"legal_conclusion":None},ensure_ascii=False));return 0
    except (OSError,ValueError,RuntimeError,ImportError):
        print("MATRIX_AUTO_NOT_COMPLETED; 已有材料保留，未完成不得判为查无。",file=sys.stderr);return 2
    except Exception:
        print("MATRIX_AUTO_FAILED; 已有材料保留，未完成不得判为查无。",file=sys.stderr);return 2
