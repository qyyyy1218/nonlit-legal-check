"""Explicit, local staged case import: no external data or official evidence. """
from __future__ import annotations
import argparse
import csv
import hashlib
import io
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from . import case_import, mcp_adapter, workflow, project_roles as pr

FILES=case_import.STAGE_FILES
MAX_FILE=32*1024*1024

def need(ok,code):
    if not ok:raise ValueError(code)

def digest(data):return hashlib.sha256(data).hexdigest()

def stable(path):
    p=mcp_adapter.path_check(path)
    before=p.stat()
    need(0<before.st_size<=MAX_FILE,"FILE_SIZE")
    identity=lambda s:(s.st_dev,s.st_ino,s.st_size,s.st_mtime_ns)
    with p.open("rb") as f:
        need(identity(os.fstat(f.fileno()))==identity(before),"FILE_CHANGED")
        raw=f.read(before.st_size+1)
        need(identity(os.fstat(f.fileno()))==identity(before),"FILE_CHANGED")
    need(len(raw)==before.st_size and identity(p.stat())==identity(before),"FILE_CHANGED")
    return raw

def parse_stage(stage):
    stage=mcp_adapter.path_check(stage,directory=True)
    raw={name:stable(stage/name) for name in FILES}
    audit=json.loads(raw["import-review.json"].decode("utf8"),object_pairs_hook=mcp_adapter.unique)
    need(type(audit) is dict and set(audit)=={"schema","source_sha256","verified","status","mapping_semantic_sha256",
         "excluded_sheet_indices","project","sheets_review","source_locations","issues","note","outputs_sha256"},"AUDIT_SCHEMA")
    need(audit["schema"]==case_import.VERSION and audit["verified"] is False and audit["status"]=="PENDING_REVIEW","NOT_PENDING_REVIEW")
    need(all(isinstance(audit[k],str) and re.fullmatch("[0-9a-f]{64}",audit[k]) for k in ("source_sha256","mapping_semantic_sha256")),"AUDIT_HASH")
    hashes={name:digest(raw[name]) for name in FILES[:3]}
    need(audit["outputs_sha256"]==hashes,"CSV_HASH_MISMATCH")
    fingerprint=case_import.stage_fingerprint({k:digest(v) for k,v in raw.items()})
    return raw,audit,fingerprint

def write_snapshot(path,raw):
    path.mkdir()
    for name,data in raw.items():
        with (path/name).open("xb") as f:f.write(data)

def review_snapshot(snap,audit):
    subjects=workflow.rows(snap/"subjects.csv",workflow.SUBJECTS,("parent_id","holding_pct"))
    tasks=workflow.build(snap/"subjects.csv",snap/"matters.csv")
    locations=audit["source_locations"]
    need(type(locations) is list and len(locations)==len(tasks),"MATTER_AUDIT_COUNT")
    need(all(type(row) is dict and "matter_id" in row and "subject_id" in row for row in locations),"AUDIT_LOCATION")
    need({(row["matter_id"],row["subject_id"]) for row in locations}=={(key,t["subject"]["subject_id"]) for key,t in tasks.items()},"MATTER_AUDIT_BINDING")
    proj=audit["project"]
    need(type(proj) is dict and set(proj)=={"project_type","board","start_date","end_date"},"AUDIT_PROJECT")
    need(all(t["matter"]["project_type"]==proj["project_type"] and t["matter"]["board"]==proj["board"]
         and proj["start_date"]<=t["matter"]["start_date"]<=t["matter"]["end_date"]<=proj["end_date"]
         for t in tasks.values()),"AUDIT_PROJECT_BINDING")
    expected={k for k,v in subjects.items() if v["role"] in pr.CORPORATE}
    identities=set();codes=set()
    with (snap/"identity_candidates.csv").open(encoding="utf-8-sig",newline="") as f:
        reader=csv.reader(f,strict=True)
        need(next(reader,None)==["subject_id","company_code","status"],"IDENTITY_HEADER")
        for row in reader:
            need(len(row)==3 and row[0] in expected and row[0] not in identities,"IDENTITY_SCOPE")
            identities.add(row[0])
            code=row[1]
            if code:
                check,_=case_import.uscc(case_import.Cell(code),"identity candidate")
                need(check==code and code not in codes and row[2]=="format_only_pending_human_review","IDENTITY_FORMAT")
                codes.add(code)
            else:need(row[2]=="unknown_pending_human_review","IDENTITY_STATE")
    need(identities==expected,"IDENTITY_MISSING")
    need(type(audit["issues"]) is list and type(audit["excluded_sheet_indices"]) is list,"AUDIT_REVIEW")
    return {"subjects":len(subjects),"matters":len(tasks),"pending_issues":len(audit["issues"]),
            "identity_candidates":len(identities),"status":"PENDING_REVIEW","verified":False}

def check_stage(stage):
    raw,audit,fp=parse_stage(stage)
    with tempfile.TemporaryDirectory(prefix="lzt-case-check-") as td:
        snap=Path(td)/"snapshot";write_snapshot(snap,raw)
        return dict(review_snapshot(snap,audit),fingerprint=fp)

def import_stage(stage,dest,fp):
    raw,audit,actual=parse_stage(stage)
    need(isinstance(fp,str) and fp==actual,"PREVIEW_CHANGED_OR_MISSING")
    dest=Path(dest)
    parent=mcp_adapter.path_check(dest.parent,directory=True)
    need(dest.is_absolute() and dest.name not in ("",".","..") and not dest.exists() and not dest.is_symlink(),"NEW_PROJECT_REQUIRED")
    mcp_adapter.path_check(dest,optional=True)
    need(stage.resolve() not in dest.resolve().parents and dest.resolve() not in stage.resolve().parents,"PROJECT_STAGE_SEPARATE")
    with tempfile.TemporaryDirectory(prefix=".lzt-new-case-",dir=parent) as td:
        holder=Path(td);snap=holder/"snapshot";write_snapshot(snap,raw)
        result=review_snapshot(snap,audit)
        project=holder/"project"
        workflow.initialize(project,snap/"subjects.csv",snap/"matters.csv")
        state=workflow.snapshot(project)
        need(len(state)==result["matters"] and all(t["status"]=="pending" and not t["history"] and not t["evidence"] for t in state.values()),"IMPORT_STATE")
        # Retain a fixed local input snapshot for audit; not official evidence or exported workpaper.
        snap.rename(project/"_case_import")
        need(not dest.exists() and not dest.is_symlink(),"NEW_PROJECT_REQUIRED")
        os.rename(project,dest)
    return dict(result,fingerprint=fp,imported=True)

def main(argv=None):
    p=argparse.ArgumentParser(prog="case-stage",allow_abbrev=False)
    sub=p.add_subparsers(dest="action",required=True)
    a=sub.add_parser("check");a.add_argument("stage",type=Path)
    b=sub.add_parser("import");b.add_argument("stage",type=Path);b.add_argument("project",type=Path)
    b.add_argument("--fingerprint",required=True);b.add_argument("--confirm",action="store_true")
    args=p.parse_args(argv)
    try:
        if args.action=="check":out=check_stage(args.stage)
        else:
            if not args.confirm:
                print("OPERATOR_CONFIRMATION_REQUIRED",file=sys.stderr);return 3
            out=import_stage(args.stage,args.project,args.fingerprint)
        print(json.dumps(out,ensure_ascii=False));return 0
    except Exception:
        # Private source fields, file paths, IDs and parser errors never printed.
        print("STAGE_REVIEW_FAILED: 检查暂存清单、CSV摘要、项目范围与目标新目录；原数据未被确认。",file=sys.stderr)
        return 2

if __name__=="__main__":sys.exit(main())
