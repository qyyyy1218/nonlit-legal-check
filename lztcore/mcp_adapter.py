"""Local read-only MCP and explicit offline commercial-candidate intake.
No network, credentials, arbitrary tool paths, provider invocation or legal conclusions.
Project-summary tool only registers when an operator explicitly opts into a project and IDs.
"""
from __future__ import annotations

import argparse
from contextlib import closing, contextmanager
from datetime import date, datetime, timezone
from hashlib import sha256
from importlib.resources import files
from pathlib import Path
from typing import Any
import json
import os
import re
import sqlite3
import stat
import sys
from urllib.parse import urlsplit
from uuid import uuid4

from lztcore import scope, queueplan, proof, bridge

ID = r"[A-Za-z0-9_-]{1,64}"
HOST = r"(?=.{1,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}"
BINDING = r"[0-9a-f]{32}"
NOTICE = "仅本地待人工复核，不代表主体、来源真伪、查询覆盖范围、查无或法律结论。"
VERIFIED = {"verified": False, "legal_conclusion": None}
ALLOWED_ROLES = frozenset(("发行人", "董事", "监事", "高级管理人员", "子公司"))
STATUS = frozenset(("results", "empty", "partial", "auth_required", "rate_limited", "failed", "not_run"))
IDENTITY_SOURCES = frozenset(("business_license", "official_register", "reviewed_project_record"))

class Refused(ValueError):
    pass


def gate(ok, code="INVALID_INPUT"):
    if not ok:
        raise Refused(code)


def matches(pattern, value):
    return isinstance(value, str) and re.fullmatch(pattern, value) is not None


def exact(value, keys):
    gate(type(value) is dict and set(value) == set(keys.split()), "SCHEMA")


def unique(pairs):
    obj = dict(pairs)
    gate(len(obj) == len(pairs), "DUPLICATE_JSON_KEY")
    return obj


def printable(value, max_len=128):
    return (isinstance(value, str) and 0 < len(value) <= max_len and value.isprintable()
            and value == value.strip())


def path_check(raw, *, directory=False, optional=False):
    path = Path(raw)
    gate(path.is_absolute() and ".." not in path.parts and not str(path).startswith(("//", "\\\\"))
         and ":" not in str(path)[len(path.drive):], "PATH")
    # Every ancestor must be an ordinary path, not a symlink or Windows junction.
    for item in (*reversed(path.parents), path):
        if os.name == "nt" and item.name:
            reserved = getattr(os.path, "isreserved", lambda n: Path(n).is_reserved())(item.name)
            gate(not reserved and not item.name.endswith((".", " ")), "PATH")
        try:
            meta = item.lstat()
        except FileNotFoundError:
            if item == path and optional:
                return None
            raise Refused("PATH_MISSING") from None
        gate(not stat.S_ISLNK(meta.st_mode) and not getattr(meta, "st_file_attributes", 0)&1024, "LINK")
        if item != path or directory:
            gate(stat.S_ISDIR(meta.st_mode), "DIRECTORY")
        else:
            gate(stat.S_ISREG(meta.st_mode) and meta.st_nlink == 1, "ORDINARY_FILE")
    return path


def project(root, name):
    gate(matches(ID, name), "PROJECT_ID")
    base = path_check(root, directory=True)
    place = path_check(base / name, directory=True)
    gate(place.resolve().parent == base.resolve(), "PATH_ESCAPE")
    return place


def db_file(place, name, optional=False):
    path = path_check(place/name, optional=optional)
    if path is None:
        return None
    gate(0 < path.stat().st_size <= 32 * 1024**2, "DB_SIZE")
    # Only ordinary rollback journals. WAL or shm create mutable side effects.
    gate(path_check(place/(name+"-wal"), optional=True) is None
         and path_check(place/(name+"-shm"), optional=True) is None, "WAL_NOT_SUPPORTED")
    path_check(place/(name+"-journal"), optional=True)
    return path


@contextmanager
def readonly_db(path):
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro", uri=True, timeout=2.0)) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("BEGIN")
        gate(db.execute("PRAGMA journal_mode").fetchone()[0] in ("delete", "truncate", "persist"),
             "DB_JOURNAL")
        yield db


def task(place, matter_id, *, expected_identity=None):
    gate(matches(ID, matter_id), "MATTER_ID")
    path = db_file(place, "workflow.db")
    if expected_identity is not None:
        gate(identity(place)==expected_identity, "PROJECT_REPLACED")
    with readonly_db(path) as db:
        gate(db.execute("SELECT type FROM sqlite_master WHERE name='tasks'").fetchone()==("table",), "DB_SCHEMA")
        row = db.execute("SELECT body FROM tasks WHERE id=?", (matter_id,)).fetchone()
        gate(row is not None and isinstance(row[0], str) and len(row[0]) <= 2*1024**2, "TASK_MISSING_OR_LARGE")
        # Validates review history and derives same revision as queueplan.
        data = queueplan.read_task(matter_id, row[0])
    if expected_identity is not None:
        gate(identity(place)==expected_identity, "PROJECT_REPLACED")
    gate(data["review"] in ("pending", "approved", "paused") and data["registrations"]>=0, "TASK_STATE")
    return data


def identity(place):
    path = db_file(place, "workflow.db")
    meta = path.stat()
    return queueplan.digest([str(path.resolve()), meta.st_dev, meta.st_ino])


def site_catalog():
    raw = files("lztcore").joinpath("site_catalog.json").read_bytes()
    gate(sha256(raw).hexdigest()==bridge.SITE_CATALOG_SHA256, "CATALOG_HASH")
    data = json.loads(raw, object_pairs_hook=unique)
    checked = bridge.sites()
    gate(set(checked)=={s["id"] for s in data["sites"]}, "CATALOG")
    gate(data.get("mode") == "manual_reference_only" and len(data["sites"]) <= 100, "CATALOG")
    def select(site):
        gate(site.get("auto_run") is False and matches(r"[a-z][a-z0-9_-]{0,63}",site["id"]), "CATALOG")
        return {"id":site["id"],"name":site["name"],"url":site["url"],"gate":site["gate"],
                "auth":site["auth"],"pending":site["pending"],"auto_run":False}
    return dict(as_of=data["as_of"],mode="manual_reference_only",sites=[select(s) for s in data["sites"]],**VERIFIED,notice=NOTICE)


def status(place, matter_id, *, expected_identity=None):
    # Restrict SQL to one approved-for-disclosure ID supplied by the operator.
    t = task(place, matter_id, expected_identity=expected_identity)
    output = dict(matter_id=matter_id, review_state=t["review"], evidence_registrations=t["registrations"],
                  evidence_state="REGISTERED_PENDING_REVIEW" if t["registrations"] else "MISSING_OR_NOT_REGISTERED",
                  jobs=[], **VERIFIED, notice=NOTICE)
    side = db_file(place,"queueplan.db", optional=True)
    if side is None:
        output["queue_state"]="NOT_ASSIGNED_OR_CREATED"
        if expected_identity is not None:
            gate(identity(place)==expected_identity,"PROJECT_REPLACED")
        return output
    allowed = {s["id"] for s in site_catalog()["sites"]}|{"demo"}
    with readonly_db(side) as db:
        expected = {"binding", "jobs", "stops", "events"}
        gate({r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")} == expected, "QUEUE_SCHEMA")
        gate(db.execute("SELECT project FROM binding").fetchall()==[(identity(place),)], "QUEUE_BINDING")
        rows=db.execute("SELECT site,revision,step,(claim IS NOT NULL) FROM jobs WHERE matter=? LIMIT 101",(matter_id,)).fetchall()
        gate(len(rows)<=100,"TOO_MANY_JOBS")
        for s,revision,step,claimed in rows:
            gate(step in queueplan.STEPS and matches(r"[0-9a-f]{64}",revision),"QUEUE_STATE")
            stop=db.execute("SELECT reason FROM stops WHERE site=?",(s,)).fetchone()
            reason=stop[0] if stop else None
            gate(reason is None or reason in queueplan.STOPS,"QUEUE_STATE")
            state = ("REVIEW_REQUIRED" if t["review"]!="approved" else "STALE_REVIEW" if revision!=t["revision"] else
                     "HANDOFF_PENDING_REVIEW" if step=="handed_off" else "BLOCKED" if reason else "CLAIMED" if claimed else "READY")
            output["jobs"].append(dict(site=s if s in allowed else "manual_unknown_site",step=step,state=state,stop_reason=reason))
    output["queue_state"]="ASSIGNED" if output["jobs"] else "NOT_ASSIGNED_OR_CREATED"
    if expected_identity is not None:
        gate(identity(place)==expected_identity,"PROJECT_REPLACED")
    return output


def sdk_compatible(version):
    # Stable SDK release 1.27.2 or later, below major 2. No third-party comparator
    # at module import; core commands remain usable without SDK dependencies.
    match=re.fullmatch(r"1\.(\d+)\.(\d+)(?:\.post\d+)?(?:\+[A-Za-z0-9.]+)?",version)
    return bool(match and tuple(map(int,match.groups())) >= (27,2))


def serve(args):
    # Import the optional SDK only for server mode. No fallback network install.
    from importlib.metadata import version
    from mcp.server.fastmcp import FastMCP
    gate(sdk_compatible(version("mcp")), "MCP_SDK_VERSION_REQUIRED")
    from mcp.server.fastmcp.exceptions import ToolError
    from mcp.types import ToolAnnotations
    place=None; startup_identity=None
    if args.project is not None or args.root is not None or args.allow_matter:
        gate(args.root is not None and args.project is not None and 0<len(args.allow_matter)<=100
             and len(set(args.allow_matter))==len(args.allow_matter)
             and all(matches(ID,x) for x in args.allow_matter), "PROJECT_OPT_IN_REQUIRED")
        place=project(args.root,args.project)
        startup_identity=identity(place)
        for key in args.allow_matter:
            task(place,key,expected_identity=startup_identity)
    allowed=frozenset(args.allow_matter)
    server=FastMCP("非诉网核助手-只读",instructions="本地只读提示。项目状态默认不开放。仅显式白名单事项可查状态。不要调用外部网站、传输主体或把结果理解为查无。",log_level="WARNING")
    hints=ToolAnnotations(readOnlyHint=True,destructiveHint=False,idempotentHint=True,openWorldHint=False)
    def guarded(fn):
        try:
            return fn()
        except Refused as e:
            # Refused messages are fixed codes only; no reflected arguments/paths.
            raise ToolError(str(e)) from None
        except (OSError, ValueError, KeyError, TypeError, sqlite3.Error, RuntimeError, RecursionError):
            raise ToolError("LOCAL_DATA_UNAVAILABLE_OR_INCONSISTENT") from None

    @server.tool(name="official_sites",description="列出待人工核实的官方入口和认证边界；不访问网站。",annotations=hints,structured_output=True)
    def official_sites() -> dict[str, Any]:
        return guarded(site_catalog)

    @server.tool(name="suggest_review_scope",description="基于公开规则，按项目类型与角色拟查。不提供自动授权或法律结论。",annotations=hints,structured_output=True)
    def suggest_review_scope(project_type: str, role: str) -> dict[str, Any]:
        def result():
            gate(project_type in ("IPO","再融资") and role in ALLOWED_ROLES,"SCOPE_ENUM")
            return dict(scope.suggest(project_type,role),verified=False,notice=NOTICE)
        return guarded(result)

    if place is not None:
        @server.tool(name="project_matter_status",description="仅查询用户启动时明确授权的事项ID，返回审核/分站待办/材料数量。不会返回主体、证据原文、文件路径或操作令牌。",annotations=hints,structured_output=True)
        def project_matter_status(matter_id: str) -> dict[str, Any]:
            def result():
                gate(matter_id in allowed,"MATTER_NOT_AUTHORIZED")
                # Recheck root and ancestors on each call; no arbitrary path from tools.
                current=project(args.root,args.project)
                return status(current,matter_id,expected_identity=startup_identity)
            return guarded(result)
    server.run(transport="stdio")


def load_json(path, *, with_digest=False):
    path=path_check(path)
    before=path.stat()
    gate(0<before.st_size<=2*1024**2,"JSON_SIZE")
    with path.open("rb") as fh:
        initial=os.fstat(fh.fileno())
        gate((initial.st_dev,initial.st_ino,initial.st_size,initial.st_mtime_ns)==
             (before.st_dev,before.st_ino,before.st_size,before.st_mtime_ns),"FILE_CHANGED")
        raw=fh.read(before.st_size+1)
        after=os.fstat(fh.fileno())
    end=path.stat()
    gate(len(raw)==before.st_size and (after.st_dev,after.st_ino,after.st_size,after.st_mtime_ns)==
         (end.st_dev,end.st_ino,end.st_size,end.st_mtime_ns)==
         (before.st_dev,before.st_ino,before.st_size,before.st_mtime_ns),"FILE_CHANGED")
    value=json.loads(raw.decode("utf-8-sig"),object_pairs_hook=unique,parse_constant=lambda _:(_ for _ in ()).throw(Refused("JSON_CONSTANT")))
    return (value,sha256(raw).hexdigest()) if with_digest else value


def local_json(place, name, *, with_digest=False):
    gate(matches(r"[A-Za-z0-9_-]{1,64}\.json",name),"JSON_BASENAME")
    return load_json(place/name,with_digest=with_digest)


def write_new(path, data):
    path_check(path.parent,directory=True)
    # Exclusive create, no overwrite. Interrupted writes remain nonvalid and require review.
    with path.open("x",encoding="utf8",newline="\n") as fh:
        json.dump(data,fh,ensure_ascii=False,sort_keys=True,indent=2,allow_nan=False)
        fh.write("\n")
        fh.flush()
        os.fsync(fh.fileno())


def candidate_folder(place, create=False):
    folder=place/"_commercial_candidates"
    if create:
        try: folder.mkdir()
        except FileExistsError: pass
    return path_check(folder,directory=True)


def today():
    return datetime.now(timezone.utc).isoformat()


def safe_commercial_text(value):
    # Fixed field schemas are primary. Refuse obvious credential-like values without
    # ever reflecting them to a preview, error, or candidate. Not a universal secret detector.
    gate(isinstance(value,str) and not re.search(
        r"(?i)(?:\b(?:password|passwd|secret|api[-_ ]?key|access[-_ ]?token|refresh[-_ ]?token|token|authorization|cookie|session(?:id)?|credential)\s*[:=]|\bbearer\s+[A-Za-z0-9_.-]+|(?:^|[^A-Za-z0-9])(?:sk[-_](?:proj[-_])?[A-Za-z0-9_-]{8,}|AKIA[A-Z0-9]{16}|eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}))",
        value),"COMMERCIAL_SENSITIVE_VALUE")


def prepare(args):
    gate(args.confirm,"OPERATOR_CONFIRMATION_REQUIRED")
    place=project(args.root,args.project)
    t=task(place,args.matter)
    gate(t["review"]=="approved","PLAN_APPROVAL_REQUIRED")
    gate(t["role"] in ("issuer","subsidiary"),"CORPORATE_ONLY")
    cfg=local_json(place,args.request)
    exact(cfg,"provider_id provider_host category entity_identifier identity_source")
    gate(matches(ID,cfg["provider_id"]) and matches(HOST,cfg["provider_host"]) and printable(cfg["category"]),"PROVIDER_CONFIG")
    gate(cfg["identity_source"] in IDENTITY_SOURCES,"IDENTITY_SOURCE")
    for key in ("provider_id","provider_host","category","entity_identifier"):safe_commercial_text(cfg[key])
    proof.check_identifier(cfg["entity_identifier"],cfg["provider_host"])
    uid=uuid4().hex
    # Source identity and expected scope are set from operator-reviewed inputs, never provider results.
    binding=dict(schema="commercial-binding-1",binding_id=uid,project_identity=identity(place),review_revision=t["revision"],
                 matter_id=args.matter,subject_id=t["subject_id"],name=t["name"],start_date=t["start_date"],end_date=t["end_date"],
                 provider_id=cfg["provider_id"],provider_host=cfg["provider_host"],category=cfg["category"],
                 entity_identifier=cfg["entity_identifier"],identity_source=cfg["identity_source"],created_at=today(),**VERIFIED)
    out=candidate_folder(place,create=True)
    write_new(out/(uid+"-binding.json"),binding)
    print(json.dumps(dict(binding_id=uid,state="AWAITING_MANUAL_PROVIDER_INPUT",**VERIFIED),ensure_ascii=False))


def safe_source(url, host):
    # Exact HTTPS origin. No query, fragment, credentials, percent encoding, dynamic redirect or secret-looking path.
    gate(matches(r"https://"+re.escape(host)+r"/[A-Za-z0-9._~/-]{1,300}",url),"SOURCE_URL")
    parsed=urlsplit(url)
    parts=parsed.path.split("/")
    gate(parsed.scheme=="https" and parsed.netloc==host and not parsed.query and not parsed.fragment
         and not any(p in (".","..") for p in parts) and "//" not in parsed.path
         and not re.search(r"(?i)(?:token|session|password|api[-_]?key|credential|secret|cookie|authorization)",parsed.path)
         and not any(re.search(r"(?<![0-9])1[3-9][0-9]{9}(?![0-9])|(?<![0-9])[0-9]{17}[0-9Xx](?![0-9])|(?<![0-9])[0-9]{15}(?![0-9])",part)
                     or re.fullmatch(r"[A-Za-z0-9_-]{48,}",part) and re.search("[A-Za-z]",part) and re.search("[0-9]",part)
                     for part in parts),"SOURCE_URL")
    safe_commercial_text(url)


def commercial_checked(args):
    """Single validation path shared by read-only preview and existing importer."""
    gate(matches(BINDING,args.binding),"BINDING_ID")
    place=project(args.root,args.project)
    folder=candidate_folder(place)
    b,bsha=load_json(folder/(args.binding+"-binding.json"),with_digest=True)
    exact(b,"schema binding_id project_identity review_revision matter_id subject_id name start_date end_date provider_id provider_host category entity_identifier identity_source created_at verified legal_conclusion")
    gate(b["schema"]=="commercial-binding-1" and b["binding_id"]==args.binding and b["project_identity"]==identity(place)
         and b["verified"] is False and b["legal_conclusion"] is None,"BINDING_MISMATCH")
    gate(matches(ID,b["provider_id"]) and matches(HOST,b["provider_host"]) and printable(b["category"]) and b["identity_source"] in IDENTITY_SOURCES,"PROVIDER_CONFIG")
    proof.check_identifier(b["entity_identifier"],b["provider_host"])
    for key in ("provider_id","provider_host","category","name","entity_identifier"):safe_commercial_text(b[key])
    selected=getattr(args,"matter",None)
    if selected is not None:gate(selected==b["matter_id"],"SELECTED_MATTER_MISMATCH")
    t=task(place,b["matter_id"])
    gate(t["review"]=="approved" and t["role"] in ("issuer","subsidiary") and t["revision"]==b["review_revision"]
         and all(t[k]==b[k] for k in ("subject_id","name","start_date","end_date")),"STALE_REVIEW")
    safe_commercial_text(t["matter"])
    resp,rsha=local_json(place,args.response,with_digest=True)
    exact(resp,"schema binding_id provider_id state request records")
    gate(resp["schema"]=="commercial-response-1" and resp["binding_id"]==args.binding and resp["provider_id"]==b["provider_id"],"RESPONSE_BINDING")
    req=resp["request"]
    exact(req,"matter_id subject_id name entity_identifier category start_date end_date")
    gate(all(req[k]==b[k] for k in req),"REQUEST_MISMATCH")
    state=resp["state"]
    rows=resp["records"]
    gate(state in STATUS and type(rows) is list and len(rows)<=2000,"RESPONSE_STATE")
    gate((state=="results" and bool(rows)) or state=="partial" or (state not in ("results","partial") and not rows),"RESULT_COUNT")
    seen=set()
    doc_keys=set()
    for row in rows:
        exact(row,"record_id name entity_identifier category document_no record_date source_url date_kind")
        gate(matches(ID,row["record_id"]) and printable(row["document_no"],96),"ROW_ID")
        for key in ("record_id","document_no"):safe_commercial_text(row[key])
        gate(row["record_id"] not in seen,"DUPLICATE_RECORD")
        seen.add(row["record_id"])
        doc_key=(row["document_no"],row["category"])
        gate(doc_key not in doc_keys,"DUPLICATE_DOCUMENT")
        doc_keys.add(doc_key)
        gate(all(row[k]==b[k] for k in ("name","entity_identifier","category")),"ROW_SUBJECT_OR_CATEGORY_MISMATCH")
        # Date must be labeled (decision vs publication etc.), never inferred execution completion.
        gate(row["date_kind"] in ("decision", "publication", "registration", "effective", "other"),"DATE_KIND")
        proof.day(row["record_date"])
        gate(b["start_date"]<=row["record_date"]<=b["end_date"],"OUTSIDE_REVIEW_PERIOD")
        safe_source(row["source_url"],b["provider_host"])
    gate(identity(place)==b["project_identity"] and task(place,b["matter_id"])["revision"]==b["review_revision"],"STALE_REVIEW")
    # Hash exact bytes, not a path supplied by a provider. The digest is local only.
    pin=sha256(json.dumps([bsha,rsha,b["project_identity"],b["review_revision"],args.binding],separators=(",",":")).encode()).hexdigest()
    return place,folder,b,t,resp,pin


def preview(args):
    place,folder,b,t,resp,pin=commercial_checked(args)
    gate(path_check(folder/(args.binding+"-candidate.json"),optional=True) is None,"CANDIDATE_ALREADY_EXISTS")
    # Reconstruct only explicitly displayed normalized fields; never dump arbitrary raw JSON.
    rows=[{k:row[k] for k in ("record_id","document_no","record_date","date_kind","source_url")} for row in resp["records"]]
    summary=dict(schema="commercial-preview-1",binding_id=args.binding,provider_id=b["provider_id"],
        provider_host=b["provider_host"],route="https://"+b["provider_host"],
        route_kind="COMMERCIAL_UNVERIFIED_NO_GOVERNMENT_ROUTE",matter_id=b["matter_id"],matter=t["matter"],subject_id=b["subject_id"],
        name=b["name"],entity_identifier=b["entity_identifier"],identity_source=b["identity_source"],
        category=b["category"],start_date=b["start_date"],end_date=b["end_date"],role=t["role"],
        review_revision=b["review_revision"],query_state=resp["state"],record_count=len(rows),records=rows,
        preview_digest=pin,state="PREVIEW_ONLY_NOT_IMPORTED",official_evidence_registered=False,**VERIFIED,
        notice=NOTICE+" 状态及条数仅商业线索；零条、失败均不代表官方查询查无。")
    print(json.dumps(summary,ensure_ascii=False))


def ingest(args):
    gate(args.confirm,"OPERATOR_CONFIRMATION_REQUIRED")
    place,folder,b,t,resp,pin=commercial_checked(args)
    reviewed=getattr(args,"preview_digest",None)
    if reviewed is not None:
        gate(matches(r"[0-9a-f]{64}",reviewed) and reviewed==pin,"PREVIEW_CHANGED_REVIEW_AGAIN")
    req=resp["request"];state=resp["state"];rows=resp["records"]
    # Do not preserve raw provider output, credentials, unknown fields, or create official evidence.
    result=dict(schema="commercial-candidate-1",binding_id=args.binding,matter_id=b["matter_id"],subject_id=b["subject_id"],
                provider_id=b["provider_id"],provider_host=b["provider_host"],received_at=today(),source_kind="COMMERCIAL_UNVERIFIED",
                query_state=state,review_state="PENDING_HUMAN_REVIEW",record_count=len(rows),
                request=req,records=rows,binding_digest=sha256(json.dumps(b,ensure_ascii=False,sort_keys=True).encode()).hexdigest(),
                official_evidence_registered=False,**VERIFIED,notice=NOTICE)
    gate(identity(place)==b["project_identity"] and task(place,b["matter_id"])["revision"]==b["review_revision"],"STALE_REVIEW")
    write_new(folder/(args.binding+"-candidate.json"),result)
    print(json.dumps(dict(binding_id=args.binding,state="PENDING_HUMAN_REVIEW",query_state=state,record_count=len(rows),official_evidence_registered=False,**VERIFIED),ensure_ascii=False))


def main(argv=None):
    p=argparse.ArgumentParser(prog="mcp_adapter",allow_abbrev=False)
    sub=p.add_subparsers(dest="action",required=True)
    srv=sub.add_parser("serve",allow_abbrev=False)
    srv.add_argument("--root",type=Path)
    srv.add_argument("--project")
    srv.add_argument("--allow-matter",action="append",default=[])
    for action in ("prepare-commercial","preview-commercial","ingest-commercial"):
        cmd=sub.add_parser(action,allow_abbrev=False)
        cmd.add_argument("--root",type=Path,required=True)
        cmd.add_argument("--project",required=True)
        if action!="preview-commercial":cmd.add_argument("--confirm",action="store_true")
        if action=="prepare-commercial":
            cmd.add_argument("--matter",required=True)
            cmd.add_argument("--request",required=True,help="approved config JSON basename in project")
        else:
            cmd.add_argument("--binding",required=True)
            cmd.add_argument("--response",required=True,help="normalized provider response JSON basename in project")
            cmd.add_argument("--matter",help="optional independently selected matter ID")
            if action=="ingest-commercial":
                cmd.add_argument("--preview-digest",help="exact digest from reviewed preview; required by desktop")
    args=p.parse_args(argv)
    try:
        if args.action=="serve": serve(args)
        elif args.action=="prepare-commercial": prepare(args)
        elif args.action=="preview-commercial": preview(args)
        else: ingest(args)
        return 0
    except Refused as e:
        print(str(e),file=sys.stderr)
        return 3
    except ImportError:
        print("OPTIONAL_MCP_SDK_UNAVAILABLE; use an already trusted compatible environment",file=sys.stderr)
        return 2
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error, RuntimeError, RecursionError):
        print("LOCAL_DATA_UNAVAILABLE_OR_INCONSISTENT",file=sys.stderr)
        return 2

if __name__=="__main__":
    sys.exit(main())




