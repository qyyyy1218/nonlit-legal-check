"""Narrow local Shanghai municipal double-public penalty listing observation.
Export candidates only; never update project or certify a negative legal result.
"""
import argparse,hashlib,json,re,shutil,subprocess,sys
from datetime import datetime,timezone
from pathlib import Path
from . import manual_public as mp, proof, intake, wide
ROUTE="https://xyfw.fgw.sh.gov.cn/credit-front/doublepublic/dict_?type=oc"
SCHEMA="lzt-public-list-observation-v1"
SCOPE="信用上海市级双公示行政处罚数据"

def require(ok,reason):
    if not ok:raise ValueError(reason)

def digest(p):
    return proof.read(p,p.stat().st_size)

_PDF_PROGRAM="""import json,sys
from pypdf import PdfReader
pdf=PdfReader(sys.argv[1],strict=True)
if pdf.is_encrypted or len(pdf.pages)>10:raise ValueError('unsupported')
text=[p.extract_text() or '' for p in pdf.pages]
if sum(map(len,text))>100000:raise ValueError('text cap')
print(json.dumps(text,ensure_ascii=True))
"""

def parse_pdf(p):
    # No OCR or fetch; fail closed. Limit file size and parser runtime.
    require(p.stat().st_size<=10*1024**2,"PDF_SIZE")
    from .runtime_process import probe_command, process_options
    r=subprocess.run(probe_command("_public-zero-pdf-probe",_PDF_PROGRAM,p),capture_output=True,encoding="utf8",timeout=25,**process_options())
    require(r.returncode==0 and len(r.stdout)<=1000000,"PDF_PARSE")
    return json.loads(r.stdout)

def validate(status,pages,name,identifier,identity_source):
    require(status.get("status")=="PUBLIC_LIST_EXPLICIT_ZERO_SCOPED" and status.get("scope")==SCOPE,"SCOPED_OBSERVATION_REQUIRED")
    require(status.get("entry")==ROUTE and status.get("exact_entered_name")==name and status.get("sample_uscc")==identifier
       and status.get("sample_identity_source")==identity_source,"SUBJECT_OR_ROUTE_MISMATCH")
    require(status.get("query_field")=="#title 文书号或相对人名称（本轮完整相对人名称；非USCC）","NAME_ONLY_REQUIRED")
    require(status.get("date_filter_controls_visible") is False and status.get("pagination_controls_visible") is False,"SCOPE_MISMATCH")
    require(status.get("submission_count")==1 and type(status.get("submission_count")) is int and status.get("screen_visual_verified") is True
      and status.get("first_pdf_page_checked") is True,"OPERATOR_ATTESTATION_REQUIRED")
    require(status.get("explicit_displayed_total")==0 and type(status.get("explicit_displayed_total")) is int and status.get("display_cap")==200
      and status.get("displayed_no_data")=="--没有查询到数据--" and status.get("displayed_count_text")=="（共0条 最多显示200条 其余信息请在查询框搜索查询）","EXPLICIT_ZERO_REQUIRED")
    require(status.get("historical_clearance") is False and status.get("legal_conclusion") is None,"OVERCLAIM")
    submitted=mp.ensure_time(status["submitted_at"]); captured=mp.ensure_time(status["captured_at"])
    require(submitted<=captured,"CAPTURE_BEFORE_QUERY")
    require(len(pages)==status.get("pdf_page_count") and len(pages)==2,"PDF_PAGE_MISMATCH")
    t=pages[0]
    require(name in t and "行政相对人名称" in t and "行政处罚决定书文号" in t and ROUTE in t,"PDF_QUERY_OR_ROUTE_MISSING")
    require(re.search(re.escape(name)+r"\s*查\s*询",t) is not None,"PDF_QUERY_FIELD_NOT_VISIBLE")
    require(status["displayed_no_data"] in t and status["displayed_count_text"] in t,"PDF_ZERO_TEXT_MISSING")
    require(re.findall(r"共\s*(\d+)\s*条",t)==["0"],"PDF_POSITIVE_OR_AMBIGUOUS_COUNT")
    require(not re.search(r"验证码|请先登录|请输入密码|登录后查询|访问受限|请完成验证|captcha|access denied|challenge required",t,re.I),"PDF_AUTH_OR_ERROR")
    require(captured.strftime("%Y/%m/%d %H:%M") in t,"PDF_CAPTURE_MINUTE_NOT_VISIBLE")
    return {"query_mode":"NAME_ONLY","entity_identifier_is_query":False,"query_name":name,"date_filter":None,
            "observed_total":0,"display_cap":200,"source_url":ROUTE,"captured_at":status["captured_at"],
            "submitted_at":status["submitted_at"],"legal_conclusion":None,"historical_clearance":False,
            "full_site_coverage":False,"official_origin_bytes_verified":False,"verified":False,
            "source_identity_verified_by_program":False,"scope_kind":"CURRENT_PUBLIC_LIST_DISPLAY_ONLY",
            "scope":SCOPE,"source_status_attestation_verified_by_program":False}

def create(project,matter,status_path,pdf,png,out,identifier,identity_source,*,confirm=False):
    require(confirm is True,"OPERATOR_CONFIRMATION_REQUIRED")
    place=mp.project(project);task=mp.task(place,matter)
    identity=mp.identity(place)
    # Explicit independent official-register reference; not proof of source identity or queried USCC.
    mp.source_url("www.shanghai.gov.cn",identity_source,False)
    proof.check_identifier(identifier,"xyfw.fgw.sh.gov.cn")
    supplied=[proof.safe_path(x) for x in (status_path,pdf,png)]
    require(supplied[0].stat().st_size<=65536,"STATUS_SIZE")
    def uniq(pairs):
        d=dict(pairs);require(len(d)==len(pairs),"DUPLICATE_STATUS_KEYS");return d
    raw=supplied[0].read_bytes();status=json.loads(raw,object_pairs_hook=uniq)
    files=status["evidence"];require(len(files)==2,"EVIDENCE_COUNT")
    shas=[digest(x) for x in supplied[1:]]
    require(shas[0]!=shas[1],"DUPLICATE_CONTENT")
    for file,meta,sha,ext in zip(supplied[1:],files,shas,(".pdf",".png")):
        require(file.suffix.lower()==ext and file.name==meta["path"] and meta["sha256"]==sha and meta["bytes"]==file.stat().st_size,"ATTESTED_BYTES_MISMATCH")
    # PNG container integrity, not visual authenticity; screenshot is human-attested.
    require(supplied[2].stat().st_size<=32*1024**2,"PNG_SIZE")
    require(intake.inspect_png(supplied[2])["state"]=="image_container_checked","PNG_INVALID")
    text_pages=parse_pdf(supplied[1])
    obs=validate(status,text_pages,task["name"],identifier,identity_source)
    require(task==mp.task(place,matter) and identity==mp.identity(place),"STALE_APPROVAL")
    require(not out.exists(),"DESTINATION_MUST_BE_NEW")
    mp.normal_dir(out.parent);out.mkdir()
    src=out/"source";src.mkdir()
    entries=[]
    for file,sha,kind,dest in zip(supplied[1:],shas,("PRINTED_PDF","LOCAL_SCREENSHOT"),("result-print.pdf","result-screen.png")):
        target=src/dest
        with file.open("rb") as f,target.open("xb") as g:shutil.copyfileobj(f,g)
        require(digest(target)==sha and digest(file)==sha,"COPY_CHANGED")
        entries.append({"path":"source/"+dest,"origin":"browser","source_url":ROUTE,"captured_at":obs["captured_at"],"sha256":sha})
    require(hashlib.sha256(raw).hexdigest()==digest(supplied[0]),"ATTESTATION_CHANGED")
    require(task==mp.task(place,matter) and identity==mp.identity(place),"STALE_APPROVAL")
    report={"schema":SCHEMA,"state":"UNREGISTERED_SCOPED_ZERO_OBSERVATION_CANDIDATE","project_identity":identity,
       "matter":matter,"approval_revision":task["revision"],"identity_source":identity_source,"entity_identifier":identifier,
       "observation":obs,"attestation_sha256":hashlib.sha256(raw).hexdigest(),
       "files":[{**e,"declared_representation":k} for e,k in zip(entries,("PRINTED_PDF","LOCAL_SCREENSHOT"))],
       "official_evidence_registered":False}
    (out/"observation.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),"utf8")
    # A current displayed zero is not a zero finding. Wide's partial status has no result field.
    ledger={"project":matter,"records":[{"id":"OBS01","sheet":3,"group":3,"subject_id":task["subject_id"],
      "subject":task["name"],"role":"发行人" if task["role"]=="issuer" else "子公司",
      "site":"信用上海市级双公示行政处罚数据","status":"partial","verified":False,
      "query":obs["query_name"],"period":"无日期筛选（仅当前公开列表）",
      "remarks":"人工确认提交后页面显示0条、最多200条；仅名称查询；打印PDF/截图旁证；不表示历史期间查无或全站核验。候选未登记。",
      "evidence":entries}]}
    (out/"wide-input.json").write_text(json.dumps(ledger,ensure_ascii=False,indent=2),"utf8")
    return report

if __name__=="__main__":
    p=argparse.ArgumentParser()
    for key in ("project","matter","status","pdf","png","output","entity_identifier","identity_source"):p.add_argument(key,type=Path if key in ("project","status","pdf","png","output") else str)
    p.add_argument("--confirm",action="store_true");a=p.parse_args()
    try:
        result=create(a.project,a.matter,a.status,a.pdf,a.png,a.output,a.entity_identifier,a.identity_source,confirm=a.confirm)
        print(json.dumps({"state":result["state"],"verified":False,"legal_conclusion":None},ensure_ascii=False))
    except (OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError) as e:
        print(json.dumps({"state":"REFUSED","reason":str(e),"verified":False}),file=sys.stderr);sys.exit(3)
