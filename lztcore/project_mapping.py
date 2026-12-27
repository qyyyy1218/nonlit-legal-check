"""Explicitly map current local project rows to historical four-sheet views.
No site query, legal result, DB mutation, commercial candidate or unbound attachment.
"""
from __future__ import annotations
import argparse, hashlib, json, re, shutil, stat, sys, tempfile
from pathlib import Path
from datetime import date
from types import SimpleNamespace as NS
from urllib.parse import urlsplit
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
from . import bridge, manual_public, mcp_adapter as mcp, queueplan, wide, workflow, project_roles as pr, scoped_zero

VERSION='wide-project-map-1'
MAX_TASKS=3000
MAX_ROWS=8000
RUN=r'[0-9a-f]{32}'

def require(ok,code):
    if not ok: raise ValueError(code)

def source_snapshot(root):
    root=mcp.path_check(Path(root).absolute(),directory=True).resolve()
    db=mcp.db_file(root,'workflow.db'); ident=mcp.identity(root)
    sig={'workflow':workflow.fingerprint(db)['sha256']}
    qdb=mcp.db_file(root,'queueplan.db',optional=True)
    sig['queue']=workflow.fingerprint(qdb)['sha256'] if qdb else None
    with mcp.readonly_db(db) as conn:
        require(conn.execute("SELECT type FROM sqlite_master WHERE name='tasks'").fetchone()==('table',),'DB_SCHEMA')
        raw=conn.execute('SELECT id,body FROM tasks ORDER BY id LIMIT ?',(MAX_TASKS+1,)).fetchall()
        require(0<len(raw)<=MAX_TASKS,'TASK_LIMIT')
        tasks={};validated={};subjects={};subject_names={};project_types=set()
        for mid,body in raw:
            require(isinstance(body,str) and len(body)<=2*1024**2,'TASK_SIZE')
            validated[mid]=queueplan.read_task(mid,body);tasks[mid]=json.loads(body,object_pairs_hook=wide.pairs)
            v=validated[mid]; subject=tasks[mid]['subject']
            require(pr.allowed(v['project_type'],v['role']),'TASK_ROLE_OR_PROJECT_TYPE')
            require(pr.board_allowed(v['project_type'],v['board']),'TASK_BOARD_UNSUPPORTED')
            require(all(date.fromisoformat(v[k]).isoformat()==v[k] for k in ('start_date','end_date')) and v['start_date']<=v['end_date'],'TASK_PERIOD_INVALID')
            require(subject_names.setdefault(v['subject_id'],v['name'])==v['name'],'SUBJECT_NAME_CONFLICT')
            require(subjects.setdefault((v['subject_id'],v['role']),subject)==subject,'SUBJECT_ROLE_BINDING_CONFLICT')
            project_types.add((v['project_type'],v['board']))
        require(len(project_types)==1,'PROJECT_SCOPE_CONFLICT')
        project_type=next(iter(project_types))[0]
        require(pr.independent_roots_valid(project_type,subjects),'PROJECT_REQUIRED_INDEPENDENT_ROLES_INVALID')
    view={'sites':{},'unassigned':list(validated.values())}
    if qdb:
        with mcp.readonly_db(qdb) as conn:
            require({r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}=={'binding','jobs','stops','events'},'QUEUE_SCHEMA')
            require(conn.execute('SELECT project FROM binding').fetchall()==[(ident,)],'QUEUE_PROJECT_MISMATCH')
            require(conn.execute('SELECT count(*) FROM jobs').fetchone()[0]<=MAX_ROWS,'QUEUE_LIMIT')
            view=queueplan.snapshot(conn,validated,root)
    return root,ident,sig,tasks,validated,view

def sig_now(root):
    out={}
    for name,key in [('workflow.db','workflow'),('queueplan.db','queue')]:
        p=mcp.db_file(root,name,optional=key=='queue')
        out[key]=workflow.fingerprint(p)['sha256'] if p else None
    return out

def evidence_item(root,path,reg,origin,url=None,at=None,metadata=None):
    path=mcp.path_check(path)
    require(path.resolve().is_relative_to(root.resolve()),'EVIDENCE_ESCAPE')
    require(path.suffix.lower() in ('.pdf','.png'),'UNSUPPORTED_ATTACHMENT')
    fp=workflow.fingerprint(path)
    require(all(fp[k]==reg.get(k) for k in ('filename','size','sha256')),'REGISTRATION_MISMATCH')
    item={'path':path.relative_to(root).as_posix(),'sha256':fp['sha256'],'origin':origin}
    state="SOURCE_METADATA_NOT_PROVIDED"
    if origin=="synthetic":
        state="SYNTHETIC_SOURCE"
    elif url and at:
        candidate={**item,'source_url':url,'captured_at':at}
        try:
            parts=urlsplit(url)
            require(parts.query in ("","lang=chi") and not parts.fragment and
                not re.search(r"(?<![0-9])1[3-9][0-9]{9}(?![0-9])|(?<![0-9])[0-9]{6}(?:19|20)[0-9]{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12][0-9]|3[01])[0-9]{3}[0-9Xx](?![0-9])",parts.path) and
                not any(re.fullmatch(r"[A-Za-z0-9_-]{48,}",seg) and re.search("[A-Za-z]",seg) and re.search("[0-9]",seg) for seg in parts.path.split("/")) and
                not re.search(r"(?i)(?:token|session|password|api[-_]?key|credential|secret|cookie|authorization|sso|oauth|login|captcha|%)",parts.path),
                "SOURCE_URL_NOT_EXPORTABLE")
            wide.validate_source(candidate);item=candidate;state="REPORTED"
        except (ValueError,TypeError,UnicodeError):
            state="SOURCE_URL_NOT_EXPORTABLE"
    elif url or at:
        state="SOURCE_METADATA_INVALID"
    if metadata is not None:
        item['source_metadata']={**metadata,'synthetic':origin=="synthetic",
            'official_origin_bytes_verified':False,'source_identity_verified_by_program':False,
            'full_site_coverage':False,'metadata_state':state,'declared_captured_at':at}
        wide.source_metadata(item)
    return item

def row(v,site,site_name,state,scope):
    return {'row_id':'','matter_id':v['matter_id'],'subject_id':v['subject_id'],'subject':v['name'],
            'role':v['role'],'period':v['start_date']+' ~ '+v['end_date'],'matter':v['matter'],'board':v['board'],
            'project_type':v['project_type'],'approval':v['review'],'revision':v['revision'],
            'site_id':site,'site':site_name,'queue_state':state,'scope':scope,'evidence':[],'excluded':[]}

def checkpoint(cancel=None,progress=None,phase="",done=0,total=0):
    if cancel is not None and cancel():raise ValueError("MAPPING_CANCELLED")
    if progress is not None:progress(phase,done,total)

# A full manual check independently re-hashes and re-inspects every file in a capture.
# It starts an isolated PDF parser subprocess per PDF. Keep at most four independent
# read-only checks in flight, in the same deterministic traversal order. The window
# belongs to one preview only; no worker output is reused across a preview/export.
MANUAL_CHECK_WORKERS=4

def manual_keys(tasks,validated):
    keys=[];unique=set()
    for mid,t in sorted(tasks.items()):
        require(len(t['evidence'])<=2000,'REGISTRATION_LIMIT')
        if validated[mid]['review']!='approved':continue
        seen=set()
        for reg in t['evidence']:
            sha=reg.get('sha256','');name=reg.get('filename','');note=reg.get('note','')
            if not (isinstance(sha,str) and re.fullmatch(r'[0-9a-f]{64}',sha) and isinstance(name,str) and Path(name).name==name and isinstance(note,str)):continue
            if sha in seen:continue
            seen.add(sha)
            match=re.match(r'manual_public_single=('+RUN+r'); capture=('+RUN+r');',note)
            if match is not None and match.groups() not in unique:
                unique.add(match.groups());keys.append(match.groups())
                # Do not retain an unbounded scheduling list. Huge/unusual inputs keep
                # the original serial path and all existing task/row limits.
                if len(keys)>MAX_ROWS:return ()
    return tuple(keys)

class ManualCheckWindow:
    def __init__(self,root,tasks,validated,reinspect,cancel):
        self.root=root;self.reinspect=reinspect;self.cancel=cancel
        self.keys=manual_keys(tasks,validated) if reinspect else ()
        self.iterator=iter(self.keys);self.pool=None;self.pending={}
    def __enter__(self):
        if len(self.keys)>1:
            self.pool=ThreadPoolExecutor(max_workers=min(MANUAL_CHECK_WORKERS,len(self.keys)),thread_name_prefix='lzt-manual-inspect')
            try:self.refill()
            except BaseException:
                self.pool.shutdown(wait=True,cancel_futures=True);raise
        return self
    def refill(self):
        if self.pool is None:return
        checkpoint(self.cancel)
        while len(self.pending)<MANUAL_CHECK_WORKERS:
            key=next(self.iterator,None)
            if key is None:break
            self.pending[key]=self.pool.submit(manual_public.checked,self.root,*key,reinspect=True)
    def get(self,key):
        checkpoint(self.cancel)
        future=self.pending.pop(key,None)
        if future is None:
            # Serial for structural checks, single captures, a failed repeated key,
            # or unusual scheduling order. Never bypass a fresh full inspection.
            return manual_public.checked(self.root,*key,reinspect=self.reinspect)
        try:
            while True:
                checkpoint(self.cancel)
                try:inspected=future.result(timeout=.05);break
                except FutureTimeout:
                    if future.done():raise
            # The worker can finish before its row is consumed. Recheck all registered
            # bytes and complete state, compare exact manifest/expected/attachment
            # metadata and current approval to the full inspection before using it.
            # Main row acceptance still compares registered manifest fingerprint and
            # per-file hash; final preview still compares complete DB signature.
            fresh=manual_public.checked(self.root,*key,reinspect=False)
            require(fresh==inspected,'PARALLEL_INSPECTION_CHANGED')
            return fresh
        finally:
            self.refill()
    def __exit__(self,exc_type,exc,tb):
        if self.pool is not None:
            self.pool.shutdown(wait=True,cancel_futures=True)
            self.pending.clear()

def preview(root,*,reinspect=True,cancel=None,progress=None,phase="preview"):
    # Fast mode is only used after a complete current preview has been matched.
    # It still checks the exact registered manifest and all bytes, dates, bindings,
    # approved revision, task/queue state and scope. Never expose it as a CLI option.
    checkpoint(cancel,progress,phase)
    root,ident,sig,tasks,validated,view=source_snapshot(root)
    with ManualCheckWindow(root,tasks,validated,reinspect,cancel) as manual_checks:
        return _preview_rows(root,ident,sig,tasks,validated,view,reinspect,cancel,progress,phase,manual_checks)

def _preview_rows(root,ident,sig,tasks,validated,view,reinspect,cancel,progress,phase,manual_checks):
    catalog=bridge.sites(); catalog['demo']={'name':'SYNTHETIC DEMO'}
    rows=[];route_rows={};unbound={};manual_rows={};runs={};manuals={}
    for site,group in sorted(view['sites'].items()):
        require(isinstance(site,str) and re.fullmatch(r'[a-zA-Z0-9_-]{1,64}',site),'MALFORMED_QUEUE_SITE')
        for job in group['jobs']:
            mid=job['matter_id'];v=validated[mid]
            r=row(v,site,catalog[site]['name'] if site in catalog else '未知站点（待确认）: '+site,job['state'] if site in catalog else 'blocked','assigned_site' if site in catalog else 'unknown_site')
            route_rows[(mid,site)]=r;rows.append(r)
    for v in view['unassigned']:
        r=row(v,'not_assigned','NOT_ASSIGNED','unassigned','no_assigned_site');rows.append(r);unbound[v['matter_id']]=r
    def fallback(v):
        mid=v['matter_id']
        if mid not in unbound:
            r=row(v,'unbound_registration','UNBOUND_REGISTRATION','pending','unbound_registered_material')
            rows.append(r);unbound[mid]=r
        return unbound[mid]
    completed=0;total=sum(len(t['evidence']) for t in tasks.values())
    for mid,t in sorted(tasks.items()):
        checkpoint(cancel)
        v=validated[mid];seen=set()
        require(len(t['evidence'])<=2000,'REGISTRATION_LIMIT')
        for reg in t['evidence']:
            checkpoint(cancel,progress,phase,completed,total);completed+=1
            sha=reg.get('sha256','');name=reg.get('filename','');note=reg.get('note','')
            r=None
            try:
                require(isinstance(sha,str) and re.fullmatch(r'[0-9a-f]{64}',sha) and isinstance(name,str) and Path(name).name==name and isinstance(note,str),'INVALID_REGISTRATION')
                require(v['review']=='approved','CURRENT_APPROVAL_REQUIRED')
                require(sha not in seen,'DUPLICATE_REGISTRATION');seen.add(sha)
                rm=re.match(r'run=('+RUN+r');',note)
                mm=re.match(r'manual_public_single=('+RUN+r'); capture=('+RUN+r');',note)
                if rm:
                    run=rm[1]
                    if run not in runs:
                        folder=mcp.path_check(root/'_handoffs'/run,directory=True)
                        meta=bridge.get(folder/'bridge.json')
                        require(meta.get('project')==str(root) and meta.get('matter')==mid and meta.get('revision')==v['revision'],'RUN_SCOPE_MISMATCH')
                        rc,check=bridge.audit_archive(NS(root=root,run=run));require(rc==0 and check.get('verified') is False,'RUN_NOT_AUDITED')
                        data,manifest_hash=bridge.proof.read(folder/'evidence'/'result-manifest.json')
                        manifest_fp=workflow.fingerprint(folder/'evidence'/'result-manifest.json')
                        require(manifest_fp['sha256']==manifest_hash and any(
                            all(registry.get(k)==manifest_fp[k] for k in ('filename','size','sha256')) and
                            registry.get('note','').startswith(f'run={run};') for registry in t['evidence']),
                            'HANDOFF_MANIFEST_REGISTRATION_MISMATCH')
                        matches={f['name']:(p['url'],p['captured_at'],p['number']) for p in data['pages'] for f in p['files']}
                        runs[run]=(meta,folder/'evidence',matches,manifest_hash)
                    meta,folder,matches,manifest_hash=runs[run]
                    require(meta['matter']==mid and meta['revision']==v['revision'],'RUN_SCOPE_MISMATCH')
                    r=route_rows.get((mid,meta['site']));require(r is not None,'RUN_QUEUE_MISSING')
                    require(name in matches,'MANIFEST_OR_NON_SOURCE_FILE')
                    url,at,page_number=matches[name]
                    item=evidence_item(root,folder/name,reg,'synthetic' if meta['demo'] else 'supplement',url,at,
                        dict(binding_kind='HANDOFF',manifest_sha256=manifest_hash,declared_representation='UNSPECIFIED',
                            representation_basis='NOT_DECLARED_BY_HANDOFF',handoff_page_number=page_number))
                elif mm:
                    key=mm.groups()
                    if key not in manuals:
                        _,info,current,data,paths,mh=manual_checks.get(key)
                        require(current['matter_id']==mid and current['revision']==v['revision'],'MANUAL_SCOPE_MISMATCH')
                        require(data['can_register_candidate'] is True,'MANUAL_REVIEW_NOT_REGISTERABLE')
                        manifest_fp=workflow.fingerprint(paths[0])
                        require(manifest_fp['sha256']==mh and any(
                            all(registry.get(k)==manifest_fp[k] for k in ('filename','size','sha256')) and
                            registry.get('note','').startswith(f'manual_public_single={key[0]}; capture={key[1]};')
                            for registry in t['evidence']), 'MANUAL_MANIFEST_REGISTRATION_MISMATCH')
                        byname={p.name:(p,f) for p,f in zip(paths[1:],data['files'])}
                        manuals[key]=(info,current,data,byname,mh,manifest_fp)
                    info,current,data,byname,mh,manifest_fp=manuals[key]
                    require(current['matter_id']==mid and current['revision']==v['revision'],'MANUAL_SCOPE_MISMATCH')
                    require(any(all(registry.get(k)==manifest_fp[k] for k in ('filename','size','sha256')) and registry.get('note')==note for registry in t['evidence']),
                        'MANUAL_MANIFEST_REGISTRATION_MISMATCH')
                    if key not in manual_rows:
                        r=row(v,'manual_public_'+key[1],info['official_host'],'pending','single_document_not_full_site');rows.append(r);manual_rows[key]=r
                    r=manual_rows[key]
                    require(name in byname,'MANIFEST_OR_NON_SOURCE_FILE')
                    path,f=byname[name]
                    obs=data['observed']
                    item=evidence_item(root,path,reg,'synthetic' if data['synthetic'] else 'supplement',obs['official_url'],obs['captured_at'],
                        dict(binding_kind='MANUAL_PUBLIC_SINGLE',manifest_sha256=mh,declared_representation=f['kind'],
                             representation_basis='OPERATOR_DECLARED_MANIFEST',document_no=obs['document_no'],
                             category=obs['category'],decision_date=obs['decision_date'],publication_date=obs['publication_date'],
                             date_basis=obs['date_basis'],document_pages_declared=obs['declared_document_pages'],
                             page_from=f['page_from'],page_to=f['page_to'],**({'identity_evidence_state':'EMBEDDED_USCC_NOT_FOUND_CANDIDATE_ONLY'} if f['kind']=='ORIGINAL_PDF' and manual_public.MISSING_IDENTIFIER_FLAG in data['flags'] else {})))
                else:
                    raise ValueError('UNBOUND_REGISTRATION')
                r['evidence'].append(item)
            except Exception as exc:
                if r is None:r=fallback(v)
                code=str(exc) if isinstance(exc,ValueError) and re.fullmatch('[A-Z0-9_]{1,80}',str(exc)) else 'INTEGRITY_OR_BINDING_NOT_CONFIRMED'
                r['excluded'].append({'registered_sha256':sha if isinstance(sha,str) and re.fullmatch(r'[0-9a-f]{64}',sha) else '', 'reason':code})
    for t,run,items in scoped_zero.records(root,reinspect=reinspect):
        checkpoint(cancel)
        v=validated[t["matter_id"]]
        require(v["revision"]==t["revision"] and v["name"]==t["name"],"SCOPED_ZERO_APPROVAL_CHANGED")
        r=row(v,"scoped_zero_"+run,"信用上海市级双公示行政处罚数据","pending","scoped_public_zero_observation_unregistered")
        r["evidence"]=items
        rows.append(r)
    checkpoint(cancel,progress,phase,total,total)
    require(len(rows)<=MAX_ROWS,'ROW_LIMIT')
    for i,r in enumerate(rows,1):r['row_id']=f'R{i:05d}'
    require(mcp.identity(root)==ident and sig_now(root)==sig,'PROJECT_CHANGED')
    data=dict(schema=VERSION,project_identity=ident,db_signature=sig,rows=rows,verified=False,legal_conclusion=None)
    data['preview_sha256']=queueplan.digest(data)
    return data

def read_preview(path):
    p=mcp.path_check(Path(path).absolute());require(p.stat().st_size<=32*1024**2,'PREVIEW_SIZE')
    data=json.loads(p.read_text(encoding='utf-8-sig'),object_pairs_hook=wide.pairs)
    require(isinstance(data,dict) and data.get('schema')==VERSION,'PREVIEW_SCHEMA')
    return data

def write_preview(root,out):
    out=wide.safe_path(out);require(not out.exists() and out.parent.is_dir(),'NEW_PREVIEW_REQUIRED')
    data=preview(root);wide.write_json(out,data);return data

def selections(data,mapping):
    require(isinstance(mapping,dict) and set(mapping)=={r['row_id'] for r in data['rows']},'EVERY_ROW_REQUIRES_EXPLICIT_MAPPING')
    for v in mapping.values():
        require(type(v) in (tuple,list) and len(v)==2 and type(v[0]) is int and type(v[1]) is int and 1<=v[0]<=4 and 1<=v[1]<=len(wide.GROUPS[v[0]-1]),'DESTINATION_INVALID')
    for r in data["rows"]:
        if r["scope"]=="scoped_public_zero_observation_unregistered":
            require(tuple(mapping[r["row_id"]])==(3,3),"SCOPED_ZERO_CREDIT_GROUP_REQUIRED")
    return mapping

PERMISSION_FEEDBACK={
    "OUTPUT_NOT_PUBLISHED_ABSENT_AT_CHECK":
        "本次发布未完成，检查时未见目标目录。请关闭占用文件的程序，选择有权限的新本地目录，重新预览并确认。不要自动重试。",
    "PUBLISHED_CLEANUP_FAILED_REVIEW_REQUIRED":
        "最终目录改名已返回成功，但临时目录清理时发生权限错误；导出结果仍未确认。请检查原目标及 manifest、归档链接和摘要，勿覆盖、删除或自动重试。临时材料只留本地私有处理。",
    "OUTPUT_STATE_UNCONFIRMED":
        "目标状态无法确认。请先检查目标目录；如已存在，核对 manifest、归档链接和摘要，勿覆盖或删除；如不存在，关闭占用后另选有权限的新目录并重新预览、确认。不要自动重试。"
}

class ExportPermissionError(PermissionError):
    """Redacted, coarse outcome. No file path or OS exception details."""
    def __init__(self,output_state):
        if output_state not in PERMISSION_FEEDBACK:output_state="OUTPUT_STATE_UNCONFIRMED"
        self.output_state=output_state
        super().__init__("PERMISSIONERROR")
    def payload(self):
        return dict(error="PERMISSIONERROR",verified=False,output_state=self.output_state,
                    guidance=PERMISSION_FEEDBACK[self.output_state])

def _absent_at_check(path):
    # Never infer absence from Path.exists() swallowing access errors. Only
    # observe a previously validated local output path; do not open/read it.
    if path is None:return False
    try:
        p=wide.safe_path(path)
        parent=p.parent.lstat()
        if (not stat.S_ISDIR(parent.st_mode) or stat.S_ISLNK(parent.st_mode)
                or getattr(parent,"st_file_attributes",0)&1024):
            return False
        try:p.lstat()
        except FileNotFoundError:return True
        return False
    except (OSError,ValueError):return False

def export(root,saved,mapping,out,*,historical=None,confirm=False,cancel=None,progress=None):
    state={"target":None,"rename_returned":False}
    try:
        return _export(root,saved,mapping,out,historical=historical,confirm=confirm,
                       cancel=cancel,progress=progress,_permission_state=state)
    except PermissionError:
        if state["rename_returned"]:
            # Only the actual rename call returned. Output may subsequently
            # change; never treat a cleanup failure as a verified success.
            outcome="PUBLISHED_CLEANUP_FAILED_REVIEW_REQUIRED"
        elif _absent_at_check(state["target"]):
            outcome="OUTPUT_NOT_PUBLISHED_ABSENT_AT_CHECK"
        else:
            outcome="OUTPUT_STATE_UNCONFIRMED"
        raise ExportPermissionError(outcome) from None

def _export(root,saved,mapping,out,*,historical=None,confirm=False,cancel=None,progress=None,_permission_state):

    require(confirm is True,'CONFIRM_REQUIRED')
    root=mcp.path_check(Path(root).absolute(),directory=True).resolve()
    current=preview(root,cancel=cancel,progress=progress,phase="export_review")
    require(current==saved,'PREVIEW_CHANGED_REGENERATE')
    mapping=selections(current,mapping);out=wide.safe_path(out)
    require(not out.exists() and out.parent.is_dir() and not out.resolve().is_relative_to(root.resolve()),'NEW_EXTERNAL_OUTPUT_REQUIRED')
    _permission_state['target']=out
    if historical is not None:
        require(all(r["project_type"] in pr.LEGACY for r in current["rows"]),"HISTORICAL_LAYOUT_SCOPE_UNSUPPORTED_USE_GENERIC")
        historical=mcp.path_check(Path(historical).absolute())
    with tempfile.TemporaryDirectory(prefix='lzt-wide-mapped-',dir=out.parent) as tmp:
        stage=Path(tmp);(stage/'source').mkdir();records=[]
        count=0;total=sum(len(r['evidence']) for r in current['rows'])
        for r in current['rows']:
            checkpoint(cancel)
            sheet,group=mapping[r['row_id']];items=[]
            for ix,e in enumerate(r['evidence'],1):
                checkpoint(cancel,progress,"copy",count,total);count+=1
                path=mcp.path_check(root.joinpath(*e['path'].split('/')))
                require(path.resolve().is_relative_to(root.resolve()),'EVIDENCE_ESCAPE')
                dest=stage/'source'/f"{r['row_id']}-{ix:04d}{path.suffix.lower()}"
                fp=workflow.fingerprint(path);require(fp['sha256']==e['sha256'],'EVIDENCE_CHANGED')
                require(fp['size']<=256*1024**2,'ATTACHMENT_SIZE')
                bridge.copy_bound(path,dest,fp['sha256'],fp['size'])
                items.append({**e,'path':dest.relative_to(stage).as_posix()})
            status='blocked' if r['approval']!='approved' or r['queue_state'] in ('blocked','review','stale') else ('partial' if items else 'pending')
            scoped=r["scope"]=="scoped_public_zero_observation_unregistered"
            note=(scoped_zero.LABEL+"；仅名称查询，最多显示200条；打印PDF及截图旁证；候选未登记；不证明全站覆盖或法律结论") if scoped else ""
            records.append(dict(id=r['row_id'],sheet=sheet,group=group,subject_id=r['subject_id'],subject=r['subject'],role=workflow.ROLES[r['role']],site=r['site'],status=status,
                verified=False,period=r['period'],remarks=f"事项 {r['matter_id']} | {r['matter']} | 审批 {r['approval']} | {r['queue_state']} | {r['scope']} | 未归档 {len(r['excluded'])} | 结论未核"+(" | "+note if scoped else ""),evidence=items,**({"query":r["subject"]} if scoped else {})))
        require(preview(root,reinspect=False,cancel=cancel,progress=progress,phase="pre_archive_integrity")==current,'PROJECT_OR_EVIDENCE_CHANGED')
        checkpoint(cancel,progress,"workbook",0,0)
        ledger=stage/'ledger.json';wide.write_json(ledger,dict(project='current_project_'+current['project_identity'][:12],records=records))
        provisional=stage/'export';project_type=current['rows'][0]['project_type'];profile=pr.layout_profile(project_type)
        result=wide.export(ledger,provisional,historical=historical,layout_profile=profile)
        checkpoint(cancel)
        audit=dict(schema=VERSION,project_identity=current['project_identity'],db_signature=current['db_signature'],preview_sha256=current['preview_sha256'],
                   confirmed_mapping={r['row_id']:{'sheet':mapping[r['row_id']][0],'group':mapping[r['row_id']][1],'matter_id':r['matter_id'],'subject_id':r['subject_id'],'subject':r['subject'],'role':workflow.ROLES[r['role']],'role_code':r['role'],'period':r['period'],'approval':r['approval'],'revision':r['revision'],'site_id':r['site_id'],'site':r['site'],'scope':r['scope'],'evidence_sha256':[e['sha256'] for e in r['evidence']],'evidence_sources':[e.get('source_metadata') for e in r['evidence']],'excluded':r['excluded']} for r in current['rows']},verified=False,legal_conclusion=None)
        if profile:audit['project_type']=project_type;audit['layout_profile']=profile
        wide.write_json(provisional/'project-mapping.json',audit)
        manifest=json.loads((provisional/'manifest.json').read_text(encoding='utf8'));manifest['sha256']['project-mapping.json']=wide.digest((provisional/'project-mapping.json').read_bytes());(provisional/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf8')
        # Compare all registered bytes and project/approval/queue state immediately
        # before publication. The fresh full preview above, verified manifest pin
        # and source SHA equality bind the inspection result to exactly these bytes.
        require(preview(root,reinspect=False,cancel=cancel,progress=progress,phase="final_integrity")==current,'PROJECT_OR_EVIDENCE_CHANGED')
        checkpoint(cancel,progress,"commit",0,0)
        checkpoint(cancel)
        require(not out.exists(),'OUTPUT_EXISTS')
        # Windows rename refuses existing directory; do not overwrite another user's output.
        provisional.rename(out)
        _permission_state["rename_returned"]=True
        return dict(manifest,verified=False,mapped_rows=len(records),excluded_registrations=sum(len(r['excluded']) for r in current['rows']))

def main(argv=None):
    p=argparse.ArgumentParser(prog='lzt-review project-map',allow_abbrev=False);s=p.add_subparsers(dest='mode',required=True)
    x=s.add_parser('preview');x.add_argument('project',type=Path);x.add_argument('output',type=Path)
    x=s.add_parser('export');x.add_argument('project',type=Path);x.add_argument('preview',type=Path);x.add_argument('output',type=Path);x.add_argument('--map',action='append',required=True);x.add_argument('--historical',type=Path);x.add_argument('--confirm',action='store_true')
    x=s.add_parser('gui');x.add_argument('project',type=Path)
    a=p.parse_args(argv)
    try:
        if a.mode=='gui':
            from .project_mapping_ui import main as gui
            return gui(a.project)
        if a.mode=='preview':
            data=write_preview(a.project,a.output);result=dict(rows=len(data['rows']),preview_sha256=data['preview_sha256'],verified=False)
        else:
            mapping={}
            for token in a.map:
                m=re.fullmatch(r'(R[0-9]{5}):([1-4]):([1-8])',token);require(m and m[1] not in mapping,'INVALID_OR_DUPLICATE_MAP');mapping[m[1]]=(int(m[2]),int(m[3]))
            result=export(a.project,read_preview(a.preview),mapping,a.output,historical=a.historical,confirm=a.confirm)
        print(json.dumps(result,ensure_ascii=False));return 0
    except ExportPermissionError as exc:
        print(json.dumps(exc.payload(),ensure_ascii=False));return 2
    except PermissionError:
        if a.mode=="export":
            print(json.dumps(ExportPermissionError("OUTPUT_STATE_UNCONFIRMED").payload(),ensure_ascii=False));return 2
        print(json.dumps(dict(error="PERMISSIONERROR",verified=False)));return 2
    except Exception as exc:
        code=str(exc) if isinstance(exc,ValueError) and re.fullmatch('[A-Z0-9_]{1,80}',str(exc)) else type(exc).__name__.upper()
        print(json.dumps(dict(error=code,verified=False)));return 2
