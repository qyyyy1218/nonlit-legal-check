"""Manually approved single-document public source candidate (local only).
No URL fetch, browser action, authentication, auto-run list updates or legal conclusions.
"""
from __future__ import annotations
import argparse
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import struct
import sys
import time
import unicodedata
from urllib.parse import urlsplit
from uuid import uuid4

try:
    from . import bridge, intake, proof, queueplan, workflow, project_roles
except ImportError:
    from lztcore import bridge, intake, proof, queueplan, workflow, project_roles

LEGACY_CORPORATE={"issuer","subsidiary"}
NEW_CORPORATE={"listed_company","target_company","counterparty_company","bond_issuer"}
# Explicit R68 contexts only: a future taxonomy extension must not silently grant this capability.
EXTENDED_PROJECT_ROLES={
    "重大资产重组":{"listed_company","target_company","counterparty_company"},
    "可转债发行":{"bond_issuer"},
    "股权激励":{"listed_company"},
}
# Only the existing reviewed manual reference routes, never a new access grant.
APPROVAL_ROUTES={"csrc_penalty":"行政处罚","sh_credit_penalty":"行政处罚","zj_license":"行政许可"}
# Deliberately NOT site_catalog/bridge routes. They only type a known, locally selected
# official original PDF after explicit current corporate approval; no site handoff or opening.
SINGLE_DOCUMENT_ROUTES={
    "zhanjiang_eia_approval_pdf":("www.zhanjiang.gov.cn",r"/attachment/0/[0-9]{1,8}/[0-9]{1,8}/[0-9]{1,10}\.pdf","项目环境影响报告表的批复","EIA_ZHANJIANG_ORIGINAL"),
    "sse_disciplinary_pdf":("www.sse.com.cn",r"/disclosure/credibility/supervision/measures/ident/c/[0-9]{1,12}/files/[0-9a-f]{32}\.pdf","纪律处分决定书","SSE_DISCIPLINARY_ORIGINAL"),
}
def single_document_source_gate(site,host,url,category):
    need(site in SINGLE_DOCUMENT_ROUTES,"SINGLE_DOCUMENT_ROUTE_REQUIRED")
    expected_host,pattern,expected_category,profile=SINGLE_DOCUMENT_ROUTES[site]
    need(host==expected_host and category==expected_category,"SINGLE_DOCUMENT_HOST_OR_CATEGORY")
    parsed=urlsplit(url)
    need(parsed.scheme=="https" and parsed.netloc==host and not parsed.query and not parsed.fragment and
         matches(pattern,parsed.path) and url==f"https://{host}{parsed.path}","SINGLE_DOCUMENT_PATH")
    return profile

EXPECT_FIELDS="official_host official_url entity_identifier identity_source category document_no decision_date source_verification_note"
APPROVAL_FIELDS="schema project_identity review_revision matter_id subject_id name role project_type board matter start_date end_date site_id expected synthetic approval_note approved_at identity_verified"
IDENTITY_SOURCES={"business_license","official_register","reviewed_project_record"}
KINDS={"ORIGINAL_PDF","HOSTED_RENDER_SCREENSHOT","LOCAL_SCREENSHOT","PRINTED_PDF","OTHER_PUBLIC_SUPPORT"}
IMAGE_KINDS={"HOSTED_RENDER_SCREENSHOT","LOCAL_SCREENSHOT"}
MAX_BYTES=128*1024**2
MAX_TOTAL=256*1024**2
MAX_DOC_PAGES=300
MAX_FILES=20
ID=r"[A-Za-z0-9_-]{1,64}"
HEX=r"[0-9a-f]{32}"
HOST=r"(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}"
NOTICE="只保留人工指定单篇来源的候选，不是站内完整查询、查无、来源真实性、法律结论或官方原件字节证明。"
UNVERIFIED=dict(verified=False,legal_conclusion=None,official_origin_bytes_verified=False,full_site_coverage=False,
                source_identity_verified_by_program=False,scope_kind="SINGLE_DOCUMENT_ONLY")

class Refused(ValueError):
    pass


def need(ok, code):
    if not ok:
        raise Refused(code)


def matches(pattern,v):
    return isinstance(v,str) and re.fullmatch(pattern,v) is not None


def exact(obj,keys):
    need(type(obj) is dict and set(obj)==set(keys.split()),"SCHEMA")


def label(v,n=256):
    return isinstance(v,str) and 0<len(v)<=n and v==v.strip() and v.isprintable()


def ensure_time(value):
    need(matches(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?(?:Z|[+-](?:0[0-9]|1[0-3]):[0-5][0-9]|[+-]14:00)",value)
         and not value.endswith("-00:00"),"TIMESTAMP")
    ts=datetime.fromisoformat(value)
    need(ts.tzinfo is not None and ts.timestamp()<=time.time()+2,"TIMESTAMP_FUTURE")
    return ts


def utc_now(): return datetime.now(timezone.utc).isoformat()


def normal_dir(path,create=False):
    path=Path(path).absolute()
    need(".." not in path.parts and not str(path).startswith(("//","\\\\")) and ":" not in str(path)[len(path.drive):],"DIRECTORY_PATH")
    if create:
        normal_dir(path.parent)
        path.mkdir()
    for part in (*reversed(path.parents),path):
        info=part.lstat()
        need(stat.S_ISDIR(info.st_mode) and not stat.S_ISLNK(info.st_mode) and not getattr(info,"st_file_attributes",0)&1024,"DIRECTORY_LINK")
        if os.name=="nt" and part.name:
            reserved=getattr(os.path,"isreserved",lambda n:Path(n).is_reserved())(part.name)
            need(not reserved and not part.name.endswith(("."," ")),"DIRECTORY_PATH")
    return path


def project(root):
    raw=Path(root)
    need(raw.is_absolute(),"ABSOLUTE_PROJECT_REQUIRED")
    place=normal_dir(raw)
    source=proof.safe_path(place/"workflow.db")
    need(0<source.stat().st_size<=32*1024**2,"DB_SIZE")
    for suffix in ("-wal","-shm"):
        p=place/("workflow.db"+suffix)
        need(not p.exists() and not p.is_symlink(),"WAL_NOT_SUPPORTED")
    journal=place/"workflow.db-journal"
    if journal.exists() or journal.is_symlink(): proof.safe_path(journal)
    return place


def identity(place):
    src=proof.safe_path(place/"workflow.db"); info=src.stat()
    return queueplan.digest([str(src.resolve()),info.st_dev,info.st_ino])


def task(place,matter,*,allow_new=False):
    need(matches(ID,matter),"MATTER_ID")
    source=proof.safe_path(place/"workflow.db")
    with closing(sqlite3.connect(source.as_uri()+"?mode=ro",uri=True,timeout=3)) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("PRAGMA trusted_schema=OFF")
        need(db.execute("PRAGMA journal_mode").fetchone()[0] in ("delete","truncate","persist"),"DB_JOURNAL")
        need(db.execute("SELECT type FROM sqlite_master WHERE name='tasks'").fetchone()==("table",),"DB_SCHEMA")
        row=db.execute("SELECT body FROM tasks WHERE id=?",(matter,)).fetchone()
        need(row and isinstance(row[0],str) and len(row[0])<=2*1024**2,"MATTER_MISSING_OR_LARGE")
        t=queueplan.read_task(matter,row[0])
    need(t["review"]=="approved","PLAN_APPROVAL_REQUIRED")
    need(t["role"] in LEGACY_CORPORATE or (allow_new and t["role"] in NEW_CORPORATE
         and t["role"] in EXTENDED_PROJECT_ROLES.get(t["project_type"],())
         and project_roles.allowed(t["project_type"],t["role"]) and project_roles.board_allowed(t["project_type"],t["board"])),"CORPORATE_ONLY")
    return t


def task_approval_fields(place,t):
    return dict(project_identity=identity(place),review_revision=t["revision"],
        **{k:t[k] for k in ("matter_id","subject_id","name","role","project_type","board","matter","start_date","end_date")})


def validate_scope(t, expected, site, synthetic):
    exact(expected,EXPECT_FIELDS)
    need(type(synthetic) is bool,"SYNTHETIC_FLAG")
    if not synthetic and site in SINGLE_DOCUMENT_ROUTES:
        single_document_source_gate(site,expected["official_host"],expected["official_url"],expected["category"])
    else:source_url(expected["official_host"],expected["official_url"],synthetic)
    need(expected["identity_source"] in IDENTITY_SOURCES,"INDEPENDENT_IDENTITY_SOURCE_REQUIRED")
    proof.check_identifier(expected["entity_identifier"],expected["official_host"])
    if synthetic:
        need(site=="demo" and expected["official_host"]=="office.example" and
             expected["entity_identifier"]=="DEMO-"+t["subject_id"] and expected["category"] in APPROVAL_ROUTES.values(),
             "SYNTHETIC_APPROVAL_SCOPE")
    elif site not in SINGLE_DOCUMENT_ROUTES:
        need(site in APPROVAL_ROUTES and expected["category"]==APPROVAL_ROUTES[site],"APPROVED_ROUTE_CATEGORY")
        row,origin=bridge.route(site)
        need(row["gate"]=="REVIEW_ONLY" and row["auto_run"] is False and
             urlsplit(origin).hostname==expected["official_host"],"APPROVED_ROUTE_HOST")
    need(label(expected["document_no"],128) and label(expected["source_verification_note"],800),"EXPECTED_LABELS")
    proof.day(expected["decision_date"])
    need(t["start_date"]<=expected["decision_date"]<=t["end_date"],"DECISION_OUTSIDE_PERIOD")


def norm_name(s):
    return "".join(unicodedata.normalize("NFKC",s).casefold().split())


CONTROL_TABLE="manual_corporate_control"
CORRECTION_FIELDS="schema project_identity subject_id name role project_type replacement_identifier identity_source correction_note confirmed_at previous_id revoked_approval_ids affected_tasks old_identifiers preview_fingerprint operator_confirmed"


def control_table(db,create=False):
    row=db.execute("SELECT type FROM sqlite_master WHERE name=?",(CONTROL_TABLE,)).fetchone()
    if row is None and create:
        db.execute("CREATE TABLE manual_corporate_control (id TEXT PRIMARY KEY, body TEXT NOT NULL)")
        row=("table",)
    need(row in (None,("table",)),"CORPORATE_CONTROL_SCHEMA")
    return row is not None


def subject_records(db):
    out={}
    grants={}
    for mid,body in db.execute("SELECT id,body FROM tasks ORDER BY id"):
        need(isinstance(body,str) and len(body)<=2*1024**2,"MATTER_MISSING_OR_LARGE")
        raw=json.loads(body);other=queueplan.read_task(mid,body);out[mid]=(other,raw)
        records=raw.get("manual_corporate_approvals",{})
        need(type(records) is dict,"CORPORATE_APPROVAL_SCHEMA")
        for aid,record in records.items():
            exact(record,APPROVAL_FIELDS)
            need(matches(r"[0-9a-f]{64}",aid) and queueplan.digest(record)==aid and aid not in grants and
                 record["matter_id"]==mid and record["subject_id"]==other["subject_id"] and record["name"]==other["name"]
                 and record["schema"]=="manual-corporate-approval-1" and record["identity_verified"] is False,
                 "CORPORATE_APPROVAL_MISMATCH")
            grants[aid]=record
    return out,grants


def control_state(place,db,rows,grants):
    demo=False;demo_pin=None;events={}
    if control_table(db):
        need(db.execute("SELECT COUNT(*) FROM manual_corporate_control").fetchone()[0]<=10000,"CORPORATE_CONTROL_LIMIT")
        for key,body in db.execute("SELECT id,body FROM manual_corporate_control ORDER BY id"):
            need(isinstance(body,str) and len(body)<=2*1024**2,"CORPORATE_CONTROL_SIZE")
            e=json.loads(body)
            if key=="demo":
                exact(e,"schema project_identity note marked_at operator_confirmed")
                need(e["schema"]=="manual-corporate-demo-1" and e["project_identity"]==identity(place) and
                     e["operator_confirmed"] is True and label(e["note"],800),"DEMO_MARKER_MISMATCH")
                ensure_time(e["marked_at"]);demo=True;demo_pin=queueplan.digest(e);continue
            exact(e,CORRECTION_FIELDS)
            need(matches(r"[0-9a-f]{64}",key) and queueplan.digest(e)==key and e["schema"]=="manual-corporate-correction-1" and
                 e["project_identity"]==identity(place) and label(e["correction_note"],800) and
                 e["identity_source"] in IDENTITY_SOURCES and e["operator_confirmed"] is True,"CORPORATE_CORRECTION_MISMATCH")
            ensure_time(e["confirmed_at"]);proof.check_identifier(e["replacement_identifier"],"www.csrc.gov.cn")
            need(type(e["affected_tasks"]) is list and len(e["affected_tasks"])>0 and
                 type(e["revoked_approval_ids"]) is list and
                 e["revoked_approval_ids"]==sorted(set(e["revoked_approval_ids"])),"CORPORATE_CORRECTION_SCHEMA")
            pv={k:e[k] for k in CORRECTION_FIELDS.split() if k not in ("schema","confirmed_at","preview_fingerprint","operator_confirmed")}
            pv.update(schema="manual-corporate-correction-preview-1",verified=False,notice=NOTICE)
            need(queueplan.digest(pv)==e["preview_fingerprint"],"CORPORATE_CORRECTION_PREVIEW_PIN")
            events[key]=e
    need(not (demo and events),"DEMO_REAL_NAMESPACE_CONFLICT")
    for t,raw in rows.values():
        need(raw.get("manual_corporate_demo_pin") == demo_pin,"DEMO_MARKER_MISMATCH")
    # Reverse pins in every affected task catch missing/deleted correction events even when
    # all affected matters were already paused and no new pause-history event was appended.
    for mid,(t,raw) in rows.items():
        ids=raw.get("manual_corporate_correction_ids",[])
        need(type(ids) is list and len(ids)==len(set(ids)) and set(ids)==
             {key for key,e in events.items() if any(a.get("matter_id")==mid for a in e["affected_tasks"])},
             "CORPORATE_CORRECTION_REVERSE_PIN")
        for h in raw["history"]:
            if h["action"]=="pause" and h["note"].startswith("企业身份更正，须重新审核："):
                key=h["note"].removeprefix("企业身份更正，须重新审核：")
                need(key in ids,"CORPORATE_CORRECTION_REVERSE_PIN")
    # Exactly one linear correction chain per subject; all referenced approvals must still exist.
    by_subject={}
    for key,e in events.items():by_subject.setdefault(e["subject_id"],{})[key]=e
    revoked=set();latest={}
    for sid,chain in by_subject.items():
        previous="";seen=set()
        while True:
            nexts=[(k,e) for k,e in chain.items() if e["previous_id"]==previous]
            if not nexts:break
            need(len(nexts)==1,"CORPORATE_CORRECTION_CHAIN")
            key,e=nexts[0]
            need(key not in seen,"CORPORATE_CORRECTION_CHAIN")
            seen.add(key)
            if previous:
                need(ensure_time(e["confirmed_at"])>ensure_time(chain[previous]["confirmed_at"]),"CORPORATE_CORRECTION_CHAIN")
            actual={k for k,(t,raw) in rows.items() if t["subject_id"]==sid}
            snapshots=e["affected_tasks"];mids=set()
            for a in snapshots:
                exact(a,"matter_id review_revision review")
                mid=a["matter_id"];need(mid in actual and mid not in mids,"CORPORATE_CORRECTION_TASK_SCOPE")
                mids.add(mid);t,raw=rows[mid]
                need(t["name"]==e["name"] and t["role"]==e["role"] and t["project_type"]==e["project_type"] and
                     matches(r"[0-9a-f]{64}",a["review_revision"]) and a["review"] in ("approved","paused","pending"),"CORPORATE_CORRECTION_TASK_SCOPE")
                if a["review"]=="approved":
                    need(any(x["action"]=="pause" and x["at"]==e["confirmed_at"] and
                             x["note"]=="企业身份更正，须重新审核："+key for x in raw["history"]),"CORPORATE_CORRECTION_PAUSE_MISSING")
            need(mids==actual,"CORPORATE_CORRECTION_TASK_SCOPE")
            old_codes=set()
            if previous:old_codes.add(chain[previous]["replacement_identifier"])
            for aid in e["revoked_approval_ids"]:
                g=grants.get(aid)
                need(g and aid not in revoked and g["subject_id"]==sid and g["name"]==e["name"] and
                     not g["synthetic"] and g["matter_id"] in actual and ensure_time(g["approved_at"])<=ensure_time(e["confirmed_at"]),
                     "CORPORATE_CORRECTION_GRANT_SCOPE")
                revoked.add(aid);old_codes.add(g["expected"]["entity_identifier"])
            need(e["old_identifiers"]==sorted(old_codes) and e["replacement_identifier"] not in old_codes,"CORPORATE_CORRECTION_OLD_CODES")
            need(previous or e["revoked_approval_ids"],"CORPORATE_CORRECTION_NO_GRANTS")
            previous=key
        need(seen==set(chain),"CORPORATE_CORRECTION_CHAIN")
        latest[sid]=(previous,chain[previous])
    # Do not accept a correction that omitted an existing earlier grant, even after a normal pause.
    for aid,g in grants.items():
        need(g["project_identity"]==identity(place),"CORPORATE_APPROVAL_MISMATCH")
        if g["subject_id"] in latest:
            _,e=latest[g["subject_id"]]
            need(aid in revoked or ensure_time(g["approved_at"])>ensure_time(e["confirmed_at"]),"CORPORATE_CORRECTION_GRANT_OMITTED")
    return demo,revoked,latest


def explicit_mode(place,db,synthetic,*,extended=True):
    rows,grants=subject_records(db);demo,revoked,latest=control_state(place,db,rows,grants)
    need(not (demo and not synthetic),"DEMO_PROJECT_REAL_FORBIDDEN")
    if extended:need(not synthetic or demo,"SYNTHETIC_REQUIRES_ISOLATED_DEMO_PROJECT")
    need(all(g["synthetic"]==demo for g in grants.values()),"DEMO_REAL_NAMESPACE_CONFLICT")
    return rows,grants,revoked,latest


def mark_demo(root,note,*,confirm=False):
    need(confirm is True,"OPERATOR_CONFIRMATION_REQUIRED");need(label(note,800),"APPROVAL_NOTE_REQUIRED")
    place=project(root)
    need(not any((place/n).exists() for n in ("queueplan.db","_manual_public_candidates","_handoffs","_commercial_candidates","_case_import")),
         "DEMO_PROJECT_MUST_BE_PRISTINE")
    with closing(workflow.connect(place)) as db,db:
        db.execute("BEGIN IMMEDIATE")
        rows,grants=subject_records(db);demo,revoked,latest=control_state(place,db,rows,grants)
        need(not grants and not latest and all(t["review"]=="pending" and not raw["history"] and not raw["evidence"]
               and (t["name"].startswith("虚构") or t["name"].startswith("Fictional ")) for t,raw in rows.values()),"DEMO_PROJECT_MUST_BE_PRISTINE_FICTIONAL")
        if not demo:
            control_table(db,create=True)
            marker=dict(schema="manual-corporate-demo-1",project_identity=identity(place),
                        note=note,marked_at=utc_now(),operator_confirmed=True)
            db.execute("INSERT INTO manual_corporate_control VALUES (?,?)",("demo",workflow.dump(marker)))
            for mid,(t,raw) in rows.items():
                raw["manual_corporate_demo_pin"]=queueplan.digest(marker)
                db.execute("UPDATE tasks SET body=? WHERE id=?",(workflow.dump(raw),mid))
    return dict(state="LOCAL_SYNTHETIC_ONLY_PROJECT",verified=False,notice=NOTICE)


def correction_preview_in(place,db,matter,replacement,identity_source,note):
    need(matches(ID,matter) and identity_source in IDENTITY_SOURCES and label(note,800),"CORPORATE_CORRECTION_SCOPE")
    proof.check_identifier(replacement,"www.csrc.gov.cn")
    rows,grants,revoked,latest=explicit_mode(place,db,False)
    need(matter in rows,"MATTER_MISSING_OR_LARGE")
    t,_=rows[matter]
    need(t["role"] in EXTENDED_PROJECT_ROLES.get(t["project_type"],()) and
         project_roles.allowed(t["project_type"],t["role"]) and project_roles.board_allowed(t["project_type"],t["board"]),"CORPORATE_ONLY")
    sid=t["subject_id"];affected=[];active=[];old=[]
    for mid,(o,raw) in rows.items():
        if o["subject_id"]==sid:
            need(o["name"]==t["name"] and o["role"]==t["role"] and o["project_type"]==t["project_type"],"SUBJECT_ROLE_CONFLICT")
            affected.append(dict(matter_id=mid,review_revision=o["revision"],review=o["review"]))
        else:need(norm_name(o["name"])!=norm_name(t["name"]),"HOMONYM_REQUIRES_SEPARATE_IDENTITY_REVIEW")
    for aid,g in grants.items():
        if aid in revoked:continue
        code=g["expected"]["entity_identifier"]
        if g["subject_id"]==sid:active.append(aid);old.append(code)
        elif code==replacement:raise Refused("IDENTIFIER_ALREADY_BOUND_OTHER_SUBJECT")
    for other,(_,e) in latest.items():
        if other!=sid:need(e["replacement_identifier"]!=replacement,"IDENTIFIER_ALREADY_BOUND_OTHER_SUBJECT")
    old_event=latest.get(sid)
    need(active or old_event,"CORPORATE_CORRECTION_NO_GRANTS")
    if old_event:old.append(old_event[1]["replacement_identifier"])
    need(replacement not in old,"CORPORATE_CORRECTION_REPLACEMENT_UNCHANGED")
    preview=dict(schema="manual-corporate-correction-preview-1",project_identity=identity(place),subject_id=sid,
                 name=t["name"],role=t["role"],project_type=t["project_type"],replacement_identifier=replacement,
                 identity_source=identity_source,correction_note=note,previous_id=old_event[0] if old_event else "",
                 revoked_approval_ids=sorted(active),affected_tasks=affected,old_identifiers=sorted(set(old)),
                 verified=False,notice=NOTICE)
    return dict(preview,fingerprint=queueplan.digest(preview))


def preview_correction(root,matter,replacement,identity_source,note):
    place=project(root);src=proof.safe_path(place/"workflow.db")
    with closing(sqlite3.connect(src.as_uri()+"?mode=ro",uri=True,timeout=3)) as db:
        db.execute("PRAGMA query_only=ON");db.execute("PRAGMA trusted_schema=OFF");db.execute("BEGIN")
        return correction_preview_in(place,db,matter,replacement,identity_source,note)


def correct_corporate(root,matter,replacement,identity_source,note,fingerprint,*,confirm=False):
    need(confirm is True,"OPERATOR_CONFIRMATION_REQUIRED")
    place=project(root)
    with closing(workflow.connect(place)) as db,db:
        db.execute("BEGIN IMMEDIATE")
        preview=correction_preview_in(place,db,matter,replacement,identity_source,note)
        need(matches(r"[0-9a-f]{64}",fingerprint) and preview["fingerprint"]==fingerprint,"CORRECTION_PREVIEW_CHANGED")
        e={k:preview[k] for k in CORRECTION_FIELDS.split() if k not in ("schema","confirmed_at","preview_fingerprint","operator_confirmed")}
        e.update(schema="manual-corporate-correction-1",confirmed_at=utc_now(),preview_fingerprint=fingerprint,operator_confirmed=True)
        key=queueplan.digest(e)
        control_table(db,create=True)
        db.execute("INSERT INTO manual_corporate_control VALUES (?,?)",(key,workflow.dump(e)))
        for a in e["affected_tasks"]:
            mid=a["matter_id"];raw=json.loads(db.execute("SELECT body FROM tasks WHERE id=?",(mid,)).fetchone()[0])
            raw.setdefault("manual_corporate_correction_ids",[]).append(key)
            if a["review"]=="approved":
                raw["status"]="paused"
                raw["history"].append(dict(action="pause",note="企业身份更正，须重新审核："+key,at=e["confirmed_at"]))
            db.execute("UPDATE tasks SET body=? WHERE id=?",(workflow.dump(raw),mid))
        rows,grants=subject_records(db);control_state(place,db,rows,grants)
    return dict(correction_id=key,revoked_approval_ids=e["revoked_approval_ids"],affected_tasks=e["affected_tasks"],
                state="CORRECTION_RECORDED_REAPPROVAL_REQUIRED",verified=False,notice=NOTICE)


def independent_approval_checks(place,db,t,expected,synthetic):
    rows,grants,revoked,latest=explicit_mode(place,db,synthetic)
    # A duplicate name across distinct IDs is unresolved here, even if a code was typed.
    for other,raw in rows.values():
        if other["subject_id"]!=t["subject_id"]:
            need(norm_name(other["name"])!=norm_name(t["name"]),"HOMONYM_REQUIRES_SEPARATE_IDENTITY_REVIEW")
    for aid,record in grants.items():
        if aid in revoked:continue
        if record["expected"]["entity_identifier"]==expected["entity_identifier"]:
            need(record["subject_id"]==t["subject_id"],"IDENTIFIER_ALREADY_BOUND_OTHER_SUBJECT")
        if record["subject_id"]==t["subject_id"]:
            need(record["expected"]["entity_identifier"]==expected["entity_identifier"],"SUBJECT_IDENTIFIER_CONFLICT")
    for sid,(_,e) in latest.items():
        if sid!=t["subject_id"]:
            need(e["replacement_identifier"]!=expected["entity_identifier"],"IDENTIFIER_ALREADY_BOUND_OTHER_SUBJECT")
        else:
            need(e["replacement_identifier"]==expected["entity_identifier"],"CORRECTED_IDENTIFIER_REQUIRED")
            current=rows[t["matter_id"]][1]
            approvals=[x for x in current["history"] if x["action"]=="approve"]
            need(approvals and ensure_time(approvals[-1]["at"])>ensure_time(e["confirmed_at"]),"CORRECTION_REAPPROVAL_REQUIRED")
    return revoked


def approve_corporate(root,matter,expected,site,note,*,confirm=False,synthetic=False):
    need(confirm is True,"OPERATOR_CONFIRMATION_REQUIRED")
    need(label(note,800),"APPROVAL_NOTE_REQUIRED")
    place=project(root);t=task(place,matter,allow_new=True)
    need(t["role"] in NEW_CORPORATE,"EXTENDED_CORPORATE_ONLY")
    validate_scope(t,expected,site,synthetic)
    approval=dict(schema="manual-corporate-approval-1",**task_approval_fields(place,t),
                  expected=expected,site_id=site,synthetic=synthetic,approval_note=note,
                  approved_at=utc_now(),identity_verified=False)
    key=queueplan.digest(approval)
    with closing(workflow.connect(place)) as db,db:
        db.execute("BEGIN IMMEDIATE")
        row=db.execute("SELECT body FROM tasks WHERE id=?",(matter,)).fetchone()
        need(row,"MATTER_MISSING_OR_LARGE")
        live=queueplan.read_task(matter,row[0]);raw=json.loads(row[0])
        need(live["review"]=="approved" and task_approval_fields(place,live)==task_approval_fields(place,t),"STALE_REVIEW")
        independent_approval_checks(place,db,live,expected,synthetic)
        records=raw.setdefault("manual_corporate_approvals",{})
        need(type(records) is dict,"APPROVAL_LIMIT")
        for existing_id,existing in records.items():
            if all(existing.get(k)==approval[k] for k in approval if k!="approved_at"):
                confirmed=corporate_approval(place,t,existing_id,expected,synthetic,db)
                return dict(approval_id=existing_id,approval=confirmed,verified=False,notice=NOTICE)
        need(len(records)<200,"APPROVAL_LIMIT")
        records[key]=approval
        db.execute("UPDATE tasks SET body=? WHERE id=?",(workflow.dump(raw),matter))
    return dict(approval_id=key,approval=approval,verified=False,notice=NOTICE)


def corporate_approval(place,t,key,expected,synthetic,db=None):
    need(matches(r"[0-9a-f]{64}",key),"CORPORATE_APPROVAL_REQUIRED")
    if db is None:
        src=proof.safe_path(place/"workflow.db")
        with closing(sqlite3.connect(src.as_uri()+"?mode=ro",uri=True,timeout=3)) as ro:
            ro.execute("PRAGMA query_only=ON");ro.execute("PRAGMA trusted_schema=OFF")
            return corporate_approval(place,t,key,expected,synthetic,ro)
    row=db.execute("SELECT body FROM tasks WHERE id=?",(t["matter_id"],)).fetchone()
    need(row,"MATTER_MISSING_OR_LARGE")
    raw=json.loads(row[0]);live=queueplan.read_task(t["matter_id"],row[0])
    need(live["review"]=="approved" and task_approval_fields(place,live)==task_approval_fields(place,t),"STALE_REVIEW")
    a=raw.get("manual_corporate_approvals",{}).get(key)
    need(type(a) is dict,"CORPORATE_APPROVAL_REQUIRED")
    exact(a,APPROVAL_FIELDS)
    need(queueplan.digest(a)==key and a["schema"]=="manual-corporate-approval-1" and
         a["identity_verified"] is False and a["synthetic"] is synthetic and label(a["approval_note"],800) and
         a["expected"]==expected and all(a[k]==v for k,v in task_approval_fields(place,t).items()),"CORPORATE_APPROVAL_MISMATCH")
    ensure_time(a["approved_at"])
    validate_scope(t,expected,a["site_id"],synthetic)
    revoked=independent_approval_checks(place,db,t,expected,synthetic)
    need(key not in revoked,"CORPORATE_APPROVAL_REVOKED")
    return a


def source_url(host,url,synthetic):
    need(matches(HOST,host),"HOST")
    # This narrow entry is intentionally not an arbitrary URL allowlist.
    need((synthetic and host.endswith(".example")) or (not synthetic and (host.endswith(".gov.cn") or host=="gov.cn")),"UNREVIEWED_HOST_CLASS")
    need(matches(r"https://"+re.escape(host)+r"/[A-Za-z0-9._~/-]{1,500}",url),"SOURCE_URL")
    parsed=urlsplit(url)
    need(parsed.scheme=="https" and parsed.netloc==host and not parsed.query and not parsed.fragment
         and not any(p in (".","..") for p in parsed.path.split("/")) and "//" not in parsed.path
         and not re.search(r"(?i)(?:token|session|password|api[-_]?key|credential|secret|cookie|authorization|sso|oauth|login|captcha)",parsed.path),"SOURCE_URL")


def source_form(place,path):
    p=Path(path)
    if not p.is_absolute():
        need(matches(r"[A-Za-z0-9_-]{1,64}\.json",str(p)),"FORM_BASENAME")
        p=place/p
    need(p.parent.absolute()==place.absolute() and matches(r"[A-Za-z0-9_-]{1,64}\.json",p.name),"FORM_PATH")
    form,_=proof.read(p)
    return form


def write_new(path,obj):
    normal_dir(path.parent)
    with path.open("x",encoding="utf8",newline="\n") as f:
        json.dump(obj,f,ensure_ascii=False,sort_keys=True,indent=2,allow_nan=False)
        f.write("\n"); f.flush(); os.fsync(f.fileno())


def folder(place,create=False):
    out=place/"_manual_public_candidates"
    if create:
        try: normal_dir(out,create=True)
        except FileExistsError: normal_dir(out)
    return normal_dir(out)


def binding_id(expected):
    # Same matter, revision, subject, date, category, exact official origin/doc no -> same binding.
    # Exclude URL variants to reject repeat preparation of the same single publication.
    keys=("project_identity","review_revision","matter_id","subject_id","official_host","entity_identifier","category","document_no","decision_date")
    return queueplan.digest([expected[k] for k in keys])[:32]


def prepare(root,matter,expected,*,confirm=False,synthetic=False,approval_id=None):
    need(confirm is True,"OPERATOR_CONFIRMATION_REQUIRED")
    place=project(root); t=task(place,matter,allow_new=approval_id is not None)
    exact(expected,EXPECT_FIELDS)
    single_route=None
    if t["role"] in NEW_CORPORATE:
        approved=corporate_approval(place,t,approval_id,expected,synthetic)
        if approved["site_id"] in SINGLE_DOCUMENT_ROUTES:single_route=approved["site_id"]
    else:
        need(approval_id is None,"EXTENDED_CORPORATE_ONLY")
        with closing(sqlite3.connect((place/"workflow.db").as_uri()+"?mode=ro",uri=True,timeout=3)) as db:
            if control_table(db):explicit_mode(place,db,synthetic,extended=False)
    if single_route:single_document_source_gate(single_route,expected["official_host"],expected["official_url"],expected["category"])
    else:source_url(expected["official_host"],expected["official_url"],synthetic)
    need(expected["identity_source"] in IDENTITY_SOURCES,"INDEPENDENT_IDENTITY_SOURCE_REQUIRED")
    proof.check_identifier(expected["entity_identifier"],expected["official_host"])
    need(label(expected["category"],128) and label(expected["document_no"],128)
         and label(expected["source_verification_note"],800),"EXPECTED_LABELS")
    proof.day(expected["decision_date"])
    need(t["start_date"]<=expected["decision_date"]<=t["end_date"],"DECISION_OUTSIDE_PERIOD")
    info=dict(schema="public-single-binding-1",project_identity=identity(place),review_revision=t["revision"],matter_id=matter,
              subject_id=t["subject_id"],name=t["name"],start_date=t["start_date"],end_date=t["end_date"],
              operator_confirmed=True,synthetic=synthetic,prepared_at=utc_now(),**expected,**UNVERIFIED,notice=NOTICE)
    if approval_id is not None:
        info["corporate_approval_id"]=approval_id
        info["schema"]="public-single-binding-2"
        if single_route:
            info["schema"]="public-single-binding-3";info["single_document_route"]=single_route
    key=binding_id(info); info["binding_id"]=key
    need(task(place,matter,allow_new=approval_id is not None)["revision"]==t["revision"] and identity(place)==info["project_identity"],"STALE_REVIEW")
    home=folder(place,create=True)/("bind-"+key)
    try: normal_dir(home,create=True)
    except FileExistsError: raise Refused("DOCUMENT_ALREADY_BOUND") from None
    write_new(home/"expected.json",info)
    return dict(binding_id=key,state="AWAITING_OBSERVED_SINGLE_DOCUMENT",**UNVERIFIED,notice=NOTICE)


def load(root,key):
    need(matches(HEX,key),"BINDING_ID")
    place=project(root)
    home=normal_dir(folder(place)/("bind-"+key))
    info,digest=proof.read(home/"expected.json")
    single=info.get("schema")=="public-single-binding-3"
    extended=info.get("schema") in ("public-single-binding-2","public-single-binding-3")
    exact(info,"schema binding_id project_identity review_revision matter_id subject_id name start_date end_date operator_confirmed synthetic prepared_at official_host official_url entity_identifier identity_source category document_no decision_date source_verification_note verified legal_conclusion official_origin_bytes_verified full_site_coverage source_identity_verified_by_program scope_kind notice"+(" corporate_approval_id" if extended else "")+(" single_document_route" if single else ""))
    need(info["schema"] in ("public-single-binding-1","public-single-binding-2","public-single-binding-3") and info["binding_id"]==key and binding_id(info)==key and
         info["project_identity"]==identity(place) and info["operator_confirmed"] is True
         and all(info[k]==v and (type(info[k]) is type(v)) for k,v in UNVERIFIED.items()),"BINDING_MISMATCH")
    need(type(info["synthetic"]) is bool and info["identity_source"] in IDENTITY_SOURCES and label(info["source_verification_note"],800),"BINDING_SCOPE")
    if single:
        need(info["synthetic"] is False,"SINGLE_DOCUMENT_ROUTE_NOT_SYNTHETIC")
        single_document_source_gate(info["single_document_route"],info["official_host"],info["official_url"],info["category"])
    else:source_url(info["official_host"],info["official_url"],info["synthetic"])
    proof.check_identifier(info["entity_identifier"],info["official_host"])
    proof.day(info["decision_date"]); ensure_time(info["prepared_at"])
    t=task(place,info["matter_id"],allow_new=extended)
    need((t["role"] in NEW_CORPORATE)==extended,"CORPORATE_APPROVAL_REQUIRED")
    if extended:
        a=corporate_approval(place,t,info["corporate_approval_id"],{k:info[k] for k in EXPECT_FIELDS.split()},info["synthetic"])
        need((a["site_id"] in SINGLE_DOCUMENT_ROUTES)==single and
             (not single or a["site_id"]==info["single_document_route"]),"SINGLE_DOCUMENT_APPROVAL_MISMATCH")
    else:
        with closing(sqlite3.connect((place/"workflow.db").as_uri()+"?mode=ro",uri=True,timeout=3)) as db:
            if control_table(db):explicit_mode(place,db,info["synthetic"],extended=False)
    need(t["revision"]==info["review_revision"] and all(t[k]==info[k] for k in ("name","subject_id","start_date","end_date"))
         and t["start_date"]<=info["decision_date"]<=t["end_date"],"STALE_REVIEW")
    return place,home,info,digest,t


def inspect_jpeg(path):
    # Limited container checks only (not visual decoding, semantics or complete forensic validation).
    with path.open("rb") as f:
        need(f.read(2)==b"\xff\xd8","JPEG_SIGNATURE")
        f.seek(-2,2); need(f.read(2)==b"\xff\xd9","JPEG_INCOMPLETE")
        f.seek(2)
        width=height=None
        sof={0xc0,0xc1,0xc2,0xc3,0xc5,0xc6,0xc7,0xc9,0xca,0xcb,0xcd,0xce,0xcf}
        for _ in range(4096):
            first=f.read(1); need(first==b"\xff","JPEG_MARKER")
            b=f.read(1)
            while b==b"\xff": b=f.read(1)
            need(bool(b) and b!=b"\0","JPEG_MARKER")
            mark=b[0]
            if mark==0xda:
                need(width and height,"JPEG_DIMENSIONS")
                length=f.read(2); need(len(length)==2,"JPEG_SEGMENT")
                size=struct.unpack(">H",length)[0]; need(size>=2 and len(f.read(size-2))==size-2,"JPEG_SEGMENT")
                need(f.tell()<path.stat().st_size-2,"JPEG_SCAN_DATA")
                return dict(state="jpeg_container_checked",width=width,height=height)
            need(mark not in (0xd8,0xd9) and mark not in range(0xd0,0xd8),"JPEG_MARKER")
            if mark==1: continue
            length=f.read(2); need(len(length)==2,"JPEG_SEGMENT")
            size=struct.unpack(">H",length)[0]; need(size>=2,"JPEG_SEGMENT")
            payload=f.read(size-2); need(len(payload)==size-2,"JPEG_SEGMENT")
            if mark in sof:
                need(width is None and len(payload)>=6,"JPEG_SOF")
                height,width=struct.unpack(">HH",payload[1:5])
                need(1<=width<=32768 and 1<=height<=32768 and width*height<=100_000_000,"IMAGE_DIMENSIONS")
        raise Refused("JPEG_MARKER_LIMIT")


def inspect(path,hints):
    ext=path.suffix.lower()
    if ext==".pdf": return intake.inspect_pdf(path,hints)
    if ext==".png": return intake.inspect_png(path)
    need(ext in (".jpg",".jpeg"),"FILE_TYPE")
    return inspect_jpeg(path)


def selected_file(raw):
    need(isinstance(raw,str) and Path(raw).is_absolute(),"ABSOLUTE_SELECTED_FILE_REQUIRED")
    path=proof.safe_path(Path(raw))
    need(path.suffix.lower() in (".pdf",".png",".jpg",".jpeg") and 0<path.stat().st_size<=MAX_BYTES,"FILE_TYPE_OR_SIZE")
    return path


def copy_selected(src,dest,before,captured,prepared,allow_prior,hints):
    time.sleep(.45)
    need(proof.signature(src.stat())==before,"SOURCE_STILL_CHANGING")
    mtime=before[3]/1e9
    need(mtime<=time.time()+2,"SOURCE_FUTURE_MTIME")
    prior=mtime+1<captured.timestamp() or captured.timestamp()+1<prepared.timestamp() or mtime+1<prepared.timestamp()
    need(not prior or allow_prior,"OLD_SOURCE_REQUIRES_PRIOR_REVIEW")
    h=hashlib.sha256(); count=0
    with src.open("rb") as f,dest.open("xb") as g:
        opened=proof.signature(os.fstat(f.fileno()))
        need(opened[:4]==before[:4],"SOURCE_CHANGED_BEFORE_COPY")
        while block:=f.read(65536):
            count+=len(block); need(count<=before[2],"SOURCE_GREW")
            h.update(block); g.write(block)
        need(proof.signature(os.fstat(f.fileno()))==opened,"SOURCE_CHANGED_DURING_COPY")
        g.flush(); os.fsync(g.fileno())
    need(count==before[2] and proof.signature(src.stat())==before,"SOURCE_CHANGED_DURING_COPY")
    digest=h.hexdigest()
    need(proof.read(dest,count)==digest,"COPY_HASH_MISMATCH")
    inspected=inspect(dest,hints)
    need(proof.read(dest,count)==digest,"COPY_CHANGED_DURING_INSPECTION")
    return dict(filename=dest.name,bytes=count,sha256=digest,source_basename=src.name,
                source_modified_at=datetime.fromtimestamp(mtime,timezone.utc).isoformat(),
                prior_or_timestamp_mismatch=prior,inspection=inspected,local_copy_hash_matches=True,
                official_origin_bytes_verified=False)


def validate_observed(info,obs):
    exact(obs,"official_url name entity_identifier category document_no decision_date date_basis publication_date captured_at declared_document_pages prior_review prior_reason files")
    need(all(obs[k]==info[k] for k in ("official_url","name","entity_identifier","category","document_no","decision_date")),"OBSERVED_SUBJECT_OR_DOCUMENT_MISMATCH")
    need(obs["date_basis"]=="decision","DECISION_DATE_BASIS_REQUIRED")
    proof.day(obs["decision_date"])
    need(info["start_date"]<=obs["decision_date"]<=info["end_date"],"DECISION_OUTSIDE_PERIOD")
    pub=obs["publication_date"]
    if pub:
        proof.day(pub); need(pub>=obs["decision_date"],"PUBLICATION_DATE_BEFORE_DECISION")
    else: need(pub=="","PUBLICATION_DATE")
    captured=ensure_time(obs["captured_at"])
    need(type(obs["prior_review"]) is bool and (label(obs["prior_reason"],600) if obs["prior_review"] else obs["prior_reason"]==""),"PRIOR_REVIEW_REASON")
    need(type(obs["declared_document_pages"]) is int and 1<=obs["declared_document_pages"]<=MAX_DOC_PAGES,"DOCUMENT_PAGES")
    need(type(obs["files"]) is list and 1<=len(obs["files"])<=MAX_FILES,"FILES")
    return captured


def file_preflight(info,obs):
    sources=[]; originals=0; names=set(); total=0
    n=obs["declared_document_pages"]
    if "single_document_route" in info:need(len(obs["files"])==1 and obs["files"][0].get("kind")=="ORIGINAL_PDF","SINGLE_DOCUMENT_ORIGINAL_ONLY")
    for item in obs["files"]:
        exact(item,"path kind page_from page_to")
        kind=item["kind"]; need(kind in KINDS,"EVIDENCE_KIND")
        src=selected_file(item["path"])
        need(src.suffix.lower()==".pdf" if kind in ("ORIGINAL_PDF","PRINTED_PDF") else
             src.suffix.lower() in (".png",".jpg",".jpeg") if kind in IMAGE_KINDS else True,"EVIDENCE_FILE_KIND")
        a,b=item["page_from"],item["page_to"]
        need(type(a) is int and type(b) is int and 1<=a<=b<=n,"FILE_PAGE_RANGE")
        if src.suffix.lower() in (".png",".jpg",".jpeg"):
            need(a==b,"IMAGE_ONE_DECLARED_PAGE")
        if kind=="ORIGINAL_PDF":
            originals+=1
            need(originals==1 and (a,b)==(1,n) and info["official_url"].lower().endswith(".pdf"),"ORIGINAL_PDF_SCOPE")
        resolved=str(src.resolve()).casefold() if os.name=="nt" else str(src.resolve())
        need(resolved not in names,"DUPLICATE_SELECTED_PATH")
        names.add(resolved)
        before=proof.signature(src.stat()); total+=before[2]
        need(0<before[2]<=MAX_BYTES and total<=MAX_TOTAL,"FILE_SIZE_LIMIT")
        sources.append((src,kind,a,b,before))
    return sources


def hints(info,missing_candidate=False):
    h={"name":info["name"],"entity_identifier":info["entity_identifier"],"document_no":info["document_no"]}
    if missing_candidate:h["_missing_identifier_candidate"]=True
    if "single_document_route" in info:
        h["_official_single_profile"]=SINGLE_DOCUMENT_ROUTES[info["single_document_route"]][3]
        h["_profile_decision_date"]=info["decision_date"]
    return h


MISSING_IDENTIFIER_FLAG="ORIGINAL_EMBEDDED_USCC_NOT_FOUND_CANDIDATE_ONLY"

def review_flags(files,doc_pages,prior,allow_missing_identifier=False,single_profile=None):
    flags=set()
    coverage={}
    blocked=False
    for item in files:
        k=item["kind"]; pages=coverage.setdefault(k,set()); pages.update(range(item["page_from"],item["page_to"]+1))
        state=item["inspection"].get("state")
        if single_profile:
            detail=item["inspection"].get("official_single_profile_detail") or {}
            if (len(files)!=1 or k!="ORIGINAL_PDF" or state!="text_present" or
                detail.get("profile")!=single_profile or detail.get("all_pages_text_inspected") is not True or
                detail.get("direct_party_document_category_date_anchors") is not True or
                detail.get("conflicting_labeled_value_detected") is not False):
                flags.add("SINGLE_DOCUMENT_PROFILE_ANCHORS_REQUIRE_REVIEW");blocked=True
            else:flags.add("SINGLE_DOCUMENT_PROFILE_ANCHORS_MATCH_NOT_SOURCE_PROOF")
        if item["filename"].endswith(".pdf"):
            pc=item["inspection"].get("page_count")
            if pc is not None and pc!=item["page_to"]-item["page_from"]+1:
                flags.add("DECLARED_AND_PHYSICAL_PAGES_DIFFER")
                blocked=True
            if state=="text_present":
                matches_text=item["inspection"].get("embedded_text_presence_hints") or {}
                if k=="ORIGINAL_PDF" and not all(matches_text.get(x) is True for x in ("name","entity_identifier","document_no")):
                    detail=item["inspection"].get("missing_identifier_candidate_detail") or {}
                    safe_missing=(allow_missing_identifier is True and matches_text.get("name") is True and
                        matches_text.get("document_no") is True and matches_text.get("entity_identifier") is False and
                        detail.get("all_pages_text_inspected") is True and detail.get("exact_name_line_or_label") is True and
                        detail.get("exact_document_line_or_label") is True and detail.get("identifier_like_text_detected") is False and
                        detail.get("conflicting_labeled_value_detected") is False)
                    if safe_missing:flags.add(MISSING_IDENTIFIER_FLAG)
                    else:
                        flags.add("ORIGINAL_TEXT_IDENTITY_OR_DOCUMENT_HINT_MISSING")
                        blocked=True
                flags.add("TEXT_MATCH_IS_NOT_SOURCE_PROOF")
            elif state=="no_embedded_text": flags.add("SCAN_OR_IMAGE_PDF_NEEDS_VISUAL_REVIEW")
            else: flags.add("PDF_PARSER_OR_TEXT_INSPECTION_REVIEW")
        else:
            flags.add("SCREENSHOT_OR_IMAGE_NEEDS_VISUAL_REVIEW")
    if prior or any(f["prior_or_timestamp_mismatch"] for f in files): flags.add("PRIOR_OR_TIMESTAMP_UNCERTAIN")
    if not any(f["kind"]=="ORIGINAL_PDF" for f in files): flags.add("NO_OPERATOR_DECLARED_ORIGINAL_PDF")
    if not any(len(v)==doc_pages for v in coverage.values()): flags.add("DECLARED_PAGE_COVERAGE_PARTIAL")
    return sorted(flags),{k:sorted(v) for k,v in sorted(coverage.items())},not blocked


def previous_hashes(home,key):
    seen=set()
    # Only our own deterministic binding children; incomplete attempt retained, never considered complete.
    for item in home.iterdir():
        if not matches(r"capture-[0-9a-f]{32}",item.name): continue
        sub=normal_dir(item)
        run=item.name[8:]
        p=sub/("review-"+run+".json")
        if not p.exists() and not p.is_symlink(): continue
        data,_=proof.read(p)
        need(type(data) is dict and data.get("binding_id")==key and data.get("capture_id")==run,"PREVIOUS_CAPTURE_CORRUPT")
        for f in data["files"]:
            need(matches(r"[0-9a-f]{64}",f["sha256"]),"PREVIOUS_CAPTURE_CORRUPT")
            seen.add(f["sha256"])
    return seen


def capture(root,key,obs,*,confirm=False,allow_missing_identifier=False,draft_source=None):
    need(confirm is True,"OPERATOR_CONFIRMATION_REQUIRED")
    place,home,info,expected_sha,t=load(root,key)
    captured=validate_observed(info,obs); prepared=ensure_time(info["prepared_at"])
    if "single_document_route" in info:single_document_source_gate(info["single_document_route"],info["official_host"],obs["official_url"],info["category"])
    else:source_url(info["official_host"],obs["official_url"],info["synthetic"])
    sources=file_preflight(info,obs)
    pinned_path=None
    if draft_source is not None:
        exact(draft_source,"path bytes sha256 expected_sha256")
        need(draft_source["expected_sha256"]==expected_sha and type(draft_source["bytes"]) is int
             and 0<draft_source["bytes"]<=MAX_BYTES and matches(r"[0-9a-f]{64}",draft_source["sha256"]),"DRAFT_SOURCE_BINDING")
        pinned_path=selected_file(draft_source["path"])
        matched=[(src,kind,meta) for src,kind,_,_,meta in sources if src==pinned_path]
        need(len(matched)==1 and matched[0][1] in ("ORIGINAL_PDF","PRINTED_PDF") and pinned_path.suffix.lower()==".pdf"
             and matched[0][2][2]==draft_source["bytes"] and proof.read(pinned_path,draft_source["bytes"])==draft_source["sha256"],
             "DRAFT_SOURCE_CHANGED")
    need(type(allow_missing_identifier) is bool and (not allow_missing_identifier or any(k=="ORIGINAL_PDF" for _,k,_,_,_ in sources)),"ORIGINAL_MISSING_IDENTIFIER_EXPLICIT_KIND_REQUIRED")
    # Strictly do not recapture a file from our own candidate archive.
    protected=folder(place).resolve()
    for src,_,_,_,before in sources:
        need(not src.resolve().is_relative_to(protected),"SOURCE_IS_ARCHIVED_CANDIDATE")
        prior=before[3]/1e9+1<captured.timestamp() or captured.timestamp()+1<prepared.timestamp() or before[3]/1e9+1<prepared.timestamp()
        need(not prior or obs["prior_review"],"OLD_SOURCE_REQUIRES_PRIOR_REVIEW")
    previous=previous_hashes(home,key)
    run=uuid4().hex
    out=normal_dir(home/("capture-"+run),create=True)
    records=[]; seen=set()
    for i,(src,kind,a,b,before) in enumerate(sources,1):
        dest=out/f"doc-{run}-{i:02}{src.suffix.lower()}"
        record=copy_selected(src,dest,before,captured,prepared,obs["prior_review"],hints(info,allow_missing_identifier and kind=="ORIGINAL_PDF"))
        if pinned_path is not None and src==pinned_path:
            # Bind the actual archived bytes, not merely a UI pre-check. No
            # manifest can be written if a source changed between draft and copy.
            need(record["bytes"]==draft_source["bytes"] and record["sha256"]==draft_source["sha256"],"DRAFT_SOURCE_CHANGED")
        need(record["sha256"] not in seen and record["sha256"] not in previous,"DUPLICATE_SOURCE_BYTES")
        seen.add(record["sha256"])
        records.append(dict(record,kind=kind,page_from=a,page_to=b))
    flags,coverage,registerable=review_flags(records,obs["declared_document_pages"],obs["prior_review"],allow_missing_identifier,SINGLE_DOCUMENT_ROUTES[info["single_document_route"]][3] if "single_document_route" in info else None)
    _,_,_,again,current=load(place,key)
    need(again==expected_sha and current["revision"]==t["revision"],"STALE_REVIEW")
    # Selected input paths intentionally omitted; candidate files now independently inspectable by relative name.
    observed={k:v for k,v in obs.items() if k!="files"}
    result=dict(schema="manual-public-single-candidate-1",binding_id=key,capture_id=run,expected_sha256=expected_sha,
                observed=observed,files=records,flags=flags,declared_page_coverage_by_kind=coverage,
                state="PENDING_HUMAN_REVIEW" if registerable else "CONTENT_OR_PAGE_MISMATCH_REVIEW_REQUIRED",
                can_register_candidate=registerable,operator_confirmed=True,synthetic=info["synthetic"],created_at=utc_now(),
                official_evidence_registered=False,**UNVERIFIED,notice=NOTICE)
    if allow_missing_identifier:result["allow_missing_embedded_uscc_candidate"]=True
    write_new(out/("review-"+run+".json"),result)
    return dict(binding_id=key,capture_id=run,state=result["state"],file_count=len(records),flags=flags,
                can_register_candidate=registerable,official_evidence_registered=False,**UNVERIFIED,notice=NOTICE)


def checked(root,key,run,*,reinspect=True):
    need(matches(HEX,run),"CAPTURE_ID")
    place,home,info,expected_sha,t=load(root,key)
    out=normal_dir(home/("capture-"+run)); manifest=out/("review-"+run+".json")
    data,manifest_hash=proof.read(manifest)
    allow_missing_identifier=data.get("allow_missing_embedded_uscc_candidate",False)
    need(type(allow_missing_identifier) is bool and ("allow_missing_embedded_uscc_candidate" not in data or allow_missing_identifier is True),"MISSING_IDENTIFIER_FLAG")
    exact(data,"schema binding_id capture_id expected_sha256 observed files flags declared_page_coverage_by_kind state can_register_candidate operator_confirmed synthetic created_at official_evidence_registered verified legal_conclusion official_origin_bytes_verified full_site_coverage source_identity_verified_by_program scope_kind notice"+(" allow_missing_embedded_uscc_candidate" if allow_missing_identifier else ""))
    need(data["schema"]=="manual-public-single-candidate-1" and data["binding_id"]==key and data["capture_id"]==run and data["expected_sha256"]==expected_sha
         and data["operator_confirmed"] is True and data["synthetic"]==info["synthetic"] and data["official_evidence_registered"] is False
         and all(type(data[k]) is type(v) and data[k]==v for k,v in UNVERIFIED.items()),"CANDIDATE_BINDING")
    ensure_time(data["created_at"])
    exact(data["observed"],"official_url name entity_identifier category document_no decision_date date_basis publication_date captured_at declared_document_pages prior_review prior_reason")
    observed=dict(data["observed"],files=data["files"])
    captured=validate_observed(info,observed); prepared=ensure_time(info["prepared_at"])
    records=data["files"]
    need(type(records) is list and 1<=len(records)<=MAX_FILES,"FILES")
    names=set(); seen=set(); total=0; originals=0
    paths=[manifest]
    for i,f in enumerate(records,1):
        exact(f,"filename bytes sha256 source_basename source_modified_at prior_or_timestamp_mismatch inspection local_copy_hash_matches official_origin_bytes_verified kind page_from page_to")
        need(matches(r"doc-"+run+rf"-{i:02}\.(?:pdf|png|jpg|jpeg)",f["filename"]) and f["filename"] not in names,"CANDIDATE_FILE_NAME")
        names.add(f["filename"])
        need(type(f["bytes"]) is int and 0<f["bytes"]<=MAX_BYTES and matches(r"[0-9a-f]{64}",f["sha256"])
             and f["sha256"] not in seen,"CANDIDATE_FILE_META")
        seen.add(f["sha256"]); total+=f["bytes"]; need(total<=MAX_TOTAL,"FILE_SIZE_LIMIT")
        need(label(f["source_basename"],256) and type(f["prior_or_timestamp_mismatch"]) is bool and f["local_copy_hash_matches"] is True
             and f["official_origin_bytes_verified"] is False,"CANDIDATE_FILE_META")
        mtime=ensure_time(f["source_modified_at"]).timestamp()
        prior=mtime+1<captured.timestamp() or captured.timestamp()+1<prepared.timestamp() or mtime+1<prepared.timestamp()
        need(prior is f["prior_or_timestamp_mismatch"] and (not prior or observed["prior_review"]),"CANDIDATE_TIME_STATE")
        need(f["kind"] in KINDS and type(f["page_from"]) is int and type(f["page_to"]) is int and
             1<=f["page_from"]<=f["page_to"]<=observed["declared_document_pages"],"FILE_PAGE_RANGE")
        p=proof.safe_path(out/f["filename"])
        if p.suffix.lower() in (".png",".jpg",".jpeg"): need(f["page_from"]==f["page_to"],"IMAGE_ONE_DECLARED_PAGE")
        need(p.suffix.lower()==".pdf" if f["kind"] in ("ORIGINAL_PDF","PRINTED_PDF") else p.suffix.lower() in (".png",".jpg",".jpeg") if f["kind"] in IMAGE_KINDS else True,"EVIDENCE_FILE_KIND")
        if f["kind"]=="ORIGINAL_PDF":
            originals+=1
            need(originals==1 and (f["page_from"],f["page_to"])==(1,observed["declared_document_pages"]) and info["official_url"].lower().endswith(".pdf"),"ORIGINAL_PDF_SCOPE")
        need(proof.read(p,f["bytes"])==f["sha256"],"ARCHIVE_HASH_MISMATCH")
        if reinspect:
            fresh=inspect(p,hints(info,allow_missing_identifier and f["kind"]=="ORIGINAL_PDF"))
            need(fresh==f["inspection"],"INSPECTION_CHANGED_REVIEW_REQUIRED")
            need(proof.read(p,f["bytes"])==f["sha256"],"ARCHIVE_CHANGED_DURING_CHECK")
        paths.append(p)
    need({p.name for p in out.iterdir()}==names|{manifest.name},"CANDIDATE_EXTRANEOUS_FILES")
    flags,coverage,registerable=review_flags(records,observed["declared_document_pages"],observed["prior_review"],allow_missing_identifier,SINGLE_DOCUMENT_ROUTES[info["single_document_route"]][3] if "single_document_route" in info else None)
    need(flags==data["flags"] and coverage==data["declared_page_coverage_by_kind"] and data["can_register_candidate"] is registerable
         and data["state"]==("PENDING_HUMAN_REVIEW" if registerable else "CONTENT_OR_PAGE_MISMATCH_REVIEW_REQUIRED"),"CANDIDATE_REVIEW_STATE")
    need(proof.read(manifest)[1]==manifest_hash,"MANIFEST_CHANGED")
    return place,info,t,data,paths,manifest_hash


def check(root,key,run):
    _,_,_,data,_,mh=checked(root,key,run)
    return dict(binding_id=key,capture_id=run,state=data["state"],file_count=len(data["files"]),
                flags=data["flags"],candidate_manifest_sha256=mh,can_register_candidate=data["can_register_candidate"],
                **UNVERIFIED,notice=NOTICE)


def register(root,key,run,*,confirm=False):
    need(confirm is True,"OPERATOR_CONFIRMATION_REQUIRED")
    place,info,t,data,paths,mh=checked(root,key,run)
    need(data["can_register_candidate"] is True,"CONTENT_OR_PAGE_MISMATCH_REVIEW_REQUIRED")
    need(task(place,t["matter_id"],allow_new="corporate_approval_id" in info)["revision"]==t["revision"] and identity(place)==info["project_identity"],"STALE_REVIEW")
    # Use existing workflow evidence shape and fingerprint; no bridge queue mutation.
    # Its evidence records remain unverified and per-document, not an official site coverage result.
    types=",".join(sorted({f["kind"] for f in data["files"]}))
    note=(f"manual_public_single={key}; capture={run}; " + ("SYNTHETIC DEMO; " if info["synthetic"] else "")
          + f"{types}; " + ("ORIGINAL EMBEDDED USCC NOT FOUND; IDENTITY REVIEW REQUIRED; " if MISSING_IDENTIFIER_FLAG in data["flags"] else "") + ("PRIOR/TIMESTAMP REVIEW; " if data["observed"]["prior_review"] else "")
          + "单篇候选待核；清单及截图/打印为旁证，原件来源及字节真实性未证明，不表示全站查无。")
    expected=[(mh,paths[0].stat().st_size)]+[(f["sha256"],f["bytes"]) for f in data["files"]]
    for path,(sha,size) in zip(paths,expected): need(proof.read(path,size)==sha,"ARCHIVE_HASH_MISMATCH")
    # Use workflow's existing evidence record schema, fingerprint and DB connection;
    # re-check the pinned manifest/file bytes inside a single ledger transaction.
    records=[]
    with closing(workflow.connect(place)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        row=db.execute("SELECT body FROM tasks WHERE id=?",(t["matter_id"],)).fetchone()
        need(row,"MATTER_DISAPPEARED")
        current=queueplan.read_task(t["matter_id"],row[0])
        need(current["review"]=="approved" and current["revision"]==t["revision"] and identity(place)==info["project_identity"],"STALE_REVIEW")
        if "corporate_approval_id" in info:
            corporate_approval(place,current,info["corporate_approval_id"],{k:info[k] for k in EXPECT_FIELDS.split()},info["synthetic"],db)
        raw=json.loads(row[0])
        for path,(sha,size) in zip(paths,expected):
            need(proof.read(path,size)==sha,"ARCHIVE_HASH_MISMATCH")
            rec=workflow.fingerprint(path)
            need(rec["sha256"]==sha and rec["size"]==size,"ARCHIVE_HASH_MISMATCH")
            existing=[e for e in raw["evidence"] if e["sha256"]==sha]
            if existing:
                need(any(all(e[k]==v for k,v in rec.items()) and e["note"]==note for e in existing),"EVIDENCE_ALREADY_REGISTERED_DIFFERENT_CAPTURE")
                continue
            event=dict(action="evidence",note=note,at=utc_now(),sha256=sha)
            raw["evidence"].append({**rec,**event}); raw["history"].append(event)
            records.append(sha)
        for path,(sha,size) in zip(paths,expected):
            need(proof.read(path,size)==sha,"ARCHIVE_CHANGED_BEFORE_COMMIT")
        db.execute("UPDATE tasks SET body=? WHERE id=?",(workflow.dump(raw),t["matter_id"]))
    for path,(sha,size) in zip(paths,expected): need(proof.read(path,size)==sha,"ARCHIVE_CHANGED_AFTER_REGISTRATION_REVIEW")
    return dict(binding_id=key,capture_id=run,state="REGISTERED_SINGLE_DOCUMENT_PENDING_REVIEW",registered_or_already_registered=len(paths),new_registrations=len(records),
                candidate_manifest_sha256=mh,flags=data["flags"],official_origin_bytes_verified=False,verified=False,
                legal_conclusion=None,full_site_coverage=False,source_identity_verified_by_program=False,scope_kind="SINGLE_DOCUMENT_ONLY",notice=NOTICE)


def main(argv=None):
    p=argparse.ArgumentParser(prog="manual_public",allow_abbrev=False)
    sub=p.add_subparsers(dest="command",required=True)
    for name in ("mark-demo","preview-correction","correct-corporate","approve-corporate","prepare","capture","check","register"):
        s=sub.add_parser(name,allow_abbrev=False)
        s.add_argument("project",type=Path)
        if name=="mark-demo":s.add_argument("--note",required=True)
        elif name in ("preview-correction","correct-corporate"):
            s.add_argument("matter");s.add_argument("replacement");s.add_argument("--identity-source",required=True)
            s.add_argument("--note",required=True)
            if name=="correct-corporate":s.add_argument("--fingerprint",required=True)
        elif name in ("approve-corporate","prepare"):
            s.add_argument("matter"); s.add_argument("expected"); s.add_argument("--synthetic",action="store_true")
            if name=="approve-corporate":
                s.add_argument("--site",required=True);s.add_argument("--note",required=True)
            else:s.add_argument("--approval-id")
        else:
            s.add_argument("binding")
            if name=="capture":
                s.add_argument("observed");s.add_argument("--allow-missing-embedded-uscc",action="store_true")
            else: s.add_argument("capture_id")
        if name not in ("check","preview-correction"): s.add_argument("--confirm",action="store_true")
    a=p.parse_args(argv)
    try:
        place=project(a.project)
        if a.command=="mark-demo":out=mark_demo(place,a.note,confirm=a.confirm)
        elif a.command=="preview-correction":out=preview_correction(place,a.matter,a.replacement,a.identity_source,a.note)
        elif a.command=="correct-corporate":out=correct_corporate(place,a.matter,a.replacement,a.identity_source,a.note,a.fingerprint,confirm=a.confirm)
        elif a.command=="approve-corporate": out=approve_corporate(place,a.matter,source_form(place,a.expected),a.site,a.note,confirm=a.confirm,synthetic=a.synthetic)
        elif a.command=="prepare": out=prepare(place,a.matter,source_form(place,a.expected),confirm=a.confirm,synthetic=a.synthetic,approval_id=a.approval_id)
        elif a.command=="capture": out=capture(place,a.binding,source_form(place,a.observed),confirm=a.confirm,allow_missing_identifier=a.allow_missing_embedded_uscc)
        elif a.command=="check": out=check(place,a.binding,a.capture_id)
        else: out=register(place,a.binding,a.capture_id,confirm=a.confirm)
        print(json.dumps(out,ensure_ascii=False,sort_keys=True)); return 0
    except (Refused,bridge.NeedReview) as err:
        print(str(err),file=sys.stderr); return 3
    except (ValueError,OSError,KeyError,TypeError,sqlite3.Error,RuntimeError,RecursionError):
        # Do not leak original path, content, source form or personal details in errors.
        print("LOCAL_DATA_OR_FILE_INVALID_OR_INCONSISTENT",file=sys.stderr); return 2

if __name__=="__main__":
    sys.exit(main())

