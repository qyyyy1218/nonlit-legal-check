"""Read one explicitly selected PDF and offer narrowly anchored observed fields.
No expected document values, OCR, browser, credential handling, registration or legal result.
"""
from pathlib import Path
import re
from . import technical_review as tr, proof, manual_public as mp

FIELDS={"name":"subject_name","entity_identifier":"entity_identifier","document_no":"document_no",
        "decision_date":"decision_date","category":"category"}
HUMAN_LABELS={"name":"实际主体名称","entity_identifier":"实际统一社会信用代码",
              "document_no":"实际文号","decision_date":"实际决定日期","category":"实际文书类别"}
CATEGORIES={"行政处罚","行政许可","行政强制","行政强制执行"}
CATEGORY_LABELS={"文书类别","行政决定类型","决定类别","Document Category","Category"}
REASONS={"NO_LITERAL_ANCHOR":"无明确同一行字段标签或文书标题",
         "CONFLICTING_ANCHORS":"发现多个不同实际值",
         "AMBIGUOUS_OR_UNSUPPORTED_FIELD":"字段值不明确或不符合保守格式",
         "CONFLICT_ELSEWHERE_IN_DOCUMENT":"本PDF另一字段存在冲突",
         "TEXT_UNAVAILABLE_PARTIAL_OR_LIMIT":"嵌入文本缺失、解析不完整或超限",
         "LITERAL_DRAFT_ONLY":"仅实际文字草稿"}
MAX_BYTES=32*1024**2
MAX_DRAFT_PAGES=50
NOTICE="仅选定PDF的机械字段草稿；不证明身份、来源、法律结论或文书全量。未提取的字段请手工核对填写。"
# Conservative obvious extra fields and sensitive labels; never output rejected lines.
EXTRA=re.compile(r"(?i)(?:统一社会信用代码|统一信用代码|社会信用代码|身份证号?|法定代表人|联系电话|住所|地址|行政处罚决定书文号|决定日期|公示日期|密码|口令|密钥|令牌|验证码|authorization|password|api[-_ ]?key|access[-_ ]?token|cookie|sessionid|credential)\s*[:：=]")
SECRET_SHAPE=re.compile(r"(?i)(?:\bbearer\s+[A-Za-z0-9_.-]+|(?:^|[^A-Za-z0-9])(?:sk[-_](?:proj[-_])?[A-Za-z0-9_-]{8,}|AKIA[A-Z0-9]{16}|eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}))")
NAME_FORMAT=re.compile(r"[\u3400-\u9fffA-Za-z0-9·・&.,（）()\-\s]{2,128}\Z")
CN_ENTITY_SUFFIX=re.compile(r"(?:有限公司|股份公司|公司|合伙企业(?:（(?:有限合伙|普通合伙)）|\((?:有限合伙|普通合伙)\))?|企业|分公司|集团|厂|银行|研究院|研究所|合作社|中心|服务部|协会|事务所|办事处|商行)$")
EN_ENTITY_SUFFIX=re.compile(r"(?:\b(?:Company|Co\.?|Corporation|Corp\.?|Ltd\.?|Limited|LLC|Inc\.?|Entity|Enterprise|Bank|Institute))$",re.I)
DOC_FORMAT=re.compile(r"[\u3400-\u9fffA-Za-z0-9·・.\-_/（）()〔〕\[\]【】 ]{2,96}\Z")

class DraftRefused(ValueError):pass

def need(ok,reason):
    if not ok:raise DraftRefused(reason)

def selected_pin(raw):
    try:
        path=mp.selected_file(str(raw))
        size=path.stat().st_size
        need(path.suffix.lower()==".pdf" and 0<size<=MAX_BYTES,"DRAFT_PDF_SIZE_OR_TYPE")
        sha=proof.read(path,size)
        with path.open("rb") as f:
            head=f.read(8);f.seek(max(0,size-2048));tail=f.read()
        need(head.startswith(b"%PDF-") and tail.rstrip().endswith(b"%%EOF"),"DRAFT_PDF_INCOMPLETE")
        need(proof.read(path,size)==sha,"DRAFT_SOURCE_CHANGED")
    except DraftRefused:raise
    except Exception:raise DraftRefused("DRAFT_LOCAL_PDF_UNAVAILABLE") from None
    return {"path":str(path),"bytes":size,"sha256":sha}

def verify_pin(pin):
    try:
        path=mp.selected_file(pin["path"])
        need(path.suffix.lower()==".pdf" and path.stat().st_size==pin["bytes"] and proof.read(path,pin["bytes"])==pin["sha256"],"DRAFT_SOURCE_CHANGED")
    except DraftRefused:raise
    except Exception:raise DraftRefused("DRAFT_SOURCE_CHANGED") from None

def label_map():
    mapped={}
    for key,source in FIELDS.items():
        tokens=tr.ROLE_LABELS[source] if key!="category" else CATEGORY_LABELS
        for token in tokens:mapped[tr.norm(token)]=key
    return mapped

def format_value(field,raw,allow_demo):
    # Do not reproduce unrelated sensitive line fragments or continue into another field.
    v=raw.strip()
    if not v or len(v)>128 or not v.isprintable() or EXTRA.search(v) or SECRET_SHAPE.search(v) or any(x in v for x in ("：",":","=","@","\n","\r","\t")):
        return None
    if field=="name":
        if not NAME_FORMAT.fullmatch(v):return None
        if not (CN_ENTITY_SUFFIX.search(v) or EN_ENTITY_SUFFIX.search(v)):return None
        return v
    if field=="entity_identifier":
        try:
            if allow_demo and re.fullmatch(r"DEMO-[A-Za-z0-9_-]{1,64}",v):
                proof.check_identifier(v,"demo.example")
            else:proof.check_identifier(v,"public.gov.cn")
        except Exception:return None
        return v
    if field=="document_no":
        if re.fullmatch(r"(?:1[3-9][0-9]{9}|[0-9]{15}|[0-9]{17}[0-9Xx])",v) or re.search(r"(?:身份证号?|联系电话|手机号)",v):
            return None
        return v if DOC_FORMAT.fullmatch(v) and re.search(r"[0-9]",v) else None
    if field=="decision_date":return tr.norm_date(v)
    if field=="category":return v if v in CATEGORIES else None
    return None

def anchor_line(line,labels):
    """Only literal same-line explicit label, never preceding/following text."""
    raw=line.strip()
    if not raw:return None
    # Full-width colon accepted without NFKC substitution of the actual value.
    pieces=re.split(r"[:：]",raw,maxsplit=1)
    if len(pieces)==2:
        field=labels.get(tr.norm(pieces[0]))
        if field:return field,pieces[1],"EXPLICIT_SAME_LINE_LABEL"
    elif tr.norm(raw) in labels:
        return labels[tr.norm(raw)],"","EMPTY_LABEL"
    # Whitespace-separated English/Chinese labels only by explicit full label prefix.
    for field,source in FIELDS.items():
        tokens=tr.ROLE_LABELS[source] if field!="category" else CATEGORY_LABELS
        for token in sorted(tokens,key=len,reverse=True):
            m=re.fullmatch(re.escape(token)+r"\s+(.+)",raw,re.IGNORECASE)
            if m:return field,m.group(1),"EXPLICIT_SAME_LINE_LABEL"
    return None

def draft_fields(lines,allow_demo=False):
    labels=label_map();found={k:[] for k in FIELDS}
    for l in lines:
        if l.get("basis")!="PDF_EMBEDDED_TEXT":continue
        line=l.get("text")
        if not isinstance(line,str):continue
        a=anchor_line(line,labels)
        if a:
            key,val,method=a;v=format_value(key,val,allow_demo)
            found[key].append((v,l["physical_page"],l["line"],method))
        # Exact recognized document-title anchor only near document start.
        heading=tr.heading_category({"text":line}) if l["physical_page"]==1 and l["line"]<=8 else None
        if heading in CATEGORIES:found["category"].append((heading,l["physical_page"],l["line"],"EXACT_DOCUMENT_TITLE"))
    results={}
    for k,values in found.items():
        unique={v[0] for v in values if v[0] is not None}
        if not values:results[k]={"reason":"NO_LITERAL_ANCHOR"}
        elif len(unique)>1:results[k]={"reason":"CONFLICTING_ANCHORS"}
        elif any(v[0] is None for v in values):results[k]={"reason":"AMBIGUOUS_OR_UNSUPPORTED_FIELD"}
        elif len(unique)==1:
            v,p,l,m=values[0]
            results[k]={"reason":"LITERAL_DRAFT_ONLY","value":v,"page":p,"line":l,"method":m}
        else:results[k]={"reason":"NO_LITERAL_ANCHOR"}
    # A PDF with two competing identities/documents must not yield a composite draft.
    if any(results[k]["reason"]=="CONFLICTING_ANCHORS" for k in FIELDS):
        for k in FIELDS:
            if "value" in results[k]:results[k]={"reason":"CONFLICT_ELSEWHERE_IN_DOCUMENT"}
    return results

def extract(raw,*,allow_demo=False):
    """No independent expected values accepted. Result is local memory only."""
    pin=selected_pin(raw)
    # Reuse the existing confined technical-review extractor. The explicitly selected
    # PDF's own parent is only the containment root for this one pinned file; no scan.
    entry={"file_id":"observed-draft","path":pin["path"],"bytes":pin["bytes"],"sha256":pin["sha256"]}
    extraction,state=tr.extract_batch(Path(pin["path"]).parent,[entry],False,0,20)
    verify_pin(pin)
    r=extraction.get("observed-draft",{})
    pages=r.get("physical_pages")
    if state!="OK" or r.get("state")!="PDF_TEXT_ATTEMPTED" or r.get("extraction_issues") or type(pages) is not int or not 1<=pages<=MAX_DRAFT_PAGES:
        fields={k:{"reason":"TEXT_UNAVAILABLE_PARTIAL_OR_LIMIT"} for k in FIELDS}
    else:
        lines=r.get("lines",[])
        if not lines or any(l.get("basis")!="PDF_EMBEDDED_TEXT" for l in lines):
            fields={k:{"reason":"TEXT_UNAVAILABLE_PARTIAL_OR_LIMIT"} for k in FIELDS}
        else:fields=draft_fields(lines,allow_demo=allow_demo)
    return {"pin":pin,"physical_pages":pages if type(pages) is int else None,"fields":fields,
            "verified":False,"legal_conclusion":None,"notice":NOTICE}

def mismatches(draft,expected):
    """Compare only after independent extraction; never fill or substitute from expected."""
    return [k for k in FIELDS if "value" in draft["fields"][k] and draft["fields"][k]["value"]!=expected[k]]
