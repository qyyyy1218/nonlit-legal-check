"""Explicit local pending-plan batch review. No query, site access or identity authority."""
from __future__ import annotations
import argparse
import hashlib
import json
import re
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from . import manual_public as mp, proof, queueplan, workflow

SCHEMA="pending-plan-batch-review-v1"
MAX_ITEMS=100
MAX_PLAN_BYTES=4*1024**2
NOTICE=("仅拟查范围复核；规则来源为拟查参考，具体查询渠道仍须逐项核对与分站。"
        "不产生政府网站访问授权、真实身份认定、实际核查结论或证据登记。")
class Refused(ValueError):
    def __init__(self,code,matter_id=None):
        super().__init__(code);self.matter_id=matter_id
def need(ok,code):
    if not ok: raise Refused(code)
def sha_text(s):
    return hashlib.sha256(s.encode("utf-8")).hexdigest()
def redacted_reason(e):
    if isinstance(e,KeyboardInterrupt):return "BATCH_INTERRUPTED_REVIEW_REQUIRED"
    s=str(e)
    return s if re.fullmatch(r"BATCH_[A-Z0-9_]{1,80}",s) else "BATCH_LOCAL_REVIEW_REQUIRED"
def select(items,note):
    need(type(items) in (tuple,list) and 1<=len(items)<=MAX_ITEMS,"BATCH_EXPLICIT_SELECTION_REQUIRED")
    need(all(isinstance(i,str) and re.fullmatch(r"[A-Za-z0-9_-]{1,64}",i) for i in items),
         "BATCH_INVALID_MATTER_ID")
    need(len(set(items))==len(items),"BATCH_DUPLICATE_MATTER")
    need(isinstance(note,str) and 1<=len(note.strip())<=800 and note.strip().isprintable(),
         "BATCH_REVIEW_NOTE_REQUIRED")
    return list(items),note.strip()
def preview(root,items,*,note):
    """Read a consistent current selection only; do not create files or artifacts."""
    ids,note=select(items,note)
    place=mp.project(Path(root))
    source=proof.safe_path(place/"workflow.db")
    identity=mp.identity(place)
    result=[]
    total_bytes=0
    with closing(sqlite3.connect(source.as_uri()+"?mode=ro",uri=True,timeout=3)) as db,db:
        workflow.batch_review_binding(db,source,identity)
        db.execute("PRAGMA query_only=ON")
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("BEGIN")
        workflow.batch_review_schema(db)
        need(mp.identity(place)==identity,"BATCH_PROJECT_CHANGED")
        for key in ids:
            try:
                row=db.execute("SELECT body FROM tasks WHERE id=?",(key,)).fetchone()
                need(bool(row),"BATCH_MATTER_NOT_FOUND")
                need(isinstance(row[0],str),"BATCH_BAD_TASK_ROW")
                total_bytes+=len(row[0].encode("utf-8"))
                need(total_bytes<=MAX_PLAN_BYTES,"BATCH_PREVIEW_SIZE")
                raw,t=workflow.batch_review_task(key,row[0])
                s=raw["subject"]
                result.append(dict(
                    matter_id=key,subject_id=t["subject_id"],subject_name=t["name"],
                    role=t["role"],role_label=workflow.ROLES[t["role"]],
                    parent_id=s["parent_id"],holding_pct=s["holding_pct"],
                    matter=t["matter"],project_type=t["project_type"],board=t["board"],
                    start_date=t["start_date"],end_date=t["end_date"],review_state=t["review"],
                    plan_state=raw["plan"]["state"],reference_suggestions=raw["plan"]["suggestions"],
                    flags=t["flags"],actual_query_channel="MANUAL_SITE_SELECTION_REQUIRED",
                    revision=t["revision"],body_sha256=sha_text(row[0])))
            except Exception as e:
                raise Refused(redacted_reason(e),key) from None
        try:
            context=workflow.batch_review_context(db)
            workflow.batch_review_binding(db,source,identity)
        except Exception as e:
            raise Refused(redacted_reason(e)) from None
    # NOTE: digest is a concurrency/selection pin, not a signed approval or credential.
    body=dict(schema=SCHEMA,project_identity=identity,context_sha256=context,note=note,items=result,
              action="REVIEW_PENDING_PLAN_ONLY",selected_ids=ids,selection_count=len(ids),
              verified=False,identity_verified=False,query_authorized=False,evidence_registered=False,
              legal_conclusion=None,notice=NOTICE)
    need(len(workflow.dump(body).encode("utf-8"))<=MAX_PLAN_BYTES,"BATCH_PREVIEW_SIZE")
    return dict(body,digest=queueplan.digest(body))
def commit(root,items,*,note,digest,confirm=False):
    """Guarded sequential normal workflow approvals; stop on first failed/uncertain item."""
    need(confirm is True,"BATCH_OPERATOR_CONFIRMATION_REQUIRED")
    need(isinstance(digest,str) and re.fullmatch(r"[0-9a-f]{64}",digest),"BATCH_DIGEST_FORMAT")
    # Fresh read rechecks entire displayed list before any write.
    try:
        fresh=preview(root,items,note=note)
        need(fresh["digest"]==digest,"BATCH_REVIEW_PREVIEW_AGAIN")
        p=mp.project(Path(root))
    except Refused:
        raise
    except (KeyboardInterrupt,Exception) as e:
        raise Refused(redacted_reason(e)) from None
    results=[]
    stopped=False
    for item in fresh["items"]:
        key=item["matter_id"]
        if stopped:
            results.append(dict(matter_id=key,state="NOT_ATTEMPTED_REVIEW_REQUIRED"))
            continue
        try:
            workflow.update(p,key,"approve",fresh["note"],expected_plan=dict(
                project_identity=fresh["project_identity"],context_sha256=fresh["context_sha256"],revision=item["revision"],
                body_sha256=item["body_sha256"],note_sha256=sha_text(fresh["note"])))
        except (KeyboardInterrupt,Exception) as e:
            # If commit itself failed, do not assume the outcome. Refresh ledger
            # rather than automatically retry or claim that no write occurred.
            results.append(dict(matter_id=key,state="FAILED_OR_UNCONFIRMED_REVIEW_REQUIRED",
                                reason=redacted_reason(e)))
            stopped=True
        else:
            results.append(dict(matter_id=key,state="NORMAL_WORKFLOW_APPROVAL_WRITE_RETURNED"))
    successful=sum(i["state"]=="NORMAL_WORKFLOW_APPROVAL_WRITE_RETURNED" for i in results)
    return dict(schema=SCHEMA,action="REVIEW_PENDING_PLAN_ONLY",batch_digest=digest,
                state="SELECTED_APPROVAL_WRITES_RETURNED" if not stopped else "STOPPED_REVIEW_REQUIRED",
                successful_write_returns=successful,selected_count=len(results),items=results,
                refresh_required=True,atomic_batch=False,verified=False,identity_verified=False,
                query_authorized=False,evidence_registered=False,legal_conclusion=None,notice=NOTICE)
class Parser(argparse.ArgumentParser):
    def error(self,message):raise Refused("BATCH_CLI_ARGUMENTS") from None
def main(argv=None):
    parser=Parser(allow_abbrev=False)
    sub=parser.add_subparsers(dest="command",required=True)
    for action in ("preview","commit"):
        p=sub.add_parser(action,allow_abbrev=False)
        p.add_argument("project",type=Path)
        p.add_argument("--matter",action="append",required=True,help="Repeat for each explicitly selected pending matter.")
        p.add_argument("--note",required=True,help="Human review reason; never enter credentials.")
        if action=="commit":
            p.add_argument("--digest",required=True)
            p.add_argument("--confirm",action="store_true")
    try:
        arg=parser.parse_args(argv)
        if arg.command=="preview":
            out=preview(arg.project,arg.matter,note=arg.note)
        else:
            out=commit(arg.project,arg.matter,note=arg.note,digest=arg.digest,confirm=arg.confirm)
        print(json.dumps(out,ensure_ascii=False,indent=2))
        return 3 if out.get("state")=="STOPPED_REVIEW_REQUIRED" else 0
    except Refused as e:
        # All Refused exits from commit occur during preflight, before a write
        # is attempted. Individual write failures are itemized inside commit.
        out={"schema":SCHEMA,"state":"REVIEW_REQUIRED","verified":False,
             "query_authorized":False,"write_attempted":False,"reason":redacted_reason(e)}
        if e.matter_id is not None:out["blocking_matter_id"]=e.matter_id
        print(json.dumps(out,ensure_ascii=False))
        return 3
    except (KeyboardInterrupt,Exception) as e:
        # On an unexpected interruption/error do NOT assert rollback or success.
        # Refresh the normal ledger before continuing.
        print(json.dumps({"schema":SCHEMA,"state":"REVIEW_REQUIRED","verified":False,
                          "query_authorized":False,"write_outcome":"UNCONFIRMED_REFRESH_REQUIRED",
                          "reason":redacted_reason(e)},ensure_ascii=False))
        return 3
if __name__=="__main__":sys.exit(main())