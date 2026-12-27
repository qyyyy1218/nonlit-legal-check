"""Offline, pinned, empty four-sheet layout. No arbitrary source workbook."""
from copy import deepcopy
from io import BytesIO
from xml.etree import ElementTree as ET
from zipfile import ZipFile, ZIP_DEFLATED

from openpyxl.utils import get_column_letter, range_boundaries
from .wide import LABEL, digest, require, safe_path, source_metadata

PIN = '9f506119ad74d9b6ac1fb0705295e3802d1d97d3c6a8e16f5e606d2afdd76823'
TITLES = ['发行人信用','证券核查','诉讼与处罚','进一步核查']
NS = '{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
RID = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
REL = '{http://schemas.openxmlformats.org/package/2006/relationships}'


def declared_representation_label(e):
    """Not a source-authentication claim. No URL or free-text metadata in workbook labels."""
    if e is None:
        return ""
    sm=source_metadata(e)
    if sm is None:
        return ""
    label=" / " + sm["declared_representation"]
    if sm.get("identity_evidence_state"):label+=" / 统一代码未见于嵌入文本，身份待核"
    if sm["binding_kind"]=="MANUAL_PUBLIC_SINGLE":
        label+=f' (declared {sm["page_from"]}-{sm["page_to"]}/{sm["document_pages_declared"]})'
    elif sm["binding_kind"]=="SCOPED_PUBLIC_ZERO":
        label+=" / 本次公开栏目的名称查询0条（无期间筛选，非历史结论）"
    else:
        label+=f' (handoff page {sm["handoff_page_number"]})' 
    require(len(label)<=128,"SOURCE_LABEL_LENGTH")
    return label


def fill(root, sheet, records):
    body = root.find(NS+'sheetData')
    last = int(body[-1].get('r'))
    prototype = deepcopy(body[39] if sheet==1 else body[-1])
    cells = {c.get('r'): c for c in body.iter(NS+'c')}
    blocked = set()
    for m in root.iter(NS+'mergeCell'):
        x,y,u,v = range_boundaries(m.get('ref'))
        blocked.update((i,j) for i in range(x,u+1) for j in range(y,v+1) if (i,j)!=(x,y))
    links = ET.Element(NS+'hyperlinks')
    rels = ET.Element(REL+'Relationships')

    def put(x,y,value,target=None):
        nonlocal last
        require((x,y) not in blocked, '合并区域冲突')
        while y>last:
            last+=1
            row=deepcopy(prototype)
            row.set('r',str(last))
            for c in row.iter(NS+'c'):
                pos=c.get('r').rstrip('0123456789')+str(last)
                c.set('r',pos)
                cells[pos]=c
            body.append(row)
        pos=get_column_letter(x)+str(y)
        c=cells[pos]
        require(not len(c) and len(value)<=32767,'单元格覆盖或过长')
        c.set('t','inlineStr')
        ET.SubElement(ET.SubElement(c,NS+'is'),NS+'t').text=value
        if target:
            key='rId'+str(len(links)+1)
            ET.SubElement(links,NS+'hyperlink',{'ref':pos,'{'+RID+'}id':key})
            ET.SubElement(rels,REL+'Relationship',Id=key,Type=RID+'/hyperlink',
                          TargetMode='External',Target=target)

    y=2 if sheet==1 else 3
    previous=None
    for number,r in enumerate(records,1):
        identity=f"{r['subject']} [{r['subject_id']}] {r['period']}"
        date=r['queried_at'][:10].replace('-','')
        for j,e in enumerate(r['evidence'] or [None],1):
            ref=f"{r['id']} / {j} {e['origin']}" if e else r['id']+' 缺档'
            ref+=declared_representation_label(e)
            if e and not e['pages']:
                ref+=' PNG旁证'
            if e and 'also_registered' in e:
                ref+=' 重复登记'
            status=' '.join([LABEL[r['status']],r['result'],ref])
            if sheet==1:
                while (3,y) in blocked or 41<=y<=43:  # sparse footer rows
                    y+=1
                x=3
                values=[str(number),r['role']+' '+identity,r['site'],r['query'],status,
                        r['remarks'],date,r['operator']]
            else:
                x=(3 if sheet==4 else 2)+(r['group']-1)*(4 if sheet==2 else 5)
                if sheet==2 and x==6:
                    y=max(5,y)  # reserved F3:I3, F4:I4
                if sheet==4:
                    if previous!=r['role']:
                        while (1,y) in blocked:
                            y+=1
                    if (1,y) not in blocked:
                        put(1,y,r['role'])
                    previous=r['role']
                put(2 if sheet==4 else 1,y,identity if sheet==4 else r['role']+' '+identity)
                values=[r['site']+' '+r['query'],status,r['remarks'],date,r['operator']]
                if sheet==2:
                    values[1]+=' '+values.pop(2)
            for offset,value in enumerate(values):
                put(x+offset,y,value,e['path'] if e and offset==(4 if sheet==1 else 1) else None)
            y+=1
    if len(links):
        root.insert(list(root).index(root.find(NS+'pageMargins')),links)
    dim=root.find(NS+'dimension')
    dim.set('ref',dim.get('ref').rstrip('0123456789')+str(last))
    return [last,range_boundaries(dim.get('ref'))[2]],rels


def build(template,records,book):
    path=safe_path(template)
    require(path.is_file() and path.stat().st_size==12750,'请选择已核准空表')
    raw=path.read_bytes()
    require(digest(raw)==PIN,'空表哈希不匹配')
    # Validate all bound source declarations before opening the new workbook output.
    for r in records:
        for e in r["evidence"]:
            declared_representation_label(e)
    dims=[]
    with ZipFile(BytesIO(raw)) as source, ZipFile(book,'x',ZIP_DEFLATED) as dest:
        for name in source.namelist():
            data=source.read(name)
            if name.startswith('xl/worksheets/sheet'):
                idx=int(name[-5])
                root=ET.fromstring(data)
                size,rels=fill(root,idx,[r for r in records if r['sheet']==idx])
                dims.append(size)
                data=ET.tostring(root,encoding='utf-8')
                if len(rels):
                    dest.writestr(f'xl/worksheets/_rels/sheet{idx}.xml.rels',
                                  ET.tostring(rels,encoding='utf-8'))
            dest.writestr(name,data)
    return dims


