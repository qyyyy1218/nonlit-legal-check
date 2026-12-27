"""Human-confirmed bridge linking the existing local queue, handoff and proof modules.

No network, browser session inspection, credential capture, automatic submissions, or legal conclusions.
One trusted local operator; cross-database updates are deliberately recoverable, not atomic.
"""
import argparse
from contextlib import closing
from datetime import datetime, timezone
from importlib.resources import files
from pathlib import Path
from types import SimpleNamespace as NS
from urllib.parse import urlsplit
from uuid import uuid4
import hashlib
import html
import json
import re
import sqlite3
import stat
import sys
import time

from . import handoff, proof, queueplan as queue, workflow, reservations


class NeedReview(Exception):
    pass


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def gate(ok, reason):
    if not ok:
        raise NeedReview(reason)


def q(root, action, **kwargs):
    return queue.run(NS(root=root, action=action, **kwargs))


SITE_CATALOG_SHA256="6e2654898f307990f383f5d21b42c76f3b872972f1d7d05e8ddc134ce07172c7"


def sites():
    raw=files("lztcore").joinpath("site_catalog.json").read_bytes()
    require(hashlib.sha256(raw).hexdigest()==SITE_CATALOG_SHA256,"Site catalog hash mismatch")
    data=json.loads(raw)
    require(data.get("mode")=="manual_reference_only","Site catalog not manual")
    rows={}
    for row in data["sites"]:
        key=row["id"]
        require(re.fullmatch(r"[a-z][a-z0-9_-]{0,63}",key) and key not in rows
                and row["auto_run"] is False,"Invalid site catalog row")
        if row["url"]:
            u=urlsplit(row["url"])
            require(u.scheme=="https" and u.hostname and u.netloc==u.hostname and not u.fragment
                    and all(c.isprintable() and not c.isspace() for c in row["url"]),"Invalid official entry")
        rows[key]=row
    return rows


def route(site, demo=False):
    if demo:
        require(site == "demo", "demo requires site 'demo'")
        return {"id":"demo","name":"Fictional offline site","url":"https://office.example/","gate":"DEMO"}, "https://office.example"
    chosen = sites().get(site)
    require(chosen and chosen["url"], "No reviewed entry URL; manual source review is required")
    u = urlsplit(chosen["url"])
    require(u.scheme == "https" and u.hostname and u.netloc == u.hostname, "Invalid reviewed origin")
    return chosen, "https://" + u.hostname


def project(path):
    require(not str(path).startswith(("//","\\\\")), "Network project path not supported")
    proof.safe_path(path/"workflow.db")
    root = path.resolve(strict=True)
    require(not str(root).startswith(("//",chr(92)*2)) and root.is_dir(), "Invalid project directory")
    queue.checked_file(root/"workflow.db")
    return root


def safe_dir(path, create=False):
    if create:
        path.mkdir(exist_ok=True)
    meta = path.lstat()
    require(stat.S_ISDIR(meta.st_mode) and not getattr(meta,"st_file_attributes",0)&0x400,
            "Expected private ordinary local directory")
    return path


def put(path, obj):
    with path.open("x",encoding="utf8") as f:
        json.dump(obj,f,ensure_ascii=False,sort_keys=True,indent=2)


def get(path):
    info,_=proof.read(path)
    return info


def context(root, site, matter):
    view=q(root,"list")
    group=view["sites"].get(site)
    gate(group,"Site not queued; add approved matter first")
    job=next((j for j in group["jobs"] if j["matter_id"]==matter),None)
    gate(job and job["review"]=="approved" and job["bound_revision"]==job["revision"],
         "Matter is not approved for current revision")
    return view, group, job


def no_alias_stops(view, site, origin):
    if site=="demo":
        return
    for key, group in view["sites"].items():
        other=sites().get(key)
        if key!=site and other and other["url"] and group.get("pause"):
            gate(urlsplit(other["url"]).hostname != urlsplit(origin).hostname,
                 "Same official host is already paused under another site alias")


def pause_binding(root, group, site, job):
    stop=group.get("pause")
    gate(stop,"Site needs an active login/CAPTCHA/authority pause")
    history=q(root,"history")["events"]
    event=next((e for e in history if e.get("event_id")==stop["pause_id"]),None)
    gate(event and event.get("matter_id")==job["matter_id"] and event.get("site")==site
         and event.get("revision")==job["revision"],"Pause belongs to a different matter/revision")
    return stop, event


def expected_for(job, origin, category, run, identifier=None):
    expect={k:job[k] for k in ("matter_id","subject_id","name","start_date","end_date")}
    expect.update(site=urlsplit(origin).hostname,category=category,run_id=run)
    if identifier is not None:
        expect["entity_identifier"]=identifier
    proof.check_binding(expect)
    return expect


REASONS={"login":"login","captcha":"captcha","authority":"corporate"}
CORPORATE_HANDOFF_ROLES=frozenset(("issuer","subsidiary"))
CORPORATE_IDENTIFIER_SOURCES=frozenset(("business_license","official_register","reviewed_project_record"))


def corporate_handoff_gate(route_data,job,identifier,identity_source):
    """Corporate-only route must not fall through to natural-person no-ID branch.
    Existing project role/USCC source constraints; not a claim of actual corporate authority.
    """
    if route_data.get("gate")=="HOLD_CORPORATE":
        gate(job.get("role") in CORPORATE_HANDOFF_ROLES,
             "CORPORATE_ROLE_REQUIRED: reviewed issuer or subsidiary only")
        gate(bool(identifier) and identity_source in CORPORATE_IDENTIFIER_SOURCES,
             "CORPORATE_USCC_SOURCE_REQUIRED: independent reviewed company identifier required")


def prepare(a):
    root=project(a.root)
    route_data, origin=route(a.site,a.demo)
    view, group, job=context(root,a.site,a.matter)
    no_alias_stops(view,a.site,origin)
    stop,_=pause_binding(root,group,a.site,job)
    reason=stop["reason"]
    gate(reason in REASONS,"Denied, rate-limited, failed, or generation waits are not authentication handoffs")
    gate(a.consent,"Operator must explicitly consent to this exact task")
    if a.demo:
        gate(job["name"].startswith("虚构"),"Demo requires fictional subject")
    else:
        permitted={"HOLD_CAPTCHA":{"captcha"},"HOLD_CORPORATE":{"authority"},"REVIEW_ONLY":{"login","captcha"}}
        gate(reason in permitted.get(route_data["gate"],set()),
             "Previously limited/unreviewed route, or mismatched auth requirement; do not retry")
    identifier=a.entity_identifier
    corporate_handoff_gate(route_data,job,identifier,a.identity_source)
    if a.demo:
        require(not identifier or identifier=="DEMO-"+job["subject_id"],"Demo identifier must be synthetic")
        identifier="DEMO-"+job["subject_id"]
    elif job["role"] in ("issuer","subsidiary"):
        gate(identifier and a.identity_source,"A real corporate USCC and independent reviewed source are required")
    else:
        require(not identifier and not a.identity_source,"Do not store natural-person identification details")
    run=uuid4().hex
    expected=expected_for(job,origin,a.category,run,identifier)
    # Validate every B constraint before any reservation or output directory is created.
    now=int(time.time())
    handoff.validate(dict(site=origin,subject=job["subject_id"],task=a.matter,
        reason=REASONS[reason],demo=a.demo,consent=True,id=run,created=now,expires=now+a.ttl))
    parent=safe_dir(root/"_handoffs",create=True)
    folder=parent/run
    reservations.reserve(parent,root,stop["pause_id"],run)
    with reservations.writing(parent,root,stop["pause_id"],run):
        # Revalidate live queue after obtaining reservation; no I/O to site.
        view,group,live=context(root,a.site,a.matter)
        no_alias_stops(view,a.site,origin)
        corporate_handoff_gate(route_data,live,identifier,a.identity_source)
        current,_=pause_binding(root,group,a.site,live)
        gate(current["pause_id"]==stop["pause_id"] and live["revision"]==job["revision"],
             "Queue or approved revision changed while reserving")
        rc,b=handoff.start(NS(directory=folder,site=origin,subject=job["subject_id"],
            task=a.matter,reason=REASONS[reason],ttl=a.ttl,demo=a.demo,consent=True))
        require(rc==0,"Handoff failed")
        if not a.demo:
            page=folder/"open.html"
            markup=page.read_text(encoding="utf8")
            src=f'href="{origin}/"'
            require(markup.count(src)==1,"Unexpected generated local page")
            page.write_text(markup.replace(src,'href='+chr(34)+html.escape(route_data["url"],quote=True)+chr(34)),encoding="utf8")
        put(folder/"expected.json",expected)
        _,ehash=proof.read(folder/"expected.json")
        meta=dict(project=str(root),site=a.site,matter=a.matter,run=run,revision=job["revision"],
                  pause_id=stop["pause_id"],origin=origin,entry=route_data["url"],handoff_id=b["id"],
                  demo=a.demo,expected_sha256=ehash,page_sha256=hashlib.sha256((folder/"open.html").read_bytes()).hexdigest(),
                  identifier_source="synthetic" if a.demo else a.identity_source)
        put(folder/"bridge.json",meta)
    return 0,dict(run=run,state="WAITING",entry=meta["entry"],local_page=str(folder/"open.html"),
                  expected=str(folder/"expected.json"),demo=a.demo,verified=False)


def load(root, run, check_res=True):
    require(re.fullmatch(r"[0-9a-f]{32}",run),"Invalid run ID")
    folder=safe_dir(safe_dir(root/"_handoffs")/run)
    meta=get(folder/"bridge.json")
    require(meta["project"]==str(root) and meta["run"]==run,"Project/run binding mismatch")
    if check_res:
        owner=reservations.lookup(folder.parent,root,meta["pause_id"])
        require(owner and owner["run"]==run and owner["state"] in ("READY","LEGACY"),
                "Handoff superseded, incomplete or incorrectly bound; use bridge recover")
    proof.safe_path(folder/"open.html")
    require((folder/"open.html").stat().st_size>0,"Local handoff page missing")
    if "page_sha256" in meta:
        require(hashlib.sha256((folder/"open.html").read_bytes()).hexdigest()==meta["page_sha256"],"Local handoff page changed")
    data,ehash=proof.read(folder/"expected.json")
    require(ehash==meta["expected_sha256"],"Approved expectation was changed")
    route_data,origin=route(meta["site"],meta["demo"])
    require(origin==meta["origin"] and route_data["url"]==meta["entry"],"Reviewed route changed")
    view,group,job=context(root,meta["site"],meta["matter"])
    corporate_handoff_gate(route_data,job,data.get("entity_identifier"),meta.get("identifier_source"))
    require(job["revision"]==meta["revision"] and data==expected_for(job,origin,data["category"],run,data.get("entity_identifier")),
            "Approved matter/identity/period changed; redo review")
    no_alias_stops(view,meta["site"],origin)
    rc,b=handoff.run(NS(action="status",directory=folder))
    require(b["id"]==meta["handoff_id"] and b["site"]==origin and b["demo"]==meta["demo"]
         and b["subject"]==job["subject_id"] and b["task"]==job["matter_id"],"Handoff binding mismatch")
    return folder,meta,data,group,job,b


def recover(a):
    root=project(a.root)
    view,group,job=context(root,a.site,a.matter)
    stop,_=pause_binding(root,group,a.site,job)
    gate(a.confirm,"Explicit confirmation required; old files will be retained")
    parent=safe_dir(root/"_handoffs",create=True)
    with reservations.transaction(parent,root) as db:
        reservations.import_legacy(db,parent,stop["pause_id"])
        prior=reservations.active(db,stop["pause_id"])
        if prior is None:
            return 0,dict(state="NO_RESERVATION",verified=False,next="Prepare a new handoff if appropriate")
        try:
            folder,meta,expected,group,job,b=load(root,prior["run"],check_res=False)
            require(meta["pause_id"]==stop["pause_id"] and meta["site"]==a.site and meta["matter"]==a.matter,
                    "Recovered handoff does not belong to this active pause")
        except (OSError,ValueError,TypeError,KeyError,NeedReview,queue.Blocked,handoff.Gate,RecursionError):
            reservations.mark(db,prior["run"],"RETIRED","incomplete or invalid; all old files retained")
            return 0,dict(state="RETIRED_INCOMPLETE",retained_run=prior["run"],verified=False,next="Prepare a new handoff, no site retry implied")
        if b["state"] in ("CANCELLED","EXPIRED"):
            reservations.mark(db,prior["run"],"RETIRED","closed or expired; all files retained")
            return 0,dict(state="RETIRED_CLOSED",retained_run=prior["run"],verified=False)
        gate(b["state"] in ("WAITING","RETURNED"),"Unknown handoff state")
        reservations.mark(db,prior["run"],"READY","validated existing local handoff; no auth inferred")
        return 0,dict(state="RECOVERED_"+b["state"],run=prior["run"],verified=False,
                      local_page=str(folder/"open.html"),entry=meta["entry"])


def resume(a):
    root=project(a.root)
    folder,meta,expected,group,job,b=load(root,a.run)
    gate(a.confirm and a.origin==meta["origin"],"Confirm actual address-bar origin for this task")
    if not group["pause"]:
        gate(b["state"]=="RETURNED","Queue was manually resumed without this handoff")
        events=q(root,"history")["events"]
        gate(any(e["action"]=="resume" and e.get("pause_id")==meta["pause_id"]
                 and e.get("site")==meta["site"] for e in events),"No matching resume event")
        return 0,dict(state="RETURNED_ALREADY",run=a.run,verified=False)
    gate(group["pause"]["pause_id"]==meta["pause_id"],"Different pause cannot be resumed")
    if b["state"]!="RETURNED":
        rc,b=handoff.run(NS(action="resume",directory=folder,site=meta["origin"],
            subject=job["subject_id"],task=job["matter_id"],origin=a.origin,confirm=True))
        gate(rc==0 and b["state"]=="RETURNED","Handoff not returned")
    # If queue resume fails after a successful return, rerunning this command safely recovers it.
    q(root,"resume",site=meta["site"],pause_id=meta["pause_id"],confirmed=True)
    return 0,dict(state="RETURNED",run=a.run,verified=False,next="Claim exact same matter; do not repeat previous submission")


def file_shape(path):
    # Only basic shape checks; never claim a PDF is readable, authentic, or complete.
    with path.open("rb") as f:
        head=f.read(8)
        f.seek(max(0,path.stat().st_size-2048))
        tail=f.read()
    if path.suffix==".pdf":
        require(head.startswith(b"%PDF-") and tail.rstrip().endswith(b"%%EOF"),"PDF incomplete or wrong format")
    elif path.suffix==".png":
        require(head==b"\x89PNG\r\n\x1a\n" and tail.endswith(b"IEND\xaeB`\x82"),"PNG incomplete or wrong format")


def copy_bound(src,dst,sha,size):
    if dst.exists():
        require(proof.read(dst,size)==sha,"Existing archived copy has different hash")
        return
    require(proof.read(src,size)==sha,"Evidence changed prior to archiving")
    with src.open("rb") as f,dst.open("xb") as g:
        while block:=f.read(65536):
            g.write(block)
    require(proof.read(dst,size)==sha,"Archived file hash differs; retain the failed run for review")


def register_many(root,job,paths,note):
    """One ledger transaction, exactly the same evidence record shape as a3.

    Queue handoff is a separate transition; retry can finish it if interrupted.
    """
    records=[workflow.fingerprint(p) for p in paths]
    require(len({r["sha256"] for r in records})==len(records),"Duplicate archive contents")
    with closing(workflow.connect(root)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        row=db.execute("SELECT body FROM tasks WHERE id=?",(job["matter_id"],)).fetchone()
        gate(row,"Matter disappeared")
        current=queue.read_task(job["matter_id"],row[0])
        gate(current["review"]=="approved" and current["revision"]==job["revision"],"Review changed")
        task=json.loads(row[0])
        for r in records:
            existing=[e for e in task["evidence"] if e["sha256"]==r["sha256"]]
            if existing:
                require(any(all(e[k]==v for k,v in r.items()) and e["note"]==note for e in existing),
                        "Already registered under a different run; review duplicates manually")
                continue
            event=dict(action="evidence",note=note,at=datetime.now(timezone.utc).isoformat(),sha256=r["sha256"])
            task["evidence"].append({**r,**event})
            task["history"].append(event)
        db.execute("UPDATE tasks SET body=? WHERE id=?",(workflow.dump(task),job["matter_id"]))


def accept(a):
    root=project(a.root)
    folder,meta,expected,group,job,b=load(root,a.run)
    gate(a.confirm,"Explicit operator review of original identity and scope required")
    gate(b["state"]=="RETURNED" and group["pause"] is None,"Authentication handoff is incomplete or site paused")
    gate(job["step"] in ("submitted","captured","handed_off") and
         (job["state"]=="claimed" or job["state"]=="handed_off"),
         "Claim the same task and checkpoint manual query submission first")
    rc,info=proof.verify(folder/"expected.json",a.result)
    if rc:
        return rc,dict(state="REVIEW_REQUIRED",proof=info,verified=False,
                       next="Keep partial/zero/error result for human review; do not mark complete")
    data,_=proof.read(a.result)
    # Intake sidecar preserves manually observed record keys, source date basis and
    # capture metadata. It is a review aid, not an original or verified fact.
    sidecar=a.result.parent/"intake-review.json"
    sideinfo=None
    if sidecar.exists() or a.result.parent.name.startswith("intake-"):
        side,sidehash=proof.read(sidecar)
        require(side.get("run")==a.run and side.get("expected_sha256")==meta["expected_sha256"]
                and side.get("observed_manifest")==data and side.get("operator_confirmed") is True
                and side.get("verified") is False and side.get("legal_conclusion") is None,
                "Intake review sidecar binding mismatch")
        from . import intake
        irc,checked=intake.recheck(root,a.run,a.result.parent)
        require(irc==0 and checked.get("sidecar_sha256")==sidehash,
                "Intake sidecar or selected original recheck failed")
        sideinfo=(sidehash,sidecar.stat().st_size)
    # Exact same current run, not a previous-session result. Actual evidence authenticity remains manual.
    for p in data["pages"]:
        gate(datetime.fromisoformat(p["captured_at"]).timestamp()>=b["at"],"Evidence predates this handoff return")
    for page in data["pages"]:
        for item in page["files"]:
            file_shape(proof.safe_path(a.result.parent/item["name"]))
    archive=safe_dir(folder/"evidence",create=True)
    manifest=archive/"result-manifest.json"
    copy_bound(proof.safe_path(a.result),manifest,info["manifest_sha256"],a.result.stat().st_size)
    paths=[manifest]
    if sideinfo:
        review_copy=archive/"intake-review.json"
        copy_bound(proof.safe_path(sidecar),review_copy,*sideinfo)
        paths.append(review_copy)
    for page in data["pages"]:
        for item in page["files"]:
            src=proof.safe_path(a.result.parent/item["name"])
            dst=archive/item["name"]
            file_shape(src)
            copy_bound(src,dst,item["sha256"],item["bytes"])
            paths.append(dst)
    # Verify the stored archive, not only the external incoming bundle.
    rr, archived=proof.verify(folder/"expected.json",manifest)
    require(rr==0 and archived==info,"Archived manifest no longer matches")
    note=f"run={a.run}; {meta['site']}; LOCAL MANIFEST MATCH ONLY; " + (
        "SYNTHETIC DEMO; " if meta["demo"] else "") + "原件、范围与真实性待人工复核；清单及录入旁证非官方原件"
    register_many(root,job,paths,note)
    # A failed checkpoint leaves the ledger registrations intact; retry same run without duplication.
    if job["step"]=="submitted":
        q(root,"checkpoint",site=meta["site"],claim_id=job["claim_id"],step="captured")
        job["step"]="captured"
    if job["step"]=="captured":
        q(root,"checkpoint",site=meta["site"],claim_id=job["claim_id"],step="handed_off")
    return 0,dict(state="HANDED_OFF_PENDING_REVIEW",proof=info,registered=len(paths),
                  archive=str(archive),verified=False,legal_conclusion=None,
                  identity_binding="entity_identifier+name" if "entity_identifier" in expected else "name_only_human_identity_required",
                  human_checks=["verify identity and USCC", "verify actual query scope and page completeness",
                    "read PDF/PNG manually; OCR/scan text not validated", "date type is not automatically enforcement-completion date"])


def audit_archive(a):
    root=project(a.root)
    folder,meta,expected,group,job,b=load(root,a.run)
    archive=folder/"evidence"
    gate(archive.is_dir(),"No archived current-run evidence; still awaiting human action")
    safe_dir(archive)
    result=archive/"result-manifest.json"
    rc,info=proof.verify(folder/"expected.json",result)
    gate(rc==0,"Archive manifest incomplete; preserve for review")
    data,_=proof.read(result)
    names=[result.name]+[f["name"] for page in data["pages"] for f in page["files"]]
    side=archive/"intake-review.json"
    if side.exists():
        v,_=proof.read(side)
        require(v.get("run")==a.run and v.get("expected_sha256")==meta["expected_sha256"]
                and v.get("observed_manifest")==data and v.get("operator_confirmed") is True
                and v.get("verified") is False,"Archived operator sidecar invalid")
        names.append(side.name)
    gate({p.name for p in archive.iterdir()}==set(names),"Unregistered or missing archive member")
    task=workflow.snapshot(root)[job["matter_id"]]
    for name in names:
        path=proof.safe_path(archive/name)
        fp=workflow.fingerprint(path)
        require(any(all(row[k]==v for k,v in fp.items()) and row["note"].startswith("run="+a.run+";")
                    for row in task["evidence"]),"Archive digest not registered for this same run")
    gate(job["step"]=="handed_off","Files registered but queue handoff still pending; review recovery")
    return 0,dict(state="ARCHIVE_HASH_MATCH_PENDING_REVIEW",files=len(names),proof=info,
                  verified=False,legal_conclusion=None)


def export_project(a):
    """Export original a3 workpaper plus expressly non-conclusive queue/intake indexes."""
    root=project(a.root)
    require(not str(a.out).startswith(("//",chr(92)*2)),"Use local output directory")
    for ancestor in reversed(a.out.absolute().parents):safe_dir(ancestor)
    view=q(root,"list")
    site_rows=[["site","site_name","site_gate","matter_id","subject_id","name","review","queue_state",
                "step","site_pause_reason","next","evidence_registered","conclusion"]]
    source_sites=sites()
    for key,group in view["sites"].items():
        route_info=source_sites.get(key,{})
        for j in group["jobs"]:
            site_rows.append([key,route_info.get("name","合成演练" if key=="demo" else "目录外人工"),
                route_info.get("gate","DEMO" if key=="demo" else "UNKNOWN"),j["matter_id"],j["subject_id"],j["name"],
                j["review"],j["state"],j["step"],(group["pause"] or {}).get("reason",""),j.get("next",""),
                j["registrations"],"未核，待人工复核"])
    for j in view["unassigned"]:
        site_rows.append(["","未分站","",j["matter_id"],j["subject_id"],j["name"],j["review"],"unassigned","start",
                          "",j.get("next",""),j["registrations"],"未核，待分站及人工复核"])
    intake_rows=[["run","site","matter","local_bundle","observed_state","stored_attachments",
                  "local_consistency","review_reason","conclusion"]]
    parent=root/"_handoffs"
    if parent.is_dir() and not parent.is_symlink():
        for folder in sorted(parent.iterdir()):
            if not re.fullmatch("[0-9a-f]{32}",folder.name):continue
            try:
                safe_dir(folder)
                m=get(folder/"bridge.json")
                require(m["project"]==str(root) and m["run"]==folder.name,"Different project")
            except (OSError,ValueError,TypeError,KeyError):
                continue
            for bundle in sorted(folder.iterdir()):
                if not re.fullmatch(r"intake-[A-Za-z0-9_-]{1,64}",bundle.name):continue
                row=[folder.name,m["site"],m["matter"],str(bundle.relative_to(root))]
                try:
                    safe_dir(bundle)
                    data,_=proof.read(bundle/"result.json")
                    side,_=proof.read(bundle/"intake-review.json")
                    from . import intake
                    rc,check=intake.recheck(root,folder.name,bundle)
                    row += [data["state"],check["stored_attachments"],"matched_pending_review" if rc==0 else "review_required",
                            side.get("review_reason",side.get("state","human_review_required"))]
                except (OSError,ValueError,TypeError,KeyError,RuntimeError,NeedReview,queue.Blocked,handoff.Gate):
                    row += ["unknown","","unverified_or_incomplete","需人工核对原件或当前审核/交接绑定"]
                intake_rows.append(row+["未核，非官方结论"])
    workflow.export(root,a.out)
    workflow.csv_out(a.out/"site-status.csv",site_rows)
    workflow.csv_out(a.out/"intake-review-index.csv",intake_rows)
    summary=("全体事项仍未核；site-status.csv 为本机队列状态，intake-review-index.csv 为本机录入旁证索引，"
             "均非官网结果/法律结论。\n")
    with (a.out/"export-notes.txt").open("x",encoding="utf8") as f:
        f.write(summary)
    return 0,dict(state="EXPORTED_PENDING_HUMAN_REVIEW",directory=str(a.out),
                  site_items=len(site_rows)-1,intake_bundles=len(intake_rows)-1,verified=False)


def demo_start(a):
    # Explicitly fictional, local-only and creates a new project.
    workflow.demo(a.root)
    root=project(a.root)
    q(root,"add",matter="M01",site="demo")
    claim=q(root,"claim",site="demo",matter="M01")["claim_id"]
    q(root,"checkpoint",site="demo",claim_id=claim,step="opened")
    q(root,"pause",site="demo",claim_id=claim,reason="captcha")
    rc,data=prepare(NS(root=root,site="demo",matter="M01",category="行政处罚",demo=True,
        consent=True,ttl=900,entity_identifier=None,identity_source=None))
    data["next"]="Open local_page yourself; simulate authentication and paste local handoff string using bridge resume"
    return rc,data


def demo_evidence(a):
    root=project(a.root)
    folder,meta,e,group,job,b=load(root,a.run)
    gate(meta["demo"] and b["state"]=="RETURNED" and not group["pause"],"Synthetic demo only, handoff must be returned")
    gate(job["step"] in ("opened","submitted"),"Unexpected demo step")
    if job["state"]=="ready":
        claim=q(root,"claim",site="demo",matter=job["matter_id"])["claim_id"]
    else:
        gate(job["state"]=="claimed","Demo task not claimable")
        claim=job["claim_id"]
    if job["step"]=="opened":
        q(root,"checkpoint",site="demo",claim_id=claim,step="submitted")
    bundle=folder/"synthetic-incoming";bundle.mkdir()
    pages=[]
    for i in (1,2):
        name=f"synthetic-page-{i}.txt"
        content=f"SYNTHETIC ONLY; no government query; page {i}; run {a.run}\n".encode()
        (bundle/name).write_bytes(content)
        row=dict(id=f"D{i}",name=e["name"],category=e["category"],date=f"2025-01-0{i}",entity_identifier=e["entity_identifier"])
        pages.append(dict(number=i,url="https://office.example/results",captured_at=datetime.now(timezone.utc).isoformat(),
            records=[row],files=[dict(name=name,bytes=len(content),sha256=hashlib.sha256(content).hexdigest())]))
    put(bundle/"result.json",dict(binding=e,state="results",total=2,page_size=1,page_count=2,pages=pages))
    return 0,dict(state="SYNTHETIC_BUNDLE_READY",result=str(bundle/"result.json"),run=a.run,verified=False)


def main(argv=None):
    p=argparse.ArgumentParser(prog="lzt-review bridge",description="Local operator authentication and evidence handoff")
    sub=p.add_subparsers(dest="action",required=True)
    sub.add_parser("sites")
    for action in ("prepare","resume","accept","status","cancel","recover","audit","export","demo-start","demo-evidence"):
        s=sub.add_parser(action)
        s.add_argument("root",type=Path)
        if action=="prepare":
            s.add_argument("site");s.add_argument("matter");s.add_argument("category")
            s.add_argument("--consent",action="store_true");s.add_argument("--demo",action="store_true")
            s.add_argument("--ttl",type=int,default=900)
            s.add_argument("--entity-identifier",help="Independently reviewed corporate USCC only")
            s.add_argument("--identity-source",choices=("business_license","official_register","reviewed_project_record"))
        elif action=="export":
            s.add_argument("out",type=Path)
        elif action=="recover":
            s.add_argument("site");s.add_argument("matter")
            s.add_argument("--confirm",action="store_true")
        elif action!="demo-start":
            s.add_argument("run")
            if action=="resume":
                s.add_argument("--origin",required=True)
            if action=="accept":
                s.add_argument("result",type=Path)
            if action in ("resume","accept"):
                s.add_argument("--confirm",action="store_true")
    try:
        a=p.parse_args(argv)
        if a.action=="sites":
            rc, payload=0,dict(sites=list(sites().values()),mode="manual_reference_only",verified=False)
        elif a.action=="prepare":
            rc,payload=prepare(a)
        elif a.action=="demo-start":
            rc,payload=demo_start(a)
        elif a.action=="demo-evidence":
            rc,payload=demo_evidence(a)
        elif a.action=="audit":
            rc,payload=audit_archive(a)
        elif a.action=="export":
            rc,payload=export_project(a)
        elif a.action=="recover":
            rc,payload=recover(a)
        elif a.action=="resume":
            rc,payload=resume(a)
        elif a.action=="accept":
            rc,payload=accept(a)
        elif a.action=="cancel":
            f,m,e,g,j,b=load(project(a.root),a.run)
            gate(b["state"]=="WAITING" and g["pause"] is not None and g["pause"]["pause_id"]==m["pause_id"],
                 "Only a waiting handoff may be cancelled; queue remains paused")
            rc,_=handoff.run(NS(action="cancel",directory=f))
            payload=dict(state="CANCELLED",run=a.run,verified=False)
        else:
            f,m,e,g,j,b=load(project(a.root),a.run)
            rc,payload=0,dict(run=a.run,handoff=b["state"],queue=j["state"],step=j["step"],verified=False)
    except (NeedReview,queue.Blocked,handoff.Gate,reservations.ReservationBlocked) as exc:
        rc,payload=3,dict(state="REVIEW_REQUIRED",error=str(exc),verified=False)
    except (OSError,ValueError,TypeError,KeyError,sqlite3.Error,RecursionError) as exc:
        rc,payload=2,dict(state="INVALID",error=str(exc),verified=False)
    print(json.dumps(payload,ensure_ascii=False,sort_keys=True))
    return rc

