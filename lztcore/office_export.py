"""Local Word/Excel export of the existing review ledger, never legal conclusions."""
from __future__ import annotations
import argparse
import csv
from datetime import datetime,timezone
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from types import SimpleNamespace as NS

from . import bridge,mcp_adapter,workflow

WARNING="全部未核，待经办律师人工复核；拟查审核与文件摘要一致性不代表官网查询结果、查无、证据真实性或法律结论。"
PRIVATE="本机私有工作底稿。不得公开发布、外传客户资料或将商业候选、录入旁证视作官方原件。"
WORD_NAME="核查工作底稿.docx"
EXCEL_NAME="网核台账.xlsx"
HEX=r"[0-9a-f]{64}"
RUN=r"[0-9a-f]{32}"
ROLE=workflow.ROLES

STATUS_CN={"approved":"拟查已审核","pending":"待拟查审核","paused":"审核暂停",
    "approve":"拟查审核","pause":"暂停审核","ready":"可认领","claimed":"已认领",
    "blocked":"暂停待处理","waiting":"等候同站","stale":"审核已变更","review":"待审核",
    "handed_off":"材料交还待复核","unassigned":"未分站","start":"未打开","opened":"本人已打开",
    "submitted":"已提交","captured":"材料待核","captcha":"需本人验证码","login":"需本人登录",
    "authority":"需企业授权","limited":"限流停止","denied":"拒绝停止","failed":"故障待核",
    "pending_generation":"待生成","REVIEW_ONLY":"人工核查入口","HOLD_CAPTCHA":"需本人验证码",
    "HOLD_CORPORATE":"需法人授权","HOLD_403":"此前403停止","HOLD_521":"此前521停止",
    "HOLD_SOURCE":"来源待核停止","DEMO":"合成演练","empty":"商业返回空（未核）",
    "results":"商业返回候选","partial":"商业部分结果","auth_required":"商业需授权",
    "rate_limited":"商业限流","not_run":"商业未查询"}

def label(code):
    return STATUS_CN.get(code,code)

class ExportError(ValueError):pass

def need(ok,code):
    if not ok:raise ExportError(code)

def clean(value,limit=2000):
    text="" if value is None else str(value)
    # OOXML cannot store invalid control characters. Keep legitimate line breaks.
    text="".join(ch if ch in "\n\t" or 32<=ord(ch)<=0xD7FF or 0xE000<=ord(ch)<=0xFFFD or 0x10000<=ord(ch)<=0x10FFFF else "�" for ch in text)
    return text if len(text)<=limit else text[:limit-15]+"…[截断，见本机底账]"

def excel_text(value):
    s=clean(value,32760)
    if s.lstrip().startswith(("=","+","-","@")):
        s="'"+s
    return s

def csv_rows(path):
    with path.open(encoding="utf-8-sig",newline="") as f:return list(csv.DictReader(f))

def local_rel(root,path):
    return path.relative_to(root).as_posix()

def db_signature(root):
    result={}
    for fname in ("workflow.db","queueplan.db"):
        file=mcp_adapter.path_check(root/fname,optional=fname!="workflow.db")
        result[fname]=workflow.fingerprint(file)["sha256"] if file else None
    return result

def inspect_archive(root,run,cache):
    if run in cache:return cache[run]
    result=None
    try:
        folder=mcp_adapter.path_check(root/"_handoffs"/run,directory=True)
        meta=bridge.get(folder/"bridge.json")
        need(meta.get("project")==str(root) and meta.get("run")==run,"ARCHIVE_BINDING")
        code,check=bridge.audit_archive(NS(root=root,run=run))
        if code==0 and check.get("verified") is False:
            result=(folder/"evidence",meta)
    except Exception:
        # Missing, tampered, partial, or stale runs remain explicitly unverified.
        pass
    cache[run]=result
    return result

def checked_manual(root,binding,capture,cache):
    key=(binding,capture)
    if key in cache:return cache[key]
    result=None
    try:
        from . import manual_public
        _,info,t,data,paths,mh=manual_public.checked(root,binding,capture)
        result=(info,t,data,paths,mh)
    except Exception:pass
    cache[key]=result
    return result

MANUAL_KINDS={
    "ORIGINAL_PDF":"经办人声明的单篇原件PDF（官方字节未验证）",
    "HOSTED_RENDER_SCREENSHOT":"托管渲染截图旁证（非PDF原件）",
    "LOCAL_SCREENSHOT":"本机截图旁证（非PDF原件）",
    "PRINTED_PDF":"浏览器打印PDF旁证（非官方原件）",
    "OTHER_PUBLIC_SUPPORT":"其它单篇支持材料（旁证）",
}

def manual_rows(root,tasks,cache):
    out=[];folder=mcp_adapter.path_check(root/"_manual_public_candidates",directory=True,optional=True)
    if folder is None:return out
    for bind in sorted(folder.iterdir()):
        if not re.fullmatch("bind-"+RUN,bind.name):continue
        try:mcp_adapter.path_check(bind,directory=True)
        except (OSError,ValueError):continue
        for cap in sorted(bind.iterdir()):
            if not re.fullmatch("capture-"+RUN,cap.name):continue
            bid,cid=bind.name[5:],cap.name[8:]
            result=checked_manual(root,bid,cid,cache)
            if result is None:
                out.append(dict(binding=bid,capture=cid,matter="待核",source="",doc_no="",decision="",scope="单篇；非全站",
                    type="单篇候选/归档不完整",pages="",sha="",path="—",state="本机候选无法复核",registered="未知",conclusion="未核",declared_total="",coverage="",flags="候选绑定或副本无法复核"))
                continue
            info,t,data,paths,mh=result
            observed=data["observed"];mid=t["matter_id"]
            coverage="；".join(f'{MANUAL_KINDS.get(k,k)}：{len(v)}声明页' for k,v in data["declared_page_coverage_by_kind"].items())
            flags="；".join(data["flags"])
            records=[(paths[0],mh,"本机单篇核对清单（旁证）","—")]+[
                (path,f["sha256"],MANUAL_KINDS.get(f["kind"],"单篇待核材料"),str(f["page_from"])+"–"+str(f["page_to"]))
                for path,f in zip(paths[1:],data["files"])]
            for path,sha,kind,pages in records:
                reg=any(e.get("sha256")==sha and e.get("filename")==path.name and e.get("note","").startswith("manual_public_single="+bid+"; capture="+cid+";")
                        for e in tasks[mid]["evidence"])
                out.append(dict(binding=bid,capture=cid,matter=mid,source=observed["official_url"],doc_no=observed["document_no"],
                    decision=observed["decision_date"],scope="单篇；非全站",type=("合成演练｜" if data["synthetic"] else "")+kind,
                    pages=pages,sha=sha,path=local_rel(root,path),state=data["state"],registered="已登记待核" if reg else "仅候选未登记",conclusion="未核",
                    declared_total=observed["declared_document_pages"],coverage=coverage,flags=flags))
            need(len(out)<=4000,"MANUAL_INDEX_LIMIT")
    return out

def local_failure(root,folder,reg):
    """A definite local missing/mismatched file is FAIL; no authenticity inference."""
    try:
        mcp_adapter.path_check(folder,directory=True)
        name=reg.get("filename","")
        need(Path(name).name==name and name not in ("",".",".."),"FILENAME")
        f=folder/name
        checked=mcp_adapter.path_check(f,optional=True)
        if checked is None:return ("FAIL","已登记的本机相对文件缺失；不得引用",local_rel(root,f))
        fp=workflow.fingerprint(checked)
        if not all(fp[k]==reg.get(k) for k in ("filename","size","sha256")):
            return ("FAIL","本机文件与登记摘要/字节不符；不得引用",local_rel(root,f))
    except Exception:pass
    return None

def evidence_index(root,tasks,manual_cache):
    rows=[];cache={}
    for mid,t in tasks.items():
        for reg in t["evidence"]:
            kind="本机登记（原件未定位）"
            index="—（当前登记无已验证相对位置）"
            integrity="仅登记摘要；未实际定位或核对文件"
            source="";scope="";page="";technical="UNKNOWN"
            name=reg.get("filename","")
            match=re.match(r"run=([0-9a-f]{32});",reg.get("note",""))
            if match:
                run=match[1]; archive=inspect_archive(root,run,cache)
                integrity="归档一致性无法确认；需人工复核"
                if archive is not None:
                    folder,meta=archive
                    try:
                        need(meta.get("matter")==mid and Path(name).name==name,"EVIDENCE_SCOPE")
                        path=bridge.proof.safe_path(folder/name)
                        fp=workflow.fingerprint(path)
                        need(all(reg.get(k)==fp[k] for k in ("sha256","filename","size")),"EVIDENCE_DIGEST")
                        index=local_rel(root,path)
                        integrity="本机归档/登记摘要一致；内容、来源、范围待核"
                        technical="MATCH"
                        if name=="result-manifest.json":kind="本机结果清单（非官方原件）"
                        elif name=="intake-review.json":kind="人工录入旁证（非官方原件）"
                        else:kind="同次归档文件（真实性待核）"
                        if meta.get("demo"):kind="合成演练｜"+("合成材料（非官网证据）" if name not in ("result-manifest.json","intake-review.json") else kind)
                    except Exception:pass
                if technical!="MATCH":
                    try:
                        folder=mcp_adapter.path_check(root/"_handoffs"/run,directory=True)
                        meta=bridge.get(folder/"bridge.json")
                        need(meta.get("project")==str(root) and meta.get("run")==run and meta.get("matter")==mid,"ARCHIVE_BINDING")
                        fail=local_failure(root,folder/"evidence",reg)
                        if fail:technical,integrity,index=fail
                    except Exception:pass
            elif re.match(r"manual_public_single=([0-9a-f]{32}); capture=([0-9a-f]{32});",reg.get("note","")):
                link=re.match(r"manual_public_single=([0-9a-f]{32}); capture=([0-9a-f]{32});",reg["note"])
                result=checked_manual(root,*link.groups(),manual_cache)
                kind="单篇公开候选（非全站）"
                integrity="单篇候选无法复核；仍待人工"
                scope="单篇；非全站"
                if result:
                    info,current,data,paths,mh=result
                    try:
                        need(current["matter_id"]==mid,"MANUAL_MATTER")
                        path=next(p for p in paths if p.name==name)
                        fp=workflow.fingerprint(path)
                        need(all(fp[k]==reg[k] for k in ("filename","sha256","size")),"MANUAL_REGISTRATION")
                        index=local_rel(root,path)
                        source=data["observed"]["official_url"]
                        integrity="单篇本机摘要一致；官方原始字节/真实性未证明"
                        technical="MATCH"
                        if path==paths[0]:kind="单篇人工核对清单（旁证）"
                        else:
                            record=next(x for x in data["files"] if x["filename"]==name)
                            kind=MANUAL_KINDS.get(record["kind"],"单篇待核材料")
                            page=str(record["page_from"])+"–"+str(record["page_to"])
                        if data["synthetic"]:kind="合成演练｜"+kind
                    except Exception:pass
                if technical!="MATCH":
                    try:
                        from . import manual_public
                        bind,capture=link.groups()
                        _,home,_,_,current=manual_public.load(root,bind)
                        need(current["matter_id"]==mid,"MANUAL_MATTER")
                        fail=local_failure(root,home/("capture-"+capture),reg)
                        if fail:technical,integrity,index=fail
                    except Exception:pass
            elif "虚构演练材料"==reg.get("note"):
                kind="合成演练占位（非官网证据）"
            rows.append({"id":f"E{len(rows)+1:05}","matter":mid,"subject":t["subject"]["subject_id"],"name":name,
                         "kind":kind,"path":index,"bytes":reg.get("size",""),"sha":reg.get("sha256",""),
                         "registered_at":reg.get("at",""),"integrity":integrity,"source":source,"scope":scope,"pages":page,"technical":technical,"conclusion":"未核"})
    # No registration means explicitly no obtained file in this ledger, not a negative search.
    for mid,t in tasks.items():
        if not t["evidence"]:
            rows.append({"id":f"E{len(rows)+1:05}","matter":mid,"subject":t["subject"]["subject_id"],
                "name":"—","kind":"未取得／未登记","path":"—","bytes":"","sha":"","registered_at":"",
                "integrity":"无登记材料；不能据此认定查无","source":"","scope":"","pages":"","technical":"UNKNOWN","conclusion":"未核"})
    return rows

def commercial_index(root,tasks):
    out=[];folder=mcp_adapter.path_check(root/"_commercial_candidates",directory=True,optional=True)
    if folder is None:return out
    members=sorted(p for p in folder.iterdir() if re.fullmatch(RUN+r"-(?:binding|candidate)\.json",p.name))
    need(len(members)<=4000,"COMMERCIAL_INDEX_LIMIT")
    for run in sorted({p.name.split("-")[0] for p in members}):
        row={"binding":run,"matter":"待人工识别","provider":"未核","state":"本地绑定待核","count":"",
             "path":"—","integrity":"未取得可核验规范响应","classification":"商业线索；非官方证据"}
        try:
            b=mcp_adapter.load_json(folder/(run+"-binding.json"))
            need(b.get("schema")=="commercial-binding-1" and b.get("binding_id")==run
                 and b.get("verified") is False and b.get("legal_conclusion") is None
                 and b.get("matter_id") in tasks,"COMMERCIAL_BINDING")
            row["matter"]=b["matter_id"];row["provider"]=b.get("provider_id","未核")
            row["state"]="待人工提供商业查询结果"
            row["path"]=local_rel(root,folder/(run+"-binding.json"))
            # A later review revision or moved project cannot silently be considered current.
            current=mcp_adapter.task(root,b["matter_id"])
            fresh=b.get("project_identity")==mcp_adapter.identity(root) and b.get("review_revision")==current["revision"] and current["review"]=="approved"
            cp=folder/(run+"-candidate.json")
            if cp.exists():
                d=mcp_adapter.load_json(cp)
                need(d.get("schema")=="commercial-candidate-1" and d.get("binding_id")==run
                     and d.get("matter_id")==b["matter_id"] and d.get("subject_id")==b["subject_id"]
                     and d.get("provider_id")==b["provider_id"] and d.get("provider_host")==b["provider_host"]
                     and d.get("source_kind")=="COMMERCIAL_UNVERIFIED" and d.get("review_state")=="PENDING_HUMAN_REVIEW"
                     and d.get("verified") is False and d.get("official_evidence_registered") is False
                     and d.get("legal_conclusion") is None and d.get("query_state") in mcp_adapter.STATUS
                     and isinstance(d.get("records"),list) and d.get("record_count")==len(d["records"])
                     and d.get("binding_digest")==hashlib.sha256(json.dumps(b,ensure_ascii=False,sort_keys=True).encode()).hexdigest(),
                     "COMMERCIAL_CANDIDATE")
                row.update(state=d["query_state"],count=d["record_count"],path=local_rel(root,cp),
                           integrity="商业候选与本机绑定摘要一致；非查询真实性验证")
            if not fresh:row["integrity"]="旧审核或项目绑定变更；待人工复核"
        except Exception:
            row.update(state="候选不完整或不一致",count="",path="—",integrity="无法核对本机候选；不得引用")
        out.append(row)
    return out

ORIGINAL_IDENTITY_PENDING_FLAG="ORIGINAL_EMBEDDED_USCC_NOT_FOUND_CANDIDATE_ONLY"
MANUAL_FLAG_ACTIONS={
    ORIGINAL_IDENTITY_PENDING_FLAG:"原PDF嵌入文本未见统一代码，身份待核；旁证匹配不能替代原件身份核查，需按严格流程取得并核对正确统一代码。",
    "DECLARED_AND_PHYSICAL_PAGES_DIFFER":"声明页与PDF物理页不一致；重新核页数，禁止将该候选直接登记",
    "ORIGINAL_TEXT_IDENTITY_OR_DOCUMENT_HINT_MISSING":"原件文本未找到预期名称/统一代码/文号之一；核主体与文书，禁止直接登记",
    "TEXT_MATCH_IS_NOT_SOURCE_PROOF":"已取得嵌入文本提示；无需重复技术定位，但核实际主体角色、来源及适用范围",
    "SCAN_OR_IMAGE_PDF_NEEDS_VISUAL_REVIEW":"扫描PDF无嵌入文本；本版不含OCR，须本人阅读实际页面",
    "PDF_PARSER_OR_TEXT_INSPECTION_REVIEW":"PDF解析或文本检查能力不足；核原件/本机解析",
    "SCREENSHOT_OR_IMAGE_NEEDS_VISUAL_REVIEW":"截图或图像为旁证；核实际页内容及是否覆盖需要的部分",
    "PRIOR_OR_TIMESTAMP_UNCERTAIN":"旧档或取得时间不明；保持旧档标识，不冒充同次查询",
    "NO_OPERATOR_DECLARED_ORIGINAL_PDF":"无经办人声明的官方原始PDF；如项目需要，按正常授权渠道取得",
    "DECLARED_PAGE_COVERAGE_PARTIAL":"声明页覆盖不足；明确局部范围或依法补齐所需页",
}
def grouped_manual(model):
    by={}
    matters={r["id"]:r for r in model["matters"]}
    for row in model["manual"]:
        key=(row["binding"],row["capture"])
        g=by.setdefault(key,dict(binding=row["binding"],capture=row["capture"],matter=row["matter"],
            subject=matters.get(row["matter"],{}).get("name","待核"),source=row["source"],doc_no=row["doc_no"],
            decision=row["decision"],declared_total=row.get("declared_total",""),coverage=row.get("coverage",""),
            flags=row.get("flags",""),state=row["state"],rows=0,registered=0,refs=[]))
        g["rows"]+=1
        if row["registered"]=="已登记待核":
            g["registered"]+=1
            refs=[e["id"] for e in model["evidence"] if e["matter"]==row["matter"] and e["sha"]==row["sha"] and e["path"]==row["path"]]
            g["refs"]+=refs
    return list(by.values())

def action_plan(model):
    # Concrete priority queue derived from the actual local workflow, not additional legal assumptions.
    out=[]
    def add(mid,category,priority,reference,state,next_step):
        out.append(dict(matter=mid,category=category,priority=priority,reference=reference,status=state,next=next_step))
    for m in model["matters"]:
        mid=m["id"]
        if m["review"]!="approved":
            add(mid,"拟查审核","1",m["subject"],m["review"],"先核主体、日期、拟查范围与权限；完成审批前不查询。")
            continue
        jobs=[job for job in model["sites"] if job["matter_id"]==mid]
        for job in jobs:
            state=job["queue_state"];step=job["step"];reason=job["site_pause_reason"]
            if state=="handed_off":continue
            if job["site_gate"] in ("HOLD_403","HOLD_521","HOLD_SOURCE") or reason in ("limited","denied"):
                add(mid,"站点暂停或不可用","1",job["site_name"],state+"/"+reason,"停止；保留失败记录，按官方渠道人工确认下一步，不绕过或重复重提。")
            else:
                add(mid,"分站执行","2",job["site_name"],state+"/"+step+((" / "+reason) if reason else ""),job["next"] or "按正常授权确认实际站点任务。")
        regs=[e for e in model["evidence"] if e["matter"]==mid and e["sha"]]
        for code,priority,task in [
            ("FAIL","1","已定位材料缺失或摘要/字节不符；排除引用、核对版本，再正常取得文件。"),
            ("UNKNOWN","2","定位原文件或核实本机绑定/登记一致性；不把未知认作没有记录。"),
            ("MATCH","3","本机副本/登记摘要已核一致；无需重复验同一hash，仍核实际文书内容、官方来源和法律范围。")]:
            group=[e["id"] for e in regs if e.get("technical")==code]
            if group:add(mid,"材料技术检查",priority,"、".join(group),code,task)
        if not regs and any(j["step"]=="handed_off" for j in jobs):
            add(mid,"材料缺口","1","—","UNKNOWN","队列已交还但无登记材料；先核断点与原始证据。")
    mechanical=model.get("mechanical",{})
    completed={(s["binding"],s["capture"]) for s in mechanical.get("summaries",[]) if s.get("binding") and s.get("valid_identity")}
    for g in model["manual_summary"]:
        if ORIGINAL_IDENTITY_PENDING_FLAG in g["flags"]:
            add(g["matter"],"原PDF身份待核","2",g["doc_no"] or "Excel 单篇候选","UNKNOWN",MANUAL_FLAG_ACTIONS[ORIGINAL_IDENTITY_PENDING_FLAG])
        if (g["binding"],g["capture"]) in completed:continue
        flaglist=[x for x in g["flags"].split("；") if x]
        todo=[MANUAL_FLAG_ACTIONS[x] for x in flaglist if x in MANUAL_FLAG_ACTIONS]
        if not todo:todo=["单篇范围与来源仍需人工核，不代表全站；完整材料索引见Excel。"]
        if g["registered"]<g["rows"]:todo.append("未登记部分先检查本机副本并明确决定是否登记。")
        refs="、".join(g["refs"]) or "Excel 单篇公开候选"
        add(g["matter"],"单篇文书","2",g["doc_no"] or refs,g["state"],"；".join(todo))
    field_todos={}
    for t in mechanical.get("todos",[]):
        field_todos.setdefault(t["matter"],[]).append(t)
    for mid,group in field_todos.items():
        conflicts=sum(t["action"]=="RESOLVE_CONFLICT" for t in group)
        add(mid,"字段核验待办","1" if conflicts else "2","Excel 字段人工待办",
            f"{len(group)}项（明确冲突{conflicts}项）","按专门字段待办表定位相应文书与页/字段；已MATCH不重复机械核验。")
    for g in model["commercial"]:
        add(g["matter"],"商业线索","2",g["binding"],g["state"],"商业线索独立待核；需要时通过有权的官方来源验证，不把空结果当查无。")
    return sorted(out,key=lambda x:(x["priority"],x["matter"],x["category"]))

def build_model(root,legacy,tasks,*,ocr=False):
    need(ocr is False,"PUBLIC_CORE_OCR_NOT_INCLUDED")
    sites=csv_rows(legacy/"site-status.csv")
    intake=csv_rows(legacy/"intake-review-index.csv")
    manual_cache={}
    ev=evidence_index(root,tasks,manual_cache)
    manual=manual_rows(root,tasks,manual_cache)
    base_evidence=csv_rows(legacy/"evidence.csv")
    # Cross-check that the exact existing CSV report and current registered items match.
    left=sorted((r["matter_id"],r["sha256"],r["size"]) for r in base_evidence if r["sha256"])
    right=sorted((r["matter"],str(r["sha"]),str(r["bytes"])) for r in ev if r["sha"])
    need(left==right,"EVIDENCE_EXPORT_MISMATCH")
    need({r["matter_id"] for r in sites}==set(tasks),"SITE_EXPORT_MISMATCH")
    need(all(r["review"]==tasks[r["matter_id"]]["status"] for r in sites),"REVIEW_EXPORT_MISMATCH")
    matters=[]
    for mid,t in tasks.items():
        s,m=t["subject"],t["matter"]
        h=next((x for x in reversed(t["history"]) if x.get("action") in ("approve","pause")),{})
        matters.append({"id":mid,"subject":s["subject_id"],"name":s["name"],"role":ROLE.get(s["role"],s["role"]),
            "parent":s["parent_id"] or "—","holding":s["holding_pct"]+"%" if s["holding_pct"] else "未知" if s["role"]=="subsidiary" else "不适用",
            "type":m["project_type"],"board":m["board"],"start":m["start_date"],"end":m["end_date"],"matter":m["matter"],
            "review":t["status"],"review_action":h.get("action","—"),"review_at":h.get("at","—"),
            "registered":len(t["evidence"]),"flags":"；".join(t["flags"]) or "—","conclusion":"未核"})
    # Legacy intake index may contain free-form review reason; do not embed it or source payloads.
    intake=[{k:r[k] for k in ("run","site","matter","local_bundle","observed_state","stored_attachments","local_consistency","conclusion")} for r in intake]
    model={"matters":matters,"sites":sites,"evidence":ev,"intake":intake,"commercial":commercial_index(root,tasks),"manual":manual,
            "generated_at":datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")}
    model["manual_summary"]=grouped_manual(model)
    from .technical_product import analyze_project
    model["mechanical"]=analyze_project(root,tasks,model["manual_summary"],ev,ocr=ocr)
    model["actions"]=action_plan(model)
    return model

def stats(model):
    matters=model["matters"]
    return {"subjects":len({r["subject"] for r in matters}),"matters":len(matters),
            "reviewed_plans":sum(r["review"]=="approved" for r in matters),
            "registrations":sum(r["registered"] for r in matters),
            "technical_digest_matched":sum(row["technical"]=="MATCH" for row in model["evidence"]),
            "technical_digest_failed":sum(row["technical"]=="FAIL" for row in model["evidence"]),
            "technical_digest_unknown":sum(bool(row["sha"]) and row["technical"]=="UNKNOWN" for row in model["evidence"]),
            "missing_matters":sum(not r["registered"] for r in matters),
            "site_rows":len(model["sites"]),"commercial_candidates":len(model["commercial"]),
            "operator_bundles":len(model["intake"]),"manual_single_rows":len(model["manual"]),"manual_documents":len({g["binding"] for g in model["manual_summary"]}),
            "manual_captures":len(model["manual_summary"]),"action_rows":len(model["actions"]),
            "content_technical_match":model["mechanical"]["counts"]["MATCH"],"content_technical_fail":model["mechanical"]["counts"]["FAIL"],
            "content_technical_unknown":model["mechanical"]["counts"]["UNKNOWN"],"mechanical_reviewed_groups":model["mechanical"]["reviewed"],
            "mechanical_skipped_groups":model["mechanical"]["skipped"],"verified":False}

def messages():
    return [("结论",WARNING),("保密",PRIVATE),("相对索引","所有位置均相对于原本机项目根，不是报告目录。仅摘要匹配不等于来源、主体或结果范围真实。"),
            ("登记状态","拟查审批与材料登记是流程状态；未取得、失败、拒绝、部分、空结果不得认定查无。技术MATCH仅指本机副本/清单/登记摘要一致，FAIL表示已定位的本机文件缺失或摘要/字节不符，UNKNOWN表示未定位或无法确认完整绑定；不是实际内容自动核验。"),
            ("商业与旁证","商业候选及人工录入旁证独立列示，不是官方核查结果。未复制原始响应或证据文件。"),
            ("历史说明","完整的原有拟查规则、审核及登记说明可在本机 workpaper.md / evidence.csv 核对。Office仅摘要，不复制自由文本说明或凭据。")]

MATTER_COLS=[("事项ID","id",13),("主体ID","subject",14),("主体名称","name",26),("角色","role",14),("所属ID","parent",14),("持股","holding",12),("项目类型","type",13),("板块","board",13),("期间开始","start",15),("期间结束","end",15),("拟查事项","matter",27),("拟查审核","review",14),("最近审核操作","review_action",16),("最近审核UTC","review_at",28),("登记数","registered",10),("拟查提示","flags",30),("核查结论","conclusion",12)]
SITE_COLS=[("站点ID","site",20),("站点","site_name",28),("入口门禁","site_gate",22),("事项ID","matter_id",13),("主体ID","subject_id",13),("主体名称","name",26),("拟查审核","review",14),("队列状态","queue_state",15),("查询断点","step",14),("暂停原因","site_pause_reason",20),("下一步","next",44),("登记材料数","evidence_registered",15),("结论","conclusion",25)]
EVIDENCE_COLS=[("材料索引ID","id",16),("事项ID","matter",13),("主体ID","subject",13),("登记文件名","name",32),("类型","kind",28),("项目相对索引","path",65),("文件字节","bytes",16),("登记摘要 SHA256","sha",68),("登记UTC","registered_at",30),("一致性状态","integrity",48),("单篇来源","source",55),("范围","scope",20),("文书页","pages",12),("技术摘要","technical",16),("结论","conclusion",12)]
INTAKE_COLS=[("交接ID","run",36),("站点","site",20),("事项ID","matter",13),("项目相对索引","local_bundle",62),("录入状态","observed_state",20),("附件数","stored_attachments",13),("一致性","local_consistency",32),("结论","conclusion",25)]
COMM_COLS=[("绑定ID","binding",36),("事项ID","matter",16),("供应商标识","provider",22),("商业检索状态","state",26),("候选数","count",14),("项目相对索引","path",62),("一致性/缺口","integrity",48),("分类","classification",31)]

MANUAL_COLS=[("绑定ID","binding",34),("采集ID","capture",34),("事项ID","matter",13),("单篇来源","source",68),("文号","doc_no",28),
    ("决定日期","decision",16),("范围","scope",20),("材料类型","type",42),("文书页","pages",13),("SHA256","sha",68),
    ("项目相对索引","path",70),("候选状态","state",34),("登记状态","registered",20),("声明文书总页","declared_total",16),("声明页覆盖","coverage",48),("具体待核旗标","flags",46),("结论","conclusion",12)]

ACTION_COLS=[("优先级（1先）","priority",13),("事项ID","matter",14),("待办类别","category",20),("对应索引/站点","reference",40),("当前状态","status",35),("明确下一步","next",90)]

TECH_COLS=[("事项ID","matter",14),("文书/采集引用","reference",32),("本次技术组ID","review_id",35),("范围","scope",16),("类别","kind",14),
 ("材料索引","evidence_refs",20),("检查字段","field",35),("机械状态","status",15),("理由","reason",60),
 ("代码","reason_code",48),("来源位置/置信","citation",85),("匹配依据","matched_basis",22),("候选计数","candidate_count",15)]
TODO_COLS=[("事项ID","matter",14),("字段","field",32),("动作","action",24),("实际原因","reason",70),("文书引用","references",48),("对应位置","scopes",80)]

def write_excel(path,model):
    from openpyxl import Workbook
    from openpyxl.styles import Font,PatternFill,Alignment,Border,Side
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.dimensions import ColumnDimension
    wb=Workbook();wb.remove(wb.active)
    line=Side(style="thin",color="DCE4EB")
    def tab(name,cols,rows):
        sh=wb.create_sheet(name)
        for j,(title,_,width) in enumerate(cols,1):
            cell=sh.cell(1,j,title);cell.data_type="s";cell.font=Font(name="Microsoft YaHei",size=10,bold=True,color="FFFFFF")
            cell.fill=PatternFill("solid",fgColor="204A64");cell.alignment=Alignment(vertical="center",wrap_text=True)
            sh.column_dimensions[get_column_letter(j)].width=width
        sh.row_dimensions[1].height=30
        for i,row in enumerate(rows,2):
            for j,(_,key,width) in enumerate(cols,1):
                value=excel_text(row.get(key,""))
                cell=sh.cell(i,j);cell.value=value;cell.data_type="s";cell.number_format="@"
                cell.font=Font(name="Microsoft YaHei",size=10,color="19334D")
                cell.alignment=Alignment(vertical="top",wrap_text=True)
                cell.fill=PatternFill("solid",fgColor="F0F5F8" if i%2==0 else "FFFFFF")
                cell.border=Border(bottom=line)
            sh.row_dimensions[i].height=36 if name in ("材料索引","分站待办","商业候选","录入旁证","说明") else 28
        sh.freeze_panes="A2";sh.auto_filter.ref=sh.dimensions
        sh.sheet_view.showGridLines=False
        sh.sheet_properties.pageSetUpPr.fitToPage=True
        sh.page_setup.orientation="landscape";sh.page_setup.paperSize=sh.PAPERSIZE_A4
        sh.page_setup.fitToWidth=1;sh.page_setup.fitToHeight=0
        sh.print_title_rows="1:1"
        return sh
    summary=[{"topic":a,"value":b} for a,b in messages()]
    summary+= [{"topic":"生成时间","value":model["generated_at"]}]
    summary += [{"topic":k,"value":v} for k,v in stats(model).items()]
    tab("说明",[("说明项","topic",30),("内容","value",100)],summary)
    tab("主体事项",MATTER_COLS,model["matters"])
    tab("分站待办",SITE_COLS,model["sites"])
    tab("材料索引",EVIDENCE_COLS,model["evidence"])
    tab("录入旁证",INTAKE_COLS,model["intake"])
    tab("商业候选",COMM_COLS,model["commercial"])
    tab("单篇公开候选",MANUAL_COLS,model["manual"])
    tab("下一步待办",ACTION_COLS,model["actions"])
    from .technical_product import field_label
    technical=[dict(r,field=field_label(r["field"])+" / "+r["field"]) for r in model["mechanical"]["checks"]]
    todo=[dict(r,field=field_label(r["field"])+" / "+r["field"]) for r in model["mechanical"]["todos"]]
    tab("技术字段核验",TECH_COLS,technical)
    tab("字段人工待办",TODO_COLS,todo)
    wb.properties.title="非诉网核助手｜待人工复核工作底稿"
    wb.properties.creator="非诉网核助手"
    wb.save(path)

def write_word(path,model):
    from docx import Document
    from docx.shared import Cm,Pt,RGBColor
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.enum.table import WD_TABLE_ALIGNMENT,WD_CELL_VERTICAL_ALIGNMENT
    doc=Document();sec=doc.sections[0]
    sec.page_width=Cm(21);sec.page_height=Cm(29.7)
    sec.top_margin=Cm(2);sec.bottom_margin=Cm(2);sec.left_margin=Cm(2);sec.right_margin=Cm(2)
    sec.header_distance=Cm(0.8);sec.footer_distance=Cm(0.8)
    for name,size,color,bold in [("Normal",10,"24384A",False),("Title",26,"204A64",True),("Heading 1",18,"204A64",True),("Heading 2",13,"204A64",True)]:
        style=doc.styles[name];style.font.name="Microsoft YaHei";style.font.size=Pt(size);style.font.bold=bold
        style.font.color.rgb=RGBColor.from_string(color)
        style.element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"),"Microsoft YaHei")
        style.paragraph_format.space_after=Pt(5)
    def p(text="",style=None,keep=False):
        para=doc.add_paragraph(clean(text),style=style)
        if keep:para.paragraph_format.keep_with_next=True
        return para
    def decorate_cell(cell,text,header=False,shade=False):
        para=cell.paragraphs[0];para.paragraph_format.space_after=Pt(3);para.paragraph_format.space_before=Pt(2)
        if header:para.paragraph_format.keep_with_next=True
        run=para.add_run(clean(text,1200));run.font.name="Microsoft YaHei";run.font.size=Pt(9);run.bold=header
        run._element.get_or_add_rPr().rFonts.set(qn("w:eastAsia"),"Microsoft YaHei")
        run.font.color.rgb=RGBColor.from_string("FFFFFF" if header else "24384A")
        if header or shade:
            shd=OxmlElement("w:shd");shd.set(qn("w:fill"),"204A64" if header else "F0F5F8")
            cell._tc.get_or_add_tcPr().append(shd)
        cell.vertical_alignment=WD_CELL_VERTICAL_ALIGNMENT.CENTER
    def table(head,rows,widths):
        tb=doc.add_table(rows=1,cols=len(head));tb.autofit=False;tb.alignment=WD_TABLE_ALIGNMENT.CENTER;tb.style="Table Grid"
        for col,w in zip(tb.columns,widths):col.width=Cm(w)
        for cell,w,txt in zip(tb.rows[0].cells,widths,head):cell.width=Cm(w);decorate_cell(cell,txt,header=True)
        prop=tb.rows[0]._tr.get_or_add_trPr();repeat=OxmlElement("w:tblHeader");repeat.set(qn("w:val"),"true");prop.append(repeat)
        prop.append(OxmlElement("w:cantSplit"))
        for i,row in enumerate(rows):
            rr=tb.add_row()
            # Prevent fragmenting short row bodies across pages; verbose details go to paragraphs.
            prop=rr._tr.get_or_add_trPr();prop.append(OxmlElement("w:cantSplit"))
            for cell,w,txt in zip(rr.cells,widths,row):
                cell.width=Cm(w);decorate_cell(cell,txt,shade=i%2==0)
                # Short tables should stay contiguous, while long tables may repeat their header.
                if len(rows)<=3 and i<len(rows)-1:
                    cell.paragraphs[0].paragraph_format.keep_with_next=True
        return tb
    header=sec.header.paragraphs[0];header.text="非诉网核助手 · 私有工作底稿";header.alignment=WD_ALIGN_PARAGRAPH.RIGHT
    footer=sec.footer.paragraphs[0];footer.alignment=WD_ALIGN_PARAGRAPH.CENTER
    footer.add_run("全部未核 / 待人工复核  ·  第 ")
    field=OxmlElement("w:fldSimple");field.set(qn("w:instr"),"PAGE");footer._p.append(field)
    footer.add_run(" 页")
    p("非诉网核助手","Title")
    p("网络核查工作底稿｜内部审阅稿","Heading 1")
    p("生成时间："+model["generated_at"])
    warning=p(WARNING);warning.runs[0].bold=True;warning.runs[0].font.color.rgb=RGBColor.from_string("9C392B")
    p(PRIVATE)
    st=stats(model)
    table(["本机流程概览","数量 / 状态"],[
        ("主体 / 事项",f"{st['subjects']} / {st['matters']}"),("拟查计划已审核",st["reviewed_plans"]),
        ("登记材料 / 未登记事项",f"{st['registrations']} / {st['missing_matters']}"),
        ("本机摘要 MATCH / FAIL / UNKNOWN",f"{st['technical_digest_matched']} / {st['technical_digest_failed']} / {st['technical_digest_unknown']}（仅已登记材料）"),
        ("分站 / 录入旁证 / 商业绑定",f"{st['site_rows']} / {st['operator_bundles']} / {st['commercial_candidates']}"),
        ("单篇文书 / 采集批次 / 材料索引",f"{st['manual_documents']} / {st['manual_captures']} / {st['manual_single_rows']}"),
        ("下一步分流",f"{st['action_rows']}项（含已摘要MATCH、不重复hash）"),
        ("本次技术检查点 MATCH / FAIL / UNKNOWN",f"{st['content_technical_match']} / {st['content_technical_fail']} / {st['content_technical_unknown']}"),
        ("技术核验已检查 / 未本次完成组",f"{st['mechanical_reviewed_groups']} / {st['mechanical_skipped_groups']}") ,
        ("结论","未核；均待人工复核")],[8.5,8.5])
    p("索引路径均相对原本机项目，不是报告目录。未复制证据原件或商业响应。完整审核说明见配套本机 Markdown/CSV。")
    doc.add_page_break()
    p("一、优先处理与已完成的技术工作","Heading 1")
    p("仅展示优先级1/2的前12项；完整分流及MATCH不重复技术核验清单见Excel“下一步待办”。")
    actions=[a for a in model["actions"] if a["priority"] in ("1","2")][:12]
    if actions:table(["优先级 / 事项","对应状态 / 索引","明确下一步"],[(a["priority"]+" / "+a["matter"],a["status"]+"；"+a["reference"],a["next"]) for a in actions],[3.1,5.0,8.9])
    else:p("未发现待办状态变更；仍应核实际来源与法律范围。")
    p("二、主体与拟查事项","Heading 1")
    table(["事项 / 主体ID","主体名称 / 角色","拟查期间、事项","状态 / 登记数"],[
        (r["id"]+" / "+r["subject"],r["name"]+" / "+r["role"],r["start"]+" 至 "+r["end"]+"；"+r["matter"],label(r["review"])+" / "+str(r["registered"]))
        for r in model["matters"]],[3,4.6,6,3.4])
    p("三、分站查询与待办","Heading 1")
    for r in model["matters"]:
        p(r["id"]+"｜"+r["name"]+" — "+r["matter"],"Heading 2")
        p(f'{r["type"]} · {r["board"]} · {r["start"]} 至 {r["end"]}；所属 {r["parent"]}；持股 {r["holding"]}。')
        p(f'拟查审核：{label(r["review"])}；最近审核操作：{label(r["review_action"])} / {r["review_at"]}；提示：{r["flags"]}。结论仍未核。')
        matches=[x for x in model["sites"] if x["matter_id"]==r["id"]]
        table(["站点 / 入口门禁","队列状态 / 断点","暂停原因及下一步"],[
            (x["site_name"]+" / "+label(x["site_gate"]),label(x["queue_state"])+" / "+label(x["step"]),(label(x["site_pause_reason"]) or "—")+"；"+x["next"])
            for x in matches],[5.1,4.4,7.5])
        ev_ids=[x["id"]+" "+x["kind"] for x in model["evidence"] if x["matter"]==r["id"]]
        p("材料索引："+"；".join(ev_ids)+"。")
    p("四、材料登记及缺口索引","Heading 1")
    p("下表为登记摘要。合成演练、结果清单、人工旁证不属于官方原件；归档摘要一致不能证实材料真实性。")
    for e in (x for x in model["evidence"] if x["sha"]):
        p(f'{e["id"]}｜{e["matter"]}｜{e["kind"]}',"Heading 2",keep=True)
        p("登记文件："+str(e["name"])+"；登记时间UTC："+str(e["registered_at"] or "—")+"；字节："+str(e["bytes"] or "—"),keep=True)
        p("本机相对索引："+str(e["path"]),keep=True)
        p("登记SHA256："+str(e["sha"] or "—"),keep=True)
        if e.get("source"):p("单篇来源与文号见文书汇总；本材料范围："+e["scope"]+"；实际文书页："+e["pages"],keep=True)
        p("技术摘要："+e["technical"]+"；一致性："+e["integrity"]+"；法律结论：未核。")
    missing=[x for x in model["evidence"] if not x["sha"]]
    if missing:
        p("未取得／未登记事项","Heading 2")
        table(["材料索引ID","事项 / 主体ID","缺口状态"],[(x["id"],x["matter"]+" / "+x["subject"],x["integrity"]) for x in missing],[3.3,4.4,9.3])
    p("五、人工录入旁证","Heading 1")
    if not model["intake"]:p("未发现录入旁证索引；不表示完成核查。")
    else:
        for x in model["intake"]:
            p(f'{x["matter"]}｜{x["site"]}｜{x["observed_state"]}｜附件数：{x["stored_attachments"]}；{x["local_consistency"]}')
            p("本机相对索引："+x["local_bundle"]+"；非官方原件。")
    p("六、商业候选（独立于官方证据）","Heading 1")
    if not model["commercial"]:p("无本机商业候选索引；不代表查无。")
    else:
        table(["事项 / 供应商","状态 / 候选数","一致性 / 分类"],[
            (x["matter"]+" / "+str(x["provider"]),label(x["state"])+" / "+str(x["count"]),x["integrity"]+"；"+x["classification"])
            for x in model["commercial"]],[5,4.5,7.5])
        for x in model["commercial"]:p("绑定："+x["binding"]+"；项目相对索引："+x["path"])
    p("七、未预置官网单篇公开文书汇总","Heading 1")
    p("只列单篇候选，截图、打印、清单和未登记候选不是官方原件或全站覆盖。")
    if not model["manual_summary"]:p("本机无此类型候选索引；不能认定查无。")
    for g in model["manual_summary"]:
        p(g["matter"]+"｜"+g["subject"]+"｜"+(g["doc_no"] or "文书待核"),"Heading 2",keep=True)
        p("单篇来源："+g["source"]+"；决定日期："+g["decision"]+"；声明文书总页："+str(g["declared_total"] or "未知")+"；范围仅单篇，非全站。",keep=True)
        p("声明覆盖："+(g["coverage"] or "未知")+"；候选记录 "+str(g["rows"])+" 项（含清单），已登记 "+str(g["registered"])+" 项；官方原始字节未证明。",keep=True)
        p("对应材料索引："+("、".join(g["refs"]) or "Excel 单篇公开候选待核")+"。逐页相对路径与SHA仅在材料索引/Excel保存，不重复列示。",keep=True)
        current=next((t for t in model["mechanical"]["summaries"] if t.get("binding")==g["binding"] and t.get("capture")==g["capture"] and t.get("valid_identity")),None)
        if ORIGINAL_IDENTITY_PENDING_FLAG in g["flags"]:
            p("原PDF统一代码身份待核："+MANUAL_FLAG_ACTIONS[ORIGINAL_IDENTITY_PENDING_FLAG])
        if current:
            p("候选登记状态："+g["state"]+"；本次字段机械核验见技术组及具体待办，不再按历史旗标重复要求核同一字段。结论未核。")
        else:
            p("当前状态："+g["state"]+"；缺口："+"；".join(MANUAL_FLAG_ACTIONS.get(x,x) for x in g["flags"].split("；") if x)+"；结论未核。")
    p("八、本次字段级机械核验","Heading 1")
    from .technical_product import field_label
    p("仅检查同一项目受绑定本机文件的机械字段；MATCH无需重复技术检查，FAIL/UNKNOWN保留明确原因。"+"本版仅有嵌入文本核验，扫描件须本人阅读。")
    if not model["mechanical"]["summaries"]:p("当前无可供本次字段级核验的已绑定文书或登记PDF/图像；不能认定查无。")
    for n,summary in enumerate(model["mechanical"]["summaries"],1):
        reference=("采集 "+summary["capture"][:8]) if summary.get("capture") else summary["reference"]
        p(f'{summary["matter"]}｜技术组{n}（{reference}）｜MATCH {summary["MATCH"]} / FAIL {summary["FAIL"]} / UNKNOWN {summary["UNKNOWN"]}',"Heading 2",keep=True)
        semantic=[x for x in model["mechanical"]["document_checks"] if x["review_id"]==summary["review_id"]]
        matches=[field_label(x["field"]) for x in semantic if x["status"]=="MATCH"]
        unresolved=[x for x in semantic if x["status"]!="MATCH"]
        if matches:p("已机械匹配（不重复定位对应字段）："+"、".join(dict.fromkeys(matches))+"。")
        if unresolved:table(["仍未机械核准的字段","机械状态","原因"],[(field_label(x["field"]),x["status"],x["reason"]) for x in unresolved],[4.2,3.2,9.6])
        if not semantic:p("绑定或文件检查未能生成文书字段结果；详见Excel技术字段核验。")
    p("需人工的具体字段与位置已按同类原因合并，不在Word逐页重复；完整技术引用与待办见Excel“技术字段核验”“字段人工待办”。")
    p("复核提示","Heading 1")
    for a,b in messages()[2:]:p(a+"："+b)
    doc.core_properties.title="非诉网核助手｜待人工复核工作底稿"
    doc.core_properties.author="非诉网核助手"
    doc.save(path)

def export(root,out,formats,*,ocr=False):
    need(ocr is False,"PUBLIC_CORE_OCR_NOT_INCLUDED")
    root=mcp_adapter.path_check(root,directory=True)
    # bridge records the strict canonical spelling. Validate both before and after
    # resolution; never use case-folded equality as evidence of identity.
    canonical=root.resolve(strict=True)
    need(root.samefile(canonical),"PROJECT_IDENTITY")
    root=mcp_adapter.path_check(canonical,directory=True)
    out=Path(out)
    need(out.is_absolute() and not out.exists() and not out.is_symlink(),"NEW_LOCAL_OUTPUT_REQUIRED")
    mcp_adapter.path_check(out,directory=True,optional=True)
    need(root not in out.resolve().parents and out.resolve() not in root.parents,"OUTPUT_PROJECT_SEPARATE")
    for dep in (["docx"] if "word" in formats else [])+(["openpyxl"] if "excel" in formats else []):
        need(importlib.util.find_spec(dep) is not None,"OPTIONAL_DEPENDENCY_UNAVAILABLE_"+dep)
    before=db_signature(root);tasks=workflow.snapshot(root)
    with tempfile.TemporaryDirectory(prefix=".lzt-office-",dir=out.parent) as td:
        staging=Path(td)/"report"
        rc,data=bridge.export_project(NS(root=root,out=staging))
        need(rc==0 and data.get("verified") is False,"LEGACY_EXPORT_FAILED")
        model=build_model(root,staging,tasks,ocr=ocr)
        need(db_signature(root)==before,"LEDGER_CHANGED_DURING_EXPORT")
        if "word" in formats:write_word(staging/WORD_NAME,model)
        if "excel" in formats:write_excel(staging/EXCEL_NAME,model)
        need(db_signature(root)==before,"LEDGER_CHANGED_DURING_EXPORT")
        technical_snapshot={"verified":False,"legal_conclusion":None,"official_origin_verified":False,"full_site_coverage":False,
            "generated_at":model["generated_at"],"counts":model["mechanical"]["counts"],"reviewed_groups":model["mechanical"]["reviewed"],
            "skipped_groups":model["mechanical"]["skipped"],"ocr":model["mechanical"]["ocr"],"reports":model["mechanical"]["reports"],
            "grouped_human_todos":model["mechanical"]["todos"],
            "notice":"本次实时机械检查报告（默认无实际提取文字值），仅本机核对；不得作为以后项目的自动可信输入。"}
        (staging/"technical-live-report.json").write_text(json.dumps(technical_snapshot,ensure_ascii=False,indent=2,allow_nan=False)+"\n",encoding="utf8")
        files={p.name:workflow.fingerprint(p)["sha256"] for p in sorted(staging.iterdir()) if p.is_file()}
        manifest={"status":"EXPORTED_PENDING_HUMAN_REVIEW","verified":False,"legal_conclusion":None,"summary":stats(model),
                  "generated_at":model["generated_at"],"files_sha256":files,
                  "note":"仅本机输出摘要；不证明官方真实性、完整性或查无。任何文件变化须人工复核。"}
        (staging/"office-export-manifest.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+"\n",encoding="utf8")
        need(not out.exists() and not out.is_symlink(),"NEW_LOCAL_OUTPUT_REQUIRED")
        os.rename(staging,out)
    return {"state":"EXPORTED_PENDING_HUMAN_REVIEW","verified":False,"summary":stats(model),"formats":list(formats)}

def main(argv=None):
    p=argparse.ArgumentParser(prog="office-export",allow_abbrev=False)
    p.add_argument("project",type=Path);p.add_argument("output",type=Path)
    p.add_argument("--format",choices=("both","word","excel"),default="both")
    p.add_argument("--confirm",action="store_true")
    p.add_argument("--ocr",action="store_true",help="This edition excludes OCR; explicit request is refused")
    a=p.parse_args(argv)
    if a.ocr:
        print("PUBLIC_CORE_OCR_NOT_INCLUDED",file=sys.stderr);return 2
    if not a.confirm:
        print("OPERATOR_CONFIRMATION_REQUIRED",file=sys.stderr);return 3
    try:
        formats=("word","excel") if a.format=="both" else (a.format,)
        result=export(a.project,a.output,formats,ocr=a.ocr)
        print(json.dumps(result,ensure_ascii=False));return 0
    except ExportError as e:print(str(e),file=sys.stderr);return 2
    except Exception:
        print("OFFICE_EXPORT_FAILED: 核对本机项目、输出新目录、文件完整性及可选依赖；未确认报告。",file=sys.stderr);return 2
if __name__=="__main__":sys.exit(main())
