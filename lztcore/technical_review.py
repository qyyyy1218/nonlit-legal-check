"""Local technical field reconciliation — never a legal or official-source determination."""
from __future__ import annotations
import argparse
from collections import defaultdict
from contextlib import closing
import csv
from datetime import date
import hashlib
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import stat
import secrets
import subprocess
import sys
import tempfile
import unicodedata

VERSION="technical-review-1"
MAX_TEXT_PAGE=100000
MAX_TOTAL_TEXT=1500000
MAX_PAGES=300
OCR_THRESHOLD=.90
MATCH="MATCH";FAIL="FAIL";UNKNOWN="UNKNOWN"
KINDS={"ORIGINAL_PDF","PRINTED_PDF","HOSTED_RENDER_SCREENSHOT","LOCAL_SCREENSHOT","OTHER_PUBLIC_SUPPORT"}
BASE_NOTICE="仅自动核验文件机械字段与独立预期的一致性；不证明官方出处/字节真实性、认证权限、全站结果完整性、法律重大性或查无。"
ROLE_LABELS={
    "subject_name":("行政相对人名称","被处罚单位名称","被处罚单位","被处罚人名称","被处罚人","当事人名称","当事人（单位）","当事人(单位)","行政相对人","申请单位","被许可人名称","被许可人","公司名称","企业名称","单位名称","当事人",
                    "Subject Name","Penalized Entity","Party Name","Entity Name"),
    "entity_identifier":("统一社会信用代码","统一信用代码","社会信用代码","Unified Social Credit Code","USCC","Entity Identifier"),
    "document_no":("行政处罚决定书文号","行政许可决定书文号","行政决定文号","处罚决定书文号","决定书文号","文书编号","决定文号","处罚文号","文号","Document No.","Document Number","Decision No.","Document No"),
    "decision_date":("行政处罚决定日期","作出行政处罚决定日期","行政许可决定日期","作出决定日期","行政决定日期","决定作出日期","处罚决定日期","决定日期","Decision Date","Date of Decision"),
    "publication_date":("公示日期","发布日期","公开日期","Publication Date","Published Date"),
    "category":("文书类别","处罚类别","行政决定类型","决定类别","Document Category","Category"),
}
CATEGORY_TITLES={
    "行政处罚决定书":"行政处罚","行政处罚决定":"行政处罚",
    "行政许可决定书":"行政许可","行政许可决定":"行政许可",
    "行政强制决定书":"行政强制","行政强制执行决定书":"行政强制",
    "administrative penalty decision":"行政处罚","administrative licensing decision":"行政许可",
    "administrative enforcement decision":"行政强制",
}
DATE_RE=r"(?:(\d{4})[-/](\d{1,2})[-/](\d{1,2})|(\d{4})年(\d{1,2})月(\d{1,2})日)"
DOC_RE=r"[\w\u4e00-\u9fff·\-.]{1,50}(?:〔|\[|\(|（)\d{4}(?:〕|\]|\)|）)[\w\u4e00-\u9fff\-]{1,50}号"
UUID=r"[0-9a-f]{32}"

class LocalReviewError(Exception):
    pass

def safe_need(ok,code):
    if not ok:raise LocalReviewError(code)

def core_modules():
    if __package__:
        from . import manual_public,proof,queueplan
    else:
        # Standalone test directory only; integrated package uses the relative imports.
        sibling=Path(__file__).resolve().parent/"baseline-a8"
        if sibling.is_dir():sys.path.insert(0,str(sibling))
        from lztcore import manual_public,proof,queueplan
    return manual_public,proof,queueplan

def norm(v):
    return re.sub(r"\s+","",unicodedata.normalize("NFKC",str(v))).casefold()

def norm_date(v):
    s=norm(v)
    if '/' in s and '-' in s:return None
    m=re.fullmatch(DATE_RE,s)
    if not m:return None
    groups=m.groups()[:3] if m.group(1) else m.groups()[3:]
    try:return date(*map(int,groups)).isoformat()
    except (ValueError,TypeError):return None

def normalized(field,v):
    if field in ("decision_date","publication_date"):return norm_date(v)
    if not isinstance(v,str) or not v.strip() or not v.isprintable() or len(v)>300:return None
    if field=="category":
        raw=norm(v)
        return next((norm(k) for k in set(CATEGORY_TITLES.values()) if norm(k)==raw),raw)
    return norm(v)

def sha_text(v):
    return hashlib.sha256(str(v).encode("utf8")).hexdigest()

def item(field,status,reason,**extra):
    return dict(field=field,status=status,reason=reason,**extra)

def record(field,value,line,method):
    if not isinstance(value,str) or len(value)>300:return None
    value=value.strip(" \t\r\n").rstrip("。；;")
    if not value:return None
    normalized_value=normalized(field,value)
    valid=normalized_value is not None
    # Preserve malformed labeled fields as uncertainty, never silently discard
    # contradictory low-confidence or unreadable identifiers/dates.
    if field=="entity_identifier" and valid:
        upper=normalized_value.upper()
        valid=bool(re.fullmatch(r"[0-9ABCDEFGHJKLMNPQRTUWXY]{18}",upper) or re.fullmatch(r"DEMO-[A-Z0-9_-]{1,64}",upper))
    return dict(value=value,normalized=normalized_value if valid else None,valid_format=valid,file_id=line["file_id"],
                physical_page=line.get("physical_page"),document_page=line.get("document_page"),
                line=line["line"],method=method,basis=line["basis"],confidence=line.get("confidence"))

def labeled(line,label):
    # A semantic label must start the line, not an incidental mention elsewhere.
    raw=unicodedata.normalize("NFKC",line["text"]).strip()
    for token in sorted(ROLE_LABELS[label],key=len,reverse=True):
        s=unicodedata.normalize("NFKC",token)
        m=re.match(r"^"+re.escape(s)+r"(?:\s*:\s*|\s+)(.+)$",raw,re.IGNORECASE)
        if m:
            val=m.group(1).strip()
            # Never infer value from preceding/following unrelated lines.
            return val
        # OCR often adds spaces between Asian label glyphs; only permit removing
        # whitespace in the label when an explicit colon separates it and value.
        parts=raw.split(":",1)
        if len(parts)==2 and norm(parts[0])==norm(s):return parts[1].strip()
        if norm(raw)==norm(s)+":" or norm(raw)==norm(s):
            # Unambiguous terminal label; caller may consider immediately next line.
            return ""
    return None

def heading_category(line):
    raw=unicodedata.normalize("NFKC",line["text"]).strip()
    return next((v for k,v in CATEGORY_TITLES.items() if norm(raw)==norm(k)),None)

def extract_candidates(lines):
    fields=defaultdict(list)
    by_page=defaultdict(list)
    for line in lines:
        by_page[(line["file_id"],line["physical_page"])].append(line)
    for seq in by_page.values():
        seq.sort(key=lambda l:l["line"])
        for idx,line in enumerate(seq):
            for field in ROLE_LABELS:
                value=labeled(line,field)
                method="EXPLICIT_FIELD_LABEL"
                location=line
                if value=="" and idx+1<len(seq):
                    nex=seq[idx+1]
                    # Split-line label values are accepted only when the next line is
                    # directly adjacent and contains no recognized label. OCR confidence
                    # propagates conservatively from both label and value.
                    if nex["line"]==line["line"]+1 and all(labeled(nex,k) is None for k in ROLE_LABELS):
                        value=nex["text"]
                        loc=dict(nex)
                        if line["basis"]=="LOCAL_OCR" or nex["basis"]=="LOCAL_OCR":
                            loc["basis"]="LOCAL_OCR";loc["confidence"]=min(line.get("confidence") or 0,nex.get("confidence") or 0)
                        location=loc;method="EXPLICIT_FIELD_LABEL_NEXT_LINE"
                if value:
                    r=record(field,value,location,method)
                    if r:fields[field].append(r)
            category=heading_category(line)
            if category and line["line"]<=8:
                r=record("category",category,line,"DOCUMENT_TITLE")
                if r:fields["category"].append(r)
            raw=norm(line["text"])
            if line["line"]<=12 and re.fullmatch(DOC_RE,raw,re.IGNORECASE):
                r=record("document_no",line["text"],line,"STANDALONE_DOCUMENT_NUMBER")
                if r:fields["document_no"].append(r)
        # A dated signature footer is only a candidate on a document with a
        # recognized decision title on some page, a standalone date preceded by
        # a recognizable agency line, and near the end of the document.
    has_decision_title=any(r["method"]=="DOCUMENT_TITLE" for r in fields["category"])
    if has_decision_title:
        declared=[l["document_page"] for l in lines if l.get("document_page") is not None]
        last_decl=max(declared,default=None)
        for seq in by_page.values():
            if not seq:continue
            # Do not select an earlier page footer from a partial capture.
            if last_decl is not None and seq[0].get("document_page")!=last_decl:continue
            if seq[0].get("declared_total") is not None and seq[0].get("document_page")!=seq[0]["declared_total"]:continue
            for i in range(max(1,len(seq)-8),len(seq)):
                l=seq[i];prev=seq[i-1]
                if norm_date(l["text"]) and re.fullmatch(r".{3,100}(?:局|厅|委员会|人民政府|大队|支队|管理处|分局|bureau|commission|department)",norm(prev["text"]),re.IGNORECASE):
                    loc=dict(l)
                    if l["basis"]=="LOCAL_OCR" or prev["basis"]=="LOCAL_OCR":
                        loc["basis"]="LOCAL_OCR";loc["confidence"]=min(l.get("confidence") or 0,prev.get("confidence") or 0)
                    r=record("decision_date",l["text"],loc,"AGENCY_SIGNATURE_FOOTER")
                    if r:fields["decision_date"].append(r)
    return fields

def qualified(r):
    return r["basis"]=="PDF_EMBEDDED_TEXT" or (r["basis"]=="LOCAL_OCR" and type(r.get("confidence")) in (int,float) and r["confidence"]>=OCR_THRESHOLD)

def cite(r,show_values):
    out={k:r.get(k) for k in ("file_id","physical_page","document_page","line","method","basis","confidence")}
    out["valid_format"]=r["valid_format"];out["normalized_value_sha256"]=sha_text(r["normalized"] if r["normalized"] is not None else norm(r["value"]))
    if show_values:out["local_extracted_value"]=r["value"]
    return out

def compare(field,expect,candidates,all_lines,show_values):
    exp=normalized(field,expect) if expect not in (None,"") else None
    out={"citations":[cite(r,show_values) for r in candidates[:30]],"candidate_count":len(candidates)}
    if exp:
        out["expected_normalized_sha256"]=sha_text(exp)
        if show_values:out["local_expected_value"]=expect
    if any(not r["valid_format"] for r in candidates):
        return item(field,UNKNOWN,"MALFORMED_LABELED_FIELD_REVIEW",**out)
    values={r["normalized"] for r in candidates}
    high=[r for r in candidates if qualified(r)]
    high_vals={r["normalized"] for r in high}
    # Never ignore a conflicting candidate merely because it has lower confidence.
    if len(values)>1:return item(field,UNKNOWN,"CONFLICTING_LABELED_FIELDS_REVIEW",**out)
    if not candidates:
        if exp and any(exp in norm(l["text"]) for l in all_lines):
            return item(field,UNKNOWN,"EXPECTED_VALUE_MENTIONED_BUT_NOT_LABELED",**out)
        return item(field,UNKNOWN,"LABELED_FIELD_NOT_EXTRACTED",**out)
    if not exp:return item(field,UNKNOWN,"NO_INDEPENDENT_EXPECTED_FIELD",**out)
    if not high:return item(field,UNKNOWN,"ONLY_LOW_CONFIDENCE_OCR_FIELD",**out)
    actual=next(iter(high_vals))
    if actual!=exp:
        if exp in actual and field in ("subject_name","document_no"):
            return item(field,UNKNOWN,"LABELED_FIELD_HAS_EXTRA_CONTEXT_OR_NAME_VARIANT",**out)
        # An OCR mismatch is a contradiction candidate, not definitive failure.
        if any(r["basis"]=="PDF_EMBEDDED_TEXT" for r in high):
            return item(field,FAIL,"EXPLICIT_FIELD_CONTRADICTS_EXPECTED",**out)
        return item(field,UNKNOWN,"OCR_CONTRADICTION_REVIEW",**out)
    basis="PDF_EMBEDDED_TEXT" if any(r["basis"]=="PDF_EMBEDDED_TEXT" for r in high) else "LOCAL_OCR"
    return item(field,MATCH,"EXPLICIT_FIELD_MATCH",matched_basis=basis,
                matched_min_confidence=min((r.get("confidence") or 1 for r in high),default=1),**out)

def period_check(start,end,candidates,show_values):
    out={"citations":[cite(r,show_values) for r in candidates[:30]],"approved_period":{"start":start,"end":end}}
    if any(not r["valid_format"] for r in candidates):
        return item("decision_period",UNKNOWN,"MALFORMED_DECISION_DATE_REVIEW",**out)
    vals={r["normalized"] for r in candidates}
    if len(vals)!=1:return item("decision_period",UNKNOWN,"DECISION_DATE_AMBIGUOUS_OR_NOT_EXTRACTED",**out)
    high=[r for r in candidates if qualified(r)]
    if not high:return item("decision_period",UNKNOWN,"ONLY_LOW_CONFIDENCE_OCR_FIELD",**out)
    v=next(iter(vals))
    if start<=v<=end:return item("decision_period",MATCH,"EXTRACTED_DECISION_DATE_IN_APPROVED_PERIOD",**out)
    if any(r["basis"]=="PDF_EMBEDDED_TEXT" for r in high):return item("decision_period",FAIL,"EXTRACTED_DECISION_DATE_OUTSIDE_PERIOD",**out)
    return item("decision_period",UNKNOWN,"OCR_DATE_OUTSIDE_PERIOD_REVIEW",**out)

def worker_file(ent,project):
    # Explicit local project and pinned bytes only; this is a private subprocess
    # adapter, not a general extraction entry point.
    root=Path(project).absolute()
    path=Path(ent["path"]).absolute()
    safe_need(not str(root).startswith(("//","\\\\")) and ".." not in root.parts and ".." not in path.parts,"WORKER_PATH")
    safe_need(path.resolve().is_relative_to(root.resolve()),"WORKER_OUTSIDE_PROJECT")
    for item_path in (*reversed(path.parents),path):
        meta=item_path.lstat()
        safe_need(not stat.S_ISLNK(meta.st_mode) and not getattr(meta,"st_file_attributes",0)&1024,"WORKER_LINK")
    info=path.stat()
    safe_need(stat.S_ISREG(info.st_mode) and info.st_nlink==1 and 0<info.st_size==ent["bytes"]<=128*1024**2,"WORKER_SIZE")
    with path.open("rb") as src:digest=hashlib.file_digest(src,"sha256").hexdigest()
    safe_need(digest==ent["sha256"],"WORKER_HASH")
    return path

def worker_extract():
    request=json.load(sys.stdin)
    expected_session=os.environ.get("LZT_TECH_REVIEW_WORKER_SESSION")
    safe_need(bool(expected_session) and secrets.compare_digest(expected_session,request.get("worker_session","")),"PRIVATE_WORKER_REQUIRED")
    safe_need(request.get("ocr") is False,"PUBLIC_CORE_OCR_NOT_INCLUDED")
    total_chars=0
    for ent in request["files"]:
        fid=ent["file_id"]
        result=dict(file_id=fid,physical_pages=None,lines=[],state="UNKNOWN",ocr_pages=[],
                    extraction_issues=[])
        page_data=[]
        try:
            path=worker_file(ent,request["project"])
            if path.suffix.lower()==".pdf":
                try:
                    from pypdf import PdfReader
                    with path.open("rb") as f:
                        pdf=PdfReader(f,strict=False)
                        if pdf.is_encrypted:raise LocalReviewError("PDF_ENCRYPTED")
                        n=len(pdf.pages);result["physical_pages"]=n
                        safe_need(0<n<=MAX_PAGES,"PDF_PAGE_LIMIT")
                        for i,pg in enumerate(pdf.pages,1):
                            try:
                                text=(pg.extract_text() or "")
                                if len(text)>MAX_TEXT_PAGE:
                                    result["extraction_issues"].append({"page":i,"reason":"TEXT_PAGE_LIMIT"});text=text[:MAX_TEXT_PAGE]
                                page_data.append((i,text))
                            except Exception:
                                result["extraction_issues"].append({"page":i,"reason":"PDF_PAGE_TEXT_EXTRACTION_FAILED"})
                                page_data.append((i,""))
                except Exception as exc:
                    result["extraction_issues"].append({"reason":"PDF_PARSER_UNAVAILABLE_OR_FAILED","type":type(exc).__name__})
                if page_data:
                    result["state"]="PDF_TEXT_ATTEMPTED"
            elif path.suffix.lower() in (".png",".jpg",".jpeg"):
                try:
                    from PIL import Image
                    with Image.open(path) as im:
                        safe_need(im.width*im.height<=36_000_000,"IMAGE_SIZE_LIMIT")
                        im.verify()
                    result["physical_pages"]=1;page_data=[(1,"")];result["state"]="IMAGE_CONTAINER"
                except Exception as exc:result["extraction_issues"].append({"reason":"IMAGE_PARSER_FAILED","type":type(exc).__name__})
            else:result["extraction_issues"].append({"reason":"UNSUPPORTED_FILE_TYPE"})
            for i,text in page_data:
                if text.strip():
                    result["lines"].extend(dict(physical_page=i,line=j,text=line,basis="PDF_EMBEDDED_TEXT",confidence=None)
                          for j,line in enumerate(text.splitlines(),1) if line.strip())
                else:result["extraction_issues"].append({"page":i,"reason":"NO_EMBEDDED_TEXT_OCR_NOT_INCLUDED"})
            keep=[]
            for l in result["lines"]:
                if total_chars+len(l["text"])>MAX_TOTAL_TEXT:
                    result["extraction_issues"].append({"reason":"TOTAL_TEXT_LIMIT"});break
                keep.append(l);total_chars+=len(l["text"])
            result["lines"]=keep
        except Exception as exc:result["extraction_issues"].append({"reason":"EXTRACTION_FAILED","type":type(exc).__name__})
        # This stdout is a private subprocess pipe; parent never logs raw text.
        print(json.dumps(result,ensure_ascii=False,allow_nan=False),flush=True)
    return 0

def _extract_batch_once(project,files,ocr,max_ocr_pages,timeout):
    safe_need(ocr is False,"PUBLIC_CORE_OCR_NOT_INCLUDED")
    token=secrets.token_hex(32)
    request={"project":str(project),"worker_session":token,
             "files":[{"file_id":x["file_id"],"path":str(x["path"]),"bytes":x["bytes"],"sha256":x["sha256"]} for x in files],
             "ocr":ocr,"max_ocr_pages":max_ocr_pages}
    env={**os.environ,"PYTHONUTF8":"1","CUDA_VISIBLE_DEVICES":"","OMP_NUM_THREADS":"2","MKL_NUM_THREADS":"2",
         "LZT_TECH_REVIEW_WORKER_SESSION":token}
    from .runtime_process import extract_command, process_options
    worker=extract_command(__file__)
    raw="";state="OK"
    try:
        r=subprocess.run(worker,input=json.dumps(request),capture_output=True,encoding="utf8",
                         errors="replace",timeout=timeout,**process_options(env))
        raw=r.stdout
        if r.returncode:state="WORKER_EXIT_NONZERO"
    except subprocess.TimeoutExpired as e:
        raw=e.stdout or ""
        if isinstance(raw,bytes):raw=raw.decode("utf8","replace")
        state="WORKER_TIMEOUT_PARTIAL"
    except OSError:state="WORKER_START_FAILED"
    out={}
    for l in raw.splitlines():
        try:
            d=json.loads(l)
            if d.get("file_id") in {x["file_id"] for x in files}:out[d["file_id"]]=d
        except (ValueError,TypeError):continue
    return out,state

def merge_ocr_batch(baseline,baseline_state,enhanced,enhanced_state):
    """Each complete JSON line is emitted only after that file has finished.
    Missing OCR records never erase independent container/text checks.
    Conflicting observations are explicitly uncertain, not promoted.
    """
    out={}
    for fid in baseline.keys() | enhanced.keys():
        before=baseline.get(fid);after=enhanced.get(fid)
        if after is None:
            out[fid]={**before,"_record_worker_state":"OK","_ocr_batch_state":enhanced_state}
            continue
        merged={**after,"_record_worker_state":"OK","_ocr_batch_state":enhanced_state}
        if before and before.get("physical_pages") is not None:
            bp=before["physical_pages"];ap=after.get("physical_pages")
            if ap is None:
                merged["physical_pages"]=bp
            elif ap!=bp:
                merged["physical_pages"]=None
                merged["extraction_issues"]=[*merged.get("extraction_issues",[]),{"reason":"CONFLICTING_PHYSICAL_PAGE_OBSERVATIONS"}]
                merged["lines"]=[]
                out[fid]=merged;continue
            # OCR only reads pages without text. Keep independently extracted embedded
            # lines that were absent from the OCR run, and never overwrite a disagreement.
            existing={(x.get("physical_page"),x.get("line"),x.get("basis"),x.get("text")) for x in merged.get("lines",[])}
            merged["lines"]=[*merged.get("lines",[]),*(x for x in before.get("lines",[]) if (x.get("physical_page"),x.get("line"),x.get("basis"),x.get("text")) not in existing)]
            # If OCR did not parse an already readable file, retain its fast complete
            # extraction; the OCR path has no additional facts in this case.
            if not after.get("lines") and before.get("lines") and not before.get("extraction_issues"):
                merged={**before,"_record_worker_state":"OK","_ocr_batch_state":enhanced_state}
        out[fid]=merged
    return out


def extract_batch(project,files,ocr,max_ocr_pages,timeout):
    safe_need(ocr is False,"PUBLIC_CORE_OCR_NOT_INCLUDED")
    return _extract_batch_once(project,files,False,max_ocr_pages,timeout)


def read_task_snapshot(project,matter,manual,proof,queue,*,approved_manual=False):
    place=manual.project(project);src=proof.safe_path(place/"workflow.db")
    with closing(sqlite3.connect(src.as_uri()+"?mode=ro",uri=True,timeout=3)) as db:
        db.execute("PRAGMA query_only=ON");db.execute("PRAGMA trusted_schema=OFF")
        safe_need(db.execute("PRAGMA journal_mode").fetchone()[0] in ("delete","truncate","persist"),"DB_JOURNAL")
        row=db.execute("SELECT body FROM tasks WHERE id=?",(matter,)).fetchone()
        safe_need(row and isinstance(row[0],str) and len(row[0])<=4*1024**2,"TASK_MISSING_OR_TOO_LARGE")
        t=queue.read_task(matter,row[0]);raw=json.loads(row[0])
    safe_need(t["review"]=="approved","PLAN_APPROVAL_REQUIRED")
    safe_need(t["role"] in ("issuer","subsidiary") or (approved_manual and t["role"] in manual.NEW_CORPORATE),"CORPORATE_ONLY")
    return place,t,raw.get("evidence",[]),manual.identity(place)

def registration(evidence,path,sha,size,manual_binding=None,run=None):
    exact=[e for e in evidence if e.get("filename")==path.name and e.get("sha256")==sha and e.get("size")==size]
    if manual_binding is not None:
        exact=[e for e in exact if f"manual_public_single={manual_binding}; capture={run}; " in e.get("note","")]
    if len(exact)==1:return item("ledger_registration",MATCH,"REGISTERED_FILENAME_SIZE_SHA_MATCH")
    if len(exact)>1:return item("ledger_registration",FAIL,"DUPLICATE_EXACT_LEDGER_REGISTRATION")
    if any(e.get("filename")==path.name for e in evidence):return item("ledger_registration",FAIL,"REGISTERED_NAME_HASH_OR_CAPTURE_DIFFERS")
    if manual_binding:return item("ledger_registration",UNKNOWN,"CANDIDATE_NOT_YET_REGISTERED")
    return item("ledger_registration",FAIL,"SELECTED_FILE_NOT_REGISTERED_FOR_MATTER")

def file_report(f,x,extract_state,ledger):
    checks=[item("local_sha256",MATCH,"FILE_BYTES_MATCH_PINNED_SHA256"),ledger]
    pages=x.get("physical_pages")
    a,b=f.get("page_from"),f.get("page_to")
    expected_pages=(b-a+1) if a is not None and b is not None else f.get("expected_pages")
    if pages is None:checks.append(item("physical_pages",UNKNOWN,"PAGE_COUNT_NOT_READ"))
    elif expected_pages is None:checks.append(item("physical_pages",MATCH,"PHYSICAL_COUNT_EXTRACTED_NO_INDEPENDENT_EXPECTED",actual_pages=pages))
    elif pages==expected_pages:checks.append(item("physical_pages",MATCH,"PHYSICAL_COUNT_MATCHES_DECLARED_SPAN",actual_pages=pages,expected_pages=expected_pages))
    else:checks.append(item("physical_pages",FAIL,"PHYSICAL_COUNT_DIFFERS_FROM_DECLARED_SPAN",actual_pages=pages,expected_pages=expected_pages))
    kind=f.get("kind")
    ext=f["path"].suffix.lower()
    if kind=="ORIGINAL_PDF":
        if ext!=".pdf":checks.append(item("file_kind",FAIL,"IMAGE_OR_OTHER_FILE_CANNOT_BE_DECLARED_ORIGINAL_PDF"))
        elif pages is not None:checks.append(item("file_kind",MATCH,"PDF_CONTAINER_COMPATIBLE_WITH_DECLARED_KIND_NOT_SOURCE_PROOF"))
        else:checks.append(item("file_kind",UNKNOWN,"PDF_CONTAINER_NOT_PARSED"))
    elif kind in ("HOSTED_RENDER_SCREENSHOT","LOCAL_SCREENSHOT"):
        if ext in (".png",".jpg",".jpeg") and pages==1:
            checks.append(item("file_kind",MATCH,"SCREENSHOT_CONTAINER_COMPATIBLE_NOT_ORIGINAL"))
        elif ext not in (".png",".jpg",".jpeg"):checks.append(item("file_kind",FAIL,"SCREENSHOT_KIND_FILE_CONTAINER_MISMATCH"))
        else:checks.append(item("file_kind",UNKNOWN,"IMAGE_CONTAINER_NOT_PARSED"))
    elif kind=="PRINTED_PDF":
        checks.append(item("file_kind",MATCH if ext==".pdf" and pages is not None else UNKNOWN,"PRINTED_PDF_NOT_ORIGINAL"))
    else:checks.append(item("file_kind",UNKNOWN,"NO_INDEPENDENT_SOURCE_KIND_OR_OTHER_SUPPORT"))
    lines=x.get("lines",[])
    record_state=x.get("_record_worker_state",extract_state)
    complete=bool(lines and not x.get("extraction_issues") and record_state=="OK")
    checks.append(item("content_extraction",MATCH if complete else UNKNOWN,
                       "TEXT_OR_LOCAL_OCR_EXTRACTED_NOT_SEMANTIC_PROOF" if complete else "PARTIAL_CONTENT_EXTRACTION_REVIEW" if lines else "NO_READABLE_TEXT_NOT_ZERO_RESULT",
                       text_lines=sum(l.get("basis")=="PDF_EMBEDDED_TEXT" for l in lines),ocr_lines=sum(l.get("basis")=="LOCAL_OCR" for l in lines),
                       extraction_issues=x.get("extraction_issues",[]),worker_state=record_state,ocr_batch_state=x.get("_ocr_batch_state", "NOT_REQUESTED")))
    return {"file_id":f["file_id"],"kind_declared":kind,"file_sha256":f["sha256"],"checks":checks}

def semantic_checks(lines,expected,t,show_values):
    candidates=extract_candidates(lines)
    fields=("subject_name","entity_identifier","category","document_no","decision_date")
    if expected.get("publication_date"):fields+=("publication_date",)
    comparisons=[compare(k,expected.get(k),candidates.get(k,[]),lines,show_values) for k in fields]
    comparisons.append(period_check(t["start_date"],t["end_date"],candidates.get("decision_date",[]),show_values))
    s=next(x for x in comparisons if x["field"]=="subject_name")
    c=next(x for x in comparisons if x["field"]=="entity_identifier")
    comparisons.append(item("subject_identity_technical",
                            FAIL if FAIL in (s["status"],c["status"]) else MATCH if s["status"]==c["status"]==MATCH else UNKNOWN,
                            "NAME_AND_UNIQUE_CODE_BOTH_TECHNICALLY_MATCH" if s["status"]==c["status"]==MATCH else
                            "NAME_OR_CODE_CONTRADICTS_EXPECTED" if FAIL in (s["status"],c["status"]) else "NAME_AND_CODE_NOT_BOTH_VERIFIED"))
    return comparisons

ORIGINAL_PENDING_FLAG="ORIGINAL_EMBEDDED_USCC_NOT_FOUND_CANDIDATE_ONLY"
ORIGINAL_PENDING_NOTE="ORIGINAL EMBEDDED USCC NOT FOUND; IDENTITY REVIEW REQUIRED;"

def original_identity_gate(checks, *, original_pending=False, original_id_check=None):
    """A supporting document's matched identifier cannot satisfy an original PDF.
    A flagged missing-code candidate must re-enter strict intake before any upgrade.
    Keep contrary evidence explicit, and preserve citations without a match claim.
    """
    code=next(c for c in checks if c["field"]=="entity_identifier")
    identity=next(c for c in checks if c["field"]=="subject_identity_technical")
    support_only=(original_id_check is not None and original_id_check["status"]!=MATCH and code["status"]==MATCH)
    if not original_pending and not support_only:return False
    reason=("SUPPORTING_ID_NOT_ORIGINAL_ID" if support_only else "ORIGINAL_EMBEDDED_USCC_NOT_FOUND_CANDIDATE_ONLY")
    if code["status"]!=FAIL:
        previous=code["status"]
        for k in list(code):
            if k.startswith("matched_"):code.pop(k)
        code.update(status=UNKNOWN,reason=reason,aggregate_observation_status=previous)
    if identity["status"]!=FAIL:
        identity.update(status=UNKNOWN,reason="ORIGINAL_IDENTITY_REQUIRES_HUMAN_REVIEW")
    checks.append(item("original_identity_pending",UNKNOWN,"ORIGINAL_EMBEDDED_USCC_NOT_FOUND_CANDIDATE_ONLY" if original_pending else "SUPPORTING_ID_NOT_ORIGINAL_ID"))
    return True


def unresolved(report):
    groups={}
    def add(check,scope):
        st=check["status"]
        if st==MATCH:return
        key=(scope,check["field"])
        groups[key]={"scope":scope,"field":check["field"],"action":"RESOLVE_CONFLICT" if st==FAIL else "HUMAN_REVIEW_NEEDED","reason":check["reason"]}
    for i in report.get("binding_checks",[]):add(i,"binding")
    for f in report.get("files",[]):
        for i in f["checks"]:add(i,f["file_id"])
    for d in report.get("documents",[]):
        for i in d["checks"]:
            if i["field"]=="subject_identity_technical":continue # component checks already identify the missing fields
            add(i,d["document_id"])
    groups[("external","source_origin_authorization_coverage")]={"scope":"external","field":"source_origin_authorization_coverage","action":"HUMAN_REVIEW_NEEDED","reason":"OFFICIAL_BYTES_ORIGIN_LIVE_SITE_COVERAGE_AND_AUTHORITY_NOT_AUTOMATED"}
    groups[("legal","legal_significance")]={"scope":"legal","field":"legal_significance","action":"HUMAN_REVIEW_NEEDED","reason":"NO_AUTOMATED_MATERIALITY_OR_LEGAL_CONCLUSION"}
    return list(groups.values())

def final_report(report):
    checks=list(report.get("binding_checks",[]))
    for f in report.get("files",[]):checks+=f["checks"]
    for d in report.get("documents",[]):checks+=d["checks"]
    report["technical_counts"]={s:sum(i["status"]==s for i in checks) for s in (MATCH,FAIL,UNKNOWN)}
    report["human_todos"]=unresolved(report)
    report["technical_conflicts_present"]=any(i["status"]==FAIL for i in checks)
    report["all_mechanical_checks_reconciled"]=bool(checks) and all(i["status"]==MATCH for i in checks)
    report["ready_for_legal_review"]=False
    report["verified"]=False;report["legal_conclusion"]=None
    report["official_origin_verified"]=False;report["full_site_coverage"]=False
    return report

def invalid_report(mode,code):
    return final_report(dict(schema=VERSION,mode=mode,binding_checks=[item("binding_integrity",FAIL,code)],
                             files=[],documents=[],notice=BASE_NOTICE))

def review_manual(root,binding,run,ocr=False,max_ocr_pages=4,timeout=90,show_values=False):
    safe_need(ocr is False,"PUBLIC_CORE_OCR_NOT_INCLUDED")
    manual,proof,queue=core_modules()
    try:
        place,info,t,manifest,paths,manifest_sha=manual.checked(root,binding,run,reinspect=False)
        if ORIGINAL_PENDING_FLAG in manifest.get("flags",[]):
            # Earlier registered candidates may predate stricter absence/contradiction checks.
            # For this explicit exception re-read exact pinned original before technical export.
            place,info,t,manifest,paths,manifest_sha=manual.checked(root,binding,run,reinspect=True)
        place,t2,evidence,ident=read_task_snapshot(place,t["matter_id"],manual,proof,queue,approved_manual="corporate_approval_id" in info)
        safe_need(t2["revision"]==t["revision"] and ident==info["project_identity"],"STALE_APPROVAL")
        binding_checks=[item("binding_integrity",MATCH,"ROUND35_EXPECTED_MANIFEST_APPROVAL_HASHES_MATCH"),
                        item("current_plan_approval",MATCH,"CURRENT_INDEPENDENT_APPROVAL_REVISION_MATCH"),
                        dict(registration(evidence,paths[0],manifest_sha,paths[0].stat().st_size,binding,run),field="manifest_ledger_registration")]
        files=[]
        for i,(f,p) in enumerate(zip(manifest["files"],paths[1:]),1):
            files.append(dict(file_id=f"F{i:02}",path=p,sha256=f["sha256"],bytes=f["bytes"],
                              kind=f["kind"],page_from=f["page_from"],page_to=f["page_to"]))
        extracted,state=extract_batch(place,files,ocr,max_ocr_pages,timeout)
        all_lines=[];reports=[]
        total=manifest["observed"]["declared_document_pages"]
        for f in files:
            x=extracted.get(f["file_id"],{})
            reports.append(file_report(f,x,state,registration(evidence,f["path"],f["sha256"],f["bytes"],binding,run)))
            same_span=x.get("physical_pages")==f["page_to"]-f["page_from"]+1
            for l in x.get("lines",[]):
                all_lines.append(dict(l,file_id=f["file_id"],document_page=f["page_from"]+l["physical_page"]-1 if same_span else None,declared_total=total))
        expected=dict(subject_name=info["name"],entity_identifier=info["entity_identifier"],category=info["category"],
                      document_no=info["document_no"],decision_date=info["decision_date"],publication_date=manifest["observed"].get("publication_date"))
        sem=semantic_checks(all_lines,expected,t,show_values)
        originals=[f for f in files if f["kind"]=="ORIGINAL_PDF"]
        original_id_check=None
        if originals:
            original_ids={f["file_id"] for f in originals};original_lines=[l for l in all_lines if l["file_id"] in original_ids]
            original_candidates=extract_candidates(original_lines)
            original_id_check=compare("entity_identifier",expected["entity_identifier"],original_candidates.get("entity_identifier",[]),original_lines,show_values)
        original_identity_pending=original_identity_gate(sem,original_pending=ORIGINAL_PENDING_FLAG in manifest.get("flags",[]),original_id_check=original_id_check)
        if not originals:
            sem.append(item("declared_original_pdf",UNKNOWN,"ONLY_SCREENSHOTS_OR_OTHER_SUPPORT_NOT_ORIGINAL"))
        elif all(extracted.get(f["file_id"],{}).get("physical_pages")==f["page_to"]-f["page_from"]+1 for f in originals):
            sem.append(item("declared_original_pdf",MATCH,"OPERATOR_DECLARED_ORIGINAL_PDF_CONTAINER_ONLY"))
        else:sem.append(item("declared_original_pdf",UNKNOWN,"DECLARED_ORIGINAL_PDF_CONTAINER_OR_PAGE_COUNT_NOT_RECONCILED"))
        valid_by_kind=defaultdict(set)
        for f in files:
            if extracted.get(f["file_id"],{}).get("physical_pages")==f["page_to"]-f["page_from"]+1:
                valid_by_kind[f["kind"]].update(range(f["page_from"],f["page_to"]+1))
        sem.append(item("document_declared_coverage",MATCH if any(len(v)==total for v in valid_by_kind.values()) else UNKNOWN,
                        "DECLARED_PAGE_RANGES_AND_PHYSICAL_COUNTS_NOT_OFFICIAL_COMPLETENESS",declared_pages=total))
        # Recheck immutable candidate bytes, approval, and ledger after extraction.
        _,_,current,_,_,again=manual.checked(root,binding,run,reinspect=False)
        _,new_t,new_e,new_id=read_task_snapshot(place,t["matter_id"],manual,proof,queue,approved_manual="corporate_approval_id" in info)
        safe_need(current["revision"]==t["revision"]==new_t["revision"] and again==manifest_sha
                  and new_id==ident and new_e==evidence,"SOURCE_OR_LEDGER_CHANGED_DURING_REVIEW")
        return final_report(dict(schema=VERSION,mode="manual_public_single",binding_id=binding,capture_id=run,
                matter_id=t["matter_id"],review_revision=t["revision"],binding_checks=binding_checks,files=reports,
                original_identity_pending=original_identity_pending,
                documents=[{"document_id":"SINGLE_DOCUMENT","checks":sem}],notice=BASE_NOTICE))
    except (manual.Refused,LocalReviewError) as exc:
        code=str(exc);return invalid_report("manual_public_single",code if re.fullmatch(r"[A-Z0-9_]{1,100}",code) else "BINDING_OR_LOCAL_INTEGRITY_FAILED")
    except Exception as exc:return invalid_report("manual_public_single","BINDING_OR_LOCAL_INTEGRITY_FAILED_"+type(exc).__name__.upper())

def review_ledger(root,matter,selected,expected_path=None,ocr=False,max_ocr_pages=4,timeout=90,show_values=False):
    safe_need(ocr is False,"PUBLIC_CORE_OCR_NOT_INCLUDED")
    manual,proof,queue=core_modules()
    try:
        place,t,evidence,ident=read_task_snapshot(root,matter,manual,proof,queue)
        expected={"subject_name":t["name"]};kind="OTHER_PUBLIC_SUPPORT";declared=None
        exp_path=None;expect_sha=None
        if expected_path is not None:
            exp_path=proof.safe_path(Path(expected_path).absolute())
            safe_need(exp_path.resolve().is_relative_to(place.resolve()),"EXPECTED_FORM_OUTSIDE_PROJECT")
            form,expect_sha=proof.read(exp_path)
            allowed={"matter_id","review_revision","identity_source","entity_identifier","category","document_no","decision_date","publication_date","kind","declared_document_pages","synthetic"}
            safe_need(type(form) is dict and set(form)<=allowed and form.get("matter_id")==matter and form.get("review_revision")==t["revision"],
                      "INDEPENDENT_EXPECTED_FORM_STALE_OR_INVALID")
            safe_need(form.get("identity_source") in ("business_license","official_register","reviewed_project_record"),"INDEPENDENT_IDENTITY_SOURCE_REQUIRED")
            for field in ("entity_identifier","category","document_no","decision_date","publication_date"):
                if field in form:
                    safe_need(normalized(field,form[field]) is not None,"EXPECTED_FIELD_INVALID")
                    expected[field]=form[field]
            if "entity_identifier" in expected:
                safe_need(type(form.get("synthetic",False)) is bool,"EXPECTED_SYNTHETIC_FLAG_INVALID")
                proof.check_identifier(expected["entity_identifier"],"test.example" if form.get("synthetic") else "official.gov.cn")
            kind=form.get("kind",kind);safe_need(kind in KINDS,"EXPECTED_KIND_INVALID")
            declared=form.get("declared_document_pages")
            safe_need(declared is None or (type(declared) is int and 1<=declared<=MAX_PAGES),"EXPECTED_PAGE_COUNT_INVALID")
        safe_need(1<=len(selected)<=20,"FILE_COUNT_LIMIT")
        files=[];total_size=0;seen=set()
        for ix,raw in enumerate(selected,1):
            p=proof.safe_path(Path(raw).absolute())
            safe_need(p.resolve().is_relative_to(place.resolve()),"SELECTED_FILE_OUTSIDE_PROJECT")
            safe_need(p.suffix.lower() in (".pdf",".png",".jpg",".jpeg"),"SELECTED_FILE_TYPE")
            size=p.stat().st_size;total_size+=size;safe_need(0<size<=128*1024**2 and total_size<=256*1024**2,"SELECTED_FILE_SIZE_LIMIT")
            sha=proof.read(p,size);safe_need(sha not in seen,"DUPLICATE_SELECTED_FILE");seen.add(sha)
            reg=registration(evidence,p,sha,size)
            bound_kind=kind;missing_original=False
            if reg["status"]==MATCH:
                records=[r for r in evidence if r.get("filename")==p.name and r.get("sha256")==sha and r.get("size")==size]
                notes=[r.get("note","") for r in records]
                if any(ORIGINAL_PENDING_NOTE in note for note in notes):
                    missing_original=True
                    link=re.match(r"manual_public_single=([0-9a-f]{32}); capture=([0-9a-f]{32});",notes[0])
                    safe_need(link is not None,"MISSING_ORIGINAL_CAPTURE_BINDING")
                    _,_,mt,md,mpaths,_=manual.checked(place,*link.groups(),reinspect=True)
                    safe_need(mt["matter_id"]==matter and mt["revision"]==t["revision"] and ORIGINAL_PENDING_FLAG in md.get("flags",[]),"MISSING_ORIGINAL_CAPTURE_BINDING")
                    actual=[f for f,archive in zip(md["files"],mpaths[1:]) if archive.resolve()==p.resolve() and f["sha256"]==sha]
                    safe_need(len(actual)==1,"MISSING_ORIGINAL_CAPTURE_FILE_BINDING")
                    bound_kind=actual[0]["kind"]
            files.append(dict(file_id=f"F{ix:02}",path=p,sha256=sha,bytes=size,kind=bound_kind,expected_pages=declared,registration=reg,missing_original=missing_original))
        # Do not extract any file that does not match an independently registered fingerprint.
        good=[f for f in files if f["registration"]["status"]==MATCH]
        extracted,state=extract_batch(place,good,ocr,max_ocr_pages,timeout) if good else ({}, "NO_REGISTERED_INPUT")
        reports=[];documents=[]
        for f in files:
            reg=f["registration"];x=extracted.get(f["file_id"],{})
            if reg["status"]!=MATCH:
                reports.append({"file_id":f["file_id"],"kind_declared":kind,"file_sha256":f["sha256"],
                                "checks":[item("local_sha256",FAIL,"FILE_NOT_MATCHED_TO_PINNED_LEDGER_SHA256"),reg]})
                continue
            reports.append(file_report(f,x,state,reg))
            lines=[dict(l,file_id=f["file_id"],document_page=l["physical_page"],declared_total=x.get("physical_pages"))
                   for l in x.get("lines",[])]
            semantic=semantic_checks(lines,expected,t,show_values)
            if f.get("missing_original"):
                original_identity_gate(semantic,original_pending=True,original_id_check=item("entity_identifier",UNKNOWN,"SUPPORTING_ID_NOT_ORIGINAL_ID") if f["kind"]!="ORIGINAL_PDF" else None)
            documents.append({"document_id":f["file_id"],"checks":semantic})
        _,new_t,new_e,new_ident=read_task_snapshot(place,matter,manual,proof,queue)
        safe_need(new_t["revision"]==t["revision"] and new_e==evidence and new_ident==ident,"SOURCE_OR_LEDGER_CHANGED_DURING_REVIEW")
        for f in files:safe_need(proof.read(f["path"],f["bytes"])==f["sha256"],"SOURCE_CHANGED_DURING_REVIEW")
        if exp_path:safe_need(proof.read(exp_path)[1]==expect_sha,"EXPECTED_FORM_CHANGED_DURING_REVIEW")
        return final_report(dict(schema=VERSION,mode="selected_ledger_evidence",matter_id=matter,review_revision=t["revision"],
                binding_checks=[item("current_plan_approval",MATCH,"CURRENT_APPROVAL_REVISION_READ"),
                                item("expected_document_binding",MATCH if expect_sha else UNKNOWN,
                                     "OPERATOR_SELECTED_FORM_BOUND_TO_CURRENT_APPROVAL_NOT_SOURCE_PROOF" if expect_sha else "ONLY_PROJECT_SUBJECT_AND_PERIOD_AVAILABLE")],
                files=reports,documents=documents,original_identity_pending=any(f.get("missing_original") for f in files),notice=BASE_NOTICE))
    except (LocalReviewError,manual.Refused) as exc:
        code=str(exc);return invalid_report("selected_ledger_evidence",code if re.fullmatch(r"[A-Z0-9_]{1,100}",code) else "LOCAL_INTEGRITY_FAILED")
    except Exception as exc:return invalid_report("selected_ledger_evidence","LOCAL_INTEGRITY_FAILED_"+type(exc).__name__.upper())

def save_report(report,out):
    manual,proof,queue=core_modules()
    out=Path(out).absolute();manual.normal_dir(out.parent)
    safe_need(not out.exists() and not out.is_symlink(),"OUTPUT_MUST_BE_NEW")
    out.mkdir()
    with (out/"technical-review.json").open("x",encoding="utf8") as f:json.dump(report,f,ensure_ascii=False,indent=2,allow_nan=False);f.write("\n")
    with (out/"technical-checks.csv").open("x",encoding="utf-8-sig",newline="") as f:
        w=csv.writer(f);w.writerow(["scope","field","status","reason","matched_basis","candidate_count"])
        for x in report.get("binding_checks",[]):w.writerow(["binding",x["field"],x["status"],x["reason"],x.get("matched_basis",""),x.get("candidate_count","")])
        for section,ident in (("files","file_id"),("documents","document_id")):
            for row in report.get(section,[]):
                for x in row["checks"]:w.writerow([row[ident],x["field"],x["status"],x["reason"],x.get("matched_basis",""),x.get("candidate_count","")])
    with (out/"human-todos.csv").open("x",encoding="utf-8-sig",newline="") as f:
        w=csv.writer(f);w.writerow(["scope","field","action","reason"])
        for x in report["human_todos"]:w.writerow([x[k] for k in ("scope","field","action","reason")])

def main(argv=None):
    if argv is None and len(sys.argv)==2 and sys.argv[1]=="_extract-worker":return worker_extract()
    p=argparse.ArgumentParser(prog="technical_review",allow_abbrev=False)
    sub=p.add_subparsers(dest="mode",required=True)
    for mode in ("manual","ledger"):
        x=sub.add_parser(mode,allow_abbrev=False)
        x.add_argument("project",type=Path)
        if mode=="manual":x.add_argument("binding");x.add_argument("capture")
        else:
            x.add_argument("matter");x.add_argument("--file",action="append",required=True,type=Path)
            x.add_argument("--expect",type=Path,help="本项目内独立预期，需当前审批版本")
        x.add_argument("out",type=Path)
        x.add_argument("--ocr",action="store_true",help="This edition excludes OCR; explicit request is refused")
        x.add_argument("--max-ocr-pages",type=int,default=4)
        x.add_argument("--timeout",type=int,default=90)
        x.add_argument("--include-values",action="store_true",help="明确允许在本机报告列显示已提取字段值；默认仅哈希")
    a=p.parse_args(argv)
    try:
        safe_need(a.ocr is False,"PUBLIC_CORE_OCR_NOT_INCLUDED")
        safe_need(1<=a.max_ocr_pages<=10 and 10<=a.timeout<=180,"EXTRACTION_LIMIT_INVALID")
        kwargs=dict(ocr=a.ocr,max_ocr_pages=a.max_ocr_pages,timeout=a.timeout,show_values=a.include_values)
        if a.mode=="manual":report=review_manual(a.project,a.binding,a.capture,**kwargs)
        else:report=review_ledger(a.project,a.matter,a.file,a.expect,**kwargs)
        save_report(report,a.out)
        print(json.dumps(dict(status="CONFLICT" if report["technical_counts"][FAIL] else "TECHNICAL_REVIEW_ONLY",
                              technical_counts=report["technical_counts"],human_todos=len(report["human_todos"]),
                              verified=False,legal_conclusion=None),ensure_ascii=False))
        return 3 if report["technical_counts"][FAIL] else 0
    except LocalReviewError as exc:
        print(str(exc),file=sys.stderr);return 2
    except Exception as exc:
        print("LOCAL_REPORT_FAILED_"+type(exc).__name__.upper(),file=sys.stderr);return 2

if __name__=="__main__":sys.exit(main())

