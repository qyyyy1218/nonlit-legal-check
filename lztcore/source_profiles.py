"""Opt-in, preview-only profiles for two precisely selected public document types.
Requires frozen R104 local lztcore, no expected values, network, OCR, registration or capture.
"""
import re
from pathlib import Path
from urllib.parse import urlsplit
from . import observed_draft as od, technical_review as tr

PROFILES={
    'EIA_ZHANJIANG_ORIGINAL':('www.zhanjiang.gov.cn',r'/attachment/0/[0-9]{1,8}/[0-9]{1,8}/[0-9]{1,10}\.pdf'),
    'SSE_DISCIPLINARY_ORIGINAL':('www.sse.com.cn',r'/disclosure/credibility/supervision/measures/ident/c/[0-9]{1,12}/files/[0-9a-f]{32}\.pdf'),
}
FIELDS=tuple(od.FIELDS)
REASON='PROFILE_ANCHORS_MISSING_OR_CONFLICTING'

def source_gate(profile,url,confirmed):
    if confirmed is not True or profile not in PROFILES: raise ValueError('PROFILE_EXPLICIT_CHOICE_REQUIRED')
    host,pattern=PROFILES[profile]
    u=urlsplit(url)
    if u.scheme!='https' or u.netloc!=host or u.query or u.fragment or not re.fullmatch(pattern,u.path):
        raise ValueError('PROFILE_SOURCE_ROUTE_REFUSED')
    return url

def compact(s):return ''.join(s.split())

def one(items):
    if len(items)!=1: raise ValueError(REASON)
    return items[0]

def result(value,line,method):
    return {'value':value,'reason':'LITERAL_DRAFT_ONLY','page':line['physical_page'],'line':line['line'],'method':method}

def profile_draft(profile,lines,pages):
    out={k:{'reason':REASON} for k in FIELDS}
    if profile not in PROFILES:return out
    try:
        if type(pages) is not int or not 1<=pages<=50 or not lines or any(l.get('basis')!='PDF_EMBEDDED_TEXT' for l in lines):raise ValueError(REASON)
        if {l['physical_page'] for l in lines}!=set(range(1,pages+1)):raise ValueError(REASON)
        first=[l for l in lines if l['physical_page']==1 and l['line']<=18]
        last=[l for l in lines if l['physical_page']==pages]
        text=lambda l:compact(l['text'])
        # Exact footer signer/date pair, no registry/publication date substitution.
        signer='湛江市生态环境局' if profile=='EIA_ZHANJIANG_ORIGINAL' else '上海证券交易所'
        date_matches=[]
        for a,b in zip(lines,lines[1:]):
            if a["physical_page"]!=b["physical_page"] or text(a)!=signer:
                continue
            raw=text(b)
            # Count competing date shapes before calendar validation. Numeric
            # forms are vetoes only; never broaden the accepted footer format.
            if not re.fullmatch(tr.DATE_RE,raw):
                continue
            d=tr.norm_date(raw)
            if not d or not re.fullmatch(r'[0-9]{4}年[0-9]{1,2}月[0-9]{1,2}日',raw):
                raise ValueError(REASON)
            date_matches.append((d,b))
        date,date_line=one(date_matches)
        if date_line not in last:raise ValueError(REASON)
        if profile=='EIA_ZHANJIANG_ORIGINAL':
            # Explicit agency document-number series, adjacent split title and addressee.
            number_lines=[l for l in lines if re.fullmatch(r'湛开环建〔[0-9]{4}〕[0-9]{1,6}号',text(l))]
            n=one(number_lines); j=first.index(n)
            seq=first[j+1:j+4]
            if len(seq)!=3:raise ValueError(REASON)
            heading=text(seq[0])+text(seq[1]); name_line=seq[2]
            if not re.fullmatch(r'关于[\u3400-\u9fffA-Za-z0-9（）()·]{3,140}项目环境影响报告表的批复',heading):raise ValueError(REASON)
            nm=re.fullmatch(r'(.+)[：:]',text(name_line))
            name=od.format_value('name',nm.group(1),False) if nm else None
            if not name:raise ValueError(REASON)
            # Reject competing corporate addressees in header and generic observed conflicts.
            addressees=[l for l in lines if re.fullmatch(r'.+[：:]',text(l)) and od.format_value('name',text(l)[:-1],False)]
            if len(addressees)!=1 or addressees[0]!=name_line:raise ValueError(REASON)
            category='项目环境影响报告表的批复'; category_line=seq[1]
        else:
            # Narrow direct company + other responsible persons decision, not any discipline title.
            title=one([l for l in first if text(l)=='纪律处分决定书']); j=first.index(title)
            if j==0 or text(first[j-1])!=signer or j+5>=len(first):raise ValueError(REASON)
            n=first[j+1]
            if not re.fullmatch(r'〔[0-9]{4}〕[0-9]{1,8}号',text(n)):raise ValueError(REASON)
            if len([l for l in lines if re.fullmatch(r'〔[0-9]{4}〕[0-9]{1,8}号',text(l))])!=1:raise ValueError(REASON)
            if not re.fullmatch(r'─{3,}',text(first[j+2])):raise ValueError(REASON)
            heading=text(first[j+3])+text(first[j+4]); m=re.fullmatch(r'关于对(.+)及有关责任人予以公开谴责的决定',heading)
            name=od.format_value('name',m.group(1),False) if m else None
            if not name or name.count("有限公司")!=1 or text(first[j+5])!='当事人：':raise ValueError(REASON)
            name_line=first[j+6] if j+6<len(first) else None
            if name_line is None or not re.fullmatch(re.escape(name)+r'[，,]A股证券简称[:：][^；;]{1,20}',text(name_line)):raise ValueError(REASON)
            if j+7>=len(first) or not re.fullmatch(r'[^；;，,]{1,20}[，,]A股证券代码[:：][0-9]{6}[；;]',text(first[j+7])):raise ValueError(REASON)
            # Any additional direct-company party marker, including on later page, refuses.
            corporate_party=[]
            for l in lines:
                candidate=re.match(r'^([^，,：:；;]{2,128})[，,](?:A股证券简称[:：]|证券简称[:：]|股票简称[:：])',text(l))
                if candidate and od.format_value('name',candidate.group(1),False):corporate_party.append(l)
            if one(corporate_party)!=name_line:raise ValueError(REASON)
            # Reject additional corporate parties with a standalone company-first opening.
            for l in lines:
                if l==name_line:continue
                m=re.match(r'^([^，,：:；;。]{2,128})[，,：:；;]',text(l))
                if m and od.format_value('name',m.group(1),False):raise ValueError(REASON)
            category='纪律处分决定书';category_line=title
        # Independent generic labels cannot contradict our narrow structural anchors.
        for l in lines:
            m=re.fullmatch(r'(?:主体名称|企业名称|当事人)[:：](.+)',text(l))
            if m and od.format_value('name',m.group(1),False) not in (None,name):raise ValueError(REASON)
        generic=od.draft_fields(lines,False)
        values={'name':name,'document_no':text(n),'decision_date':date}
        for k,v in values.items():
            item=generic[k]
            if item['reason'] in ('CONFLICTING_ANCHORS','CONFLICT_ELSEWHERE_IN_DOCUMENT'):raise ValueError(REASON)
            if 'value' in item and compact(item['value'])!=compact(v):raise ValueError(REASON)
        if generic['category']['reason']=='CONFLICTING_ANCHORS' or 'value' in generic['category']:raise ValueError(REASON)
        out={'name':result(name,name_line,'PROFILE_EXPLICIT_CORPORATE_PARTY_OR_RECIPIENT'),
             'document_no':result(text(n),n,'PROFILE_EXACT_HEADER_DOCUMENT_NUMBER'),
             'decision_date':result(date,date_line,'PROFILE_SIGNER_ADJACENT_DATE'),
             'category':result(category,category_line,'PROFILE_LITERAL_TITLE_NOT_LEGAL_TAXONOMY'),
             'entity_identifier':{'reason':'PROFILE_NO_INDEPENDENT_ANCHORED_USCC'}}
    except (ValueError,IndexError,KeyError,TypeError):pass
    return out

def extract(path,profile,url,*,confirmed=False):
    source_gate(profile,url,confirmed)
    pin=od.selected_pin(path)
    e,s=tr.extract_batch(Path(pin['path']).parent,[dict(file_id='profile-draft',**pin)],False,0,20)
    od.verify_pin(pin)
    row=e.get('profile-draft',{}); pages=row.get('physical_pages')
    fields={k:{'reason':'TEXT_UNAVAILABLE_PARTIAL_OR_LIMIT'} for k in FIELDS}
    if s=='OK' and row.get('state')=='PDF_TEXT_ATTEMPTED' and not row.get('extraction_issues'):
        fields=profile_draft(profile,row.get('lines',[]),pages)
    return {'pin':pin,'source_url':url,'profile':profile,'physical_pages':pages,'fields':fields,
            'verified':False,'legal_conclusion':None,'registration':False,'route_approval':False,
            'notice':'仅原件指定格式的文字草稿，不验证来源、不构成法律分类或登记，须人工核对。'}

