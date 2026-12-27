"""Offline four-view export. Never import the template as an editable workbook."""
import argparse
import hashlib
import ipaddress
import json
import math
import os
from pathlib import Path
import re
import shutil
import sys
from datetime import datetime
from io import BytesIO
from zipfile import ZipFile
from urllib.parse import urlsplit, parse_qsl

NAMES = ["发行人信用", "证券核查", "诉讼及处罚", "进一步核查"]
GROUPS = [
    ["发行人信用"], ["证券监管", "证券交易所"],
    ["企业公示", "商业旁证", "信用", "裁判文书", "执行", "失信", "税务", "搜索处罚"],
    ["市场监管", "证券监管", "执行", "其他"]]
WIDTH = [10, 9, 41, 22]
LABEL = dict(pending="待核", blocked="受阻", failed="失败", partial="部分",
             positive="人工登记命中", zero="人工登记限定范围零结果")
TEXT = ("query", "period", "remarks", "result", "queried_at", "operator")


def require(ok, why):
    if not ok:
        raise ValueError(why)


def safe_path(p):
    # Local files only, including on Windows. Check components before opening.
    p = Path(p)
    require(not str(p).startswith(("//", "\\\\")) and not (p.drive and not p.is_absolute()),
            "不支持网络或驱动器相对路径")
    p = p.absolute()
    for q in [*reversed(p.parents), p]:
        require(q.name != ".." and ":" not in q.name and not q.is_symlink(), "不支持链接或回退路径")
        if q.exists():
            require(not (getattr(q.lstat(), "st_file_attributes", 0) & 1024), "不支持重解析点")
    return p


def digest(b):
    return hashlib.sha256(b).hexdigest()


def write_json(path, obj):
    with path.open("x", encoding="utf8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)


def slug(s):
    return "x-" + re.sub(r"[^a-zA-Z0-9\u4e00-\u9fff_-]", "_", s)[:12] + "-" + digest(s.encode())[:8]


def pairs(items):
    obj = dict(items)
    require(len(obj) == len(items), "JSON 键重复")
    return obj


def validate(data):
    require(isinstance(data, dict) and set(data) == {"project", "records"}, "清单结构不符")
    text(data["project"])
    records = data["records"]
    require(isinstance(records, list) and 0 < len(records) <= 10000, "记录数不符")
    ids, names = set(), {}
    base = {"id", "subject_id", "subject", "role", "site", "status"}
    for r in records:
        require(isinstance(r, dict) and set(r) <= base | set(TEXT) |
                {"sheet", "group", "evidence", "verified"}, "记录含未定义字段")
        for k in base:
            text(r[k])
        for k in TEXT:
            text(r.setdefault(k, ""), optional=True)
        require(r["id"] not in ids, "任务 ID 重复")
        ids.add(r["id"])
        require(names.setdefault(r["subject_id"], r["subject"]) == r["subject"], "主体 ID 冲突")
        s, g = r["sheet"], r["group"]
        require(type(s) is int and type(g) is int and 1 <= s <= 4 and
                1 <= g <= len(GROUPS[s-1]), "工作表或分组越界")
        status = r["status"]
        require(status in LABEL and type(r.setdefault("verified", False)) is bool, "状态不符")
        if r["queried_at"]:
            require(re.fullmatch(r"\d{4}-\d\d-\d\d(?:[T ]\d\d:\d\d.*)?", r["queried_at"]),
                    "日期格式不符")
            datetime.fromisoformat(r["queried_at"])
        require(isinstance(r.setdefault("evidence", []), list), "材料须为数组")
        if status in ("positive", "zero"):
            require(r["verified"] and all(r[k].strip() for k in ("query", "result", "queried_at")),
                    "结果须人工核对查询、时间及内容")
        else:
            require(not r["verified"] and not r["result"], "未核状态不得登记结果")


def text(value, optional=False):
    require(type(value) is str and len(value) <= 2000 and value.isprintable()
            and (optional or value.strip()), "文本缺失、过长或含控制字符")


def inspect_file(blob, ext):
    if ext == ".pdf":
        from pypdf import PdfReader
        require(blob.startswith(b"%PDF-") and blob.rstrip().endswith(b"%%EOF"), "PDF 截断或格式不符")
        reader = PdfReader(BytesIO(blob), strict=True)
        require(not reader.is_encrypted and len(reader.pages) > 0, "PDF 加密或无页")
        for page in reader.pages:
            require(page.mediabox.width > 0 and page.mediabox.height > 0, "页面尺寸无效")
        return len(reader.pages)
    from PIL import Image
    with Image.open(BytesIO(blob), formats=["PNG"]) as im:
        im.verify()
    with Image.open(BytesIO(blob), formats=["PNG"]) as im:
        im.load()
    return 0


def validate_source(e):
    """Optional operator-reported metadata; this never verifies the site or queries it."""
    has_url = "source_url" in e
    has_time = "captured_at" in e
    require(has_url == has_time, "来源网址与采集时间须同时提供")
    if not has_url:
        return
    require(e["origin"] != "synthetic", "合成材料不得申报真实网址与采集时间")
    url, at = e["source_url"], e["captured_at"]
    text(url); text(at)
    require(not re.search(r"[\\\s]", url), "来源网址格式不符")
    u = urlsplit(url)
    require(u.scheme.lower() in ("https", "http") and u.hostname and
            u.username is None and u.password is None and "." in u.hostname and
            not u.hostname.lower().endswith((".local", ".internal", ".localhost")),
            "来源必须为普通公开HTTP(S)网址，不得包含登录凭证")
    host = u.hostname.encode("idna").decode("ascii")
    require(re.fullmatch(r"[A-Za-z0-9.-]+", host) and
            all(n and len(n)<=63 and n[0]!="-" and n[-1]!="-" for n in host.split(".")),
            "来源域名格式不符")
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        ip = None
    require(ip is None or ip.is_global, "来源网址不得使用本机或内网IP")
    require(not any(k.lower() in {"token", "access_token", "refresh_token",
            "session", "sessionid", "sid", "password", "secret", "apikey",
            "api_key", "authorization", "auth", "ticket", "signature"}
            for k, _ in parse_qsl(u.query, keep_blank_values=True)),
            "来源网址可能带有凭证，请提供无凭证的原网址")
    d = datetime.fromisoformat(at)
    require("T" in at and d.tzinfo is not None and d.utcoffset() is not None,
            "采集时间必须包含具体时间与时区")


DECLARED_REPRESENTATIONS = frozenset(("ORIGINAL_PDF", "HOSTED_RENDER_SCREENSHOT",
    "LOCAL_SCREENSHOT", "PRINTED_PDF", "OTHER_PUBLIC_SUPPORT", "UNSPECIFIED"))
METADATA_STATES = frozenset(("REPORTED", "SYNTHETIC_SOURCE", "SOURCE_URL_NOT_EXPORTABLE",
    "SOURCE_METADATA_INVALID", "SOURCE_METADATA_NOT_PROVIDED"))

def source_metadata(e):
    """Bound metadata is a statement, not an authenticity or coverage finding."""
    meta=e.get("source_metadata")
    if meta is None:
        return None
    common={"binding_kind","manifest_sha256","declared_representation","representation_basis",
            "official_origin_bytes_verified","source_identity_verified_by_program",
            "full_site_coverage","metadata_state","synthetic","declared_captured_at"}
    manual={"document_no","category","decision_date","publication_date","date_basis",
            "document_pages_declared","page_from","page_to"}
    handoff={"handoff_page_number"}
    scoped={"selection_sha256","query_mode","observed_total","display_cap","date_filter","historical_clearance","query_name","category","submitted_at"}
    require(type(meta) is dict and meta.get("binding_kind") in ("MANUAL_PUBLIC_SINGLE","HANDOFF","SCOPED_PUBLIC_ZERO"),"SOURCE_METADATA_SCHEMA")
    is_manual=meta["binding_kind"]=="MANUAL_PUBLIC_SINGLE"
    is_scoped=meta["binding_kind"]=="SCOPED_PUBLIC_ZERO"
    require(set(meta)==common|(manual if is_manual else scoped if is_scoped else handoff)|({"identity_evidence_state"} if is_manual and "identity_evidence_state" in meta else set()),"SOURCE_METADATA_SCHEMA")
    require(re.fullmatch(r"[a-f0-9]{64}",meta["manifest_sha256"] or "") is not None,"SOURCE_METADATA_HASH")
    require(all(meta[k] is False for k in ("official_origin_bytes_verified","source_identity_verified_by_program","full_site_coverage")),"SOURCE_METADATA_OVERCLAIM")
    require(type(meta["synthetic"]) is bool and meta["synthetic"]==(e["origin"]=="synthetic"),"SOURCE_METADATA_SYNTHETIC")
    require(e["origin"] in ("synthetic","supplement"),"SOURCE_METADATA_ORIGIN")
    require(meta["metadata_state"] in METADATA_STATES and
        (meta["metadata_state"]=="REPORTED")==("source_url" in e) and
        (meta["metadata_state"]=="SYNTHETIC_SOURCE")==meta["synthetic"],"SOURCE_METADATA_STATE")
    declared_at=meta["declared_captured_at"]
    if declared_at is not None:
        text(declared_at)
        require("T" in declared_at and datetime.fromisoformat(declared_at).utcoffset() is not None,"SOURCE_CAPTURE_TIME")
    if "captured_at" in e:require(e["captured_at"]==declared_at,"SOURCE_CAPTURE_TIME")
    kind=meta["declared_representation"]
    require(kind in DECLARED_REPRESENTATIONS,"SOURCE_REPRESENTATION")
    if is_manual:
        if "identity_evidence_state" in meta:require(kind=="ORIGINAL_PDF" and meta["identity_evidence_state"]=="EMBEDDED_USCC_NOT_FOUND_CANDIDATE_ONLY","SOURCE_IDENTITY_STATE")
        require(kind!="UNSPECIFIED" and meta["representation_basis"]=="OPERATOR_DECLARED_MANIFEST","SOURCE_REPRESENTATION")
        for k in ("document_no","category","decision_date"):
            text(meta[k])
        for k in ("decision_date","publication_date"):
            if meta[k] or k=="decision_date":
                require(re.fullmatch(r"\d{4}-\d{2}-\d{2}",meta[k]) is not None,"SOURCE_DATE")
                datetime.fromisoformat(meta[k])
        require(meta["date_basis"]=="decision","SOURCE_DATE_BASIS")
        a,b,n=(meta[k] for k in ("page_from","page_to","document_pages_declared"))
        require(all(type(x) is int for x in (a,b,n)) and 1<=a<=b<=n<=10000,"SOURCE_PAGE_RANGE")
        ext=Path(e["path"]).suffix.lower()
        require(kind not in ("ORIGINAL_PDF","PRINTED_PDF") or ext==".pdf","SOURCE_FILE_KIND")
        require(kind not in ("HOSTED_RENDER_SCREENSHOT","LOCAL_SCREENSHOT") or ext==".png","SOURCE_FILE_KIND")
    elif is_scoped:
        require(meta["representation_basis"]=="OPERATOR_DECLARED_SCOPED_OBSERVATION" and e["origin"]=="supplement" and not meta["synthetic"]
             and meta["metadata_state"]=="REPORTED" and e.get("source_url")=="https://xyfw.fgw.sh.gov.cn/credit-front/doublepublic/dict_?type=oc"
             and kind in ("PRINTED_PDF","LOCAL_SCREENSHOT") and Path(e["path"]).suffix.lower()==(".pdf" if kind=="PRINTED_PDF" else ".png")
             and re.fullmatch(r"[0-9a-f]{64}",meta["selection_sha256"] or "") is not None
             and meta["query_mode"]=="NAME_ONLY" and type(meta["observed_total"]) is int and meta["observed_total"]==0
             and type(meta["display_cap"]) is int and meta["display_cap"]==200 and meta["date_filter"] is None
             and meta["historical_clearance"] is False and meta["category"]=="行政处罚","SCOPED_ZERO_SOURCE_METADATA")
        text(meta["query_name"]);text(meta["submitted_at"])
        require("T" in meta["submitted_at"] and datetime.fromisoformat(meta["submitted_at"]).utcoffset() is not None
            and datetime.fromisoformat(meta["submitted_at"])<=datetime.fromisoformat(declared_at),"SCOPED_ZERO_SOURCE_TIME")
    else:
        require(kind=="UNSPECIFIED" and meta["representation_basis"]=="NOT_DECLARED_BY_HANDOFF","SOURCE_REPRESENTATION")
        require(type(meta["handoff_page_number"]) is int and 1<=meta["handoff_page_number"]<=10000,"SOURCE_PAGE_RANGE")
    return meta

def source_index(records):
    """Legacy index stays byte-equivalent in structure unless a new source binding is present."""
    entries=[]
    for r in records:
        for e in r["evidence"]:
            meta=source_metadata(e)
            item={"task_id":r["id"],"path":e["path"],"sha256":e["sha256"],
                  "bytes":e["bytes"],"pages":e["pages"],"origin":e["origin"],
                  "source_url":e.get("source_url"),"captured_at":e.get("captured_at"),
                  "metadata_state":meta["metadata_state"] if meta else ("REPORTED" if "source_url" in e else "NOT_PROVIDED")}
            if meta is not None:item["source_metadata"]=meta
            entries.append(item)
    return {"schema_version":2 if any("source_metadata" in e for e in entries) else 1,
            "source_validation":"OPERATOR_REPORTED_ONLY","entries":entries}


def archive(data, source, out, *, names=None):
    names=NAMES if names is None else names
    counts = dict(pdf=0, png=0, pages=0, max_pages=0, duplicates=0)
    files = {}
    (out / "evidence").mkdir()
    for i, r in enumerate(data["records"], 1):
        local = set()
        supported = False
        for j, e in enumerate(r["evidence"], 1):
            require(isinstance(e, dict) and {"path", "sha256", "origin"} <= set(e) <=
                    {"path", "sha256", "origin", "source_url", "captured_at", "source_metadata"}, "材料字段不符")
            validate_source(e)
            meta=source_metadata(e)
            if meta and meta["binding_kind"]=="SCOPED_PUBLIC_ZERO":
                require(r["status"]=="partial" and r["verified"] is False and not r["result"]
                      and r["subject"]==r["query"]==meta["query_name"] and r["sheet"]==3 and r["group"]==3,
                      "SCOPED_ZERO_MUST_STAY_SCOPED_PARTIAL")
            origin = e["origin"]
            require(origin in ("browser", "original", "supplement", "synthetic"), "来源错误")
            text(e["path"])
            parts = e["path"].split("/")
            require(all(p not in ("", ".", "..") and p.rstrip(". ") == p and
                        not re.search(r'[\\:*?"<>|]', p) and
                        not re.fullmatch(r"(?i)(con|prn|aux|nul|com\d|lpt\d)(\..*)?", p)
                        for p in parts), "材料路径不合法")
            path = safe_path(source.joinpath(*parts))
            ext = path.suffix.lower()
            require(ext in (".pdf", ".png") and path.is_file() and
                    0 < path.stat().st_size <= 256*1024**2, "材料类型或大小不符")
            blob = path.read_bytes()
            h = digest(blob)
            require(h == e["sha256"].lower(), "材料 SHA256 不匹配")
            require(h not in local, "同一记录重复登记相同材料")
            local.add(h)
            pages = inspect_file(blob, ext)
            supported |= bool(pages and origin in ("browser", "original"))
            folder = (Path("evidence") / slug(data["project"]) / names[r["sheet"]-1] /
                      slug(r["role"]) / slug(r["site"]) / slug(r["subject"] + "-" + r["subject_id"]))
            rel = folder / f"{i:05d}-{j:03d}-{h[:12]}{ext}"
            target = out / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as f:
                f.write(blob)
            require(digest(target.read_bytes()) == h, "原件写回校验失败")
            e.update(path=rel.as_posix(), sha256=h, pages=pages, bytes=len(blob))
            if h in files:
                e["also_registered"] = files[h]
                counts["duplicates"] += 1
            files.setdefault(h, r["id"])
            counts[ext[1:]] += 1
            counts["pages"] += pages
            counts["max_pages"] = max(counts["max_pages"], pages)
        if r["status"] in ("positive", "zero"):
            require(supported, "结果缺少非合成、非旁证 PDF")
    return counts


def bounded(x, low, high):
    f = float(x)
    require(math.isfinite(f) and low <= f <= high, "版式参数越界")
    return f


def template_parts(path):
    from defusedxml.ElementTree import fromstring
    with ZipFile(path) as z:
        names = z.namelist()
        require(len(names) == len(set(names)) <= 4096, "模板包异常")

        def xml(name):
            require(z.getinfo(name).file_size <= 12*1024**2, "模板结构过大")
            tree = fromstring(z.read(name), forbid_dtd=True)
            for node in tree.iter():
                node.tag = node.tag.rsplit("}", 1)[-1]
            return tree

        rels = {n.get("Id"): n.get("Target") for n in xml("xl/_rels/workbook.xml.rels")
                if n.get("TargetMode", "Internal") == "Internal" and n.get("Type", "").endswith("/worksheet")}
        sheets = xml("xl/workbook.xml").findall("sheets/sheet")
        require(len(sheets) == 4, "模板必须恰有四张可见表")
        paths = []
        for sheet in sheets:
            require(sheet.get("state", "visible") == "visible", "拒绝隐藏表")
            rid = sheet.get("{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id")
            target = rels[rid]
            require(re.fullmatch(r"(/xl/)?worksheets/sheet[0-9]+\.xml", target), "模板工作表关系异常")
            paths.append("xl/" + target.split("/")[-2] + "/" + target.split("/")[-1])
        require(len(set(paths)) == 4, "重复工作表")
        styles = xml("xl/styles.xml") if "xl/styles.xml" in names else None
        return [xml(p) for p in paths], styles


def style(cell, index, styles):
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    if styles is None or not index:
        return
    xf = styles.find("cellXfs")[index]

    def rgb(n, default):
        c = n.get("rgb", "") if n is not None else ""
        return c if re.fullmatch("[a-fA-F0-9]{8}", c) else default

    def flag(n):
        return n is not None and n.get("val", "1") in ("1", "true")

    font = styles.find("fonts")[int(xf.get("fontId", 0))]
    size = font.find("sz")
    cell.font = Font(name="宋体", size=bounded(size.get("val"), 6, 48) if size is not None else 11,
                     bold=flag(font.find("b")), italic=flag(font.find("i")),
                     underline=font.find("u").get("val","single") if font.find("u") is not None else None,
                     color=rgb(font.find("color"), "FF000000"))
    fill = styles.find("fills")[int(xf.get("fillId", 0))].find("patternFill")
    if fill is not None and fill.get("patternType") == "solid":
        cell.fill = PatternFill("solid", fgColor=rgb(fill.find("fgColor"), "FFFFFFFF"))
    else:
        cell.fill = PatternFill()
    border = styles.find("borders")[int(xf.get("borderId", 0))]
    sides = {}
    for k in ("top", "bottom", "left", "right"):
        side = border.find(k)
        if side is not None:
            sides[k] = Side(style=side.get("style"), color=rgb(side.find("color"), "FF000000"))
    cell.border = Border(**sides)
    align = xf.find("alignment")
    if align is not None:
        cell.alignment = Alignment(horizontal=align.get("horizontal"), vertical=align.get("vertical"),
                                   wrap_text=True)


def structure(ws, xml, styles, width, headers, end):
    from openpyxl.utils import get_column_letter, coordinate_to_tuple, range_boundaries
    if xml is None:
        return
    for col in xml.findall("cols/col"):
        for i in range(max(1, int(col.get("min"))), min(width, int(col.get("max"))) + 1):
            if col.get("width"):
                ws.column_dimensions[get_column_letter(i)].width = bounded(col.get("width"), 1, 255)
    for row in xml.findall("sheetData/row"):
        n = int(row.get("r"))
        if not 1 <= n <= end:
            continue
        if row.get("ht"):
            ws.row_dimensions[n].height = bounded(row.get("ht"), 1, 409)
        for c in row.findall("c"):
            y, x = coordinate_to_tuple(c.get("r"))
            if 1 <= x <= width and y == n:
                style(ws.cell(y, x), int(c.get("s", 0)), styles)
    for node in xml.findall("mergeCells/mergeCell"):
        x, y, right, bottom = range_boundaries(node.get("ref"))
        require(1 <= x <= right <= width and 1 <= y <= bottom <= 1048576, "模板合并越界")
        if y > end:
            continue
        require(bottom <= end and (bottom <= headers or y > headers), "合并跨越表头或有效行")
        first = ws.cell(y, x)
        for row in ws.iter_rows(min_row=y, max_row=bottom, min_col=x, max_col=right):
            for cell in row:
                if cell is not first:
                    require(cell.value is None or (cell.value == first.value and not cell.hyperlink),
                            "模板合并将覆盖不同数据")
        ws.merge_cells(start_row=y, start_column=x, end_row=bottom, end_column=right)
    page = xml.find("pageSetup")
    if page is not None:
        if page.get("orientation") in ("landscape", "portrait"):
            ws.page_setup.orientation = page.get("orientation")
        for attr, low, high in (("paperSize", 1, 118), ("fitToWidth", 0, 100),
                                ("fitToHeight", 0, 100), ("scale", 10, 400)):
            if attr in page.attrib:
                val = int(bounded(page.get(attr), low, high))
                setattr(ws.page_setup, attr, str(val) if attr == "paperSize" else val)
    pp = xml.find("sheetPr/pageSetUpPr")
    if pp is not None:
        ws.sheet_properties.pageSetUpPr.fitToPage = pp.get("fitToPage") in ("1", "true")
    margins = xml.find("pageMargins")
    if margins is not None:
        for k in ("left", "top", "right", "bottom", "header", "footer"):
            if k in margins.attrib:
                setattr(ws.page_margins, k, bounded(margins.get(k), 0, 10))
    options = xml.find("printOptions")
    if options is not None:
        for k in ("horizontalCentered", "verticalCentered", "gridLines"):
            setattr(ws.print_options, k, options.get(k) in ("1", "true"))


def put(ws, y, x, value, link=None):
    if not value:
        return
    cell = ws.cell(y, x)
    require(len(value) <= 32000, "单元格文本过长")
    cell.value = value
    cell.data_type = "s"
    if link:
        cell.hyperlink = link
        cell.data_type = "s"


def join(*values):
    return "\n".join(v for v in values if v)


def render(ws, idx, records, xml, styles):
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter
    width = WIDTH[idx]
    headers = 1 if idx == 0 else 2
    prefix = 2 if idx == 3 else 1
    stride = 4 if idx == 1 else 5
    merges = []
    if not idx:
        for x, label in enumerate(("序号", "核查范围", "网站", "查询", "结果 / 状态", "备注",
                                   "查询日期", "经办人", "复核人", "证据"), 1):
            put(ws, 1, x, label)
    else:
        for x, label in enumerate(["角色", "主体"] if idx == 3 else ["公司"], 1):
            put(ws, 1, x, label)
            merges.append((1, x, 2, x))
        for g, label in enumerate(GROUPS[idx]):
            left = prefix + 1 + stride*g
            put(ws, 1, left, label)
            merges.append((1, left, 1, left+stride-1))
            sub = ["网站", "结果 / 状态", "日期", "经办人 / 证据"] if idx == 1 else [
                "查询", "结果 / 状态", "备注", "日期 / 时间", "经办人 / 证据"]
            for x, title in enumerate(sub, left):
                put(ws, 2, x, title)
    slots = {}
    last = headers
    for number, r in enumerate(records, 1):
        key = (r["subject_id"], r["role"], r["period"])
        group = r["group"]
        name = f'{r["subject"]} [{r["subject_id"]}]'
        status = join(LABEL[r["status"]], r["result"])
        for n, e in enumerate(r["evidence"] or [None], 1):
            rows = slots.setdefault(key, [])
            target = next((a for a in rows if group not in a[1]), None)
            if not target:
                last += 1
                target = (last, set())
                rows.append(target)
            y = target[0]
            target[1].add(group)
            link = e["path"] if e else None
            ref = f'{r["id"]} / 缺档' if not e else f'{r["id"]} / {n} · {e["origin"]}'
            if e and e["pages"] == 0:
                ref += " PNG旁证"
            if e and e.get("source_metadata"):
                sm=e["source_metadata"]
                ref += " / " + sm["declared_representation"]
                if sm.get("identity_evidence_state"):ref += " / 统一代码未见于嵌入文本，身份待核"
                if sm["binding_kind"]=="MANUAL_PUBLIC_SINGLE":
                    ref += f' (declared {sm["page_from"]}-{sm["page_to"]}/{sm["document_pages_declared"]})'
                elif sm["binding_kind"]=="SCOPED_PUBLIC_ZERO":
                    ref += " / 本次公开栏目的名称查询0条（无期间筛选，非历史结论）"
                else:
                    ref += f' (handoff page {sm["handoff_page_number"]})' 
            if e and "also_registered" in e:
                ref += " 重复登记"
            if not idx:
                values = [str(number), join(r["role"], name, r["period"]), r["site"], r["query"],
                          status, r["remarks"], r["queried_at"], r["operator"], "", ref]
                x = 1
            else:
                if idx == 3:
                    put(ws, y, 1, r["role"])
                put(ws, y, prefix, join(name, r["period"], r["role"] if idx != 3 else ""))
                x = prefix + 1 + (group-1)*stride
                values = [join(r["site"], r["query"]), status, r["remarks"], r["queried_at"],
                          join(r["operator"], ref)]
                if idx == 1:
                    values[1] = join(status, values.pop(2))
            for offset, value in enumerate(values):
                put(ws, y, x+offset, value, link if offset == len(values)-1 else None)
    edge = Side(style="thin", color="FF94AABB")
    for x in range(1, width+1):
        ws.column_dimensions[get_column_letter(x)].width = 9 if not idx and x == 1 else 23
    for y in range(1, last+1):
        ws.row_dimensions[y].height = 28 if y <= headers else 64
        for x in range(1, width+1):
            c = ws.cell(y, x)
            c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            c.border = Border(left=edge, right=edge, top=edge, bottom=edge)
            c.font = Font(name="宋体", size=10, bold=y <= headers, color=(
                "FFFFFFFF" if y <= headers else "FF0059A5" if c.hyperlink else "FF152D40"),
                underline="single" if c.hyperlink else None)
            c.fill = PatternFill("solid", fgColor="FF245272" if y <= headers else
                                 "FFF1F6FA" if y % 2 else "FFFFFFFF")
    ws.freeze_panes = ws.cell(headers+1, prefix+1).coordinate
    ws.page_setup.orientation = "landscape"
    ws.page_setup.paperSize = "8" if width > 10 else "9"
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.print_title_rows = f"1:{headers}"
    ws.print_area = f"A1:{get_column_letter(width)}{last}"
    if xml is None or xml.find("mergeCells/mergeCell") is None:
        for a, b, c, d in merges:
            ws.merge_cells(start_row=a, start_column=b, end_row=c, end_column=d)
    structure(ws, xml, styles, width, headers, last)
    return [last, width]


REORG_NAMES=["项目主体信用",*NAMES[1:]]
BOND_NAMES=["可转债发行人信用",*NAMES[1:]]
INCENTIVE_NAMES=["股权激励项目主体",*NAMES[1:]]
ACQUISITION_NAMES=["上市公司收购主体",*NAMES[1:]]
SUPERVISION_NAMES=["持续督导项目主体",*NAMES[1:]]
PROFILE_NAMES={None:NAMES,"major_restructuring":REORG_NAMES,"convertible_issuance":BOND_NAMES,"listed_equity_incentive":INCENTIVE_NAMES,"listed_acquisition":ACQUISITION_NAMES,"sponsor_supervision":SUPERVISION_NAMES}

def view_names(profile=None):
    require(profile in PROFILE_NAMES,"UNKNOWN_LAYOUT_PROFILE")
    return PROFILE_NAMES[profile]

def view_groups(profile=None):
    return [[view_names(profile)[0]],*GROUPS[1:]]

def export(ledger, out, template=None, *, historical=None, layout_profile=None):
    require(not (template and historical), "模板不可混用")
    require(not layout_profile or (not template and not historical),"HISTORICAL_LAYOUT_SCOPE_UNSUPPORTED_USE_GENERIC")
    names=view_names(layout_profile)
    from openpyxl import Workbook, load_workbook
    ledger, out = safe_path(ledger), safe_path(out)
    require(not out.exists() and out.parent.is_dir(), "请选择新目录")
    require(ledger.stat().st_size <= 32*1024**2, "清单过大")
    raw = ledger.read_bytes()
    data = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=pairs)
    validate(data)
    xmls, styles = template_parts(safe_path(template)) if template else ([None]*4, None)
    out.mkdir()
    try:
        counts = archive(data, ledger.parent, out,names=names)
        titles = names
        book = out / "wide.xlsx"
        if historical:
            from .history_export import build, TITLES, PIN
            titles = TITLES
            dims = build(historical, data["records"], book)
        else:
            wb = Workbook()
            wb.remove(wb.active)
            dims = []
            for i, name in enumerate(names):
                rows = [r for r in data["records"] if r["sheet"] == i+1]
                dims.append(render(wb.create_sheet(name), i, rows, xmls[i], styles))
            wb.save(book)
            wb.close()
        expected = sorted(e["path"] for r in data["records"] for e in r["evidence"])
        check = load_workbook(book)
        try:
            actual = []
            for sheet in check:
                for row in sheet:
                    for cell in row:
                        require(cell.data_type != "f", "不允许公式")
                        if cell.hyperlink:
                            actual.append(cell.hyperlink.target)
            require(sorted(actual) == expected and check.sheetnames == titles, "归档链接或表结构校验失败")
        finally:
            check.close()
        write_json(out / "ledger.json", data)
        index = source_index(data["records"])
        write_json(out / "source_index.json", index)
        reported = sum(e["metadata_state"] == "REPORTED" for e in index["entries"])
        meta = dict(counts, dimensions=dims, records=len(data["records"]),
                    source_reported=reported, source_missing=len(index["entries"])-reported,
                    template=bool(template), input_sha256=digest(raw), clearance=False,
                    sha256={f: digest((out/f).read_bytes()) for f in ("wide.xlsx", "ledger.json", "source_index.json")})
        if layout_profile:meta["layout_profile"]=layout_profile
        if historical:
            meta.update(template=True, historical_sha256=PIN)
        write_json(out / "manifest.json", meta)
        return meta
    except Exception:
        # Only this call's newly created output; never delete a caller-supplied existing tree.
        shutil.rmtree(out)
        raise


def synthetic_pdf(i, pages):
    from pypdf import PdfWriter
    from pypdf.generic import DictionaryObject, NameObject, DecodedStreamObject
    writer = PdfWriter()
    font = DictionaryObject({NameObject("/"+k): NameObject("/"+v)
                             for k, v in {"Type": "Font", "Subtype": "Type1", "BaseFont": "Helvetica"}.items()})
    for j in range(pages):
        p = writer.add_blank_page(width=595, height=842)
        p[NameObject("/Resources")] = DictionaryObject({
            NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})})
        content = DecodedStreamObject()
        footer = "" if i % 5 == 0 else f"https://example.invalid/{i} 2026-01-02"
        content.set_data((f"BT /F1 12 Tf 50 780 Td (SYNTHETIC ONLY {i} page {j+1}) Tj "
                          f"0 -755 Td ({footer}) Tj ET").encode("ascii"))
        p[NameObject("/Contents")] = content
    dest = BytesIO()
    writer.write(dest)
    return dest.getvalue()


def demo(root):
    from PIL import Image
    root = safe_path(root)
    root.mkdir()
    data = dict(project="SYNTHETIC", records=[])
    for i in range(122):
        folder = root / "source" / str(i)
        folder.mkdir(parents=True)
        if i < 115:
            file = folder / "sample.pdf"
            file.write_bytes(synthetic_pdf(i, 139 if i == 0 else 5 if i <= 97 else 4))
        else:
            file = folder / "sample.png"
            Image.new("RGB", (36, 36), (i, 44, 70)).save(file)
        if i < 42:
            s, subject, g = 1, 0, 1
        elif i < 48:
            s, subject, g = 2, (i-42)//2, (i-42)%2+1
        elif i < 104:
            s, subject, g = 3, (i-48)//8, (i-48)%8+1
        else:
            s, subject, g = 4, i-104, 1+(i-104)%4
        data["records"].append(dict(id=f"T{i:03}", subject_id=f"S{subject}", subject=f"虚构主体{subject}",
            role="发行人" if not subject else "子公司", sheet=s, group=g, site=GROUPS[s-1][g-1],
            status="partial", remarks="合成测试，不是查询结果", evidence=[dict(
                path=file.relative_to(root).as_posix(), sha256=digest(file.read_bytes()), origin="synthetic")]))
    for i in range(18, 35):
        data["records"].append(dict(id=f"B{i}", subject_id=f"S{i}", subject=f"虚构主体{i}", role="子公司",
            sheet=4, group=1, site="市场监管", status="blocked" if i % 2 else "pending",
            remarks="模拟受阻" if i % 2 else "待核"))
    write_json(root / "ledger.json", data)
    return export(root / "ledger.json", root / "report")


def main(argv=None):
    parser = argparse.ArgumentParser(prog="wide")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("demo").add_argument("out", type=Path)
    p = sub.add_parser("export")
    p.add_argument("ledger", type=Path)
    p.add_argument("out", type=Path)
    layout = p.add_mutually_exclusive_group()
    layout.add_argument("--template", type=Path)
    layout.add_argument("--historical", type=Path, help="已核准的四表空白版式 blank.xlsx")
    p.add_argument("--confirm", action="store_true")
    try:
        args = parser.parse_args(argv)
        if args.command == "demo":
            result = demo(args.out)
        elif not args.confirm:
            print("需明确确认本机私有导出", file=sys.stderr)
            return 3
        else:
            result = export(args.ledger, args.out, args.template, historical=args.historical)
        print(json.dumps(result, ensure_ascii=False))
        return 0
    except SystemExit as e:
        return e.code
    except Exception as e:
        print("导出失败:", type(e).__name__, str(e) if type(e) is ValueError else "", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
