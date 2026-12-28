"""SSE regulator listing candidate. Ordinary visible UI only, current-month range.
Never infer absence or download a linkless document. Independent non-integrated.
"""
from datetime import date,datetime
from pathlib import Path
from urllib.parse import urlsplit,parse_qs
import hashlib,html,re

ENTRY="https://www.sse.com.cn/disclosure/credibility/supervision/measures/"
RESPONSE_HOST="query.sse.com.cn"
RESPONSE_PATH="/commonSoaQuery.do"  # Observed response only; never requested directly.
HEADERS=("证券代码","证券简称","监管类型","处理事由","涉及对象","处理日期")
PARTIAL="部分取证 · 待复核"
STOPPED="暂停 · 待复核"
EMPTY="空结果查询页 · 待复核"
class Stop(RuntimeError):pass
def need(ok,msg):
    if not ok:raise Stop(msg)
def iso(raw):
    need(isinstance(raw,str) and re.fullmatch(r"\d{4}-\d\d-\d\d",raw),"日期异常")
    return date.fromisoformat(raw)
def clean(s):return "".join(s.split())
def scope(code,start,end,today=None):
    need(isinstance(code,str) and re.fullmatch(r"\d{6}",code),"需独立批准准确证券代码")
    a,z=iso(start),iso(end)
    today=today or date.today()
    need(a<=z<=today and (a.year,a.month)==(z.year,z.month)==(today.year,today.month),"仅实测当前自然月内日期；其他期间待人工")
    return a,z
def request_matches(url,method,code,start,end):
    try:
        u=urlsplit(url)
        if method!="GET" or u.scheme!="https" or u.hostname!=RESPONSE_HOST or u.port not in (None,443) or u.username or u.password or u.fragment or u.path!=RESPONSE_PATH:return False
        q=parse_qs(u.query,keep_blank_values=True)
        keys={"isPagination":"true","pageHelp.pageSize":"25","pageHelp.pageNo":"1","pageHelp.beginPage":"1","pageHelp.endPage":"1","sqlId":"BS_KCB_GGLL_NEW","siteId":"28","channelId":"10007,10008,10009,10010","type":"","stockcode":code,"extTeacher":"","extWTFL":"","createTime":start+" 00:00:00","createTimeEnd":end+" 23:59:59","order":"createTime|desc,stockcode|asc"}
        return all(q.get(k)==[v] for k,v in keys.items())
    except (ValueError,TypeError):return False
def validate_snapshot(headers,rows,code,start,end,visible_code,visible_dates,visible_board,visible_type,visible_target,visible_total):
    need(tuple(headers)==HEADERS,"监管表头不匹配")
    need(visible_code==code and visible_dates==start+" - "+end and visible_board=="全部板块" and visible_type=="全部" and visible_target=="","可见检索范围不匹配")
    a,z=iso(start),iso(end)
    need(isinstance(rows,list) and len(rows)<=25,"当前页条数异常")
    if visible_total is not None:
        need(type(visible_total) is int and visible_total>=0 and len(rows)==min(25,visible_total),"页面总数及首屏不匹配")
    seen=set()
    for row in rows:
        need(isinstance(row,list) and len(row)==6 and all(isinstance(v,str) and v.strip() and not re.search(r'[\x00-\x1f\x7f]',v) and len(v)<=500 for v in row),"行字段异常")
        need(row[0]==code and a<=iso(row[5])<=z,"证券代码或处理日期不匹配")
        key=tuple(row);need(key not in seen,"重复记录");seen.add(key)
    return {"route":"上交所监管措施","stock_code":code,"requested_start":start,"requested_end":end,"observed_start":start,"observed_end":end,"visible_count":len(rows),"visible_total":visible_total,"page":1,"page_size":25,"coverage":"首屏；未验证全页或全部期间外的监管信息","legal_conclusion":None}
def print_checked(page,dest,required):
    from pypdf import PdfReader
    need(not dest.exists(),"证据路径已存在")
    stamp=datetime.now().astimezone().isoformat(sep=" ",timespec="seconds")
    url=page.url
    need(url==ENTRY,"官网路径变化")
    page.pdf(path=str(dest),format="A4",print_background=True,display_header_footer=True,
        header_template='<div style="font:9px Arial;width:100%;padding:0 8px">Captured: '+html.escape(stamp)+'</div>',
        footer_template='<div style="font:8px Arial;width:100%;padding:0 8px">Source: '+html.escape(url)+' <span class="pageNumber"></span>/<span class="totalPages"></span></div>',
        margin={"top":"15mm","bottom":"17mm","left":"8mm","right":"8mm"})
    raw=dest.read_bytes()
    need(100<len(raw)<=30*1024*1024 and raw.startswith(b"%PDF-") and b"%%EOF" in raw[-2048:],"打印PDF格式或大小异常")
    reader=PdfReader(dest)
    need(not reader.is_encrypted and 0<len(reader.pages)<=100,"PDF页数或加密异常")
    pages=[clean(x.extract_text() or "") for x in reader.pages]
    need(all(clean(stamp) in text and clean(url) in text for text in pages),"PDF页脚源址或真实时间缺失")
    need(all(clean(s) in "".join(pages) for s in required),"PDF查询条件或行内容未实际出现")
    return {"file":dest.name,"sha256":hashlib.sha256(raw).hexdigest(),"bytes":len(raw),"pages":len(pages),"captured_at":stamp,"url":url,"kind":"监管查询页","title":"上交所监管措施查询首屏"}
def capture_sse(context,term,start,end,folder,max_docs=0,stop=lambda:False):
    """term must be an approved exact six-digit listed stock code (not a person).
    Only current-month selector interaction has real evidence. No original PDF download
    until link-bearing row behavior is verified independently.
    Caller must supply a fresh private context and dedicated trusted output directory.
    """
    q=None; artifacts=[]; checked=None; blocked=[]
    def monitor(r):
        u=urlsplit(r.url)
        if u.hostname and (u.hostname=="sse.com.cn" or u.hostname.endswith(".sse.com.cn")) and (r.status in (401,403,412,429,451,503) or (r.request.resource_type=="document" and r.status>=400)):
            blocked.append(r.status)
    def gate():
        need(not blocked and not stop(),"受限/用户停止；不再操作该站")
        need(q.url==ENTRY,"官网页面变更")
        text=q.locator("body").inner_text(timeout=5000)
        need(not re.search(r"请输入验证码|请完成(?:人机|安全)验证|访问过于频繁|访问被拒绝|Access Denied|Please verify you are human",text,re.I),"需人工验证或拒绝访问")
    def snapshot():
        tab=q.locator("table:visible");need(tab.count()==1,"可见结果表不唯一")
        hh=[v.inner_text().strip() for v in tab.locator("thead tr:visible").locator("th,td").all()]
        rows=[]
        for row in tab.locator("tbody tr").all():
            cells=[v.inner_text().strip() for v in row.locator("td").all()]
            if len(cells)!=6: raise Stop("非已验证的有结果表结构；空表待人工")
            rows.append(cells)
        txt=q.locator("body").inner_text(timeout=5000)
        totals=re.findall(r"共\s*(\d+)\s*条",txt)
        need(len(totals)<=1,"页数提示不明确")
        selects=q.locator("button.dropdown-toggle:visible")
        labels=[x.inner_text().strip() for x in selects.all()]
        need(labels==["全部板块","全部"] or labels==["全部板块","全部","每页25条"],"可见板块/监管类型筛选发生变化")
        meta=validate_snapshot(hh,rows,term,start,end,q.locator("#inputCode").input_value(),q.locator(".js_dateRange input").input_value(),labels[0],labels[1],q.locator("input.js_code3").input_value(),int(totals[0]) if totals else None)
        return hh,rows,meta
    try:
        a,z=scope(term,start,end);need(not stop(),"用户停止")
        root=Path(folder);need(root.is_absolute() and root.is_dir() and root.resolve()==root and not any(root.iterdir()),"仅全新专用证据目录")
        context.on("response",monitor);q=context.new_page()
        r=q.goto(ENTRY,wait_until="domcontentloaded",timeout=25000)
        need(r is not None and r.status==200,"监管官网未正常打开")
        q.locator("#inputCode").wait_for(state="visible",timeout=12000);gate()
        d=q.locator(".js_dateRange input[readonly][lay-key]");d.wait_for(state="visible",timeout=10000);need(d.count()==1 and d.is_visible(),"日期框不明确")
        d.click(timeout=5000)
        cal=q.locator(".layui-laydate:visible");cal.wait_for(state="visible",timeout=8000)
        need(cal.count()==1,"可见日期选择器不明确");cal.locator(".laydate-main-list-0").wait_for(state="visible",timeout=5000);cal.locator(".laydate-main-list-1").wait_for(state="visible",timeout=5000)
        def cell(i,v):
            loc=cal.locator(f'.laydate-main-list-{i} td[lay-ymd="{v.year}-{v.month}-{v.day}"]')
            need(loc.count()==1 and loc.is_visible() and "laydate-disabled" not in (loc.get_attribute("class") or ""),"日期不可选");return loc
        cell(0,a).click(timeout=5000);cell(1,z).click(timeout=5000)
        cal.locator(".laydate-btns-confirm:visible").click(timeout=5000)
        need(d.input_value()==start+" - "+end,"日期未在官网可见字段生效")
        gate()
        inp=q.locator("#inputCode");need(inp.count()==1,"证券代码输入框不唯一")
        # On the actual visible UI filling a six-digit code auto-submits.
        # Wait for the browser's observed exact-scope response. No direct invocation.
        with q.expect_response(lambda resp:request_matches(resp.url,resp.request.method,term,start,end),timeout=18000) as seen:
            inp.fill(term)
        resp=seen.value
        need(resp.status==200,"查询响应失败；不重试")
        q.wait_for_timeout(1200);gate()
        first=snapshot();q.wait_for_timeout(400);need(first==snapshot(),"当前页变化未稳定")
        hh,rows,checked=first
        # Zero results are not live-verified: no guessed zero/absence classification.
        need(rows,"空页面需进一步人工确认")
        info=print_checked(q,root/"01-query.pdf",[term,start,end,*hh,*[x for row in rows for x in row]])
        artifacts.append(info)
        png=root/"01-query.png";q.screenshot(path=str(png),full_page=False); png_hash=hashlib.sha256(png.read_bytes()).hexdigest()
        return {"status":PARTIAL,"scope":checked,"total":checked["visible_total"],"downloaded":0,"notes":["网站查询首屏PDF有效；未取得监管措施原件，未验证全页；证券代码对应主体须法律人员复核。"],"artifacts":artifacts,"query_observation":{"official_entry":ENTRY,"response_url":resp.url,"response_status":resp.status,"method":resp.request.method,"screenshot":{"file":png.name,"sha256":png_hash,"bytes":png.stat().st_size}},"legal_conclusion":None}
    except Exception as e:
        return {"status":PARTIAL if artifacts else STOPPED,"scope":checked,"total":None,"downloaded":0,
            "notes":[str(e) if isinstance(e,Stop) else type(e).__name__],"artifacts":artifacts,"site_stop":True,"legal_conclusion":None}
    finally:
        try:context.remove_listener("response",monitor)
        except Exception:pass
        if q:
            try:q.close()
            except Exception:pass