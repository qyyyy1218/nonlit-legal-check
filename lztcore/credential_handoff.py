"""R208 prototype: matrix-bound human query handoff + manual PDF receipt.

No browser credential retrieval, query click, CAPTCHA solving, production mutation,
automatic result assertion, or use of arbitrary links from an imported Excel.
"""
from __future__ import annotations
from dataclasses import dataclass,asdict
from datetime import date,datetime,timezone
from pathlib import Path
from urllib.parse import urlsplit,parse_qsl,unquote
from io import BytesIO
import hashlib,json,re,stat,time,webbrowser
from typing import Callable

class Refused(ValueError):pass
def need(ok,code):
    if not ok:raise Refused(code)
def sha(b):return hashlib.sha256(b).hexdigest()
def stable(o):return sha(json.dumps(o,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode())
def acquired_now():return datetime.now().astimezone().isoformat(timespec="seconds")
def date_value(s):
    try:d=date.fromisoformat(s)
    except (TypeError,ValueError):raise Refused("INVALID_DATE") from None
    need(d.isoformat()==s,"INVALID_DATE");return d
# Fixed manual routes; historical blocks do not become green through this prototype.
# Exact channel names only; broad aliases and alternative sources need independent review.
ROUTES={
 "jiangsu_public":{"aliases":("信用江苏","信用江苏·法人信用查询"),"entry":"https://services.credit.jiangsu.gov.cn/",
  "mode":"USER_MANUAL_REFERENCE","scope":"江苏法人当前公开信用记录，最多50条；实际结果结构未核，未观察到日期筛选。",
  "challenge":"如原站要求验证/登录，由本人正常完成；当前入口未见强制验证。","date_mode":"NOT_OBSERVED"},
 "shanghai_penalty":{"aliases":("信用上海·行政处罚",),"entry":"https://xyfw.fgw.sh.gov.cn/credit-front/doublepublic/dict_?type=oc",
  "mode":"USER_MANUAL_REFERENCE","scope":"上海行政处罚当前公开列表；历史页面最多200条，无全历史保证。",
  "challenge":"如原站要求验证，由本人正常完成。","date_mode":"NOT_OBSERVED"},
 "national_credit_service":{"aliases":("国家政务平台信用信息查询",),"entry":"https://app.gjzwfw.gov.cn/jmopen/webapp/html5/fgwxyxxpc/index.html",
  "mode":"USER_MANUAL_REFERENCE","scope":"国家政务服务平台公开信用查询，当前结果范围未核。",
  "challenge":"历史观察有验证码；本人在原站输入，工具不读取、不代填。","date_mode":"UNKNOWN"},
 "court_debtor":{"aliases":("执行信息公开·被执行人",),"entry":"https://zxgk.court.gov.cn/gkw/html/zhixing/index.html",
  "mode":"USER_MANUAL_REFERENCE","scope":"仅被执行人单栏目，不代表失信、终本或限消全部核查。",
  "challenge":"历史有安全验证；在原站由本人完成，相关合法查询权限仍需本人核对。","date_mode":"UNKNOWN"},
 "csrc_penalty":{"aliases":("证监会及派出机构·行政处罚",),"entry":"https://www.csrc.gov.cn/csrc/zwxx/index.shtml",
  "mode":"USER_MANUAL_REFERENCE","scope":"官方信息公开→行政处罚；按实际栏目/决定书日期核对，不把全文搜索当全量。",
  "challenge":"按原站实际页面操作；任何限制停止。","date_mode":"UNKNOWN"},
 "credit_china":{"aliases":("信用中国",),"entry":"https://www.creditchina.gov.cn/","mode":"BLOCKED_REFERENCE",
  "scope":"此前访问403；不能替代授权专项报告。","challenge":"历史拒绝，不自动打开或重试。本人另核合法访问。","date_mode":"UNKNOWN"},
 "gsxt":{"aliases":("国家企业信用信息公示系统",),"entry":"https://www.gsxt.gov.cn/","mode":"BLOCKED_REFERENCE",
  "scope":"此前521；当前公开字段未核。","challenge":"历史拒绝，不自动打开或重试。","date_mode":"UNKNOWN"},
 "samr_penalty":{"aliases":("中国市场监管行政处罚文书网",),"entry":"https://cfws.samr.gov.cn/","mode":"BLOCKED_REFERENCE",
  "scope":"此前403，当前查询条件未核。","challenge":"历史拒绝，不自动打开或重试。","date_mode":"UNKNOWN"}
}
ID=re.compile(r"^R\d{5}-C\d{1,3}$")
COMPANY=re.compile(r"^(?:[\u3400-\u9fffA-Za-z0-9（）()· .&-]{2,120}(?:股份有限公司|有限责任公司|有限公司)|[A-Za-z][A-Za-z0-9 .&()'-]{2,100}(?:Limited|Ltd\.?|Corporation|Inc\.?))$")
SECRET_KEY=re.compile(r"password|passwd|secret|token|cookie|session|credential|api[_-]?key|authorization|captcha|otp|idcard|identitynumber|mobile|phone|accesscode|ticket",re.I)
PRIVATE=re.compile(r"身份证(?:号码)?|手机号码|密码|密钥|助记词|(?<!\d)\d{17}[0-9Xx](?!\d)|(?<!\d)1[3-9]\d{9}(?!\d)|\b(?:password|passwd|passphrase|secret|access[_ -]?token|api[_ -]?key|credential|authorization)\b",re.I)
PERSON_ROLE=re.compile(r"董事|监事|高管|高级管理人员|自然人|个人|director|supervisor|executive|person",re.I)
def norm(s):return re.sub(r"\s+","",s)
def safe_url(url,entry):
    need(isinstance(url,str) and 1<=len(url)<=1024 and all(c.isprintable() and not c.isspace() for c in url),"UNSAFE_SOURCE_URL")
    try:u=urlsplit(url);e=urlsplit(entry)
    except ValueError:raise Refused("UNSAFE_SOURCE_URL") from None
    need(u.scheme=="https" and u.hostname==e.hostname and u.netloc==u.hostname and not u.fragment,"SOURCE_ORIGIN_MISMATCH")
    decoded=unquote(unquote(u.path))
    need(not any(x in decoded.lower() for x in (";jsessionid","../","\\","//")) and not SECRET_KEY.search(decoded),"UNSAFE_SOURCE_PATH")
    for k,v in parse_qsl(u.query,keep_blank_values=True):
        need(not SECRET_KEY.search(k) and not SECRET_KEY.search(v) and not PRIVATE.search(v),"CREDENTIAL_LIKE_SOURCE_URL")
    return url
def matrix_modules():
    # Existing R207 public package API, read-only. No copying or modifying its code.
    from lztcore import quick_import,matrix_auto
    return quick_import,matrix_auto
@dataclass(frozen=True)
class Binding:
    schema:str
    matrix_sha256:str
    matrix_snapshot:str
    source_sha256:str
    task_id:str
    subject_id:str
    channel_id:str
    name:str
    role:str
    channel:str
    period_raw:str
    start_date:str
    end_date:str
    anchor_date:str
    route_id:str
    entry:str
    route_mode:str
    binding_sha256:str
def payload(b):return {k:v for k,v in asdict(b).items() if k!="binding_sha256"}
def bound_matrix(root,task_id,route_id,anchor_date,*,confirmed):
    need(confirmed is True and isinstance(task_id,str) and ID.fullmatch(task_id),"EXPLICIT_EXACT_TASK_CONFIRMATION_REQUIRED")
    need(route_id in ROUTES,"UNKNOWN_ROUTE")
    quick,auto=matrix_modules()
    root=Path(root).absolute()
    need(quick.is_pinned(root),"PINNED_MATRIX_REQUIRED")
    before=sha((root/quick.FILE).read_bytes())
    doc=quick.load(root)
    need(quick.is_pinned(root) and sha((root/quick.FILE).read_bytes())==before,"MATRIX_CHANGED")
    matches=[t for t in doc["tasks"] if t["id"]==task_id]
    need(len(matches)==1,"TASK_NOT_FOUND_OR_DUPLICATE")
    t=matches[0];need(t["status"]!=quick.STATUS_NA,"TASK_NOT_APPLICABLE")
    s=next(x for x in doc["subjects"] if x["id"]==t["subject"])
    c=next(x for x in doc["channels"] if x["id"]==t["channel"])
    route=ROUTES[route_id]
    need(c["name"] in route["aliases"],"CHANNEL_ROUTE_MISMATCH")
    need(c.get("url") in ("",None,route["entry"]),"UNREVIEWED_IMPORTED_URL")
    need(COMPANY.fullmatch(s["name"]) is not None and not PERSON_ROLE.search(s["role"]),"CORPORATE_PUBLIC_NAME_ONLY")
    anchor=date_value(anchor_date);need(anchor<=datetime.now().astimezone().date(),"ANCHOR_FUTURE")
    try:a,z=auto.period(s["period"],anchor)
    except Exception:raise Refused("REQUESTED_PERIOD_NEEDS_REVIEW") from None
    fields=dict(schema="r208-bound-task-1",matrix_sha256=before,matrix_snapshot=quick.snapshot_hash(doc),
        source_sha256=doc["source_sha256"],task_id=t["id"],subject_id=s["id"],channel_id=c["id"],
        name=s["name"],role=s["role"],channel=c["name"],period_raw=s["period"],start_date=a,end_date=z,
        anchor_date=anchor.isoformat(),route_id=route_id,entry=route["entry"],route_mode=route["mode"])
    return Binding(**fields,binding_sha256=stable(fields))
def recheck(root,b):
    need(isinstance(b,Binding) and stable(payload(b))==b.binding_sha256,"BINDING_TAMPERED")
    fresh=bound_matrix(root,b.task_id,b.route_id,b.anchor_date,confirmed=True)
    need(fresh==b,"STALE_MATRIX_OR_TASK_BINDING")
    return fresh

# Public UI structural observer only. It returns booleans; never reads password, cookies,
# account value, local storage, query values, page screenshots, full page text or hidden state.
# Only Jiangsu entry controls observed in R208; no independently verified real result markers.
JS_PUBLIC_UI=r"""
(spec) => {
 const v=e=>!!(e&&e.getClientRects().length&&getComputedStyle(e).visibility!=='hidden');
 if(location.origin!==spec.origin||location.pathname!==spec.path)return {match:false,challenge:false,known:false};
 const challenge=[...document.querySelectorAll('input[type=password],#captcha,[id*=captcha i],[name*=otp i],[id*=otp i],iframe[src*=captcha i]')].some(v)||/请输入验证码|安全验证|请先登录|请登录后|访问受限|请求频繁|verify you are human/i.test(document.body?.innerText||'');
 const q=document.querySelector('input#frStr'),b=document.querySelector('#frQuery');
 const known=v(q)&&v(b)&&q.type==='search'&&b.textContent.trim()==='查询';
 return {match:true,challenge,known};
}
"""
class Assist:
    def __init__(self,root,binding):
        self.root=Path(root);self.b=recheck(root,binding)
        self.state="TASK_BOUND_PENDING"
        self.opened=0;self.deadline=time.monotonic()+1800
    def report(self):
        r=ROUTES[self.b.route_id]
        return {"binding_sha256":self.b.binding_sha256,"task_id":self.b.task_id,"query_term":self.b.name,
                "requested_period":[self.b.start_date,self.b.end_date],"source_entry":self.b.entry,
                "source_scope":r["scope"],"verification_instruction":r["challenge"],"state":self.state,
                "program_authenticated_verified":False,"legal_conclusion":None,"auto_run":False,
                "result_verified":False,"query_submitted_by_helper":False}
    def check(self):
        need(time.monotonic()<self.deadline,"HANDOFF_CONSENT_EXPIRED");recheck(self.root,self.b)
    def copy_query(self,confirmed,copy:Callable[[str],None]):
        self.check();need(confirmed is True,"QUERY_COPY_CONFIRMATION_REQUIRED")
        copy(self.b.name) # exact one selected corporate name; no clipboard read
        return self.report()
    def open_once(self,confirmed,opener:Callable[[str],object]=webbrowser.open):
        self.check();need(confirmed is True,"OPEN_CONSENT_REQUIRED")
        need(self.b.route_mode=="USER_MANUAL_REFERENCE","HISTORICALLY_BLOCKED_ROUTE_NO_OPEN")
        need(self.opened==0,"NO_REPEAT_OPEN")
        self.opened+=1
        try:opener(self.b.entry)
        except Exception:self.state="OPEN_UNKNOWN_STOP";return self.report()
        self.state="OFFICIAL_PAGE_OPEN_REQUESTED_USER_ACTION"
        return self.report()
    def user_verification_done(self,confirmed):
        self.check();need(confirmed is True and self.opened==1,"OPERATOR_CONFIRMATION_REQUIRED")
        need(self.state!="OPEN_UNKNOWN_STOP","OPEN_UNCONFIRMED")
        self.state="OPERATOR_REPORTED_PENDING_PUBLIC_UI"
        return self.report()
    def confirm_public_ui(self,page,confirmed,*,synthetic_origin=None):
        self.check();need(confirmed is True and self.state=="OPERATOR_REPORTED_PENDING_PUBLIC_UI","PUBLIC_UI_CONFIRMATION_REQUIRED")
        if self.b.route_id!="jiangsu_public":
            self.state="PUBLIC_UI_NOT_INDEPENDENTLY_VERIFIED";return self.report()
        # Actual entry route was visible and unblocked, but this prototype is not a browser connector.
        # Synthetic test-only injection controls loopback origin, never any actual public/private host.
        if synthetic_origin is not None:
            u=urlsplit(synthetic_origin)
            need(u.scheme=="http" and u.hostname=="127.0.0.1" and u.netloc==f"127.0.0.1:{u.port}","INVALID_SYNTHETIC_UI")
            spec={"origin":synthetic_origin,"path":"/"}
        else:
            u=urlsplit(self.b.entry);spec={"origin":"https://"+u.hostname,"path":"/"}
        try:result=page.evaluate(JS_PUBLIC_UI,spec)
        except Exception:result={}
        if result=={"match":True,"challenge":False,"known":True}:
            self.state="PUBLIC_QUERY_UI_OBSERVED_USER_MAY_QUERY"
        else:self.state="HUMAN_OR_UI_UNKNOWN_STOP"
        return self.report()
    def user_query_done(self,confirmed):
        self.check();need(confirmed is True and self.state=="PUBLIC_QUERY_UI_OBSERVED_USER_MAY_QUERY","NO_CONFIRMED_PUBLIC_UI")
        # No automatic capture, no zero/found inference. Real Jiangsu result markers not verified.
        self.state="USER_REPORTED_QUERY_RESULT_PENDING_MANUAL_EVIDENCE"
        return self.report()

MAX_PDF=30*1024*1024
def normal_local_file(p):
    p=Path(p).absolute()
    need(not str(p).startswith(("//","\\\\")),"LOCAL_FILE_ONLY")
    meta=p.lstat()
    need(stat.S_ISREG(meta.st_mode) and not getattr(meta,"st_file_attributes",0)&0x400,"ORDINARY_FILE_REQUIRED")
    for parent in p.parents:
        try:m=parent.lstat()
        except OSError:raise Refused("LOCAL_PATH_UNVERIFIED") from None
        need(not stat.S_ISLNK(m.st_mode) and not getattr(m,"st_file_attributes",0)&0x400,"REPARSE_OR_SYMLINK_PATH")
    return p,meta
def pdf_parser_present():
    """Optional, source-only parser; presence is not a validation result."""
    import importlib.util
    try:return importlib.util.find_spec("pymupdf") is not None
    except Exception:return False

def inspect_pdf(raw,b,source_url):
    need(pdf_parser_present(),"PDF_OPTIONAL_PARSER_UNAVAILABLE")
    need(100<len(raw)<=MAX_PDF and raw.startswith(b"%PDF-") and b"%%EOF" in raw[-2048:],"PDF_FORMAT_OR_SIZE")
    try:
        import pymupdf
        with pymupdf.open(stream=raw,filetype="pdf") as doc:
            need(not doc.is_encrypted and 0<len(doc)<=300,"PDF_ENCRYPTED_OR_PAGE_LIMIT")
            # Conservative local gate; actual full visual review still mandatory.
            text="\n".join(page.get_text() for page in doc)
            need(norm(b.name) in norm(text),"PDF_EXACT_SUBJECT_TEXT_MISSING")
            need(not PRIVATE.search(text) and not PRIVATE.search(norm(text)) and not PRIVATE.search(str(doc.metadata or {})) and not SECRET_KEY.search(unquote(unquote(str(doc.metadata or {})))),"PDF_PRIVATE_OR_CREDENTIAL_TEXT")
            need(doc.embfile_count()==0 and not any(page.first_widget or page.first_annot for page in doc),"PDF_EMBEDDED_OR_INTERACTIVE")
            uri_xrefs=set()
            for page in doc:
                for link in page.get_links():
                    uri=link.get("uri")
                    need(isinstance(uri,str),"PDF_NON_URI_ACTION")
                    # Same approved official origin and no sensitive encoded URI keys; benign external links stop.
                    safe_url(uri,b.entry)
                    if type(link.get("xref")) is int and link["xref"]>0:uri_xrefs.add(link["xref"])
            # Reject active action dictionaries (including escaped PDF names); conservative, not exhaustive.
            key=re.compile(r"/(?:OpenAction|AA|JavaScript|JS|Launch|GoToR|GoToE|SubmitForm|ImportData|RichMedia|EmbeddedFiles|Filespec)(?=[\s/<>\[\](){}/%]|$)",re.I)
            need(doc.xref_length()<=100000,"PDF_OBJECT_LIMIT")
            for i in range(1,doc.xref_length()):
                obj=re.sub(r"#([0-9A-Fa-f]{2})",lambda m:chr(int(m.group(1),16)),doc.xref_object(i,compressed=False))
                need(not key.search(obj),"PDF_ACTIVE_ACTION_UNCERTAIN")
                if re.search(r"/URI(?=[\s/<>\[\](){}/%]|$)",obj,re.I):
                    need(i in uri_xrefs and not SECRET_KEY.search(unquote(unquote(obj))) and not PRIVATE.search(obj),"PDF_URI_ACTION_UNCERTAIN")
            return {"pages":len(doc),"company_text_exact":True,"source_url_visible_in_text":norm(source_url) in norm(text),
                    "requested_start_and_end_visible": b.start_date in text and b.end_date in text,
                    "textual_scope_only":True,"images_may_need_visual_review":any(page.get_images() for page in doc)}
    except Refused:raise
    except Exception:raise Refused("PDF_CONTENT_UNVERIFIED") from None
def read_original(path,b,source_url):
    p,m=normal_local_file(path)
    need(p.suffix.lower()==".pdf" and 100<m.st_size<=MAX_PDF,"PDF_FILE_REQUIRED")
    raw=p.read_bytes();after=p.stat()
    need((m.st_size,m.st_mtime_ns,m.st_ino)==(after.st_size,after.st_mtime_ns,after.st_ino) and len(raw)==m.st_size,"SOURCE_FILE_CHANGED")
    return raw,inspect_pdf(raw,b,source_url)
def attach_pdf(root,b,path,out,*,source_url,kind,user_reported_print_or_download_date,actual_period,
               operator_reported_result,confirmed):
    need(confirmed is True,"OPERATOR_PDF_BINDING_CONFIRMATION_REQUIRED");recheck(root,b)
    safe_url(source_url,b.entry)
    need(kind in ("USER_PRINTED_QUERY_PAGE","USER_SUPPLIED_ORIGINAL_DOCUMENT"),"PDF_REPRESENTATION_REQUIRED")
    stamp=date_value(user_reported_print_or_download_date)
    need(stamp<=datetime.now().astimezone().date(),"USER_REPORTED_DATE_FUTURE")
    need(operator_reported_result in ("POSITIVE","ZERO_REPORTED","UNKNOWN"),"RESULT_REPORT_SCHEMA")
    mode=ROUTES[b.route_id]["date_mode"]
    if actual_period in ("NOT_SUPPORTED","NOT_CONFIRMED"):
        actual=actual_period
    else:
        need(mode!="NOT_OBSERVED","ROUTE_DATE_FILTER_NOT_OBSERVED")
        need(isinstance(actual_period,(tuple,list)) and len(actual_period)==2,"ACTUAL_PERIOD_SCHEMA")
        a,z=map(date_value,actual_period);need(a<=z<=datetime.now().astimezone().date(),"ACTUAL_PERIOD_INVALID")
        actual=[a.isoformat(),z.isoformat()]
    if mode=="NOT_OBSERVED":need(actual in ("NOT_SUPPORTED","NOT_CONFIRMED"),"RESULT_PERIOD_NOT_VERIFIED")
    raw,checks=read_original(path,b,source_url)
    # Query print must contain its declared source URL in actual PDF text. An official
    # original document may not print its download URL; remains operator-declared.
    if kind=="USER_PRINTED_QUERY_PAGE":need(checks["source_url_visible_in_text"],"PRINT_SOURCE_URL_NOT_VISIBLE")
    root=Path(root).resolve(strict=True);out=Path(out).absolute()
    need(not str(out).startswith(("//","\\\\")) and not out.exists() and not out.is_symlink(),"NEW_LOCAL_CANDIDATE_DIRECTORY_REQUIRED")
    parent=out.parent.resolve(strict=True)
    need(parent==out.parent and parent.is_dir() and not (getattr(parent.lstat(),"st_file_attributes",0)&0x400),"ORDINARY_OUTPUT_PARENT_REQUIRED")
    need(root!=out and root not in out.parents,"CANDIDATE_OUTSIDE_PINNED_PROJECT")
    recheck(root,b)
    core={"schema":"r208-manual-receipt-1","binding":asdict(b),"artifact":{"file":"user-provided.pdf","sha256":sha(raw),"bytes":len(raw),"kind":kind,
        "source_url_operator_reported":source_url,"user_reported_print_or_download_date":stamp.isoformat(),"acquired_local_at":acquired_now()},
        "requested_period":[b.start_date,b.end_date],"actual_period_operator_reported":actual,
        "period_matches_requested_operator_report_only":actual==[b.start_date,b.end_date],
        "operator_reported_result":operator_reported_result,"mechanical_checks":checks,
        "status":"MANUAL_EVIDENCE_CANDIDATE_PENDING_REVIEW","verified":False,"legal_conclusion":None,
        "official_origin_bytes_verified":False,"full_site_coverage":False,"automatic_search_performed":False,
        "authenticated_verified":False,"operator_confirmed":True}
    manifest={**core,"receipt_sha256":stable(core)}
    # No invalid PDF bytes retained: checks complete first; separate new folder only.
    out.mkdir(exist_ok=False)
    created=[]
    try:
        p=out/"user-provided.pdf"
        with p.open("xb") as f:created.append(p);f.write(raw)
        q=out/"receipt.json"
        with q.open("x",encoding="utf8") as f:created.append(q);json.dump(manifest,f,ensure_ascii=False,indent=2)
        recheck(root,b)
        need(sha(p.read_bytes())==manifest["artifact"]["sha256"],"COPY_INTEGRITY")
    except Exception:
        for x in created:x.unlink()
        out.rmdir();raise
    return manifest
def verify_receipt(root,b,out):
    recheck(root,b);out=Path(out)
    q,_=normal_local_file(out/"receipt.json")
    need(q.stat().st_size<100000,"RECEIPT_SIZE")
    try:m=json.loads(q.read_text(encoding="utf8"))
    except Exception:raise Refused("RECEIPT_INVALID") from None
    claimed=m.pop("receipt_sha256",None)
    need(claimed==stable(m) and m.get("binding")==asdict(b) and m.get("status")=="MANUAL_EVIDENCE_CANDIDATE_PENDING_REVIEW","RECEIPT_TAMPER_OR_BINDING")
    need(m.get("verified") is False and m.get("legal_conclusion") is None and m.get("official_origin_bytes_verified") is False and
         m.get("full_site_coverage") is False and m.get("authenticated_verified") is False,"RECEIPT_ILLEGAL_UPGRADE")
    need(set(m)=={"schema","binding","artifact","requested_period","actual_period_operator_reported","period_matches_requested_operator_report_only",
                   "operator_reported_result","mechanical_checks","status","verified","legal_conclusion","official_origin_bytes_verified",
                   "full_site_coverage","automatic_search_performed","authenticated_verified","operator_confirmed"} and
         m["schema"]=="r208-manual-receipt-1" and m["requested_period"]==[b.start_date,b.end_date] and
         m["operator_confirmed"] is True and m["automatic_search_performed"] is False,"RECEIPT_SCHEMA_OR_SCOPE")
    a=m["artifact"]
    need(set(a)=={"file","sha256","bytes","kind","source_url_operator_reported","user_reported_print_or_download_date","acquired_local_at"}
         and a["file"]=="user-provided.pdf" and a["kind"] in ("USER_PRINTED_QUERY_PAGE","USER_SUPPLIED_ORIGINAL_DOCUMENT"),"RECEIPT_FILE")
    need(date_value(a["user_reported_print_or_download_date"])<=datetime.now().astimezone().date(),"RECEIPT_DATE")
    try:acquired=datetime.fromisoformat(a["acquired_local_at"])
    except (TypeError,ValueError):raise Refused("RECEIPT_DATE") from None
    need(acquired.tzinfo is not None and acquired<=datetime.now(timezone.utc) and date_value(a["user_reported_print_or_download_date"])<=acquired.date(),"RECEIPT_DATE")
    actual=m["actual_period_operator_reported"]
    if actual not in ("NOT_SUPPORTED","NOT_CONFIRMED"):
        need(ROUTES[b.route_id]["date_mode"]!="NOT_OBSERVED" and type(actual) is list and len(actual)==2,"RECEIPT_ACTUAL_PERIOD")
        start,end=map(date_value,actual);need(start<=end<=acquired.date(),"RECEIPT_ACTUAL_PERIOD")
    need(m["period_matches_requested_operator_report_only"]==(actual==[b.start_date,b.end_date]) and
         m["operator_reported_result"] in ("POSITIVE","ZERO_REPORTED","UNKNOWN"),"RECEIPT_SCOPE")
    source=safe_url(a["source_url_operator_reported"],b.entry)
    p,_=normal_local_file(out/"user-provided.pdf");raw=p.read_bytes()
    need(sha(raw)==a["sha256"] and len(raw)==a["bytes"],"PDF_BYTES_CHANGED")
    checks=inspect_pdf(raw,b,source)
    need(checks==m["mechanical_checks"] and (a["kind"]!="USER_PRINTED_QUERY_PAGE" or checks["source_url_visible_in_text"]),"PDF_MECHANICAL_CHECK_CHANGED")
    return {**m,"receipt_sha256":claimed}
