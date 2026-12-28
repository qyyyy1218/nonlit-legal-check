"""Offline evidence selection and manifest intake, compatible with a4-dot proof.
No browser/session access, automatic collection or legal findings.
"""
from . import display
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import time
from datetime import datetime, timezone
from math import ceil
from uuid import uuid4
import zlib

try:
    from . import bridge, proof
except ImportError:
    from lztcore import bridge, proof

STOP_STATES = ("login", "captcha", "authorization", "rate_limit", "denied",
               "error", "unknown", "pending_generation")
FILE_LIMIT = 128 * 1024**2
MAX_PAGES = 500

def need(ok, msg):
    if not ok:
        raise ValueError(msg)

def strict_dict(obj, keys):
    need(type(obj) is dict and set(obj) == set(keys),
         "Unexpected/missing fields; no extra credentials or sensitive fields accepted")

def label(value, field, max_len=256):
    need(isinstance(value, str) and value.strip() == value and value.isprintable()
         and 0 < len(value) <= max_len, f"Invalid {field}")
    return value

def integer(value, lo, hi, field):
    need(type(value) is int and lo <= value <= hi, f"Invalid {field}")
    return value

def utc_now():
    return datetime.now(timezone.utc)

def dump_new(path, payload):
    with Path(path).open("x", encoding="utf-8", newline="\n") as f:
        json.dump(payload, f, ensure_ascii=False, sort_keys=True, indent=2)
        f.write("\n")

def bound(project, run):
    # Do not resolve an unchecked symlink/reparse point to a different project.
    proof.safe_path(Path(project) / "workflow.db")
    root = bridge.project(Path(project))
    folder, meta, expected, group, job, handoff = bridge.load(root, run)
    need(meta["expected_sha256"] == proof.read(folder / "expected.json")[1],
         "Approved expected hash changed")
    return root, folder, meta, expected, group, job, handoff

def output_path(folder, output):
    p = Path(output)
    if not p.is_absolute():
        p = folder / p
    need(p.parent.absolute() == folder.absolute() and
         re.fullmatch(r"intake-[A-Za-z0-9_-]{1,64}", p.name) is not None,
         "Output must be a fresh intake-NAME child of the approved private handoff")
    need(not p.exists() and not p.is_symlink(), "Output already exists; never overwrite")
    return p

_PDF_PROGRAM = r"""
import json, sys, warnings, re, unicodedata
warnings.filterwarnings('ignore')
def norm(s):
    return re.sub(r"[^\w]", "", unicodedata.normalize("NFKC",s).casefold())
hints=json.loads(sys.stdin.read() or "{}")
needles={k:norm(v) for k,v in hints.items() if not k.startswith("_") and isinstance(v,str) and norm(v)}
found={k:False for k in needles}
missing_mode=hints.get("_missing_identifier_candidate") is True
profile=hints.get("_official_single_profile")
profile_mode=profile in ("EIA_ZHANJIANG_ORIGINAL","SSE_DISCIPLINARY_ORIGINAL")
profile_header=False;profile_footer=False;profile_dispositive=False;profile_party_index=None
profile_code_conflict=False;profile_competing_party=False;profile_anchor_counts=0
exact_name=False;exact_doc=False;identifier_like=False;conflicting_label=False
label_additions={
    "subject_name":("当事人", "企业名称", "单位名称", "申请人", "建设单位", "行政相对人", "公司名称", "被许可人", "受文单位", "审批对象"),
    "document_no":("文号", "决定文书号", "批复文号", "审批文号", "行政许可决定文书号"),
    "entity_identifier":("统一社会信用代码", "统一信用代码", "社会信用代码", "Unified Social Credit Code", "USCC", "Entity Identifier")}
labelsets=hints.get("_identity_label_sets") or {}
labels={k:tuple(dict.fromkeys(label_additions[k]+tuple(labelsets.get(k,())))) for k in label_additions}

def parse_label(line,field):
    raw=unicodedata.normalize("NFKC",line).strip()
    for token in sorted(labels[field],key=len,reverse=True):
        cleaned=norm(token)
        # Explicit colon permits normalization of label punctuation and whitespace.
        parts=raw.split(":",1)
        if len(parts)==2 and norm(parts[0])==cleaned:return parts[1].strip()
        # Like technical_review: label at beginning and explicit whitespace/colon separator.
        pattern=r"[\s\W_]*".join(re.escape(c) for c in cleaned)
        match=re.match(r"^"+pattern+r"(?:\s*:\s*|\s+)(.+)$",raw,re.IGNORECASE)
        if match:return match.group(1).strip()
        if norm(raw)==cleaned:return ""
    return None

def profile_compact(s):return "".join(unicodedata.normalize("NFKC",s).split())
def profile_page(lines,page_count,index):
    # Exact, narrow positive layouts observed on the two official original PDFs.
    # This does not verify source byte origin, identity, legal classification or effect.
    name=profile_compact(hints.get("name",""))
    doc=needles.get("document_no")
    items=[(i,profile_compact(x)) for i,x in enumerate(lines) if x.strip()]
    top=items[:18] if index==0 else []
    vals=[v for _,v in items]
    first=[v for _,v in top]
    header=False;footer=False;dispositive=False;party_index=None;competing=False
    anchor_count=0
    signer="湛江市生态环境局" if profile=="EIA_ZHANJIANG_ORIGINAL" else "上海证券交易所"
    dates=[]
    for a,b in zip(vals,vals[1:]):
        if a==signer:
            m=re.fullmatch(r"([0-9]{4})年([0-9]{1,2})月([0-9]{1,2})日",b)
            if m:dates.append(f"{int(m.group(1)):04}-{int(m.group(2)):02}-{int(m.group(3)):02}")
    if dates:footer=index==page_count-1 and dates==[hints.get("_profile_decision_date")]
    if dates and not footer:competing=True
    if profile=="EIA_ZHANJIANG_ORIGINAL":
        numbers=[i for i,v in enumerate(first) if re.fullmatch(r"湛开环建〔[0-9]{4}〕[0-9]{1,6}号",v)]
        anchor_count=sum(bool(re.fullmatch(r"湛开环建〔[0-9]{4}〕[0-9]{1,6}号",v)) for v in vals)
        if len(numbers)==1:
            j=numbers[0]
            if j+3<len(first):
                heading=first[j+1]+first[j+2]
                addressees=[i for i,v in enumerate(first) if re.fullmatch(r".+公司:",v)]
                header=(norm(first[j])==doc and re.fullmatch(r"关于[\u3400-\u9fffA-Za-z0-9()·]{3,140}项目环境影响报告表的批复",heading) is not None and
                        first[j+3]==name+":" and addressees==[j+3])
        # A positive EIA approval body is distinct from a mere public notice.
        dispositive=("批复如下:" in "".join(vals) or "批复如下：" in "".join(vals))
    else:
        titles=[i for i,v in enumerate(first) if v=="纪律处分决定书"]
        anchor_count=sum(bool(re.fullmatch(r"〔[0-9]{4}〕[0-9]{1,8}号",v)) for v in vals)
        if len(titles)==1:
            j=titles[0]
            if j>=1 and j+7<len(first):
                heading=first[j+3]+first[j+4]
                expected_party=re.fullmatch(re.escape(name)+r",A股证券简称:[^;]{1,20}",first[j+6])
                stock_line=re.fullmatch(r"[^;,]{1,20},A股证券代码:[0-9]{6};",first[j+7])
                header=(first[j-1]==signer and re.fullmatch(r"〔[0-9]{4}〕[0-9]{1,8}号",first[j+1]) is not None and
                        norm(first[j+1])==doc and re.fullmatch(r"─{3,}",first[j+2]) is not None and
                        heading=="关于对"+name+"及有关责任人予以公开谴责的决定" and first[j+5]=="当事人:" and
                        expected_party is not None and stock_line is not None)
                if header:party_index=top[j+5][0]
        company_openings=[i for i,v in items if re.match(r"^[^,;:。]{2,128}公司[,;:]",v)]
        if company_openings:
            expected_open=top[titles[0]+6][0] if header else None
            if any(i!=expected_open for i in company_openings):competing=True
        body="".join(vals)
        # Explicit company is a direct addressee of the dispositive sentence, not only a mention.
        dispositive=re.search(r"本所作出如下纪律处分决定:对"+re.escape(name)+r"及[^。]{1,400}予以公开谴责。",body) is not None
    return header,footer,dispositive,party_index,competing,anchor_count

try:
    from pypdf import PdfReader
except ImportError:
    print(json.dumps({"state":"parser_missing"})); raise SystemExit(0)
try:
    reader=PdfReader(sys.argv[1], strict=True)
    if reader.is_encrypted:
        print(json.dumps({"state":"encrypted_review"})); raise SystemExit(0)
    n=len(reader.pages)
    if not 1 <= n <= 300:
        print(json.dumps({"state":"page_limit_review","page_count":n})); raise SystemExit(0)
    txt=0
    extraction_failed=0
    for page_index,page in enumerate(reader.pages):
        try:
            raw=page.extract_text() or ""
            txt+=bool(raw.strip())
            # Presence hints only; cap inspected text and never return extracted contents.
            visible=norm(raw[:200000])
            for k,v in needles.items():
                found[k] |= v in visible
            if profile_mode:
                lines=[x.strip() for x in raw[:200000].splitlines()]
                ph,pf,pd,pi,comp,acount=profile_page(lines,n,page_index)
                profile_header |= ph;profile_footer |= pf;profile_dispositive |= pd
                profile_competing_party |= comp or len(raw)>200000
                profile_anchor_counts += acount
                profile_party_index=pi
            if missing_mode or profile_mode:
                # Absence is only absence from fully inspected embedded text, never proof of document identity.
                if len(raw)>200000: identifier_like=True
                compact=unicodedata.normalize("NFKC",raw[:200000]).upper()
                # Reject label presence even if split/malformed, or any code-like
                # token with spaces, dashes or dots: fail closed on ambiguity.
                # Exact token boundaries: a 20-digit engineering project code is not an 18-digit USCC.
                code_compact=re.sub(r"[\s.·\-‐‑‒–—―−]", "",compact)
                code_pattern=r"(?<![0-9A-Z])[0-9A-Z]{18}(?![0-9A-Z])"
                code_lines=[re.sub(r"[\s.·\-‐‑‒–—―−]", "",x) for x in compact.splitlines()]
                if any(re.search(code_pattern,x) for x in [code_compact,*code_lines]) or any(norm(token) in norm(compact) for token in labels["entity_identifier"]):
                    identifier_like=True
                # Broken code over adjacent lines remains suspicious, without concatenating unrelated Chinese labels.
                for i in range(len(code_lines)):
                    if not re.fullmatch(r"[0-9A-Z]{1,17}",code_lines[i]):continue
                    merged=code_lines[i]
                    for next_part in code_lines[i+1:i+18]:
                        if not re.fullmatch(r"[0-9A-Z]{1,17}",next_part):break
                        merged+=next_part
                        if len(merged)==18:identifier_like=True
                        if len(merged)>=18:break
                lines=[x.strip() for x in raw[:200000].splitlines()]
                for ix,line in enumerate(lines):
                    value=norm(line)
                    if value==needles.get("name"):exact_name=True
                    if value==needles.get("document_no"):exact_doc=True
                    for field,key in (("subject_name","name"),("document_no","document_no")):
                        actual=parse_label(line,field)
                        if actual is None:continue
                        if actual=="" and ix+1<len(lines) and all(parse_label(lines[ix+1],k) is None for k in labels):
                            # Only the exact direct-party heading+stock-line validated by the SSE
                            # profile can interpret this company-first line; no generic split-label relaxation.
                            if profile_mode and profile=="SSE_DISCIPLINARY_ORIGINAL" and field=="subject_name" and page_index==0 and ix==profile_party_index:
                                actual=hints["name"]
                            else:actual=lines[ix+1]
                        if norm(actual)!=needles.get(key):conflicting_label=True
                        elif field=="subject_name":exact_name=True
                        else:exact_doc=True
                    if profile_mode:
                        code_label=parse_label(line,"entity_identifier")
                        if code_label is not None:
                            if code_label=="" and ix+1<len(lines) and all(parse_label(lines[ix+1],k) is None for k in labels):code_label=lines[ix+1]
                            if norm(code_label)!=needles.get("entity_identifier"):profile_code_conflict=True
        except Exception: extraction_failed += 1
    state="text_present" if txt else "no_embedded_text"
    if extraction_failed: state="text_inspection_error"
    result={"state":state,"page_count":n,"pages_with_embedded_text":txt,
      "pages_text_inspection_error":extraction_failed,
      "embedded_text_presence_hints":found if txt else None}
    if missing_mode:
        result["missing_identifier_candidate_detail"]={"all_pages_text_inspected":txt==n and extraction_failed==0,
            "exact_name_line_or_label":exact_name,"exact_document_line_or_label":exact_doc,
            "identifier_like_text_detected":identifier_like,"conflicting_labeled_value_detected":conflicting_label}
    if profile_mode:
        result["official_single_profile_detail"]={"profile":profile,"all_pages_text_inspected":txt==n and extraction_failed==0,
            "direct_party_document_category_date_anchors":profile_header and profile_footer and profile_dispositive and profile_anchor_counts==1 and not profile_competing_party,
            "conflicting_labeled_value_detected":conflicting_label or profile_code_conflict}
    print(json.dumps(result))
except Exception:
    print(json.dumps({"state":"pdf_parse_error"}))
"""
def inspect_pdf(path,hints=None):
    hints=dict(hints or {})
    if hints.get("_missing_identifier_candidate") is True or hints.get("_official_single_profile") in ("EIA_ZHANJIANG_ORIGINAL","SSE_DISCIPLINARY_ORIGINAL"):
        from .technical_review import ROLE_LABELS
        hints["_identity_label_sets"]={k:list(ROLE_LABELS[k]) for k in ("subject_name","document_no","entity_identifier")}
    else:hints.pop("_identity_label_sets",None)
    with path.open("rb") as f:
        head = f.read(8)
        f.seek(max(0, path.stat().st_size - 2048))
        tail = f.read()
    need(head.startswith(b"%PDF-") and tail.rstrip().endswith(b"%%EOF"),
         "Incomplete or non-PDF file")
    try:
        from .runtime_process import probe_command, process_options
        proc = subprocess.run(probe_command("_intake-pdf-probe", _PDF_PROGRAM, path),
                              capture_output=True, text=True, encoding="utf-8",
                              input=json.dumps(hints or {},ensure_ascii=False),
                              errors="replace", timeout=25, **process_options())
        if proc.returncode:
            return {"state":"parser_failed_review"}
        return json.loads(proc.stdout)
    except subprocess.TimeoutExpired:
        return {"state":"parser_timeout_review"}
    except json.JSONDecodeError:
        return {"state":"parser_failed_review"}

def inspect_png(path):
    """Verify PNG container structure and CRCs, not visual appearance/semantics."""
    with path.open("rb") as f:
        need(f.read(8) == b"\x89PNG\r\n\x1a\n", "Non-PNG file")
        first, data_seen, ended = True, False, False
        while True:
            header = f.read(8)
            need(len(header)==8, "Incomplete PNG")
            size, kind = struct.unpack(">I4s", header)
            need(size <= FILE_LIMIT, "Invalid PNG chunk")
            crc=zlib.crc32(kind)
            remaining=size
            prefix=b""
            while remaining:
                block=f.read(min(65536,remaining))
                need(bool(block), "Incomplete PNG chunk")
                if len(prefix)<13: prefix=(prefix+block)[:13]
                remaining-=len(block)
                crc=zlib.crc32(block,crc)
            check=f.read(4)
            need(len(check)==4 and struct.unpack(">I",check)[0]==crc, "PNG CRC mismatch")
            if first:
                need(kind==b"IHDR" and size==13, "Missing PNG IHDR")
                width,height=struct.unpack(">II",prefix[:8])
                need(1<=width<=32768 and 1<=height<=32768 and width*height<=100_000_000,
                     "PNG dimensions exceed inspection limit")
                first=False
            elif kind==b"IHDR":
                raise ValueError("Duplicate PNG IHDR")
            if kind==b"IDAT": data_seen=True
            if kind==b"IEND":
                need(size==0 and data_seen and not f.read(1), "Incomplete/extra PNG content")
                ended=True
                break
        need(ended, "Missing PNG IEND")
    return {"state":"image_container_checked", "width":width,"height":height}

def copy_selected(source, dest, captured_at, returned_at, allow_prior, hints=None):
    src=proof.safe_path(Path(source))
    need(src.suffix.lower() in (".pdf",".png"), "Select a completed PDF or PNG only")
    before=proof.signature(src.stat())
    need(0 < before[2] <= FILE_LIMIT, "File is empty or exceeds intake limit")
    # A stable size/mtime is evidence of quietness, not definitive proof of browser completion.
    time.sleep(0.45)
    need(proof.signature(src.stat()) == before, "Source still changing; wait for download/print")
    mtime=before[3]/1e9
    now=time.time()
    need(mtime <= now+2, "Source modification time lies in the future")
    prior=(mtime+1 < captured_at.timestamp() or mtime < returned_at
           or captured_at.timestamp() < returned_at)
    need(not prior or allow_prior,
         "Source appears older than this capture/handoff. Choose prior evidence review if legitimate")
    digest=hashlib.sha256()
    copied=0
    with src.open("rb") as f, dest.open("xb") as g:
        opened=proof.signature(os.fstat(f.fileno()))
        need(opened[:4]==before[:4], "Source changed before copy")
        while block:=f.read(65536):
            copied+=len(block)
            need(copied <= before[2], "Source grew during copy")
            digest.update(block)
            g.write(block)
        need(proof.signature(os.fstat(f.fileno()))==opened, "Source changed during copy")
        g.flush()
        os.fsync(g.fileno())
    need(copied==before[2] and proof.signature(src.stat())==before, "Source changed during copy")
    sha=digest.hexdigest()
    need(proof.read(dest,copied)==sha, "Copied source hash mismatch")
    inspection=inspect_pdf(dest,hints) if src.suffix.lower()==".pdf" else inspect_png(dest)
    need(proof.read(dest,copied)==sha, "Archived candidate changed during inspection")
    return {"name":dest.name,"bytes":copied,"sha256":sha}, {
        "name":dest.name,"source_basename":src.name,
        "source_modified_at":datetime.fromtimestamp(mtime,timezone.utc).isoformat(),
        "prior_or_timestamp_mismatch":prior,"inspection":inspection,
        "requires_human_content_review":True}

def check_query(query, expected):
    fields={"name","category","start_date","end_date","date_basis","scope_confirmed"}
    if "entity_identifier" in expected: fields.add("entity_identifier")
    strict_dict(query, fields)
    need(query["scope_confirmed"] is True, "Confirm actual filters and scope, not merely approved plan")
    for field in ("name","category","start_date","end_date"):
        need(query[field]==expected[field], f"Actual query {field} differs from expected; save unknown instead")
    if "entity_identifier" in expected:
        need(query["entity_identifier"]==expected["entity_identifier"],
             "Actual subject code differs from approved independent code")
    need(query["date_basis"] in ("decision", "publication", "other_displayed"),
         "Choose actual shown date type; execution completion is not inferred")
    return query

def record(row, expected, keys):
    fields={"record_key","name","category","date"}
    if "entity_identifier" in expected: fields.add("entity_identifier")
    strict_dict(row, fields)
    key=label(row["record_key"],"displayed official record ID",256)
    need(not re.fullmatch(r"\d{17}[\dXx]",key),
         "Do not use a personal identification number as the record ID")
    rid="R-"+hashlib.sha256(key.encode("utf-8")).hexdigest()[:60]
    need(rid not in keys,"Duplicate displayed record ID")
    keys.add(rid)
    for field in ("name","category"):
        need(row[field]==expected[field], f"Actual returned row {field} differs from expected")
    if "entity_identifier" in expected:
        need(row["entity_identifier"]==expected["entity_identifier"],
             "Returned row identifier differs from independent approved identifier")
    d=proof.day(row["date"])
    need(proof.day(expected["start_date"])<=d<=proof.day(expected["end_date"]),
         "Returned row outside approved period")
    value={k:v for k,v in row.items() if k!="record_key"}
    value["id"]=rid
    return value, {"id":rid,"displayed_record_key":key}

def preflight(form, expected, returned_at):
    fields={"state","confirm","allow_prior","query","total","page_size","page_count","pages","zero_confirm"}
    strict_dict(form, fields)
    need(form["confirm"] is True and type(form["allow_prior"]) is bool,
         "Explicit local review/selection consent required")
    need(form["state"] in ("results","zero"), "Invalid result state")
    check_query(form["query"],expected)
    total=integer(form["total"],0,1_000_000,"displayed total")
    size=integer(form["page_size"],1,10000,"displayed page size")
    count=integer(form["page_count"],1,MAX_PAGES,"displayed page count")
    need(count==max(1,ceil(total/size)), "Displayed page count incompatible with total and size")
    need((total==0)==(form["state"]=="zero"),"State does not match displayed total")
    need(type(form["zero_confirm"]) is bool and (not total and form["zero_confirm"] is True
         or total and form["zero_confirm"] is False),
         "Zero must be explicitly observed after query; never use initial blank/no-text as zero")
    pages=form["pages"]
    need(type(pages) is list and 1<=len(pages)<=count, "Missing or excess saved pages")
    rows_seen, paths_seen=set(),set()
    prepared=[]
    last=None
    for n,page in enumerate(pages,1):
        strict_dict(page,{"number","url","captured_at","records","files"})
        need(type(page["number"]) is int and page["number"]==n,
             "Pages must form an ordered prefix beginning at page 1; missing middle page")
        stamp=proof.check_origin(page,expected["site"])
        need(stamp<=utc_now(),"Capture time lies in the future")
        need(last is None or stamp>=last, "Capture timestamps reversed")
        need(stamp.timestamp()>=returned_at or form["allow_prior"],
             "Page timestamp predates this authorized handoff")
        last=stamp
        need(type(page["records"]) is list and
             len(page["records"])==min(size,total-(n-1)*size),
             "Returned rows on this page do not match displayed pagination")
        mapped, recorded=[],[]
        for row in page["records"]:
            rec,detail=record(row,expected,rows_seen)
            mapped.append(rec);recorded.append(detail)
        need(type(page["files"]) is list and 1<=len(page["files"])<=8,
             "Select 1–8 originals per saved page")
        selected=[]
        for raw in page["files"]:
            need(isinstance(raw,str) and Path(raw).is_absolute(),
                 "Source path must be an explicit absolute local file")
            src=proof.safe_path(raw)
            need(src.suffix.lower() in (".pdf",".png"),"Select a PDF or PNG only")
            key=os.path.normcase(str(src))
            need(key not in paths_seen, "Same source selected on multiple pages")
            paths_seen.add(key)
            selected.append(src)
        prepared.append((n,page["url"],stamp,mapped,recorded,selected))
    return prepared

def build(project, run, form, output):
    root,folder,meta,expected,group,job,returned=bound(project,run)
    out=output_path(folder,output)
    need(type(form) is dict,"Invalid intake form")
    state=form.get("state")
    if state in STOP_STATES:
        strict_dict(form,{"state","confirm"})
        need(form["confirm"] is True,"Explicit review required")
        out.mkdir()
        pending=out/"result-pending.json"
        dump_new(pending,{"binding":expected,"state":state})
        rc,details=proof.verify(folder/"expected.json",pending)
        need(rc==3,"Stop state must remain review")
        dump_new(out/"intake-review.json",{"run":run,"expected_sha256":meta["expected_sha256"],
                 "state":state,"recorded_at":utc_now().isoformat(),
                 "verified":False,"legal_conclusion":None})
        pending.rename(out/"result.json")
        return 3, {"state":"REVIEW_REQUIRED","reason":state,"result":str(out/"result.json"),
                   "review":str(out/"intake-review.json"),"verified":False}
    if state=="prior_review":
        strict_dict(form,{"state","confirm","source_url","captured_at","reason","files"})
        need(form["confirm"] is True, "Explicit consent to associate older originals required")
        reason=label(form["reason"],"reason for manual association",200)
        need(isinstance(form["source_url"],str) and isinstance(form["captured_at"],str),
             "Use known source and capture timestamp, or leave unknown fields blank")
        actual_stamp=None
        if form["source_url"]:
            # Timestamp is independently optional; a placeholder is used only to validate the URL,
            # never persisted as an actual capture timestamp.
            proof.check_origin({"url":form["source_url"],"captured_at":utc_now().isoformat()},expected["site"])
        if form["captured_at"]:
            actual_stamp=proof.check_origin({"url":"https://"+expected["site"]+"/",
                                             "captured_at":form["captured_at"]},expected["site"])
            need(actual_stamp<=utc_now(),"Capture time in future")
        paths=[]
        need(type(form["files"]) is list and 1<=len(form["files"])<=8,
             "Choose 1–8 lawful local review originals")
        for raw in form["files"]:
            need(isinstance(raw,str) and Path(raw).is_absolute(),"Explicit absolute local file required")
            src=proof.safe_path(raw)
            need(src.suffix.lower() in (".pdf",".png"),"Select PDF or PNG only")
            need(src not in paths,"Duplicate source selection")
            paths.append(src)
        out.mkdir()
        copies=[];digests=set()
        try:
            for i,src in enumerate(paths,1):
                att,notes=copy_selected(src,out/f"prior-file{i:02d}{src.suffix.lower()}",
                    actual_stamp or utc_now(),returned.get("at",returned["created"]),True)
                need(att["sha256"] not in digests,"Duplicate original bytes")
                digests.add(att["sha256"])
                copies.append({**notes,"bytes":att["bytes"],"sha256":att["sha256"],
                               "current_session_evidence":False})
            _,_,m2,e2,*_=bound(project,run)
            need(e2==expected and m2["expected_sha256"]==meta["expected_sha256"],
                 "Approved expectation changed")
            pending=out/"result-pending.json"
            dump_new(pending,{"binding":expected,"state":"unknown"})
            rc,details=proof.verify(folder/"expected.json",pending)
            need(rc==3,"Prior material must be review only")
            dump_new(out/"intake-review.json",{"run":run,"expected_sha256":meta["expected_sha256"],
                     "state":"prior_review","operator_reason":reason,
                     "source_url":form["source_url"] or None,
                     "operator_reported_capture":actual_stamp.isoformat() if actual_stamp else None,
                     "files":copies,"verified":False,"legal_conclusion":None,
                     "notice":"Prior lawful originals associated for review only. No current query or authentication proved."})
            pending.rename(out/"result.json")
            return 3,{"state":"REVIEW_REQUIRED","reason":"prior_material_only",
                      "result":str(out/"result.json"),"review":str(out/"intake-review.json"),
                      "verified":False}
        except Exception:
            try: dump_new(out/"intake-incomplete.json",{"state":"INCOMPLETE_DO_NOT_ACCEPT","verified":False})
            except OSError: pass
            raise
    need(returned["state"]=="RETURNED" and group["pause"] is None,
         "Handoff not returned or site paused; use the corresponding stop state")
    need(job["state"]=="claimed" and job["step"] in ("submitted","captured"),
         "Claim this same task and checkpoint the manual query as submitted first")
    prepared=preflight(form,expected,returned["at"])
    # Preflight before creating anything. Never overwrite an earlier intake.
    out.mkdir()
    try:
        pages, page_notes, all_hashes=[],[],set()
        prior=False
        uncertain_pdf=False
        for n,url,stamp,rows,recorded,sources in prepared:
            files, file_notes=[],[]
            hints={"subject_name":expected["name"]}
            if "entity_identifier" in expected: hints["entity_identifier"]=expected["entity_identifier"]
            for detail in recorded:
                hints["record_"+detail["id"]]=detail["displayed_record_key"]
            for i,src in enumerate(sources,1):
                name=f"page{n:04d}-file{i:02d}{src.suffix.lower()}"
                att,notes=copy_selected(src,out/name,stamp,returned["at"],form["allow_prior"],hints)
                need(att["sha256"] not in all_hashes,"Duplicate original bytes, including across pages")
                all_hashes.add(att["sha256"])
                files.append(att);file_notes.append(notes)
                prior |= notes["prior_or_timestamp_mismatch"]
                uncertain_pdf |= notes["inspection"]["state"] not in (
                    "text_present","no_embedded_text","image_container_checked")
            pages.append({"number":n,"url":url,"captured_at":stamp.isoformat(),
                          "records":rows,"files":files})
            page_notes.append({"number":n,"url":url,"captured_at":stamp.isoformat(),
                               "record_keys":recorded,"files":file_notes})
        # If approval or current queue changed while copying, leave candidate unfinalized.
        _,_,new_meta,new_expected,new_group,new_job,new_return=bound(project,run)
        need(new_meta["expected_sha256"]==meta["expected_sha256"] and
             new_expected==expected and new_group["pause"] is None and
             new_job["state"]=="claimed" and new_job["step"] in ("submitted","captured") and
             new_job["claim_id"]==job["claim_id"] and new_return==returned,
             "Task/approval/handoff changed during intake; review the preserved unfinalized files")
        review_reason=None
        if prior: review_reason="prior_material_only"
        elif uncertain_pdf: review_reason="pdf_inspection_unavailable_or_incomplete"
        candidate={"binding":expected,"state":form["state"],"total":form["total"],
                   "page_size":form["page_size"],"page_count":form["page_count"],"pages":pages}
        if review_reason:
            # Keep actual selection and row/page metadata in sidecar, but never pass old/uninspected
            # materials as fresh results. Strict proof schema expects binding/state only.
            result={"binding":expected,"state":"unknown"}
        else:
            result=candidate
        pending=out/"result-pending.json"
        dump_new(pending,result)
        rc,info=proof.verify(folder/"expected.json",pending)
        need(rc in (0,3) and (not review_reason or rc==3),
             "A4 proof rejected intake")
        # Sidecar is local review aid, not an original source attachment.
        dump_new(out/"intake-review.json",{"run":run,"expected_sha256":meta["expected_sha256"],
           "operator_actual_query":form["query"], "operator_confirmed":True,
           "observed_total":form["total"],"observed_page_size":form["page_size"],
           "observed_page_count":form["page_count"],"observed_state":form["state"],
           "selected_pages":page_notes,"observed_manifest":candidate,
           "review_reason":review_reason or info.get("reason","human_review_required"),
           "verified":False,"legal_conclusion":None,
           "notices":["Check actual query, source origin, entity identity and pagination by hand.",
                      "PDF physical page count is not website result pagination.",
                      "No embedded PDF text may be scan/image; never infer zero or use as OCR.",
                      "Embedded-text substring hints are only prompts; missing or present hints do not prove wrong/right page.",
                      "No automatic proof of capture time, actual login, document authenticity or execution date."]})
        # Atomic final name, no expected mutation or queue advance.
        pending.rename(out/"result.json")
        return rc,{"state":"MANIFEST_READY_PENDING_REVIEW" if rc==0 else "REVIEW_REQUIRED",
                  "reason":review_reason or info.get("reason","human_review_required"),
                  "result":str(out/"result.json"),"review":str(out/"intake-review.json"),
                  "proof":info,"verified":False,"legal_conclusion":None}
    except Exception:
        # Do not clean up any source/copy. Failed output is never accepted (no result.json).
        try:
            dump_new(out/"intake-incomplete.json",{"state":"INCOMPLETE_DO_NOT_ACCEPT",
                     "verified":False,"recorded_at":utc_now().isoformat()})
        except OSError:
            pass
        raise

def recheck(project,run,bundle):
    _,folder,meta,expected,_,_,_=bound(project,run)
    b=Path(bundle)
    if not b.is_absolute(): b=folder/b
    need(b.parent.absolute()==folder.absolute() and re.fullmatch(r"intake-[A-Za-z0-9_-]{1,64}",b.name),
         "Bundle must be a direct intake child of the current run")
    # Read current immutable candidate bytes, check hashes; not a signature or legal validation.
    result,_=proof.read(b/"result.json")
    side,side_hash=proof.read(b/"intake-review.json")
    need(side["run"]==run and side["expected_sha256"]==meta["expected_sha256"] and
         result["binding"]==expected, "Review sidecar or manifest binding mismatch")
    rc,info=proof.verify(folder/"expected.json",b/"result.json")
    need(rc in (0,3),"A4 result invalid")
    items=[]
    observed=side.get("observed_manifest")
    if observed is not None:
        need(observed.get("binding")==expected, "Stored observed binding differs")
        if result["state"] in ("results","zero"):
            need(observed==result,"Observed metadata differs from result")
        items=[a for page in observed["pages"] for a in page["files"]]
    elif side.get("state")=="prior_review":
        items=[{k:f[k] for k in ("name","bytes","sha256")} for f in side["files"]]
    names=set()
    hashes=set()
    for f in items:
        strict_dict(f,{"name","bytes","sha256"})
        name=f["name"]
        need(re.fullmatch(r"(?:page[0-9]{4}-file[0-9]{2}|prior-file[0-9]{2})\.(?:pdf|png)",name)
             and name not in names and f["sha256"] not in hashes,
             "Unsafe or duplicate stored review file")
        need(proof.read(b/name,f["bytes"])==f["sha256"],"Stored review original hash mismatch")
        names.add(name);hashes.add(f["sha256"])
    return rc,{"state":"REVIEW_FILES_UNCHANGED","stored_attachments":len(items),
               "sidecar_sha256":side_hash,"proof":info,"verified":False,
               "notice":"Current local file/hash consistency only; not origin or legal verification."}

def gui(project,run,parent=None,on_close=None):
    import tkinter as tk
    from tkinter import ttk,filedialog,messagebox
    _,folder,meta,expected,_,_,_=bound(project,run)
    win=tk.Toplevel(parent) if parent is not None else tk.Tk()
    win.title("非诉网核助手 · 本地证据清单录入")
    win.geometry(display.geometry(win, 1060, 900))
    display.minsize(win, 840, 650)
    container=ttk.Frame(win,padding=display.dp(10));container.pack(fill="both",expand=True)
    canvas=tk.Canvas(container,highlightthickness=0)
    scrollbar=ttk.Scrollbar(container,orient="vertical",command=canvas.yview)
    canvas.configure(yscrollcommand=scrollbar.set)
    canvas.pack(side="left",fill="both",expand=True);scrollbar.pack(side="right",fill="y")
    body=ttk.Frame(canvas,padding=display.dp(6))
    anchor=canvas.create_window((0,0),window=body,anchor="nw")
    body.bind("<Configure>",lambda e:canvas.configure(scrollregion=canvas.bbox("all")))
    canvas.bind("<Configure>",lambda e:canvas.itemconfigure(anchor,width=e.width))
    body.columnconfigure(1,weight=1)
    ttk.Label(body,text="已批准任务（只读，实际查询请独立填写）",font=("",13,"bold")).grid(row=0,column=0,columnspan=2,sticky="w")
    shown=("任务 "+expected["matter_id"]+" / "+expected["name"]+" / "+expected["category"]+
        " / "+expected["start_date"]+" 至 "+expected["end_date"]+" / "+expected["site"])
    ttk.Label(body,text=shown,wraplength=display.dp(900)).grid(row=1,column=0,columnspan=2,sticky="w")
    if "entity_identifier" in expected:
        ttk.Label(body,text="预期企业代码："+expected["entity_identifier"]).grid(row=2,column=0,columnspan=2,sticky="w")
    r=3
    def field(name,value=""):
        nonlocal r
        ttk.Label(body,text=name).grid(row=r,column=0,sticky="w",pady=display.dp(2))
        v=tk.StringVar(value=value)
        ttk.Entry(body,textvariable=v).grid(row=r,column=1,sticky="ew",pady=display.dp(2))
        r+=1
        return v
    states={"有结果":"results","已提交查询并确见零条":"zero","登录页":"login","验证码":"captcha",
            "法人授权":"authorization","限流":"rate_limit","拒绝":"denied","异常":"error",
            "未知/初始空白/不覆盖实际范围":"unknown","等待正式报告生成":"pending_generation",
            "已有合法原件或范围不足（仅关联待复核）":"prior_review"}
    state=tk.StringVar(value="未知/初始空白/不覆盖实际范围")
    ttk.Label(body,text="实际页面状态").grid(row=r,column=0,sticky="w")
    ttk.Combobox(body,textvariable=state,values=list(states),state="readonly").grid(row=r,column=1,sticky="ew");r+=1
    ttk.Label(body,text="实际查询（非预期复制；无法确认范围，选未知）",font=("",11,"bold")).grid(row=r,column=0,columnspan=2,sticky="w");r+=1
    qname=field("实际查询主体全称")
    qcat=field("实际查询类别")
    qstart=field("实际起日 YYYY-MM-DD")
    qend=field("实际止日 YYYY-MM-DD")
    qid=field("页面企业代码") if "entity_identifier" in expected else None
    basis=tk.StringVar(value="decision")
    ttk.Label(body,text="查询使用的显示日期类型").grid(row=r,column=0,sticky="w")
    ttk.Combobox(body,textvariable=basis,values=("decision","publication","other_displayed"),state="readonly").grid(row=r,column=1,sticky="ew");r+=1
    scope=tk.BooleanVar();ttk.Checkbutton(body,text="我已核对实际筛选范围，与批准任务一致",variable=scope).grid(row=r,column=0,columnspan=2,sticky="w");r+=1
    total=field("页面显示总条数")
    size=field("每页条数")
    count=field("总页数")
    page_no=field("本页号","1")
    url=field("本次结果页合法 HTTPS 官方路径（不含查询参数/令牌/凭证）")
    stamp=field("看到该查询页的真实时间（含时区）")
    ttk.Button(body,text="现在（仅当前正看到此页时点击）",command=lambda:stamp.set(datetime.now().astimezone().isoformat(timespec="seconds"))).grid(row=r,column=1,sticky="w");r+=1
    row_help="该页实际结果每行一条，用 Tab 分隔：文号/记录ID、主体全称、类别、显示日期(YYYY-MM-DD)"
    if qid is not None: row_help+="、企业代码"
    ttk.Label(body,text=row_help,wraplength=display.dp(950)).grid(row=r,column=0,columnspan=2,sticky="w");r+=1
    records=tk.Text(body,height=4,wrap="none");records.grid(row=r,column=0,columnspan=2,sticky="ew");r+=1
    selected=[]
    files_label=tk.StringVar(value="未选择")
    def choose():
        values=filedialog.askopenfilenames(parent=win,title="选择本页已保存的 PDF/PNG 原件",filetypes=[("PDF/PNG","*.pdf *.png")])
        if values:
            selected[:] = list(values)
            files_label.set("；".join(Path(x).name for x in selected))
    ttk.Button(body,text="选择/重选本页原件",command=choose).grid(row=r,column=0,sticky="w")
    ttk.Label(body,textvariable=files_label,wraplength=display.dp(650)).grid(row=r,column=1,sticky="w");r+=1
    pages=[]
    page_label=tk.StringVar(value="尚未添加任何页面")
    def add_page():
        try:
            n=int(page_no.get())
            need(n==len(pages)+1,"必须从第1页顺序录入")
            rows=[]
            for line in records.get("1.0","end").strip().splitlines():
                vals=line.split("\t")
                keys=["record_key","name","category","date"]+(["entity_identifier"] if qid is not None else [])
                need(len(vals)==len(keys),"每行请按提示以 Tab 分隔完整字段")
                rows.append(dict(zip(keys,vals)))
            need(selected,"请选择本页原件")
            pages.append({"number":n,"url":url.get(),"captured_at":stamp.get(),"records":rows,"files":selected[: ]})
            page_label.set("已录入 "+str(len(pages))+" 页；"+str(sum(len(p["records"]) for p in pages))+" 条")
            page_no.set(str(n+1));selected.clear();files_label.set("未选择")
            records.delete("1.0","end");stamp.set("")
        except Exception as exc:
            messagebox.showerror("本页未保存",str(exc),parent=win)
    def remove_last():
        if pages and messagebox.askyesno("移除本页录入","仅移除最后一页的录入，原件不会删除。继续？",parent=win):
            pages.pop();page_no.set(str(len(pages)+1));page_label.set("已录入 "+str(len(pages))+" 页")
    buttons=ttk.Frame(body);buttons.grid(row=r,column=0,columnspan=2,sticky="w")
    ttk.Button(buttons,text="添加本页",command=add_page).pack(side="left")
    ttk.Button(buttons,text="撤回最后一页录入",command=remove_last).pack(side="left")
    ttk.Label(buttons,textvariable=page_label).pack(side="left",padx=display.dp(8));r+=1
    prior_reason=field("已有合法原件关联理由（不填凭据/个人证件号）")
    prior=tk.BooleanVar()
    ttk.Checkbutton(body,text="允许旧合法原件仅作为人工复核材料（不会充当本次新取证）",variable=prior).grid(row=r,column=0,columnspan=2,sticky="w");r+=1
    zero=tk.BooleanVar()
    ttk.Checkbutton(body,text="零条仅指我看到提交查询后的明确零命中，不是初始空白、扫描无文字或失败",variable=zero).grid(row=r,column=0,columnspan=2,sticky="w");r+=1
    confirm=tk.BooleanVar()
    ttk.Checkbutton(body,text="我已确认本地选取的文件及原始来源、实际结果、权限；仍需人工核查真实性",variable=confirm).grid(row=r,column=0,columnspan=2,sticky="w");r+=1
    status=tk.StringVar(value="不读取网页 Cookie、验证码或账户信息。")
    def submit():
        try:
            s=states[state.get()]
            if s in STOP_STATES:
                need(not pages and not selected,"已有录入页，请先另存有结果的页或撤回；不静默丢弃")
                form={"state":s,"confirm":confirm.get()}
            elif s=="prior_review":
                need(not pages and selected,"已有合法原件模式直接选取文件，不添加查询页")
                form={"state":s,"confirm":confirm.get(),"source_url":url.get(),
                      "captured_at":stamp.get(),"reason":prior_reason.get(),"files":selected[:]}
            else:
                need(not selected,"当前页尚未添加")
                query={"name":qname.get(),"category":qcat.get(),"start_date":qstart.get(),
                       "end_date":qend.get(),"date_basis":basis.get(),"scope_confirmed":scope.get()}
                if qid is not None: query["entity_identifier"]=qid.get()
                form={"state":s,"confirm":confirm.get(),"allow_prior":prior.get(),
                      "query":query,"total":int(total.get()),"page_size":int(size.get()),
                      "page_count":int(count.get()),"pages":pages,"zero_confirm":zero.get()}
            status.set("正在校验和复制本地证据，请等待……");win.update_idletasks()
            rc,out=build(project,run,form,"intake-"+uuid4().hex[:12])
            msg=("已生成，待人工复核" if rc==0 else "已保存待复核，不能作为完成核查")
            status.set(msg+"\n"+out["result"])
            messagebox.showinfo(msg,out["result"]+"\n"+out["reason"],parent=win)
        except Exception as exc:
            status.set("未生成有效清单；原件保留。")
            messagebox.showerror("无法生成",str(exc),parent=win)
    ttk.Button(body,text="生成本地证据清单",command=submit).grid(row=r,column=1,sticky="e");r+=1
    ttk.Label(body,textvariable=status,wraplength=display.dp(900)).grid(row=r,column=0,columnspan=2,sticky="w")
    if parent is not None:
        def close():
            win.destroy()
            if on_close is not None:on_close()
        win.protocol("WM_DELETE_WINDOW",close)
        return win
    win.mainloop()
    return 0

def main(argv=None):
    p=argparse.ArgumentParser(prog="lzt-review intake")
    sub=p.add_subparsers(dest="action",required=True)
    for action in ("gui","build","check"):
        c=sub.add_parser(action)
        c.add_argument("project",type=Path);c.add_argument("run")
        if action=="build":
            c.add_argument("form",type=Path);c.add_argument("output")
        elif action=="check":
            c.add_argument("bundle",type=Path)
    a=p.parse_args(argv)
    try:
        if a.action=="gui":
            return gui(a.project,a.run)
        if a.action=="check":
            rc,info=recheck(a.project,a.run,a.bundle)
        else:
            form,_=proof.read(a.form)
            rc,info=build(a.project,a.run,form,a.output)
        print(json.dumps(info,ensure_ascii=False,sort_keys=True))
        return rc
    except (bridge.NeedReview, bridge.queue.Blocked, bridge.handoff.Gate) as exc:
        print(json.dumps({"state":"REVIEW_REQUIRED","reason":str(exc),"verified":False},ensure_ascii=False))
        return 3
    except (OSError,ValueError,TypeError,KeyError,RuntimeError,RecursionError) as exc:
        print(json.dumps({"state":"INVALID","reason":str(exc),"verified":False},ensure_ascii=False))
        return 2

if __name__=="__main__":
    sys.exit(main())



