"""Explicit local binding of one public-list observation; never register or clear a task."""
import argparse,hashlib,json,re,sys,tempfile
from pathlib import Path
from uuid import uuid4
from . import public_zero as z, manual_public as mp, proof, wide, mcp_adapter as mcp, queueplan
LABEL="本次公开栏目的名称查询0条（无期间筛选，非历史结论）"
CATEGORY="行政处罚"
DIR="_public_list_observations"
KEYS=("status","scope","entry","exact_entered_name","query_field","sample_uscc","sample_identity_source",
      "submission_count","submitted_at","captured_at","date_filter_controls_visible","displayed_no_data",
      "displayed_count_text","explicit_displayed_total","display_cap","pagination_controls_visible",
      "screen_visual_verified","first_pdf_page_checked","legal_conclusion","historical_clearance","pdf_page_count")
require=z.require

def eligible(t):
    require(t["review"]=="approved" and t["role"] in ("issuer","subsidiary") and t["matter"] in (CATEGORY,"行政处罚核查"),"SCOPED_ZERO_CATEGORY_REQUIRED")

def subject_index(place):
    # Read-only connection and bounded task scope; do not open a writable database.
    db=mcp.db_file(place,"workflow.db")
    with mcp.readonly_db(db) as c:
        require(c.execute("SELECT type FROM sqlite_master WHERE name='tasks'").fetchone()==("table",),"SCOPED_ZERO_DB_SCHEMA")
        raw=c.execute("SELECT id,body FROM tasks ORDER BY id LIMIT 3001").fetchall()
        require(len(raw)<=3000,"SCOPED_ZERO_TASK_LIMIT")
        names={}
        for mid,body in raw:
            require(isinstance(body,str) and len(body)<=2*1024**2,"SCOPED_ZERO_TASK_SIZE")
            t=queueplan.read_task(mid,body)
            names.setdefault(t["name"],set()).add(t["subject_id"])
        return names

def unique_subject(place,t,index=None):
    # Name-only current display cannot disambiguate a same-name subject in this project.
    same=(subject_index(place) if index is None else index).get(t["name"],set())
    require(same=={t["subject_id"]},"SCOPED_ZERO_AMBIGUOUS_SUBJECT")

def read(path,cap=65536):
    path=proof.safe_path(path);require(path.stat().st_size<=cap,"SCOPED_ZERO_FILE_SIZE")
    raw=path.read_bytes();h=hashlib.sha256(raw).hexdigest()
    require(z.digest(path)==h,"SCOPED_ZERO_FILE_CHANGED")
    return json.loads(raw,object_pairs_hook=wide.pairs),h

def bind(project,matter,status,pdf,png,identifier,identity_source,*,confirm=False):
    require(confirm is True,"OPERATOR_CONFIRMATION_REQUIRED")
    place=mp.project(project);t=mp.task(place,matter);eligible(t);unique_subject(place,t)
    identity=mp.identity(place)
    status_data,status_hash=read(status)
    # Keep only required attested fields, never arbitrary source JSON values or source paths.
    attested={k:status_data[k] for k in KEYS}
    parent=place/DIR
    if parent.exists():mp.normal_dir(parent)
    else:mp.normal_dir(parent,create=True)
    existing=list(records(place,reinspect=False))
    existing_hashes={e["sha256"] for _,_,items in existing for e in items}
    require(not any(z.digest(proof.safe_path(f)) in existing_hashes for f in (pdf,png)),"SCOPED_ZERO_DUPLICATE_BYTES")
    run=uuid4().hex
    with tempfile.TemporaryDirectory(prefix="scoped-zero-stage-",dir=place) as tmp:
        candidate=Path(tmp)/"bundle"
        manifest=z.create(place,matter,status,pdf,png,candidate,identifier,identity_source,confirm=True)
        require(manifest["attestation_sha256"]==status_hash,"SCOPED_ZERO_ATTESTATION_CHANGED")
        _,mh=read(candidate/"observation.json")
        receipt={"schema":"lzt-scoped-zero-local-selection-v1","run":run,"matter":matter,
                 "approval_revision":t["revision"],"project_identity":identity,
                 "manifest_sha256":mh,"operator_confirmed":True,"attested":attested,
                 "attested_sha256":hashlib.sha256(json.dumps(attested,sort_keys=True,ensure_ascii=False).encode()).hexdigest()}
        (candidate/"selection.json").write_text(json.dumps(receipt,ensure_ascii=False,indent=2),"utf8")
        require(mp.task(place,matter)==t and mp.identity(place)==identity,"SCOPED_ZERO_STALE_APPROVAL")
        # Candidate is local-only, deliberately not a workflow.evidence row.
        candidate.rename(parent/("obs-"+run))
    return {"state":"UNREGISTERED_SCOPED_ZERO_OBSERVATION_CANDIDATE","run":run,"matter":matter,"verified":False,"legal_conclusion":None}

def checked(place,run,reinspect=True,index=None):
    require(re.fullmatch("[0-9a-f]{32}",run) is not None,"SCOPED_ZERO_RUN")
    parent=mp.normal_dir(place/DIR/("obs-"+run))
    receipt,rh=read(parent/"selection.json")
    manifest,mh=read(parent/"observation.json")
    require(set(receipt)=={"schema","run","matter","approval_revision","project_identity","manifest_sha256","operator_confirmed","attested","attested_sha256"},"SCOPED_ZERO_RECEIPT_SCHEMA")
    require(receipt["schema"]=="lzt-scoped-zero-local-selection-v1" and receipt["run"]==run and receipt["manifest_sha256"]==mh and receipt["operator_confirmed"] is True,"SCOPED_ZERO_RECEIPT_MISMATCH")
    require(set(receipt["attested"])==set(KEYS),"SCOPED_ZERO_ATTESTATION_SCHEMA")
    attested=receipt["attested"];expected_digest=hashlib.sha256(json.dumps(attested,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
    require(expected_digest==receipt["attested_sha256"],"SCOPED_ZERO_ATTESTATION_HASH")
    t=mp.task(place,receipt["matter"]);eligible(t);unique_subject(place,t,index)
    identity=mp.identity(place)
    require(identity==receipt["project_identity"]==manifest["project_identity"] and t["revision"]==receipt["approval_revision"]==manifest["approval_revision"] and t["matter_id"]==manifest["matter"],"SCOPED_ZERO_BINDING_MISMATCH")
    require(manifest["schema"]==z.SCHEMA and manifest["state"]=="UNREGISTERED_SCOPED_ZERO_OBSERVATION_CANDIDATE" and manifest["official_evidence_registered"] is False,"SCOPED_ZERO_REGISTERED_UNEXPECTED")
    obs=manifest["observation"]
    require(obs["scope_kind"]=="CURRENT_PUBLIC_LIST_DISPLAY_ONLY" and obs["source_url"]==z.ROUTE and obs["query_name"]==t["name"] and obs["query_mode"]=="NAME_ONLY" and obs["date_filter"] is None and obs["entity_identifier_is_query"] is False and type(obs["observed_total"]) is int and obs["observed_total"]==0 and obs["display_cap"]==200 and obs["historical_clearance"] is False and obs["verified"] is False and obs["legal_conclusion"] is None and obs["full_site_coverage"] is False and obs["official_origin_bytes_verified"] is False and obs["source_identity_verified_by_program"] is False and obs["source_status_attestation_verified_by_program"] is False,"SCOPED_ZERO_OVERCLAIM")
    require(len(manifest["files"])==2,"SCOPED_ZERO_FILE_COUNT")
    items=[];paths=[]
    for f,n,k in zip(manifest["files"],("result-print.pdf","result-screen.png"),("PRINTED_PDF","LOCAL_SCREENSHOT")):
        require(f["path"]=="source/"+n and f["declared_representation"]==k and f["source_url"]==z.ROUTE and f["captured_at"]==obs["captured_at"],"SCOPED_ZERO_FILE_TYPE")
        path=proof.safe_path(parent/"source"/n);require(z.digest(path)==f["sha256"],"SCOPED_ZERO_BYTES_CHANGED")
        paths.append(path)
        item={"path":path.relative_to(place).as_posix(),"origin":"supplement","sha256":f["sha256"],"source_url":z.ROUTE,"captured_at":obs["captured_at"],
            "source_metadata":{"binding_kind":"SCOPED_PUBLIC_ZERO","manifest_sha256":mh,"selection_sha256":rh,
              "declared_representation":k,"representation_basis":"OPERATOR_DECLARED_SCOPED_OBSERVATION",
              "official_origin_bytes_verified":False,"source_identity_verified_by_program":False,"full_site_coverage":False,
              "metadata_state":"REPORTED","synthetic":False,"declared_captured_at":obs["captured_at"],
              "query_mode":"NAME_ONLY","observed_total":0,"display_cap":200,"date_filter":None,"historical_clearance":False,
              "query_name":t["name"],"category":CATEGORY,"submitted_at":obs["submitted_at"]}}
        wide.source_metadata(item);items.append(item)
    if reinspect:
        proof.check_identifier(manifest["entity_identifier"],"xyfw.fgw.sh.gov.cn")
        mp.source_url("www.shanghai.gov.cn",manifest["identity_source"],False)
        actual=z.validate(attested,z.parse_pdf(paths[0]),t["name"],manifest["entity_identifier"],manifest["identity_source"])
        require(actual==obs,"SCOPED_ZERO_OBSERVATION_CHANGED")
        require(z.intake.inspect_png(paths[1])["state"]=="image_container_checked","SCOPED_ZERO_PNG")
    return t,run,items

def records(place,reinspect=True):
    parent=place/DIR
    if not parent.exists() and not parent.is_symlink():return
    parent=mp.normal_dir(parent);folders=sorted(parent.iterdir())
    require(len(folders)<=20,"SCOPED_ZERO_LIMIT")
    seen=set();index=subject_index(place)
    for folder in folders:
        require(re.fullmatch("obs-[0-9a-f]{32}",folder.name) is not None,"SCOPED_ZERO_UNEXPECTED_ENTRY")
        t,run,items=checked(place,folder.name[4:],reinspect,index)
        for e in items:
            require(e["sha256"] not in seen,"SCOPED_ZERO_DUPLICATE_BYTES");seen.add(e["sha256"])
        yield t,run,items

def main(argv=None):
    p=argparse.ArgumentParser(prog="public-zero",allow_abbrev=False)
    p.add_argument("project",type=Path);p.add_argument("matter")
    for k in ("status","pdf","png"):p.add_argument(k,type=Path)
    p.add_argument("entity_identifier");p.add_argument("identity_source");p.add_argument("--confirm",action="store_true")
    a=p.parse_args(argv)
    try:
        out=bind(a.project,a.matter,a.status,a.pdf,a.png,a.entity_identifier,a.identity_source,confirm=a.confirm)
        print(json.dumps(out,ensure_ascii=False));return 0
    except Exception as exc:
        reason=str(exc) if isinstance(exc,ValueError) and re.fullmatch("[A-Z0-9_]{1,80}",str(exc)) else type(exc).__name__
        print(json.dumps({"state":"REFUSED","reason":reason,"verified":False}));return 3
