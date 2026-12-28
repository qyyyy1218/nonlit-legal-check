"""Existing network-check list: detect matrix/long-table source layouts without legal inference."""
from __future__ import annotations
import csv
import hashlib
import json
import re
import unicodedata
import ipaddress
from pathlib import Path
from datetime import date,datetime,time
from urllib.parse import urlsplit,unquote
from . import case_import as core
from .mcp_adapter import path_check

SCHEMA="existing-checklist-1"
FILE="matrix-project.json"
PIN="matrix-project.sha256"
LEGACY_OBJECT=("查询对象","核查对象","被核查对象")
OBJECT=LEGACY_OBJECT+("查询主体","核查主体","被查询对象","被查询主体","被核查主体","核查对象名称","查询对象名称","被查询人","查验对象","网核对象","被核查人","查询人/企业","核查人/企业","主体名称","企业名称","公司名称","姓名/名称","名称/姓名","公司/姓名","企业/姓名","姓名","名称","对象","主体","subject","subject_name","entity","entity_name","name")
ROLE=("身份/职务","身份／职务","身份及职务","身份","职务","角色","主体角色","主体类型","人员类别","身份/职位","身份及职位","身份类别","查询对象类别","核查对象类别","任职","职位","role")
PERIOD=("核查期间","查询期间","核查时间范围","查询时间范围","核查日期范围","查询日期范围","核查期限","查询期限","报告期","报告期间","核查范围期间","期间","时间范围","查询时间段","核查时间段","period","check_period","time_range")
START=("核查起始日","核查开始日","查询起始日","查询开始日","核查开始日期","查询开始日期","核查起始日期","查询起始日期","起始日期","开始日期","起始日","报告期起始日","报告期开始日","报告期起","start_date","period_start")
END=("核查截止日","核查结束日","查询截止日","查询结束日","核查截止日期","查询结束日期","截止日期","结束日期","截止日","报告期截止日","报告期结束日","报告期止","end_date","period_end")
WEBSITE=("网站","核查网站","网站名称","查询网站","查验网站","核查站点","查询站点","站点","网核网站","查询平台","核查平台","平台","平台名称","核查渠道","查询渠道","渠道","数据来源网站","网站/平台","网站/渠道","核查网站/平台","查询网站/平台","website","site","site_name","channel","platform")
URL=("网址","链接","网站网址","网站链接","网站地址","查询网址","核查网址","网站入口","入口地址","url","website_url","source_url","link")
LONG_STATUS=("原表状态","核查状态","查询状态","核查结果","查询结果","网核结果","核查情况","查询情况","状态","现有记录","核查记录","原表记录","结果","核查结论","查询结论","是否存在记录","result","status","check_result")
IDENT=("统一社会信用代码/身份证号","统一社会信用代码／身份证号","统一社会信用代码或身份证号","统一社会信用代码","统一信用代码","社会信用代码","身份证","身份证号","身份证号码","证件号码","证件号","证件类型","身份证件号","公民身份号码","个人证件号码","身份证件号码","证件/统一社会信用代码","统一社会信用代码/证件号码","营业执照号","社会信用代码/身份证号","识别号","标识","uscc","company_code","id_number","identity_number")
NEUTRAL=("序号","编号","主体编号","内部编号","内部id","主体id","备注","说明","附注","核查事项","网核事项","核查内容","核查范围","核查类别","查询事项","核查人","经办人","复核人","查询人","负责人","查询日期","核查日期","查询时间","核查时间","导出时间","截止时点","来源","证据","证据编号","证据路径","截图","截图路径","文件名","文件路径","附件","附件链接","报告","报告编号","证据材料","下载链接","所属公司","任职企业","母公司","上级主体","持股比例","股权比例","出资比例","项目","项目类型","板块","备注说明","序列号","no","index","note","remarks","comment","evidence","attachment","checked_at")
KNOWN_SITES=("巨潮资讯网","上交所","深交所","北交所","信用中国","国家企业信用信息公示系统","企业信用信息公示系统","国家企业信用公示系统","全国企业信用信息公示系统","中国执行信息公开网","执行信息公开网","中国执行信息网","中国执行信息公开","执行信息公开·被执行人","执行信息公开·失信被执行人","执行信息公开·限制消费","执行信息公开·终结本次执行","中国裁判文书网","裁判文书网","人民法院公告网","中国审判流程信息公开网","中国证监会","证监会","中国证券监督管理委员会","证监会及派出机构·行政处罚","证券期货市场失信记录查询平台","中国市场监管行政处罚文书网","市场监管总局","北京市监·行政处罚","北京市企业信用信息网·企业上市合法合规信息查询","信用安康·行政处罚","信用安康·行政许可","信用湛江·行政许可","信用上海·行政处罚","信用上海","信用北京","信用江苏","信用浙江","无锡社会法人专项信用报告","上海专用信用报告","国家政务平台信用信息查询","海关企业进出口信用信息公示平台","中国海关","海关总署","国家税务总局","中国税务","国家知识产权局","中国商标网","中国专利公布公告","上海证券交易所","深圳证券交易所","北京证券交易所","中国政府采购网","全国建筑市场监管公共服务平台","中国招标投标公共服务平台","企查查","天眼查","爱企查","全国法院被执行人信息查询","执行网","裁判文书","GSXT","credit china")
DASH=re.compile(r"[\s—–―\-－/／]+")
STATUS_PENDING="待核"
STATUS_MARKER="原表短横线 · 待确认"
STATUS_ANNOTATED="原表有记录 · 待复核"
STATUS_NA="不适用 · 本人确认"
# Stable internal status strings are retained for legacy snapshots and receipt pins.
DEFAULT_MARKERS=("-", "--", "—", "——", "–", "―", "/", "不适用", "N/A")
OPTIONAL_MARKERS=("无需核查","无须核查","不需核查","不涉及","不适用","NA","N/A","N.A.","／","－")
def marker_key(value):
    return unicodedata.normalize("NFKC",value).strip().casefold() if isinstance(value,str) else ""

def marker_tokens(tokens=None):
    """Only explicitly supported standalone non-result symbols/terms; no arbitrary result text."""
    if tokens is None:tokens=DEFAULT_MARKERS
    core.need(isinstance(tokens,(list,tuple)) and len(tokens)<=32,"排除标记配置异常")
    allowed={marker_key(x) for x in DEFAULT_MARKERS+OPTIONAL_MARKERS}
    values=[]
    for token in tokens:
        core.need(isinstance(token,str) and len(token)<=32,"排除标记配置异常")
        key=marker_key(token)
        core.need(key in allowed,"排除标记须为独立符号或明确的不适用词，不能将查询结果、日期或网址当作排除标记")
        if key not in values:values.append(key)
    return tuple(values)

def display_status(status):
    return {STATUS_MARKER:"排除标记 · 待确认",STATUS_NA:"无需核查 · 本人确认"}.get(status,status)

def confirm_exclusions(doc):
    """Call only on explicit user confirmation. Mutates the new draft, never an existing saved project."""
    for task in doc["tasks"]:
        if task["status"]==STATUS_MARKER:task["status"]=STATUS_NA
    return doc

HEADER_LIMIT=30
PRIVATE=re.compile(r"(?<![0-9])(?:[0-9]{15,18}[Xx]?|1[3-9][0-9]{9})(?![0-9A-Za-z])|[A-Za-z0-9_.+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
SECRET=re.compile(r"password|secret|token|cookie|session|credential|api[_-]?key|authorization|captcha|otp",re.I)

def canon(v):
    return core.canonical(unicodedata.normalize("NFKC",v)) if isinstance(v,str) else ""

def header(tab,row):
    return [canon(tab.cell(row,c).value) for c in range(1,tab.max_col+1)]

GROUPS={"object":OBJECT,"role":ROLE,"period":PERIOD,"start":START,"end":END,"website":WEBSITE,"url":URL,"status":LONG_STATUS}
LOOKUP={k:{canon(x) for x in names} for k,names in GROUPS.items()}
IDENT_LOOKUP={canon(x) for x in IDENT}
NEUTRAL_LOOKUP={canon(x) for x in NEUTRAL}
SITE_LOOKUP={canon(x) for x in KNOWN_SITES}
LEGACY_LOOKUP={canon(x) for x in LEGACY_OBJECT}

def indexes(values,names):
    aliases={canon(n) for n in names}
    return [i+1 for i,v in enumerate(values) if v in aliases]
def index(values,names):
    matches=indexes(values,names)
    return matches[0] if len(matches)==1 else None

def sensitive_header(v):
    return v in IDENT_LOOKUP or v in {"电话","手机","地址","住址","证件","电子邮件","身份号码"} or bool(re.search(r"身份证|证件号|证件号码|护照|社会信用代码|营业执照号|手机号|联系电话|电话号码|联系方式|联系人|手机号码|家庭住址|联系地址|电子邮箱|邮箱|个人号码|idcard|passport|telephone|mobile|phone|contact|email|password|credential|token|cookie",v,re.I))

def neutral_header(v):
    return v in NEUTRAL_LOOKUP or any(v in x for x in LOOKUP.values()) or sensitive_header(v)

def http_url(raw):
    # A URL supplied by the original sheet, never fetched or expanded here.
    # Query/fragment/auth or identifier-shaped URLs are not reusable public entry links.
    if not isinstance(raw,str) or len(raw)>2048 or any(ord(c)<32 for c in raw):return ""
    try:
        s=raw.strip();x=urlsplit(s)
        if x.scheme not in ("http","https") or not x.hostname or x.username or x.password or x.query or x.fragment:return ""
        _=x.port
        host=x.hostname.casefold()
        if host in ("localhost","127.0.0.1","::1") or "." not in host or host.endswith((".local",".localhost",".internal")):return ""
        try:
            addr=ipaddress.ip_address(host)
            if not addr.is_global:return ""
        except ValueError:pass
        decoded=unquote(unquote(x.path))
        if PRIVATE.search(decoded) or SECRET.search(decoded) or re.search(r"%[0-9A-Fa-f]{2}",decoded) or any(ord(c)<32 for c in decoded):return ""
        return s
    except (ValueError,UnicodeError):return ""

def known_channel(v):
    if v in SITE_LOOKUP:return True
    if not v or neutral_header(v):return False
    return bool(re.search(r"(?:网站|官网|查询网|信息公开网|公示网|文书网|查询系统|公示系统|公开系统|查询平台|公示平台|信息公开平台|服务平台|交易所)(?:[（(].*[）)])?$",v)) or bool(http_url(v))

def layout(h):
    groups={k:[i+1 for i,v in enumerate(h) if v in aliases] for k,aliases in LOOKUP.items()}
    sites=[i+1 for i,v in enumerate(h) if known_channel(v)]
    legacy=any(v in LEGACY_LOOKUP for v in h) and bool(groups["role"] and groups["period"])
    # A clear website matrix or long-table header may have an omitted role/period.
    # Legacy original three-field header plus an unknown site-position column is
    # retained for review, rather than silently reinterpreting an ordinary roster.
    tail=bool(legacy and any(v and not neutral_header(v) for v in h[max(groups["period"]):]))
    candidate=bool((groups["object"] and (groups["website"] or sites or tail)) or ((groups["role"] or groups["period"] or groups["start"] or groups["end"]) and (groups["website"] or sites) and not groups["object"]))
    return candidate,groups,sites,legacy

def detect(tabs):
    matches=[]
    for tab in tabs:
        for row in range(1,min(tab.max_row,HEADER_LIMIT)+1):
            h=header(tab,row)
            if layout(h)[0]:matches.append((tab,row,h))
    return matches

def validate_sheet(tab):
    core.need(not tab.hidden and not tab.hidden_cols,"核查表或列已隐藏，请先人工核对原表")
    if tab.sheet is not None:
        sf=tab.sheet.sheet_format
        core.need(not getattr(sf,"zeroHeight",False),"核查表默认隐藏数据行，请先人工核对")
        core.need(not any(d.hidden or d.height==0 for d in tab.sheet.row_dimensions.values()),"核查表存在隐藏行，请先人工核对")
        core.need(not any(d.hidden or d.width==0 for d in tab.sheet.column_dimensions.values()),"核查表存在隐藏列，请先人工核对")
    for r in range(1,tab.max_row+1):
        for c in range(1,tab.max_col+1):
            cell=tab.cell(r,c)
            core.need(cell.data_type not in ("f","e"),f"工作表{tab.index} R{r}C{c}: 公式或错误需另存明确静态值")
            core.need(not re.fullmatch(r"\s*;\s*;\s*;\s*",str(cell.number_format)),"核查表存在不可见单元格格式，请先核对")
            if tab.sheet is None and isinstance(cell.value,str):
                v=cell.value.lstrip()
                core.need(not v.startswith(("=","+","@")) and (not v.startswith("-") or bool(DASH.fullmatch(v))),f"CSV R{r}C{c}: 疑似公式，需另存明确值")

def string(cell,where,optional=False,period=False):
    core.need(cell.data_type not in ("f","e"),f"{where}: 公式或错误需另存明确值")
    v=cell.value
    if optional and (v in (None,"") or isinstance(v,str) and DASH.fullmatch(v.strip())):return ""
    if period and isinstance(v,datetime):
        core.need(v.time()==time(0,0),"核查期间含具体时间，需人工确认原始期间")
        v=v.date().isoformat()
    elif period and type(v) is date:v=v.isoformat()
    value=core.safe_text(v,where,optional=optional,max_len=512)
    core.need(not PRIVATE.search(value) and not SECRET.search(value),f"{where}: 疑似个人标识或凭据，不复制，请核对原表")
    return value

def status_of(cell,markers=None):
    v=cell.value if cell is not None else None
    value=v.strip() if isinstance(v,str) else v
    return STATUS_PENDING if value in (None,"") else STATUS_MARKER if isinstance(value,str) and marker_key(value) in (marker_tokens() if markers is None else markers) else STATUS_ANNOTATED

def site_label(cell,where):
    label=string(cell,where)
    core.need(not DASH.fullmatch(label) and canon(label) not in {"无","未知","待定","不详","不适用","n/a","na"},"网站名称缺失或待确认，请核对原表")
    core.need(not (re.match(r"(?i)https?://",label) and not http_url(label)), "网站列含非公共或带参数的地址，需人工核对")
    return label

def clean_display(value,fallback):
    text=str(value)
    return fallback if PRIVATE.search(text) or SECRET.search(text) else text

def directory(tabs,selected):
    urls={};directory_tabs=set();warn=[]
    for t in tabs:
        if t.index==selected.index:continue
        for rr in range(1,min(t.max_row,HEADER_LIMIT)+1):
            hh=header(t,rr);ns=indexes(hh,WEBSITE);aa=indexes(hh,URL)
            if not ns or not aa or indexes(hh,OBJECT):continue
            directory_tabs.add(t.index)
            core.need(len(ns)==len(aa)==1,f"网站目录表{t.index}列名重复，需人工确认")
            validate_sheet(t);n,a=ns[0],aa[0]
            core.need(not t.merged(rr,n) and not t.merged(rr,a),"网站目录表头合并，需人工核对")
            for r in range(rr+1,t.max_row+1):
                nv=t.cell(r,n).value;av=t.cell(r,a).value
                if nv in (None,"") and av in (None,""):continue
                core.need(not t.merged(r,n) and not t.merged(r,a),"网站目录合并字段需确认")
                if not isinstance(nv,str) or not canon(nv) or PRIVATE.search(nv) or SECRET.search(nv):
                    warn.append(f"网站目录表{t.index}第{r}行名称缺失或待核，地址未导入");continue
                if av not in (None,""):
                    url=http_url(av);urls.setdefault(canon(nv),set()).add(url)
                    if not url:warn.append(f"网站目录表{t.index}第{r}行地址含参数或不安全，未保留")
            break
    return urls,directory_tabs,warn

def read(tabs,sha,links,source_name,*,exclusion_markers=None):
    markers=marker_tokens(exclusion_markers)
    matches=detect(tabs)
    core.need(matches,"没有识别到明确的核查清单，请确认对象和网站表头")
    core.need(len(matches)==1,"识别到多个核查清单或重复表头，请分开选择，避免默默遗漏")
    core.need(not links,"检测到外部工作簿链接，请先另存不含外链的副本")
    tab,row,h=matches[0];_,groups,sites,legacy=layout(h)
    validate_sheet(tab)
    for key,cols in groups.items():
        core.need(len(cols)<=1,f"表头字段 {key} 存在多个候选列，需人工确认")
    col={k:v[0] if v else None for k,v in groups.items()}
    obj=col["object"];role=col["role"];period=col["period"];start=col["start"];end=col["end"];website=col["website"];urlcol=col["url"];statuscol=col["status"]
    core.need(obj,"未识别唯一查询对象列，请核对表头")
    core.need(not (period and (start or end)),"同时存在期间和分列起止日期，需人工确认")
    core.need(not (website and sites),"同时存在长表网站列和网站矩阵列，需人工确认")
    mode="long" if website else "matrix"
    ident_cols=[i+1 for i,v in enumerate(h) if v in IDENT_LOOKUP or re.search(r"身份证|证件号|证件号码|护照|社会信用代码|营业执照号|idcard|passport",v,re.I)]
    private_cols=[i+1 for i,v in enumerate(h) if sensitive_header(v)]
    mapped={x for x in col.values() if x}|set(private_cols)
    warnings=[];channels=[];seen=set()
    if mode=="matrix":
        for c,v in enumerate(h,1):
            if not v:continue
            if c in mapped or neutral_header(v):continue
            label=site_label(tab.cell(row,c),f"工作表{tab.index} C{c} 表头")
            core.need(v not in seen,"核查渠道列名重复，需人工确认")
            seen.add(v)
            if c not in sites:
                # Do not silently omit a possible source channel, but never
                # claim it has been identified as a real site or authorize it.
                warnings.append(f"原表C{c}列未能识别为明确网站，暂保留为待确认渠道")
            channels.append({"id":f"C{c}","name":label,"column":c,"url":http_url(label)})
            mapped.add(c)
        core.need(channels and (sites or legacy),"未识别明确的核查网站，请确认原表或改用长表")
        core.need((tab.max_row-row)*len(channels)<=20000,"清单任务超过20000项，请按业务范围分开")
    else:
        unknown=[i+1 for i,v in enumerate(h) if v and i+1 not in mapped and not neutral_header(v)]
        if unknown:warnings.append("长表存在未识别附加列（未复制，不作为任务）："+"、".join(map(str,unknown)))
        core.need(tab.max_row-row<=20000,"清单任务超过20000项，请分开")
    blank_headers=[c for c in range(1,tab.max_col+1) if not h[c-1] and any(tab.cell(r,c).value not in (None,"") for r in range(row+1,tab.max_row+1))]
    core.need(not blank_headers,"含数据的列缺少表头，请人工确认")
    core.need(all(not tab.merged(row,c) for c in mapped),"核查表头含合并单元格，需人工确认")
    urls,directory_tabs,dirwarn=directory(tabs,tab);warnings.extend(dirwarn)
    others=[t.index for t in tabs if t.index!=tab.index and t.index not in directory_tabs]
    if others:warnings.append("未识别其他工作表（未导入）："+"、".join(map(str,others)))
    if role is None:warnings.append("未识别身份/职务列；角色全部留空，待人工确认")
    if period is None and start is None and end is None:warnings.append("未识别核查期间列；期间全部留空，待人工确认")
    subjects=[];tasks=[];blank_rows=[];long_channels={}
    for r in range(row+1,tab.max_row+1):
        namecell=tab.cell(r,obj)
        if namecell.value in (None,""):
            if any(tab.cell(r,c).value not in (None,"") for c in range(1,tab.max_col+1)):blank_rows.append(r)
            continue
        core.need(not layout(header(tab,r))[0],f"工作表{tab.index}第{r}行疑似重复表头，需分开确认")
        for c in mapped:core.need(not tab.merged(r,c),f"工作表{tab.index} R{r}C{c}: 合并字段需人工确认")
        name=string(namecell,f"第{r}行查询对象")
        rv=string(tab.cell(r,role),f"第{r}行身份",True) if role else ""
        if period:pv=string(tab.cell(r,period),f"第{r}行核查期间",True,True)
        elif start or end:
            a=string(tab.cell(r,start),f"第{r}行期间起",True,True) if start else ""
            b=string(tab.cell(r,end),f"第{r}行期间止",True,True) if end else ""
            pv="；".join(x for x in (("起始："+a) if a else "",("截止："+b) if b else "") if x)
            if bool(a)!=bool(b):warnings.append(f"第{r}行核查期间缺少起始或截止值")
            if a and b and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}",a) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}",b):
                try:
                    if date.fromisoformat(a)>date.fromisoformat(b):warnings.append(f"第{r}行核查期间起止顺序异常，保留原值待确认")
                except ValueError:warnings.append(f"第{r}行核查日期格式异常，保留原值待确认")
        else:pv=""
        sid=f"R{r:05}"
        identity="原表有标识 · 待核对" if any(tab.cell(r,c).value not in (None,"") for c in ident_cols) else "标识待补"
        subjects.append({"id":sid,"name":name,"role":rv,"period":pv,"identity":identity,"row":r})
        if role and not rv:warnings.append(f"第{r}行身份未填")
        if (period or start or end) and not pv:warnings.append(f"第{r}行期间未填")
        if mode=="long":
            label=site_label(tab.cell(r,website),f"第{r}行核查网站")
            core.need(http_url(label) or not re.search(r"[、，,；;]",label),f"第{r}行网站可能含多个渠道，请按每行一个网站拆分")
            key=canon(label)
            if key not in long_channels:
                core.need(len(long_channels)<999,"长表渠道超过999项，需分表确认以保持任务编号唯一")
                ch={"id":f"C{len(long_channels)+1}","name":label,"column":website,"url":""}
                long_channels[key]=ch;channels.append(ch)
            ch=long_channels[key]
            if http_url(label):urls.setdefault(key,set()).add(http_url(label))
            if urlcol and tab.cell(r,urlcol).value not in (None,""):
                u=http_url(tab.cell(r,urlcol).value);urls.setdefault(key,set()).add(u)
                if not u:warnings.append(f"第{r}行网站地址含参数或不安全，未保留")
            tc=statuscol or website
            tasks.append({"id":f"{sid}-{ch['id']}","subject":sid,"channel":ch["id"],"status":status_of(tab.cell(r,statuscol) if statuscol else None,markers),"row":r,"column":tc})
        else:
            for ch in channels:
                tc=ch["column"];tasks.append({"id":f"{sid}-{ch['id']}","subject":sid,"channel":ch["id"],"status":status_of(tab.cell(r,tc),markers),"row":r,"column":tc})
    core.need(bool(subjects) and bool(tasks),"清单没有有效查询对象和任务")
    if blank_rows:warnings.append("有内容但对象缺失的行未导入，需核对原表："+"、".join(map(str,blank_rows)))
    for ch in channels:
        candidates=set(urls.get(canon(ch["name"]),set()))
        if ch["url"]:candidates.add(ch["url"])
        if len(candidates)==1 and "" not in candidates:ch["url"]=next(iter(candidates))
        else:
            ch["url"]=""
            if len(candidates)>1:warnings.append(f"渠道{ch['id']}存在多种或不安全原始地址，未选择网址")
    return {"schema":SCHEMA,"source_name":clean_display(Path(source_name).name,"原始清单（文件名待核）"),"source_sha256":sha,"sheet":tab.index,
        "sheet_name":clean_display(tab.sheet.title if tab.sheet else "CSV","原始工作表（名称待核）"),"header_row":row,"subjects":subjects,"channels":channels,
        "tasks":tasks,"warnings":warnings,"exclusion_markers":list(markers),"notice":"保留原表核查范围，排除标记须经本人确认才作为无需核查，绝不等于查无；原表记录全部待复核。地址来自原表，未验证。缺失角色、期间与网站不补猜。"}

def counts(doc):
    return {s:sum(t["status"]==s for t in doc["tasks"]) for s in (STATUS_PENDING,STATUS_MARKER,STATUS_ANNOTATED,STATUS_NA)}

def protect(s):
    s=str(s)
    return "'"+s if s.lstrip().startswith(("=","+","-","@")) else s

def save(root,doc,source):
    root=Path(root).absolute();source=Path(source).absolute()
    path_check(source);path_check(root.parent,directory=True);path_check(root,directory=True,optional=True)
    core.need(not root.exists(),"目标项目目录已存在，不覆盖")
    core.need(core.read_source(source)[1]==doc["source_sha256"],"源工作簿已变化，请重新读取")
    root.mkdir(exist_ok=False)
    # The JSON is published last, so a failed partial write is never a valid project.
    subj={x["id"]:x for x in doc["subjects"]};sites={x["id"]:x for x in doc["channels"]}
    with (root/"checklist-tasks.csv").open("x",encoding="utf-8-sig",newline="") as f:
        w=csv.writer(f);w.writerow(["查询对象","身份/职务","核查期间","核查渠道","原表状态","源行","源列"])
        for t in doc["tasks"]:
            a=subj[t["subject"]];c=sites[t["channel"]]
            w.writerow([protect(v) for v in (a["name"],a["role"],a["period"],c["name"],display_status(t["status"]),t["row"],t["column"])])
    core.need(core.read_source(source)[1]==doc["source_sha256"],"写入期间源工作簿变化，项目未确认")
    with (root/FILE).open("x",encoding="utf-8") as f:json.dump(doc,f,ensure_ascii=False,indent=2)
    with (root/PIN).open("x",encoding="ascii") as f:f.write(hashlib.sha256((root/FILE).read_bytes()).hexdigest()+"\n")
    return root

def snapshot_hash(doc):
    return hashlib.sha256(json.dumps(doc,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode("utf-8")).hexdigest()

def is_pinned(root):
    root=Path(root).absolute()
    f=path_check(root/FILE);pin=path_check(root/PIN,optional=True)
    return bool(pin and pin.read_text(encoding="ascii").strip()==hashlib.sha256(f.read_bytes()).hexdigest())

def load(root):
    root=Path(root).absolute();path_check(root,directory=True);path=path_check(root/FILE)
    core.need(path.stat().st_size<=32*1024*1024,"清单项目文件超限")
    pin=path_check(root/PIN,optional=True)
    core.need(pin is None or is_pinned(root),"项目快照已变更，请从原Excel重新导入；旧项目可查看但自动核查须重新导入")
    try:d=json.loads(path.read_text(encoding="utf-8"))
    except (ValueError,OSError):raise core.InputError("清单项目格式异常") from None
    core.need(d.get("schema")==SCHEMA and isinstance(d.get("subjects"),list) and isinstance(d.get("channels"),list) and isinstance(d.get("tasks"),list),"不是已有核查清单项目")
    core.need(isinstance(d.get("source_sha256"),str) and re.fullmatch(r"[0-9a-f]{64}",d["source_sha256"]),"源清单哈希异常")
    ids=set();channels=set();row_by_id={}
    for v in d["subjects"]:
        core.need(isinstance(v,dict) and isinstance(v.get("id"),str) and re.fullmatch(r"R\d{5}",v["id"]) and v["id"] not in ids and type(v.get("row")) is int and 1<=v["row"]<=core.MAX_ROWS,"主体编号或源行异常")
        for field in ("name","role","period"):
            core.need(isinstance(v.get(field),str),f"主体{field}字段异常")
            string(core.Cell(v[field]),f"主体{field}",optional=field!="name")
        ids.add(v["id"]);row_by_id[v["id"]]=v["row"]
    for v in d["channels"]:
        core.need(isinstance(v,dict) and isinstance(v.get("id"),str) and re.fullmatch(r"C\d{1,3}",v["id"]) and v["id"] not in channels and type(v.get("column")) is int and 1<=v["column"]<=core.MAX_COLS,"渠道编号或源列异常")
        string(core.Cell(v.get("name")),"网站名称")
        core.need(v.get("url") in ("",None) or http_url(v["url"])==v["url"],"清单网址异常")
        channels.add(v["id"])
    if "exclusion_markers" in d:
        core.need(isinstance(d["exclusion_markers"],list) and list(marker_tokens(d["exclusion_markers"]))==d["exclusion_markers"],"排除标记配置异常")
    tids=set()
    core.need(len(d["tasks"])<=20000,"清单项目超限")
    for v in d["tasks"]:
        core.need(isinstance(v,dict) and v.get("subject") in ids and v.get("channel") in channels and
                  v.get("id")==v["subject"]+"-"+v["channel"] and v["id"] not in tids and
                  v.get("row")==row_by_id[v["subject"]] and type(v.get("column")) is int and 1<=v["column"]<=core.MAX_COLS and
                  v.get("status") in (STATUS_PENDING,STATUS_MARKER,STATUS_ANNOTATED,STATUS_NA),"清单任务绑定异常")
        tids.add(v["id"])
    return d

