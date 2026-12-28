"""Local explicit-mapping workbook preprocessor; no network, no legal conclusions."""
import argparse
import collections
import csv
import hashlib
import io
import json
import os
import re
import stat
import sys
import tempfile
import zipfile
from datetime import date, datetime, time
from decimal import Decimal, InvalidOperation
from pathlib import Path
if __package__:
    from . import project_roles as pr
else:
    import project_roles as pr

VERSION = 1
SUBJECT_FIELDS = ["subject_id","role","name","parent_id","holding_pct"]
MATTER_FIELDS = ["matter_id","subject_id","project_type","board","start_date","end_date","matter"]
FIELDS = ("subject_id","role","name","parent_id","parent_name","holding_pct","company_code",
          "start_date","end_date","matter")
ALIASES = {
    "subject_id": ("主体ID","主体编号","subject_id","内部主体编号"),
    "role": ("角色","职务","职位","主体类型","role","人员类别","身份/职务","身份／职务","身份及职务"),
    "name": ("姓名","名称","公司名称","企业名称","主体名称","发行人名称","子公司名称","name","查询对象","核查对象","被核查对象"),
    "parent_id": ("所属主体编号","上级主体编号","parent_id","母公司编号"),
    "parent_name": ("所属公司","所属企业","任职公司","母公司名称","上级公司","上级企业","直接股东名称"),
    "holding_pct": ("持股比例","股权比例","直接持股比例","出资比例","holding_pct","持股比例%","持股比例（%）","持股比例(%)"),
    "company_code": ("统一社会信用代码","统一信用代码","社会信用代码","uscc","company_code"),
    "start_date": ("报告期起始日","报告期开始日","起始日期","开始日期","start_date","报告期起"),
    "end_date": ("报告期截止日","报告期结束日","截止日期","结束日期","end_date","报告期止"),
    "matter": ("核查事项","网核事项","核查范围","matter"),
}
ROLE_NAMES = {
    "发行人":"issuer","发行人信息":"issuer","发行人基本信息":"issuer",
    "董事":"director","董事名单":"director","董事信息":"director",
    "监事":"supervisor","监事名单":"supervisor","监事信息":"supervisor",
    "高级管理人员":"executive","高管":"executive","高管名单":"executive",
    "高级管理人员名单":"executive","子公司":"subsidiary","子公司名单":"subsidiary",
    "子公司情况":"subsidiary","issuer":"issuer","director":"director",
    "supervisor":"supervisor","executive":"executive","subsidiary":"subsidiary",
    "上市公司":"listed_company","listed_company":"listed_company","标的企业":"target_company","标的公司":"target_company","target_company":"target_company","交易对方（企业）":"counterparty_company","counterparty_company":"counterparty_company",
    "可转债发行人":"bond_issuer","bond_issuer":"bond_issuer","激励对象候选":"incentive_candidate","incentive_candidate":"incentive_candidate",
    "被收购上市公司":"acquired_company","acquired_company":"acquired_company","企业收购人":"acquirer_company","acquirer_company":"acquirer_company",
    "受持续督导上市公司":"supervised_company","supervised_company":"supervised_company","保荐机构":"sponsor_company","sponsor_company":"sponsor_company",
}
ROLES = set(pr.ROLE_LABELS)
UNKNOWN = {"","未知","不详","未提供","待核","—","–","--","-","N/A","n/a"}
USCC_ALPHABET = "0123456789ABCDEFGHJKLMNPQRTUWXY"
USCC_WEIGHTS = (1,3,9,27,19,26,16,17,20,29,25,13,8,24,10,30,28)
MAX_BYTES = 24*1024*1024
MAX_UNZIP = 80*1024*1024
MAX_ROWS = 5001
MAX_COLS = 160
MAX_SHEETS = 40

class InputError(Exception):
    pass
class ReviewRequired(InputError):
    pass

def need(cond, msg):
    if not cond:
        raise InputError(msg)

def canonical(s):
    return re.sub(r"\s+", "", s).casefold() if isinstance(s,str) else ""

HEADER_LOOKUP={canonical(a): k for k, aa in ALIASES.items() for a in aa}

def read_source(path):
    path=Path(path)
    need(path.suffix.lower() in (".xlsx",".csv"),"只接受明确指定的 .xlsx/.csv")
    before=path.lstat()
    need(stat.S_ISREG(before.st_mode) and not path.is_symlink() and 0<before.st_size<=MAX_BYTES,
         "源须为不超过24MiB的普通文件，不接受链接或空文件")
    data=path.read_bytes()
    after=path.lstat()
    need(len(data)==before.st_size==after.st_size and before.st_mtime_ns==after.st_mtime_ns
         and before.st_ino==after.st_ino,"源文件读取期间变化")
    return data,hashlib.sha256(data).hexdigest()

def json_read(path):
    path=Path(path)
    need(path.is_file() and not path.is_symlink() and 0<path.stat().st_size<=4*1024*1024,
         "映射文件必须是明确指定的小型普通文件")
    with path.open(encoding="utf-8-sig") as f:
        return json.load(f)

def plain(value):
    return "" if value is None else str(value).strip()

def safe_text(value, where, optional=False, max_len=512):
    need(isinstance(value,str) or value is None, f"{where}: 需文本，不能猜测数字或日期")
    s=plain(value)
    if optional and not s: return ""
    need(bool(s) and len(s)<=max_len and s.isprintable(),
         f"{where}: 缺失、超长或含控制字符")
    need(not s.startswith(("=","+","-","@")),f"{where}: 疑似表格公式注入，拒绝")
    return s

def id_text(v, where):
    if isinstance(v,int) and not isinstance(v,bool):
        need(abs(v)<10**15,f"{where}: 数字内部ID超出Excel精确位数，建议另存文本")
        v=str(v)
    s=safe_text(v, where,max_len=64)
    need(bool(re.fullmatch(r"[A-Za-z0-9_-]{1,64}",s)),f"{where}: 主体ID须为ASCII字母数字下划线短横线")
    return s

def id_cell(c, where):
    if isinstance(c.value,(int,float)) and not isinstance(c.value,bool):
        need(c.number_format in ("General","0"),f"{where}: 数字ID显示格式可能含前导零，需文本副本")
    return id_text(c.value,where)

class Cell:
    def __init__(self,value=None,typ=None,fmt="General"):
        self.value=value
        self.data_type=typ
        self.number_format=fmt or "General"

class Tab:
    def __init__(self,index,worksheet=None,records=None):
        self.index=index
        self.sheet=worksheet
        self.records=records
        self.hidden=bool(worksheet is not None and worksheet.sheet_state!="visible")
        self.max_row=worksheet.max_row if worksheet is not None else len(records)
        self.max_col=worksheet.max_column if worksheet is not None else max(map(len,records),default=0)
        self.kind=ROLE_NAMES.get(worksheet.title) if worksheet is not None else None
        self.merges=list(worksheet.merged_cells.ranges) if worksheet is not None else []
        need(self.max_row<=MAX_ROWS and self.max_col<=MAX_COLS,"工作表超出安全行列限制")
        self.hidden_cols=set()
        if worksheet is not None:
            for dim in worksheet.column_dimensions.values():
                if dim.hidden:
                    self.hidden_cols.update(range(dim.min,min(self.max_col,dim.max)+1))

    def cell(self,r,c):
        if self.sheet is not None: return self.sheet.cell(r,c)
        if r>len(self.records) or c>len(self.records[r-1]): return Cell()
        v=self.records[r-1][c-1]
        return Cell(v,"f" if isinstance(v,str) and v.lstrip().startswith("=") else "s")
    def merged(self,r,c):
        return any(x.min_row<=r<=x.max_row and x.min_col<=c<=x.max_col for x in self.merges)
    def row_hidden(self,r):
        return bool(self.sheet is not None and getattr(self.sheet.row_dimensions.get(r),"hidden",False))

def workbook(path,data):
    if Path(path).suffix.lower()==".csv":
        try: content=data.decode("utf-8-sig")
        except UnicodeDecodeError: raise InputError("CSV只接受UTF-8或UTF-8 BOM，先另存副本")
        records=list(csv.reader(io.StringIO(content,newline=""),strict=True))
        need(records and len(records)<=MAX_ROWS,"CSV空白或行数超限")
        return [Tab(1,records=records)],False
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        info=z.infolist()
        need(len(info)<=2000 and sum(i.file_size for i in info)<=MAX_UNZIP,"工作簿压缩内容超出安全限制")
        need(all(not i.flag_bits&1 for i in info),"不接受加密工作簿")
        need(all(not i.filename.startswith(("/","\\")) and ".." not in i.filename.replace("\\","/").split("/") for i in info),
             "工作簿ZIP路径异常")
        links=any(i.filename.lower().startswith("xl/externallinks/") for i in info)
        need(not any(i.filename.lower().endswith("vbaproject.bin") for i in info),"不接受宏工作簿")
    try: import openpyxl
    except ImportError: raise InputError("本机缺少openpyxl，XLSX暂不能读取；可用CSV替代")
    wb=openpyxl.load_workbook(io.BytesIO(data),data_only=False,read_only=False,keep_links=False)
    need(len(wb.worksheets)<=MAX_SHEETS,"工作表数超限")
    return [Tab(i,s) for i,s in enumerate(wb.worksheets,1)],links

def header_guess(tab):
    candidates=[]
    for r in range(1,min(tab.max_row,12)+1):
        by=collections.defaultdict(list)
        for c in range(1,tab.max_col+1):
            key=HEADER_LOOKUP.get(canonical(tab.cell(r,c).value))
            if key: by[key].append(c)
        candidates.append((sum(len(v)==1 for v in by.values()),r,dict(by)))
    _,r,by=max(candidates,key=lambda q:(q[0],-q[1]),default=(0,1,{}))
    return r,by

def inspect_data(tabs,sha,has_links,header_overrides):
    report=[]
    for tab in tabs:
        r,by=header_guess(tab)
        if tab.index in header_overrides:
            r=header_overrides[tab.index]
            need(1<=r<=tab.max_row,f"工作表{tab.index}: 表头行超界")
            by=collections.defaultdict(list)
            for c in range(1,tab.max_col+1):
                k=HEADER_LOOKUP.get(canonical(tab.cell(r,c).value))
                if k: by[k].append(c)
        counts=collections.Counter()
        for rr in range(r+1,tab.max_row+1):
            for c in range(1,tab.max_col+1):
                cell=tab.cell(rr,c);v=cell.value
                if cell.data_type=="f": counts["formula"]+=1
                elif cell.data_type=="e":counts["error"]+=1
                elif v is None or v=="": counts["blank"]+=1
                elif isinstance(v,bool):counts["boolean"]+=1
                elif isinstance(v,(datetime,date)):counts["date"]+=1
                elif isinstance(v,(int,float)):counts["percent_styled" if "%" in cell.number_format else "number"]+=1
                else:counts["text"]+=1
        mapping={k:cols[0] for k,cols in by.items() if len(cols)==1}
        # Duplicate/competing relationship headers are NOT a reason to default ownership
        # to the primary issuer. Leave the mode undecided until user explicitly chooses.
        parent_candidates=sum(len(by.get(k,[])) for k in ("parent_id","parent_name"))
        parent_mode=("" if parent_candidates>1 else "column_id" if "parent_id" in mapping else
                     "column_name" if "parent_name" in mapping else
                     "none" if tab.kind in ("issuer","listed_company","target_company","counterparty_company","bond_issuer","acquired_company","acquirer_company","supervised_company","sponsor_company") else "issuer_explicit")
        report.append({"sheet":tab.index,"include":False,"sheet_kind_suggestion":tab.kind,
            "hidden_columns":sorted(tab.hidden_cols),"hidden_header":tab.row_hidden(r),
            "hidden_sheet":tab.hidden,"include_hidden":False,"allow_truncated_rows":False,"exclusion_reason":"","header_row":r,
            "first_data_row":r+1,"last_data_row":tab.max_row,
            "dimensions":{"rows":tab.max_row,"columns":tab.max_col},
            "columns":mapping,"ambiguous_header_candidates":{k:v for k,v in by.items() if len(v)>1},
            "unrecognized_columns":[c for c in range(1,tab.max_col+1) if c not in [j for a in by.values() for j in a]],
            "types_below_header":dict(counts),"merged_range_count":len(tab.merges),
            "hidden_data_rows":sum(tab.row_hidden(i) for i in range(r+1,tab.max_row+1)),
            "fixed_role":tab.kind if "role" not in mapping else None,
            "role_values":dict(ROLE_NAMES),"generated_ids": "subject_id" not in mapping,
            "parent_mode":parent_mode,
            "percentage_mode":"require_explicit_unit",
            "fixed_matters":[]})
    need(set(header_overrides)<=set(t.index for t in tabs),"未知工作表编号")
    return {"schema":VERSION,"source_sha256":sha,"confirmed":False,"external_links_detected":has_links,
            "project":{"project_type":"","board":"","start_date":"","end_date":""},
            "sheets":report,"notice":"仅提议映射。未展示源工作表名称、陌生表头和任何单元格原值；列号从1开始。确认后填写项目、角色、父主体、比例模式及核查事项，并显式include。"}

def column_value(tab,row,cols,field):
    col=cols.get(field)
    if col is None: return Cell()
    where=f"工作表{tab.index} R{row}C{col}"
    need(not tab.merged(row,col),f"{where}: 映射列有合并单元格，先人工整理副本")
    c=tab.cell(row,col)
    need(c.data_type not in ("f","e"),f"{where}: 映射字段为公式或错误，先人工确认并以值另存副本")
    return c

def exact_date(c,where):
    v=c.value
    if isinstance(v,datetime):
        need(v.time()==time(0),f"{where}: 含时分秒，拒绝自动截断")
        return v.date().isoformat(),"excel_date"
    if isinstance(v,date): return v.isoformat(),"excel_date"
    if isinstance(v,str):
        s=v.strip()
        parts=re.fullmatch(r"(\d{4})[-/](\d{1,2})[-/](\d{1,2})",s) or re.fullmatch(r"(\d{4})年(\d{1,2})月(\d{1,2})日",s)
        need(bool(parts),f"{where}: 日期非明确年月日；不猜测含糊日期或数字")
        if "/" in s: need(s.count("/")==2 and "-" not in s,f"{where}: 日期分隔符混用")
        try: return date(*map(int,parts.groups())).isoformat(),"text_date"
        except ValueError: raise InputError(f"{where}: 无效日期")
    raise InputError(f"{where}: 需明确日期；数值序号未注明Excel日期格式")

def percent(c,mode,where):
    v=c.value
    if v is None or (isinstance(v,str) and v.strip() in UNKNOWN):return "","unknown"
    if isinstance(v,bool):raise InputError(f"{where}: 持股比例不能是布尔值")
    s=plain(v)
    explicit=s.endswith(("%","％"))
    styled=(isinstance(v,(float,int)) and not isinstance(v,bool) and "%" in c.number_format)
    if explicit:s=s[:-1].strip()
    need(re.fullmatch(r"\d+(?:\.\d+)?",s) is not None,f"{where}: 比例不是明确的非负十进制")
    try:d=Decimal(s)
    except InvalidOperation:raise InputError(f"{where}: 无效比例")
    if styled: d*=100; trans="excel_fraction_percent_format"
    elif explicit: trans="text_percent"
    elif mode=="percent_points":trans="confirmed_percent_points"
    elif mode=="fraction":d*=100;trans="confirmed_fraction"
    else:raise InputError(f"{where}: 纯数字比例无单位；需明确 percent_points 或 fraction")
    need(0<=d<=100,f"{where}: 百分比超出0–100范围")
    out=format(d,"f").rstrip("0").rstrip(".") if "." in format(d,"f") else format(d,"f")
    return out or "0",trans

def uscc(c,where):
    if c.value is None or (isinstance(c.value,str) and c.value.strip() in UNKNOWN): return "","unknown"
    s=safe_text(c.value,where,max_len=18).upper()
    need(len(s)==18 and all(ch in USCC_ALPHABET for ch in s),f"{where}: 统一信用代码需18位合法字符")
    checksum=USCC_ALPHABET[(31-sum(USCC_ALPHABET.index(ch)*w for ch,w in zip(s[:17],USCC_WEIGHTS))%31)%31]
    need(s[-1]==checksum,f"{where}: 统一信用代码校验位不符")
    return s,"format_checksum_only"

def build(tabs,plan,sha,has_links):
    need(isinstance(plan,dict) and plan.get("schema")==VERSION and plan.get("source_sha256")==sha,
         "映射与源SHA256不匹配，重新分析并确认")
    if plan.get("confirmed") is not True: raise ReviewRequired("拟映射尚未确认；不能转换")
    if has_links:raise ReviewRequired("工作簿含外链；需人工另存为无外链值副本，拒绝自动读取外部源")
    proj=plan.get("project",{})
    ptype=proj.get("project_type")
    need(ptype in pr.PROJECT_TYPES,"请选择明确支持的项目类型；其他类型需另行配置和审查")
    rootroles=pr.root_roles(ptype);primaryrole=pr.primary_role(ptype)
    board=safe_text(proj.get("board"),"板块",max_len=100)
    need(pr.board_allowed(ptype,board),"可转债、股权激励、上市公司收购和持续督导仅支持明确选择沪市主板、深市主板、科创板、创业板；其他板块须独立核实")
    start,_=exact_date(Cell(proj.get("start_date")),"项目开始日期")
    end,_=exact_date(Cell(proj.get("end_date")),"项目截止日期")
    need(start<=end,"项目报告期间倒置")
    items=plan.get("sheets",[])
    need(isinstance(items,list) and items,"缺少工作表映射")
    ids=[s.get("sheet") for s in items]
    need(len(ids)==len(set(ids)) and set(ids)==set(t.index for t in tabs),"工作表必须逐一保留唯一映射，明确排除不需导入的表")
    by={t.index:t for t in tabs}
    records=[]; issues=[]; skipped=[]; sheet_review=[]
    for spec in items:
        ix=spec["sheet"]; tab=by[ix]
        if spec.get("include") is not True:
            skipped.append(ix);sheet_review.append({"sheet":ix,"include":False});continue
        if tab.hidden and spec.get("include_hidden") is not True:raise ReviewRequired(f"工作表{ix}: 隐藏表需要明确include_hidden")
        hdr=spec.get("header_row"); first=spec.get("first_data_row");last=spec.get("last_data_row")
        need(all(type(k) is int for k in (hdr,first,last)) and 1<=hdr<first<=last<=tab.max_row,f"工作表{ix}: 行范围非法")
        cols=spec.get("columns")
        need(isinstance(cols,dict) and set(cols)<=set(FIELDS) and "name" in cols
             and len(set(cols.values()))==len(cols) and all(type(v) is int and 1<=v<=tab.max_col for v in cols.values()),
             f"工作表{ix}: 字段列号无效或重复，需名称列")
        hidden = sorted(tab.hidden_cols.intersection(cols.values()))
        if hidden:
            raise ReviewRequired(f"工作表{ix}: 映射列{hidden}隐藏，请取消该映射或在副本中取消隐藏并复核")
        if tab.row_hidden(hdr) and spec.get("include_hidden") is not True:
            raise ReviewRequired(f"工作表{ix}: 表头行隐藏，须明确include_hidden")
        need(all(not tab.merged(hdr,c) for c in cols.values()),f"工作表{ix}: 映射表头含合并单元格，先整理副本")
        excluded_rows=[r for r in range(hdr+1,tab.max_row+1)
                      if not first<=r<=last and any(tab.cell(r,c).value not in (None,"") for c in cols.values())]
        if excluded_rows and spec.get("allow_truncated_rows") is not True:
            raise ReviewRequired(f"工作表{ix}: 所选范围外还有映射列内容；须明确allow_truncated_rows及原因")
        reason=safe_text(spec.get("exclusion_reason"),f"工作表{ix}: 排除行原因") if excluded_rows else ""
        sheet_entry={"sheet":ix,"include":True,"header_row":hdr,"first_data_row":first,"last_data_row":last,
                     "mapped_columns":cols,"include_hidden":spec.get("include_hidden") is True,
                     "excluded_nonempty_mapped_rows":excluded_rows,"exclusion_reason":reason,
                     "empty_mapped_rows_with_unmapped_content":[]}
        sheet_review.append(sheet_entry)
        fixed=spec.get("fixed_role"); generated=spec.get("generated_ids")
        need(("role" in cols and fixed is None) or ("role" not in cols and pr.allowed(ptype,fixed)),f"工作表{ix}: 须明确固定角色或角色列，不能并用")
        need((generated is True and "subject_id" not in cols) or (generated is False and "subject_id" in cols),
             f"工作表{ix}: 必须确认使用原有内部ID或生成内部ID")
        mode=spec.get("parent_mode")
        need(mode in ("none","issuer_explicit","column_id","column_name"),f"工作表{ix}: 须明确所属关系模式")
        need((mode=="column_id") == ("parent_id" in cols) and (mode=="column_name") == ("parent_name" in cols),
             f"工作表{ix}: 所属关系列与模式不一致")
        pct_mode=spec.get("percentage_mode")
        need(pct_mode in ("require_explicit_unit","percent_points","fraction"),f"工作表{ix}: 持股转换模式无效")
        fm=spec.get("fixed_matters",[])
        need(isinstance(fm,list),f"工作表{ix}: 固定核查事项应为列表")
        need(("matter" in cols and not fm) or ("matter" not in cols and fm),f"工作表{ix}: 须明确核查事项列或固定事项，不自动推断法律范围")
        for row in range(first,last+1):
            cells={k:column_value(tab,row,cols,k) for k in cols}
            if not any(c.value not in (None,"") for c in cells.values()):
                if any(tab.cell(row,c).value not in (None,"") for c in range(1,tab.max_col+1) if c not in cols.values()):
                    sheet_entry["empty_mapped_rows_with_unmapped_content"].append(row)
                    issues.append({"sheet":ix,"row":row,"reason":"unmapped_content_without_subject_review"})
                continue
            w=f"工作表{ix} R{row}"
            if tab.row_hidden(row) and spec.get("include_hidden") is not True:
                raise ReviewRequired(f"{w}: 隐藏数据行须明确include_hidden")
            name=safe_text(cells["name"].value,w+" 名称")
            sid=f"S{ix:02}R{row:06}" if generated else id_cell(cells["subject_id"],w+" ID")
            role=fixed
            if "role" in cols:
                rv=safe_text(cells["role"].value,w+" 角色")
                role=spec.get("role_values",{}).get(rv)
                need(pr.allowed(ptype,role),f"{w}: 角色不适用于该项目或未明确映射；不得猜测具体身份")
            need(pr.allowed(ptype,role),f"{w}: 角色不适用于该项目")
            if role in rootroles:need(mode=="none" or (mode in ("column_id","column_name") and not plain(cells.get("parent_id",cells.get("parent_name",Cell())).value)),f"{w}: 独立项目主体不得虚构所属")
            else:need(mode!="none",f"{w}: 必须明确所属关系")
            parent_ref=""
            if mode in ("column_id","column_name") and role not in rootroles:
                pc=cells["parent_id" if mode=="column_id" else "parent_name"].value
                parent_ref=id_cell(cells["parent_id"],w+" 所属ID") if mode=="column_id" else safe_text(pc,w+" 所属名称")
            pct="";pct_t="not_applicable"
            if role=="subsidiary":
                pct,pct_t=percent(cells.get("holding_pct",Cell()),pct_mode,w+" 持股")
                if not pct:issues.append({"subject_id":sid,"reason":"holding_percentage_unknown","row":row,"sheet":ix})
            elif cells.get("holding_pct",Cell()).value not in (None,""):raise InputError(f"{w}: 非子公司不可填持股比例")
            code="";code_t="not_applicable"
            if role in pr.CORPORATE:
                code,code_t=uscc(cells.get("company_code",Cell()),w+" 统一信用代码")
                if not code:issues.append({"subject_id":sid,"reason":"company_code_unknown","row":row,"sheet":ix})
                else:issues.append({"subject_id":sid,"reason":"company_code_format_only_identity_unverified","row":row,"sheet":ix})
            elif cells.get("company_code",Cell()).value not in (None,""):raise InputError(f"{w}: 人员行拒绝读取公司代码/个人证件")
            sd,st=(exact_date(cells["start_date"],w+" 开始日期") if "start_date" in cols else (start,"project_confirmed"))
            ed,et=(exact_date(cells["end_date"],w+" 截止日期") if "end_date" in cols else (end,"project_confirmed"))
            need(sd<=ed and start<=sd<=ed<=end,f"{w}: 日期倒置或超出已确认项目期间")
            matters=[safe_text(cells["matter"].value,w+" 事项")] if "matter" in cols else [safe_text(m,w+" 固定事项") for m in fm]
            need(len(set(matters))==len(matters),f"{w}: 固定事项重复")
            records.append(dict(subject_id=sid,role=role,name=name,parent_mode=mode,parent_ref=parent_ref,
                     holding_pct=pct,company_code=code, start_date=sd,end_date=ed,matters=matters,
                     source={"sheet":ix,"row":row,"columns":cols,"transform":{"id":"generated_internal_only" if generated else "explicit_source_id","percentage":pct_t,"company_code":code_t,"start":st,"end":et,"role":"confirmed_fixed" if fixed else "confirmed_mapping","matter":"source_column" if "matter" in cols else "confirmed_fixed"}}))
    need(records,"没有已明确纳入的有效记录")
    byid={r["subject_id"]:r for r in records};need(len(byid)==len(records),"主体ID重复，需人工消歧")
    issuers=[r for r in records if r["role"]==primaryrole];need(len(issuers)==1,"必须有且仅有一个明确项目主主体")
    need(pr.supporting_roles_present(ptype,[r["role"] for r in records]),"上市公司收购须明确企业收购人，持续督导须明确保荐机构")
    names=collections.defaultdict(list); codes=collections.defaultdict(list)
    for r in records:
        names[r["name"]].append(r)
        if r["company_code"]:codes[r["company_code"]].append(r)
    for group in names.values():
        if len(group)>1:
            issues.extend({"subject_id":r["subject_id"],"reason":"same_name_distinct_internal_id_review"} for r in group)
    for group in codes.values():
        need(len(group)==1,"统一信用代码重复；需人工确认并合并同一企业后再转换")
    for r in records:
        s=r["subject_id"];mode=r["parent_mode"]
        if r["role"] in rootroles:parent=""
        elif mode=="issuer_explicit":parent=issuers[0]["subject_id"]
        elif mode=="column_id":parent=r["parent_ref"]
        else:
            matches=[x for x in names.get(r["parent_ref"],[]) if pr.permitted_parent(ptype,r["role"],x["role"])]
            need(len(matches)==1,f"{s}: 所属名称无唯一企业，改用明确内部ID")
            parent=matches[0]["subject_id"]
        r["parent_id"]=parent
    for r in records:
        seen={r["subject_id"]};node=r
        while node["role"] not in rootroles:
            p=node["parent_id"]
            need(p not in seen and p in byid and pr.permitted_parent(ptype,node["role"],byid[p]["role"]),
                 f"{r['subject_id']}: 所属企业缺失、无效或形成循环")
            seen.add(p);node=byid[p]
    sub=[];mat=[];identity=[];audit_rows=[]
    for r in records:
        sub.append([r[k] for k in SUBJECT_FIELDS])
        for i,m in enumerate(r["matters"],1):
            mid=f"M{len(mat)+1:06}"
            mat.append([mid,r["subject_id"],ptype,board,r["start_date"],r["end_date"],m])
            audit_rows.append({"matter_id":mid,"subject_id":r["subject_id"],**r["source"]})
        if r["role"] in pr.CORPORATE:
            identity.append([r["subject_id"],r["company_code"],"format_only_pending_human_review" if r["company_code"] else "unknown_pending_human_review"])
    audit={"schema":VERSION,"source_sha256":sha,"verified":False,"status":"PENDING_REVIEW",
            "mapping_semantic_sha256":mapping_semantic_digest(plan),
           "excluded_sheet_indices":skipped,"project":{"project_type":ptype,"board":board,"start_date":start,"end_date":end},
           "sheets_review":sheet_review,"source_locations":audit_rows,
           "issues":issues,"note":"源定位及字段转换记录；代码校验不证明身份；事项未核，不是查无或法律判断。"}
    return sub,mat,identity,audit

def write_csv(path,head,rows):
    with path.open("x",encoding="utf-8-sig",newline="") as f:
        writer=csv.writer(f);writer.writerow(head);writer.writerows(rows)

def write_json(path,obj):
    with path.open("x",encoding="utf-8") as f:json.dump(obj,f,ensure_ascii=False,indent=2);f.write("\n")

STAGE_FILES=("subjects.csv","matters.csv","identity_candidates.csv","import-review.json")

def mapping_semantic_digest(plan):
    return hashlib.sha256(json.dumps(plan,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode("utf8")).hexdigest()


def stage_fingerprint(hashes):
    # Same exact four-file digest used when the existing adopter reviews the stage.
    need(set(hashes)==set(STAGE_FILES) and all(isinstance(v,str) and re.fullmatch(r"[0-9a-f]{64}",v) for v in hashes.values()),"暂存摘要字段不完整")
    return hashlib.sha256(json.dumps(hashes,sort_keys=True).encode()).hexdigest()


def save_output(out,product):
    out=Path(out)
    need(not out.exists() and not out.is_symlink() and out.parent.is_dir(),"输出必须为不存在的新目录，父目录已存在")
    sub,mat,identity,audit=product
    with tempfile.TemporaryDirectory(prefix=".case-import-",dir=out.parent) as tmp:
        p=Path(tmp)/"result";p.mkdir()
        write_csv(p/"subjects.csv",SUBJECT_FIELDS,sub)
        write_csv(p/"matters.csv",MATTER_FIELDS,mat)
        write_csv(p/"identity_candidates.csv",["subject_id","company_code","status"],identity)
        for file in ("subjects.csv","matters.csv","identity_candidates.csv"):
            audit.setdefault("outputs_sha256",{})[file]=hashlib.sha256((p/file).read_bytes()).hexdigest()
        write_json(p/"import-review.json",audit)
        fingerprint=stage_fingerprint({**audit["outputs_sha256"],"import-review.json":hashlib.sha256((p/"import-review.json").read_bytes()).hexdigest()})
        need(not out.exists() and not out.is_symlink(),"输出目录已出现，拒绝覆盖")
        os.rename(p,out)
    return {"subjects":len(sub),"matters":len(mat),"pending_issues":len(audit["issues"]),
            "status":"PENDING_REVIEW","verified":False,"fingerprint":fingerprint,"mapping_semantic_sha256":audit["mapping_semantic_sha256"]}

def main(argv=None):
    parser=argparse.ArgumentParser(prog="case_import",description="本地脱敏映射提议与确认转换；不联网")
    sub=parser.add_subparsers(dest="action",required=True)
    a=sub.add_parser("inspect");a.add_argument("source");a.add_argument("proposal")
    a.add_argument("--header",action="append",default=[],help="工作表编号:表头行")
    b=sub.add_parser("convert");b.add_argument("source");b.add_argument("mapping");b.add_argument("output")
    b.add_argument("--confirm",action="store_true",help="明确同意已人工复核拟映射")
    args=parser.parse_args(argv)
    try:
        data,sha=read_source(args.source);tabs,links=workbook(args.source,data)
        if args.action=="inspect":
            headers={}
            for item in args.header:
                need(re.fullmatch(r"\d+:\d+",item) is not None,"--header需要工作表编号:表头行")
                q,r=map(int,item.split(":"));need(q not in headers,"重复指定表头");headers[q]=r
            plan=inspect_data(tabs,sha,links,headers)
            write_json(Path(args.proposal),plan)
            result={"status":"MAPPING_PROPOSED_NOT_CONFIRMED","sheets":len(tabs),"source_sha256":sha,
                    "verified":False}
        else:
            if not args.confirm:raise ReviewRequired("必须明确指定--confirm")
            plan=json_read(args.mapping)
            product=build(tabs,plan,sha,links)
            need(read_source(args.source)[1]==sha,"源文件转换期间变化，拒绝写入")
            result=save_output(args.output,product)
        print(json.dumps(result,ensure_ascii=False))
        return 0
    except ReviewRequired as exc:
        print(str(exc),file=sys.stderr);return 3
    except InputError as exc:
        print(str(exc),file=sys.stderr);return 2
    except (OSError,ValueError,TypeError,KeyError,IndexError,csv.Error,zipfile.BadZipFile,InvalidOperation) as exc:
        # Do not echo input values, path names or third-party parser text.
        print("输入、映射、格式或文件错误："+type(exc).__name__,file=sys.stderr);return 2
    except Exception as exc:
        # Source parsers may raise their own exceptions; avoid leaking document data.
        print("无法读取或处理工作簿："+type(exc).__name__,file=sys.stderr);return 2

if __name__=="__main__":sys.exit(main())

