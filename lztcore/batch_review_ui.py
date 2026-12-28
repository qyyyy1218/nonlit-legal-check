"""Explicit native pending-plan review on the current checklist. No network or evidence actions."""
from __future__ import annotations
from . import display
import tkinter as tk
from tkinter import ttk
import re
import unicodedata
from urllib.parse import urlsplit,unquote
from . import batch_review as batch, workflow, scope

STATUS={"pending":"待复核","paused":"暂停","approved":"已复核"}
RESULT={"NORMAL_WORKFLOW_APPROVAL_WRITE_RETURNED":"已保存拟查范围复核",
        "FAILED_OR_UNCONFIRMED_REVIEW_REQUIRED":"失败或未确认，请复核",
        "NOT_ATTEMPTED_REVIEW_REQUIRED":"未尝试"}
REASON={"BATCH_PENDING_ONLY":"事项已暂停或已复核",
        "BATCH_TASK_CHANGED":"事项版本或记录已改变",
        "BATCH_CONTEXT_CHANGED":"项目结构已改变",
        "BATCH_CONTEXT_INVALID":"项目主体或层级关系不一致",
        "BATCH_CONTEXT_RISK_OR_PLAN_CHANGED":"当前风险或范围建议不一致",
        "BATCH_REVIEW_PREVIEW_AGAIN":"预览版本已改变",
        "BATCH_PROJECT_CHANGED":"项目已改变",
        "BATCH_DB_BINDING_CHANGED":"项目文件绑定不一致",
        "BATCH_INTERRUPTED_REVIEW_REQUIRED":"操作中断，请核实实际台账"}
LIMIT=100

SOURCE_FALLBACK="本地声明来源（展开查看完整地址）"
# Decoding is for display only; never interpret an escaped separator, direction
# override, nested escape or non-printing glyph as a trustworthy label.
MISLEADING_SEPARATORS=frozenset("/\\?#@%∕⁄／＼⧸⧵")

def printable_label(text):
    return (bool(text) and text.isprintable() and
            all(unicodedata.category(c)[0]!="C" and unicodedata.bidirectional(c) not in ("R","AL","AN") for c in text))

def display_segment(raw):
    try:
        name=unquote(raw,errors="strict")
    except UnicodeError:
        return raw,False
    if (not printable_label(name) or any(c in MISLEADING_SEPARATORS for c in unicodedata.normalize("NFKC",name))
            or any(c in MISLEADING_SEPARATORS for c in name) or name in (".","..") or re.search(r"%(?![0-9A-Fa-f]{2})",raw)):
        return raw,False
    return name,True

def source_label(url):
    """Constrained presentation only; exact URL remains in explicit disclosure."""
    try:
        if (not isinstance(url,str) or not url.startswith("https://") or
                not printable_label(url) or any(c.isspace() for c in url) or "\\" in url):
            return SOURCE_FALLBACK
        parts=urlsplit(url)
        port=parts.port # Force invalid or out-of-range ports to fail closed.
        host=parts.hostname
        if (host not in scope.REFERENCE_HOSTS or parts.username is not None or
                parts.password is not None or parts.query or parts.fragment or
                "?" in url or "#" in url or not parts.path.startswith("/") or
                not re.fullmatch(re.escape(host)+(r":[0-9]+" if port is not None else ""),parts.netloc,re.I)):
            return SOURCE_FALLBACK
        segments=parts.path.split("/")
        raw=segments[-1]
        if any(not display_segment(seg)[1] for seg in segments[:-1] if seg):
            return f"{parts.netloc} · 链接标识（原编码）：{parts.path}"
        if not raw:return f"{parts.netloc} · 网页（展开查看地址）"
        name,safe=display_segment(raw)
        if not safe:
            return f"{parts.netloc} · 链接标识（原编码）：{name}"
        if name.casefold().endswith(".pdf"):
            return f"{parts.netloc} · 链接文件名：{name}"
        if name.casefold() in ("content.shtml","index.shtml","index.html","index.htm") and len(segments)>2 and segments[-2]:
            parent,parent_safe=display_segment(segments[-2])
            # Context is a path identifier only, never a claimed source title.
            name=f"{parent}/{name}" if parent_safe else name
        return f"{parts.netloc} · 网页标识：{name}"
    except (ValueError,TypeError,UnicodeError):
        return SOURCE_FALLBACK


class BatchReviewPanel(ttk.Frame):
    def __init__(self,parent,app):
        super().__init__(parent,padding=display.dp(16))
        self.app=app
        self.active=False
        self.project=None
        self.selected={}
        self.records={}
        self.fresh=None
        self.finished=False
        self.technical_open=False
        self.note=tk.StringVar()
        self.checked=tk.BooleanVar(value=False)
        self.state=tk.StringVar()
        self.count=tk.StringVar(value="已选 0 项")
        self.columnconfigure(0,weight=1)
        self.rowconfigure(3,weight=1)
        head=ttk.Frame(self);head.grid(row=0,column=0,sticky="ew")
        head.columnconfigure(0,weight=1)
        ttk.Label(head,text="同批拟查范围复核",font=app.heading).grid(row=0,column=0,sticky="w")
        self.back=ttk.Button(head,text="返回核查清单",command=self.close)
        self.back.grid(row=0,column=1,sticky="e")
        self.subtitle=ttk.Label(self,text="勾选每一个待复核事项，核对范围后统一保存。不会执行查询或登记材料。",foreground="#596778")
        self.subtitle.grid(row=1,column=0,sticky="ew",pady=display.dp((4,10)))
        self.subtitle.bind("<Configure>",lambda e:self.subtitle.configure(wraplength=max(300,e.width-5)))
        bar=ttk.Frame(self);bar.grid(row=2,column=0,sticky="ew",pady=display.dp((0,6)));bar.columnconfigure(1,weight=1)
        ttk.Label(bar,text="共同复核理由").grid(row=0,column=0,sticky="w",padx=display.dp((0,8)))
        self.entry=ttk.Entry(bar,textvariable=self.note)
        self.entry.grid(row=0,column=1,sticky="ew")
        self.preview_btn=ttk.Button(bar,text="预览所选",command=self.preview)
        self.preview_btn.grid(row=0,column=2,padx=display.dp((8,0)))
        self.body=ttk.Panedwindow(self,orient="vertical")
        self.body.grid(row=3,column=0,sticky="nsew")
        pane=ttk.Frame(self.body);pane.columnconfigure(0,weight=1);pane.rowconfigure(1,weight=1)
        ttk.Label(pane,textvariable=self.count,foreground="#596778").grid(row=0,column=0,sticky="w")
        cols=("choose","subject","matter","period","status")
        style=ttk.Style(self)
        style.configure("Batch.Treeview",rowheight=display.dp(34),font=app.body,fieldbackground="#FFFFFF",background="#FFFFFF")
        style.configure("Batch.Treeview.Heading",background="#F5F6F8",foreground="#596778",font=app.small)
        self.tree=ttk.Treeview(pane,columns=cols,show="headings",selectmode="browse",height=5,style="Batch.Treeview")
        for c,title,w in zip(cols,("选取","主体 / 角色","拟查事项","核查期间","状态"),(45,205,145,210,84)):
            self.tree.heading(c,text=title,anchor="w")
            self.tree.column(c,width=w,minwidth=35 if c=="choose" else 70,stretch=c in ("subject","matter"))
        self.tree.grid(row=1,column=0,sticky="nsew")
        sb=ttk.Scrollbar(pane,command=self.tree.yview);sb.grid(row=1,column=1,sticky="ns")
        self.tree.configure(yscrollcommand=sb.set)
        self.tree.bind("<Button-1>",self.click_cell)
        self.tree.bind("<space>",self.space)
        self.body.add(pane,weight=1)
        section=ttk.Frame(self.body);section.columnconfigure(0,weight=1);section.rowconfigure(1,weight=1)
        detail_head=ttk.Frame(section)
        detail_head.grid(row=0,column=0,columnspan=2,sticky="ew")
        detail_head.columnconfigure(0,weight=1)
        ttk.Label(detail_head,text="逐项复核详情（本地声明，非事实验证）",foreground="#596778").grid(row=0,column=0,sticky="w")
        self.technical_btn=ttk.Button(detail_head,text="查看完整来源与版本",command=self.toggle_technical,takefocus=True)
        self.technical_btn.grid(row=0,column=1,sticky="e",pady=display.dp((0,3)))

        self.details=tk.Text(section,width=35,height=8,wrap="char",state="disabled",
            font=app.body,background="#FFFFFF",foreground="#1D2632",relief="flat",padx=display.dp(12),pady=display.dp(10),
            highlightbackground="#D8DFE7",highlightcolor="#2456A6",highlightthickness=1)
        self.details.grid(row=1,column=0,sticky="nsew")
        scroll=ttk.Scrollbar(section,command=self.details.yview);scroll.grid(row=1,column=1,sticky="ns")
        self.details.configure(yscrollcommand=scroll.set)
        self.details.tag_configure("title",font=app.heading,spacing1=display.dp(5),spacing3=display.dp(3))
        self.details.tag_configure("technical",elide=True,foreground="#596778")
        self.body.add(section,weight=2)
        self.body.bind("<Configure>",self.fit_preview,add="+")
        footer=ttk.Frame(self);footer.grid(row=4,column=0,sticky="ew",pady=display.dp((8,0)))
        footer.columnconfigure(0,weight=1)
        self.confirm=ttk.Checkbutton(footer,text="我已逐项核对主体、事项、期间、参考和风险，同意按上述理由保存拟查范围复核。",
                                      variable=self.checked,command=self.controls)
        self.confirm.grid(row=0,column=0,columnspan=2,sticky="w")
        self.result_label=ttk.Label(footer,textvariable=self.state,foreground="#596778")
        self.result_label.grid(row=1,column=0,sticky="ew",pady=display.dp((7,0)))
        self.result_label.bind("<Configure>",lambda e:self.result_label.configure(wraplength=max(200,e.width-6)))
        self.commit_btn=ttk.Button(footer,text="确认保存",style="Action.TButton",command=self.commit)
        self.commit_btn.grid(row=1,column=1,sticky="se",padx=display.dp((8,0)),pady=display.dp((7,0)))
        self.note.trace_add("write",self.invalidate)
        self.controls()
    def show(self):
        if self.app.p is None:return
        self.reset()
        self.project=self.app.p
        # Existing checklist view only; exact pending status and data will be
        # read in the guarded preview, not trusted from these display rows.
        for _,j in self.app.rows.values():
            key=j["matter_id"]
            if key in self.records:
                if any(j.get(x)!=self.records[key].get(x) for x in ("review","revision","subject_id")):
                    self.reset()
                    self.app.status.set("核查清单版本不一致，请先刷新。")
                    return
                continue
            self.records[key]=j
        for key,j in sorted(self.records.items()):
            role=workflow.ROLES.get(j.get("role"),"未知角色")
            self.tree.insert("","end",iid=key,values=("□" if j["review"]=="pending" else "—",
                f'{j["name"]} / {role}',f'{key} · {j["matter"]}',f'{j["start_date"]} 至 {j["end_date"]}',
                STATUS.get(j["review"],"待人工复核")))
        self.active=True
        self.place(relx=0,rely=0,relwidth=1,relheight=1)
        self.lift()
        self.state.set("当前项目："+self.project.name+" · 请勾选待复核事项。")
        self.display("先勾选需要复核的事项并填写共同理由。预览生成前不会保存任何审批。")
        self.controls()
        self.tree.focus_set()
    def reset(self):
        self.active=False
        self.project=None
        self.selected.clear()
        self.records.clear()
        self.fresh=None
        self.finished=False
        self.checked.set(False)
        self.note.set("")
        children=self.tree.get_children()
        if children:self.tree.delete(*children)
        self.state.set("")
        self.count.set("已选 0 项")
        self.display("")
        self.entry.configure(state="normal")
        self.back.configure(text="返回核查清单")
        self.place_forget()
        self.controls()
    def close(self):
        changed=self.finished
        self.reset()
        if changed:self.app.action(self.app.refresh)
    def display(self,message,items=()):
        self.collapse_technical()
        self.details.configure(state="normal")
        self.details.delete("1.0","end")
        self.details.insert("end",message+"\n")
        for heading,body in items:
            self.details.insert("end",heading+"\n","title")
            self.details.insert("end",body+"\n\n")
        self.details.configure(state="disabled")
        self.details.yview_moveto(0)
    def collapse_technical(self):
        self.technical_open=False
        self.technical_btn.configure(text="查看完整来源与版本")
        self.details.tag_configure("technical",elide=True)
    def toggle_technical(self):
        # Disclosure only. Do not rebuild preview, mutate its digest, change
        # chosen items, alter its reason or consent, or follow a source URL.
        if not self.active or self.finished or self.project!=self.app.p or self.fresh is None:return
        if self.fresh["selected_ids"]!=list(self.selected) or self.fresh["note"]!=self.note.get().strip():return
        self.technical_open=not self.technical_open
        self.details.tag_configure("technical",elide=not self.technical_open)
        self.technical_btn.configure(text="收起完整来源与版本" if self.technical_open else "查看完整来源与版本")
    def invalidate(self,*_):
        if self.finished:return
        self.fresh=None
        self.checked.set(False)
        if self.active:
            self.display("选择或理由已变更。请重新预览，并逐项核对。")
            self.state.set("尚未生成有效预览。")
        self.controls()
    def controls(self):
        n=len(self.selected)
        self.count.set(f"已选 {n} 项 · 单击选取列或按空格勾选")
        can=bool(self.active and self.project==self.app.p and not self.finished)
        note=self.note.get().strip()
        self.preview_btn.configure(state="normal" if can and n and note else "disabled")
        valid=can and self.fresh is not None and self.fresh["selected_ids"]==list(self.selected) and self.fresh["note"]==note
        self.technical_btn.configure(state="normal" if valid else "disabled")
        self.confirm.configure(state="normal" if valid else "disabled")
        self.commit_btn.configure(state="normal" if valid and self.checked.get() else "disabled",
                                  text=f"确认保存 {n} 项" if n else "确认保存")
    def toggle(self,key):
        if not self.active or self.finished or self.project!=self.app.p or key not in self.records or self.records[key]["review"]!="pending":return
        if key in self.selected:
            del self.selected[key];self.tree.set(key,"choose","□")
        elif len(self.selected)<LIMIT:
            self.selected[key]=True;self.tree.set(key,"choose","☑")
        else:
            self.state.set("单批最多 100 项，请分批复核。")
            return
        self.invalidate()
    def click_cell(self,event):
        if self.tree.identify_region(event.x,event.y)=="cell" and self.tree.identify_column(event.x)=="#1":
            key=self.tree.identify_row(event.y)
            if key:
                self.tree.focus(key)
                self.tree.selection_set(key)
                self.toggle(key)
            return "break"
    def space(self,event):
        self.toggle(self.tree.focus())
        return "break"
    def fit_preview(self,event=None):
        if self.active and self.fresh is not None:
            # Make actual selected detail the main reading surface after preview.
            h=self.body.winfo_height()
            if h>=180:
                self.body.sashpos(0,max(110,min(160,h//3)))
                self.tree.see(self.fresh["selected_ids"][0])
    def preview(self):
        self.invalidate()
        if not self.active or self.finished or self.project!=self.app.p or not self.selected:return
        try:
            fresh=batch.preview(self.project,list(self.selected),note=self.note.get())
            # If the preliminary list's matter version changed, require a fresh
            # checklist selection; never quietly update the selected versions.
            if any(i["revision"]!=self.records[i["matter_id"]].get("revision") for i in fresh["items"]):
                raise batch.Refused("BATCH_REVIEW_PREVIEW_AGAIN")
        except Exception as exc:
            key=getattr(exc,"matter_id",None)
            why=REASON.get(batch.redacted_reason(exc),"本地清单需要人工核对")
            self.state.set("预览未生成："+why+"。请返回刷新。"+(f" 阻断事项：{key}" if key else ""))
            return
        self.render_preview(fresh)
        self.fresh=fresh
        if fresh["selected_ids"]:self.tree.see(fresh["selected_ids"][0])
        self.update_idletasks();self.fit_preview()
        self.state.set("已生成 "+str(len(fresh["items"]))+" 项详情。请逐项阅读后勾选确认。")
        self.controls()
    def render_preview(self,fresh):
        # All substantive scope text remains visible. Only exact URLs and
        # technical version pins are grouped under one explicit disclosure.
        # Text remains read-only, selectable and copyable; no clickable links.
        self.display("本次仅复核拟查范围，不代表实际网站许可、证据登记或核查结果。")
        self.details.configure(state="normal")
        def put(text,tag=None):
            self.details.insert("end",text,tag or ())
        put("完整来源与版本可选中文本并按 Ctrl+C 复制；链接未在本次复核中联网确认。\n","technical")
        for i in fresh["items"]:
            put(i["matter_id"]+" · "+i["matter"]+"\n","title")
            fields=[f'主体：{i["subject_name"]} / {i["role_label"]}（{i["subject_id"]}）',
                f'上级主体 ID：{i["parent_id"] or "无"}；持股比例：{i["holding_pct"] or "未知或不适用"}',
                f'项目：{i["project_type"]} / {i["board"]}；拟查事项：{i["matter"]}',
                f'期间：{i["start_date"]} 至 {i["end_date"]}；当前状态：待复核',
                "风险提示："+("；".join(i["flags"]) if i["flags"] else "未标记风险（不代表无风险）"),
                "实际查询渠道：提交后仍需人工选择并核对官网。",
                "参考依据（本地规则建议，非法律结论）："]
            put("\n".join(fields)+"\n")
            if not i["reference_suggestions"]:put("未映射，需人工判断。\n")
            for r in i["reference_suggestions"]:
                put(f'{r["trigger"]}：{r["suggestion"]}\n')
                put(f'来源：{source_label(r["source"])}\n')
                put(f'条款：{r["article"]}；规则包记录核对日：{r["checked_on"]}；待人工复核\n')
                put(f'完整来源：{r["source"]}\n',"technical")
            put(f'当前事项版本：{i["revision"]}\n记录绑定：{i["body_sha256"]}\n',"technical")
            put("\n")
        put("共同复核理由\n","title")
        put(fresh["note"]+"\n")
        put("本次清单摘要（版本绑定，不是授权）\n","technical")
        put(fresh["digest"]+"\n","technical")
        self.details.configure(state="disabled")
        self.details.yview_moveto(0)
    def commit(self):
        f=self.fresh
        if not self.active or self.finished or not self.checked.get() or not f or self.project!=self.app.p or f["selected_ids"]!=list(self.selected) or f["note"]!=self.note.get().strip():return
        self.fresh=None
        self.checked.set(False)
        self.finished=True
        self.entry.configure(state="disabled")
        self.controls()
        self.state.set("正在保存已选拟查范围复核，请稍候。")
        self.update_idletasks()
        try:
            result=batch.commit(self.project,f["selected_ids"],note=f["note"],digest=f["digest"],confirm=True)
        except batch.Refused as exc:
            key=getattr(exc,"matter_id",None)
            self.display("预览版本或项目已变更。本批未开始保存，请返回刷新。"+(f" 阻断事项：{key}" if key else ""))
            self.state.set("需重新核对；没有保存。")
        except (Exception,KeyboardInterrupt):
            self.display("保存结果未确认。请刷新原项目台账核对实际状态，不要自动重试。")
            self.state.set("未确认，请返回刷新。")
        else:
            lines=[(i["matter_id"],RESULT.get(i["state"],"需核对实际台账")+
                    (" · "+REASON.get(i["reason"],"请核实实际台账") if i.get("reason") else "")) for i in result["items"]]
            self.display(f'保存返回成功 {result["successful_write_returns"]} / {result["selected_count"]} 项。'
                         "\n这不是实际查询或证据登记结果。请返回刷新原台账。",lines)
            self.state.set("已返回逐项保存状态；请刷新清单。")
        self.back.configure(text="返回并刷新清单")
        self.controls()

