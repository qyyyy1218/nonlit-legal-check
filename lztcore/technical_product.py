"""Live, bounded review of project-bound local evidence for the Office report.
No saved report is trusted or imported. No source bytes or literal extracted values exported.
"""
from __future__ import annotations
from collections import defaultdict
from pathlib import Path
import re,time
from . import technical_review as tech, mcp_adapter

FIELD_CN={"original_identity_pending":"原PDF统一代码身份待核","binding_integrity":"预期与候选绑定","current_plan_approval":"现行拟查审核",
    "manifest_ledger_registration":"候选清单登记","ledger_registration":"附件登记","local_sha256":"本机文件摘要",
    "physical_pages":"文件物理页数","file_kind":"文件容器与声明类别","content_extraction":"嵌入文本提取",
    "subject_name":"实际标注主体名称","entity_identifier":"实际标注统一代码","category":"文书类别",
    "document_no":"实际标注文号","decision_date":"实际标注决定日期","publication_date":"实际标注公示日期",
    "decision_period":"决定日期是否落入期间","subject_identity_technical":"名称与代码组合匹配",
    "declared_original_pdf":"原始PDF声明与容器","document_declared_coverage":"声明文书页覆盖",
    "expected_document_binding":"独立预期字段绑定","source_origin_authorization_coverage":"官方出处/授权/覆盖范围",
    "legal_significance":"法律适用、实际履行/重大性"}

REASON_CN={
 "ORIGINAL_EMBEDDED_USCC_NOT_FOUND_CANDIDATE_ONLY":"原PDF嵌入文本未见统一代码，身份待核；需严格原件核查，不得以旁证代替。",
 "SUPPORTING_ID_NOT_ORIGINAL_ID":"旁证匹配统一代码，不代表原PDF含正确代码；原件身份待核。",
 "ORIGINAL_IDENTITY_REQUIRES_HUMAN_REVIEW":"原PDF身份尚待人工核实，旁证不能替代原件统一代码。",
 "EXPLICIT_FIELD_MATCH":"实际明确标注字段与独立预期机械匹配",
 "EXPLICIT_FIELD_CONTRADICTS_EXPECTED":"PDF明确标注字段与独立预期冲突；不得直接采用",
 "LABELED_FIELD_NOT_EXTRACTED":"未提取到明确标注字段；需从源文书核对",
 "EXPECTED_VALUE_MENTIONED_BUT_NOT_LABELED":"仅检测到值的提及，未能确认其为该字段",
 "CONFLICTING_LABELED_FIELDS_REVIEW":"多个标注字段值冲突；需核对正确文书位置",
 "MALFORMED_LABELED_FIELD_REVIEW":"字段格式不清或损坏；需核原文",
 "NO_INDEPENDENT_EXPECTED_FIELD":"缺独立预期；补合法来源后核对",
 "ONLY_LOW_CONFIDENCE_OCR_FIELD":"仅低置信OCR识别；需查看原图",
 "OCR_CONTRADICTION_REVIEW":"OCR与预期冲突线索；不是已确认错值，需核原图",
 "LABELED_FIELD_HAS_EXTRA_CONTEXT_OR_NAME_VARIANT":"名称或文号含其他上下文/别名，需核主体与字段范围",
 "NO_READABLE_TEXT_NOT_ZERO_RESULT":"未提取可读文本；可选本机OCR或人工阅读，不是零结果",
 "PARTIAL_CONTENT_EXTRACTION_REVIEW":"仅部分文本可提取；核缺页/缺失文字",
 "TEXT_OR_LOCAL_OCR_EXTRACTED_NOT_SEMANTIC_PROOF":"已提取文字；字段语义以独立检查为准",
 "ONLY_SCREENSHOTS_OR_OTHER_SUPPORT_NOT_ORIGINAL":"只有截图或支持材料；如需原始PDF应正常授权取得",
 "DECLARED_ORIGINAL_PDF_CONTAINER_OR_PAGE_COUNT_NOT_RECONCILED":"PDF容器或页数未核一致；核实际原件",
 "OFFICIAL_BYTES_ORIGIN_LIVE_SITE_COVERAGE_AND_AUTHORITY_NOT_AUTOMATED":"核官方来源、身份授权、原始字节与实际查询覆盖；不能由本机哈希/OCR替代",
 "NO_AUTOMATED_MATERIALITY_OR_LEGAL_CONCLUSION":"经办律师判断条款适用、重大性、履行整改和法律结论",
 "EXTRACTED_DECISION_DATE_IN_APPROVED_PERIOD":"已提取决定日期且落在项目核准期间；不是执行日期",
 "EXTRACTED_DECISION_DATE_OUTSIDE_PERIOD":"已提取决定日期超出拟查期间；核是否需另列项目范围",
 "DECISION_DATE_AMBIGUOUS_OR_NOT_EXTRACTED":"决定日期无法确认；不得用公示日或其他日期代替",
 "OCR_DATE_OUTSIDE_PERIOD_REVIEW":"OCR日期可能超期；需核原文",
 "MALFORMED_DECISION_DATE_REVIEW":"决定日期格式异常；需核原文",
 "NAME_AND_UNIQUE_CODE_BOTH_TECHNICALLY_MATCH":"名称及独立统一代码均机械匹配，并不证明法律身份",
 "NAME_OR_CODE_CONTRADICTS_EXPECTED":"实际明确名称或代码与独立预期冲突",
 "NAME_AND_CODE_NOT_BOTH_VERIFIED":"名称和代码至少一项未机械核实",
 "FILE_BYTES_MATCH_PINNED_SHA256":"本机字节与固定摘要一致",
 "REGISTERED_FILENAME_SIZE_SHA_MATCH":"文件名、字节数和登记摘要一致",
 "CANDIDATE_NOT_YET_REGISTERED":"候选尚未登记；确认是否需登记",
 "REGISTERED_NAME_HASH_OR_CAPTURE_DIFFERS":"登记文件名/摘要或采集批次不一致；不可直接引用",
 "FILE_NOT_MATCHED_TO_PINNED_LEDGER_SHA256":"选定文件与登记摘要不一致，未读取其实际内容",
 "SELECTED_FILE_NOT_REGISTERED_FOR_MATTER":"未匹配该事项登记文件；不自动提取",
 "PHYSICAL_COUNT_MATCHES_DECLARED_SPAN":"实际物理页数与声明页段相符",
 "PHYSICAL_COUNT_DIFFERS_FROM_DECLARED_SPAN":"实际与声明页数不符；核原件范围",
 "PHYSICAL_COUNT_EXTRACTED_NO_INDEPENDENT_EXPECTED":"已读取物理页数，无独立预期页数",
 "PAGE_COUNT_NOT_READ":"无法读取物理页数",
 "PDF_CONTAINER_COMPATIBLE_WITH_DECLARED_KIND_NOT_SOURCE_PROOF":"PDF容器与声明类别一致，不能证明官方原始字节",
 "SCREENSHOT_CONTAINER_COMPATIBLE_NOT_ORIGINAL":"截图容器与声明一致，非官方原件",
 "NO_INDEPENDENT_SOURCE_KIND_OR_OTHER_SUPPORT":"材料类别无独立预期或属其他支持材料",
 "DECLARED_PAGE_RANGES_AND_PHYSICAL_COUNTS_NOT_OFFICIAL_COMPLETENESS":"仅对声明页段/本机物理页数进行检查，不证明官网完整性",
 "ONLY_PROJECT_SUBJECT_AND_PERIOD_AVAILABLE":"仅有项目主体和期间；其余字段需独立预期",
 "OPERATOR_DECLARED_ORIGINAL_PDF_CONTAINER_ONLY":"存在经办人声明PDF且容器检查一致，未验证官方原始字节",
}

def field_label(code):return FIELD_CN.get(code,code)
def reason_label(code):return REASON_CN.get(code,code)

def citations(check):
    # Whitelist only non-literal coordinates and confidence. Never export raw OCR fields.
    out=[]
    for c in check.get("citations",[])[:30]:
        if not isinstance(c,dict):continue
        fid=c.get("file_id","?")
        p=c.get("physical_page");line=c.get("line");doc=c.get("document_page")
        basis=c.get("basis","")
        out.append(f"{fid}/物理页{p}/文书页{doc}/行{line} {basis} 置信={c.get('confidence','')}")
    return "；".join(out)

def analyze_project(root,tasks,manual_summary,evidence,*,ocr=False):
    if ocr is not False:raise ValueError("PUBLIC_CORE_OCR_NOT_INCLUDED")
    reports=[];start=time.monotonic();budget=90;ocr_remaining=540;baseline_remaining=90
    e_by_sha=defaultdict(list)
    for x in evidence:
        if x.get("sha"):e_by_sha[(x["matter"],x["sha"])].append(x["id"])
    groups=[]
    for g in manual_summary:
        groups.append({"kind":"manual","matter":g["matter"],"ref":g["doc_no"] or g["binding"],"binding":g["binding"],"capture":g["capture"]})
    # Only already pinned/registered same-run files, not arbitrary folders or manual single-docs again.
    selected=defaultdict(list)
    for e in evidence:
        path=e.get("path","");mid=e["matter"]
        if e.get("technical")=="MATCH" and path.startswith("_handoffs/") and Path(path).suffix.lower() in (".pdf",".png",".jpg",".jpeg"):
            if tasks[mid]["subject"]["role"] in ("issuer","subsidiary") and tasks[mid]["status"]=="approved":
                selected[mid].append(root/path)
    for mid,paths in sorted(selected.items()):
        for i in range(0,len(paths),20):
            group=paths[i:i+20]
            groups.append({"kind":"ledger","matter":mid,"ref":"已登记同次归档组 "+str(i//20+1),"selected":group})
    checks=[];todos=[];summaries=[];document_checks=[];reviewed=0;skipped=0
    for g in groups:
        remaining=int(baseline_remaining if ocr else budget-(time.monotonic()-start))
        group_ocr=bool(ocr and ocr_remaining>=10)
        ref=g["ref"]+("（采集 "+g["capture"][:8]+"）" if g.get("capture") else "");mid=g["matter"]
        review_id=g.get("capture") or mid+"/"+g["ref"]
        if remaining<10:
            skipped+=1
            todos.append(dict(matter=mid,scope="本次未取证",field="content_extraction",action="HUMAN_REVIEW_NEEDED",reason="本次技术核验时间上限；可单独运行字段核验",reference=ref))
            continue
        try:
            timeout=max(10,min(180,ocr_remaining)) if group_ocr else max(10,min(20,remaining))
            group_start=time.monotonic()
            if g["kind"]=="manual":
                r=tech.review_manual(root,g["binding"],g["capture"],ocr=group_ocr,max_ocr_pages=4,timeout=timeout,show_values=False)
                expected_mode="manual_public_single"
            else:
                r=tech.review_ledger(root,mid,g["selected"],ocr=group_ocr,max_ocr_pages=4,timeout=timeout,show_values=False)
                expected_mode="selected_ledger_evidence"
            elapsed=time.monotonic()-group_start
            if group_ocr:ocr_remaining=max(0,ocr_remaining-elapsed)
            else:baseline_remaining=max(0,baseline_remaining-elapsed)
            if not (r.get("schema")==tech.VERSION and r.get("mode")==expected_mode and r.get("verified") is False
                    and r.get("legal_conclusion") is None and r.get("official_origin_verified") is False and r.get("full_site_coverage") is False):
                raise ValueError("REPORT_SCHEMA")
            if "matter_id" in r:
                actual=r["matter_id"]
                if actual not in tasks or (mid!="待核" and actual!=mid):raise ValueError("REPORT_MATTER")
                if r["review_revision"]!=mcp_adapter.task(root,actual)["revision"]:raise ValueError("STALE_REPORT")
                if g["kind"]=="manual" and (r.get("binding_id")!=g["binding"] or r.get("capture_id")!=g["capture"]):
                    raise ValueError("REPORT_BINDING")
                mid=actual
            else:
                if not any(x.get("field")=="binding_integrity" and x.get("status")=="FAIL" for x in r["binding_checks"]):raise ValueError("REPORT_UNBOUND")
            local=[];local_documents=[];file_lookup={f["file_id"]:f for f in r.get("files",[])}
            def one(scope,check,kind):
                field=check["field"];status=check["status"]
                if status not in ("MATCH","FAIL","UNKNOWN"):raise ValueError("REPORT_STATUS")
                f=file_lookup.get(scope,{})
                eids=e_by_sha.get((mid,f.get("file_sha256")),[])
                row=dict(matter=mid,reference=ref,review_id=review_id,scope=scope,kind=kind,evidence_refs="、".join(eids),field=field,
                    status=status,reason=reason_label(check["reason"]),reason_code=check["reason"],citation=citations(check),
                    matched_basis=check.get("matched_basis",""),candidate_count=check.get("candidate_count",""))
                local.append(row)
                if kind=="document":local_documents.append(row)
            for check in r.get("binding_checks",[]):one("binding",check,"binding")
            for file in r.get("files",[]):
                for check in file["checks"]:one(file["file_id"],check,"file")
            for doc in r.get("documents",[]):
                for check in doc["checks"]:one(doc["document_id"],check,"document")
            counts={s:sum(x["status"]==s for x in local) for s in ("MATCH","FAIL","UNKNOWN")}
            if counts!=r["technical_counts"]:raise ValueError("REPORT_COUNT")
            checks.extend(local);document_checks.extend(local_documents);reviewed+=1
            reports.append(dict(review_id=review_id,matter=mid,reference=ref,report=r))
            summaries.append(dict(matter=mid,reference=ref,review_id=review_id,kind=g["kind"],binding=g.get("binding",""),capture=g.get("capture",""),
                                  **counts,valid_identity="matter_id" in r,original_identity_pending=r.get("original_identity_pending") is True,ocr=group_ocr))
            for todo in r["human_todos"]:
                todos.append(dict(matter=mid,scope=todo["scope"],field=todo["field"],action=todo["action"],
                                  reason=reason_label(todo["reason"]),reference=ref))
        except Exception:
            skipped+=1
            todos.append(dict(matter=mid,scope="核验失败",field="binding_integrity",action="HUMAN_REVIEW_NEEDED",
                              reason="本次技术报告未能安全绑定或读取；需核对当前审批/原件",reference=ref))
    # Merge repeated per-page TODO with identical field, reason and action within same matter.
    # External source/legal work is grouped by matter, not per screenshot.
    combined={}
    for t in todos:
        key=(t["matter"],t["field"],t["action"],t["reason"])
        row=combined.setdefault(key,dict(matter=t["matter"],field=t["field"],action=t["action"],reason=t["reason"],references=[],scopes=[]))
        if t["reference"] not in row["references"]:row["references"].append(t["reference"])
        scope=t["reference"]+":"+t["scope"]
        if scope not in row["scopes"]:row["scopes"].append(scope)
    for x in combined.values():
        x["references"]="；".join(x["references"]);x["scopes"]="；".join(x["scopes"])
    return dict(checks=checks,todos=list(combined.values()),summaries=summaries,document_checks=document_checks,reports=reports,
                counts={st:sum(c["status"]==st for c in checks) for st in ("MATCH","FAIL","UNKNOWN")},
                reviewed=reviewed,skipped=skipped,ocr=ocr,verified=False)
