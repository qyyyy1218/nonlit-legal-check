"""Default read-first screen for an existing lawyer's checklist matrix."""
from __future__ import annotations
from collections import Counter
from copy import deepcopy
from pathlib import Path
import tkinter as tk
from tkinter import ttk,filedialog,messagebox
import webbrowser
import threading,queue,importlib.util,os
from datetime import date
from tkinter import simpledialog
from . import matrix_auto, sse_option, matrix_handoff_link as link
from . import display,quick_import as core

class MatrixView(ttk.Frame):
    def __init__(self,window,doc,source=None,root=None,back=None):
        super().__init__(window,padding=display.dp(20))
        self.window=window;self.doc=doc;self.source=source;self.root=root;self.back=back
        self.subjects={x["id"]:x for x in doc["subjects"]}
        self.channels={x["id"]:x for x in doc["channels"]}
        self.tasks={x["id"]:x for x in doc["tasks"]}
        self.worker=None;self.events=queue.Queue();self.stop_signal=threading.Event();self.observed={};self.observed_loaded=False;self.close_pending=False
        self.window.protocol("WM_DELETE_WINDOW",self.close)
        self.columnconfigure(0,weight=1);self.rowconfigure(3,weight=1)
        self.pack(fill="both",expand=True)
        self.window.title("非诉网核助手｜已有核查清单")
        self.window.geometry(display.geometry(window,1280 if root is not None else 1180,780));display.minsize(window,950 if root is not None else 800,640 if root is not None else 570)
        self.build()

    def table(self,columns,widths,parent=None):
        frame=ttk.Frame(parent or self);frame.grid(row=0 if parent else 3,column=0,sticky="nsew",pady=display.dp((0,0) if parent else (8,10)))
        frame.columnconfigure(0,weight=1);frame.rowconfigure(0,weight=1)
        style=ttk.Style(self);style.configure("Matrix.Treeview",rowheight=display.dp(30),font=display.font("Microsoft YaHei UI",14))
        tree=ttk.Treeview(frame,columns=columns,show="headings",selectmode="browse",style="Matrix.Treeview")
        for name,width in zip(columns,widths):
            tree.heading(name,text=name);tree.column(name,width=display.dp(width),minwidth=display.dp(65),stretch=True)
        tree.grid(row=0,column=0,sticky="nsew");bar=ttk.Scrollbar(frame,orient="vertical",command=tree.yview)
        bar.grid(row=0,column=1,sticky="ns");tree.configure(yscrollcommand=bar.set)
        if parent:
            horizontal=ttk.Scrollbar(frame,orient="horizontal",command=tree.xview);horizontal.grid(row=1,column=0,sticky="ew");tree.configure(xscrollcommand=horizontal.set)
        return tree

    def build(self):
        if self.root is not None:
            self.build_workbench();return
        d=self.doc; c=core.counts(d)
        ttk.Label(self,text="已有核查清单" if self.root is None else "核查任务",font=display.font("Microsoft YaHei UI",25,"bold")).grid(row=0,column=0,sticky="w")
        ttk.Label(self,text=d["source_name"]+"  ·  "+d["sheet_name"],foreground="#596778",wraplength=display.dp(930)).grid(row=1,column=0,sticky="w",pady=display.dp((5,12)))
        summary=ttk.Frame(self);summary.grid(row=2,column=0,sticky="ew")
        summary.columnconfigure(0,weight=1)
        ttk.Label(summary,text=f'{len(d["subjects"])} 个查询对象    {len(d["channels"])} 个网站    {len(d["tasks"])} 个核查组合',font=display.font("Microsoft YaHei UI",16,"bold")).grid(row=0,column=0,sticky="w")
        self.summary_text=tk.StringVar(self,f'{c[core.STATUS_PENDING]} 待核  ·  {c[core.STATUS_MARKER]} 排除标记待确认  ·  {c[core.STATUS_ANNOTATED]} 已有记录待复核'+(f'  ·  {c[core.STATUS_NA]} 无需核查（本人确认）' if c[core.STATUS_NA] else ""))
        ttk.Label(summary,textvariable=self.summary_text,foreground="#536477").grid(row=1,column=0,sticky="w",pady=display.dp((4,2)))
        warnings=d.get("warnings",[])
        ttk.Label(summary,text=("需要确认："+ "；".join(warnings[:8])) if warnings else "已识别对象、身份、期间及网站。原表证件号码不复制。",foreground="#8A4B0F" if warnings else "#536477",wraplength=display.dp(970)).grid(row=2,column=0,sticky="w",pady=display.dp(4))
        actions=ttk.Frame(self);actions.grid(row=4,column=0,sticky="ew");actions.columnconfigure(0,weight=1)
        if self.root is None:
            self.tree=self.table(("查询对象","身份 / 职务","核查期间","待核","排除标记","已有记录"),(220,240,140,80,100,100))
            by_subject={}
            for t in d["tasks"]:by_subject.setdefault(t["subject"],Counter())[t["status"]]+=1
            for a in d["subjects"]:
                by=by_subject.get(a["id"],Counter())
                self.tree.insert("","end",iid=a["id"],values=(a["name"],a["role"] or "待补",a["period"] or "待补",by[core.STATUS_PENDING],by[core.STATUS_MARKER],by[core.STATUS_ANNOTATED]))
            self.mark_na=tk.BooleanVar(self,False)
            ttk.Checkbutton(actions,text="将排除标记批量设为无需核查（本人确认）",variable=self.mark_na).grid(row=0,column=0,sticky="w")
            if self.back:ttk.Button(actions,text="换一份表",command=self.back).grid(row=0,column=1,padx=display.dp(8))
            self.import_btn=ttk.Button(actions,text="确认导入并进入待核清单",style="Action.TButton",command=self.accept)
            self.import_btn.grid(row=0,column=2,sticky="e")
            self.marker_caption=tk.StringVar(self,self.marker_label())
            ttk.Label(actions,textvariable=self.marker_caption,foreground="#596778",wraplength=display.dp(750)).grid(row=1,column=0,columnspan=2,sticky="w",pady=display.dp((8,0)))
            ttk.Button(actions,text="调整排除标记",command=self.configure_markers).grid(row=1,column=2,sticky="e",pady=display.dp((8,0)))
    def build_workbench(self):
        d=self.doc
        self.window.title("非诉网核助手  |  核查工作台")
        ink="#172B4D";muted="#596778";style=ttk.Style(self)
        style.configure("Matrix.Treeview",rowheight=display.dp(34),font=display.font("Microsoft YaHei UI",13),borderwidth=1)
        style.configure("Matrix.Treeview.Heading",font=display.font("Microsoft YaHei UI",12,"bold"),padding=display.dp(7))
        head=ttk.Frame(self);head.grid(row=0,column=0,sticky="ew");head.columnconfigure(0,weight=1)
        ttk.Label(head,text="核查工作台",font=display.font("Microsoft YaHei UI",25,"bold"),foreground=ink).grid(row=0,column=0,sticky="w")
        self.auto_btn=ttk.Button(head,text="开始自动核查",style="Action.TButton",command=self.start_auto);self.auto_btn.grid(row=0,column=1,padx=display.dp((8,6)),sticky="e")
        self.export_btn=ttk.Button(head,text="导出底稿",command=self.export);self.export_btn.grid(row=0,column=2,sticky="e")
        ttk.Label(head,text=d["source_name"]+"  ·  "+d["sheet_name"],foreground=muted,wraplength=display.dp(780)).grid(row=1,column=0,columnspan=3,sticky="w",pady=display.dp((5,8)))
        ttk.Separator(self).grid(row=1,column=0,sticky="ew",pady=display.dp((2,8)))
        overview=ttk.Frame(self);overview.grid(row=2,column=0,sticky="ew",pady=display.dp((0,9)));overview.columnconfigure(0,weight=1)
        self.summary_text=tk.StringVar(self,"");self.auto_scope=tk.StringVar(self,"");self.progress_text=tk.StringVar(self,"尚未自动查询；选择一项即可查看下一步。")
        ttk.Label(overview,text=f'{len(d["subjects"])} 个对象   /   {len(d["channels"])} 个网站   /   {len(d["tasks"])} 项核查',foreground=ink,font=display.font("Microsoft YaHei UI",16,"bold")).grid(row=0,column=0,sticky="w")
        self.retry_btn=ttk.Button(overview,text="重试失败项",state="disabled",command=lambda:self.start_auto(retry=True));self.retry_btn.grid(row=0,column=1,sticky="e",padx=display.dp((4,6)))
        self.cancel_btn=ttk.Button(overview,text="停止",state="disabled",command=self.stop_signal.set);self.cancel_btn.grid(row=0,column=2,sticky="e")
        ttk.Label(overview,textvariable=self.summary_text,foreground=muted,wraplength=display.dp(1050)).grid(row=1,column=0,columnspan=3,sticky="w",pady=display.dp((4,2)))
        ttk.Label(overview,textvariable=self.auto_scope,foreground="#214E82",wraplength=display.dp(1050)).grid(row=2,column=0,columnspan=3,sticky="w")
        self.progress=ttk.Progressbar(overview,mode="determinate",maximum=max(1,len(d["tasks"])),length=display.dp(180));self.progress.grid(row=3,column=0,columnspan=3,sticky="ew",pady=display.dp((7,2)))
        body=ttk.Frame(self);body.grid(row=3,column=0,sticky="nsew");body.columnconfigure(0,weight=1);body.rowconfigure(1,weight=1)
        top=ttk.Frame(body);top.grid(row=0,column=0,columnspan=3,sticky="ew",pady=display.dp((0,7)));top.columnconfigure(0,weight=1)
        ttk.Label(top,text="核查清单",foreground=ink,font=display.font("Microsoft YaHei UI",17,"bold")).grid(row=0,column=0,sticky="w")
        self.filter=tk.StringVar(self,"全部" if matrix_auto.receipts(self.root) else "待核")
        self.filter_box=ttk.Combobox(top,values=("待核","全部","可自动核查","可辅助核查","未接入 · 需补核","已取证 · 待复核","部分取证 · 待复核","已留存查询页 · 待复核","暂停 · 待处理",core.display_status(core.STATUS_MARKER),core.STATUS_ANNOTATED,core.display_status(core.STATUS_NA)),textvariable=self.filter,state="readonly",width=20)
        self.filter_box.grid(row=0,column=1,sticky="e")
        left=ttk.Frame(body);left.grid(row=1,column=0,sticky="nsew",padx=display.dp((0,12)));left.columnconfigure(0,weight=1);left.rowconfigure(0,weight=1)
        self.tree=self.table(("查询对象","身份 / 职务","核查期间","核查网站","状态"),(160,115,115,180,140),left)
        self.tree.tag_configure("ready",foreground="#214E82");self.tree.tag_configure("manual",foreground="#725B35");self.tree.tag_configure("stopped",foreground="#973D1D");self.tree.tag_configure("evidence",foreground="#166534");self.tree.tag_configure("excluded",foreground="#667085")
        ttk.Separator(body,orient="vertical").grid(row=1,column=1,sticky="ns")
        # Stable, lightly separated inspector; actions only shown when relevant.
        panel=ttk.Frame(body,width=display.dp(316));panel.grid(row=1,column=2,sticky="nsew",padx=display.dp((14,0)));panel.grid_propagate(False);panel.columnconfigure(0,weight=1);panel.rowconfigure(3,weight=1)
        self.detail_title=tk.StringVar(self,"请选择核查事项");self.detail_state=tk.StringVar(self,"选择左侧一行")
        ttk.Label(panel,text="事项详情",foreground=ink,font=display.font("Microsoft YaHei UI",17,"bold")).grid(row=0,column=0,sticky="w")
        ttk.Label(panel,textvariable=self.detail_title,foreground=ink,font=display.font("Microsoft YaHei UI",16,"bold"),wraplength=display.dp(300)).grid(row=1,column=0,sticky="ew",pady=display.dp((12,4)))
        ttk.Label(panel,textvariable=self.detail_state,foreground="#214E82",wraplength=display.dp(300)).grid(row=2,column=0,sticky="ew",pady=display.dp((0,7)))
        detail=ttk.Frame(panel);detail.grid(row=3,column=0,sticky="nsew");detail.columnconfigure(0,weight=1);detail.rowconfigure(0,weight=1)
        self.selected=tk.StringVar(self,"选择一项以查看源表位置和网址")
        self.detail_text=tk.Text(detail,wrap="word",relief="flat",borderwidth=0,height=8,width=24,padx=display.dp(3),pady=display.dp(4),font=display.font("Microsoft YaHei UI",13),foreground=muted,background=style.lookup("TFrame","background") or "#F0F0F0",state="disabled",cursor="arrow")
        self.detail_text.grid(row=0,column=0,sticky="nsew");detail_scroll=ttk.Scrollbar(detail,orient="vertical",command=self.detail_text.yview);detail_scroll.grid(row=0,column=1,sticky="ns");self.detail_text.configure(yscrollcommand=detail_scroll.set)
        self.selected.trace_add("write",lambda *_:self.render_detail())
        ttk.Separator(panel).grid(row=4,column=0,sticky="ew",pady=display.dp((6,8)))
        self.detail_action=ttk.Frame(panel);self.detail_action.grid(row=5,column=0,sticky="ew");self.detail_action.columnconfigure(0,weight=1)
        self.site_btn=ttk.Button(self.detail_action,text="打开原表网站",state="disabled",command=self.open_site)
        self.evidence_btn=ttk.Button(self.detail_action,text="查看已取得 PDF",state="disabled",command=self.open_evidence)
        self.assist_btn=ttk.Button(self.detail_action,text="本人办理并留存证据",state="disabled",command=self.assist_selected)
        self.manual_btn=ttk.Button(self.detail_action,text="查看人工 PDF 候选",state="disabled",command=self.open_manual_receipts)
        self.sse_btn=ttk.Button(self.detail_action,text="上交所监管补充查询",state="disabled",command=self.start_sse)
        self.sse_view_btn=ttk.Button(self.detail_action,text="查看上交所补充证据",state="disabled",command=self.view_sse)
        self.action_buttons=(self.assist_btn,self.site_btn,self.evidence_btn,self.manual_btn,self.sse_btn,self.sse_view_btn)
        self.next_hint=ttk.Label(self.detail_action,text="选中事项后显示可用操作。",foreground=muted,wraplength=display.dp(295));self.next_hint.grid(row=0,column=0,sticky="w",pady=display.dp((0,3)))
        foot=ttk.Frame(self);foot.grid(row=4,column=0,sticky="ew",pady=display.dp((9,0)));foot.columnconfigure(0,weight=1)
        ttk.Separator(foot).grid(row=0,column=0,sticky="ew")
        ttk.Label(foot,textvariable=self.progress_text,foreground=muted,wraplength=display.dp(1050)).grid(row=1,column=0,sticky="w",pady=display.dp((6,0)))
        if d.get("warnings"):ttk.Button(foot,text="查看导入提醒",command=lambda:messagebox.showinfo("导入提醒","\n".join(d["warnings"][:30]),parent=self.window)).grid(row=1,column=1,sticky="e")
        self.tree.bind("<<TreeviewSelect>>",lambda e:self.select());self.filter.trace_add("write",lambda *_:self.refresh())
        self.render_detail();self.refresh()

    def render_detail(self):
        self.detail_text.configure(state="normal");self.detail_text.delete("1.0","end");self.detail_text.insert("1.0",self.selected.get());self.detail_text.configure(state="disabled")

    def pack_actions(self):
        for btn in self.action_buttons:btn.grid_remove()
        enabled=[btn for btn in self.action_buttons if str(btn.cget("state"))=="normal"]
        self.next_hint.configure(text="当前事项可用操作" if enabled else "当前无可用操作，请核对网站或原始清单。")
        # Single contextual main action. Other actions stay neutral.
        for row,btn in enumerate(enabled,1):
            btn.configure(style="Action.TButton" if row==1 else "TButton");btn.grid(row=row,column=0,sticky="ew",pady=display.dp((3,0)))

    def marker_label(self):
        markers=self.doc.get("exclusion_markers",list(core.marker_tokens()))
        return "当前排除标记（仅整格匹配）："+("、".join(markers) if markers else "未选") + "；不是查无结果。"

    def configure_markers(self):
        if self.root is not None or self.source is None:return
        value=simpledialog.askstring("调整排除标记","输入逗号分隔的独立标记（留空表示不识别任何标记）。可选：-、--、—、——、–、―、/、不适用、N/A、NA、N.A.、无需核查、无须核查、不需核查、不涉及。",initialvalue=",".join(self.doc.get("exclusion_markers",core.marker_tokens())),parent=self.window)
        if value is None:return
        try:
            tokens=core.marker_tokens([x.strip() for x in value.replace("，",",").replace("、",",").split(",") if x.strip()])
            source=Path(self.source);raw,sha=core.core.read_source(source)
            core.core.need(sha==self.doc["source_sha256"],"源工作簿已变化，请重新读取")
            tabs,links=core.core.workbook(source,raw)
            doc=core.read(tabs,sha,links,source.name,exclusion_markers=tokens)
        except (ValueError,OSError,core.core.InputError) as exc:
            messagebox.showerror("调整未完成",str(exc),parent=self.window);return
        self.doc=doc;self.tasks={x["id"]:x for x in doc["tasks"]}
        self.mark_na.set(False)
        c=core.counts(doc)
        self.summary_text.set(f"{c[core.STATUS_PENDING]} 待核  ·  {c[core.STATUS_MARKER]} 排除标记待确认  ·  {c[core.STATUS_ANNOTATED]} 已有记录待复核")
        self.marker_caption.set(self.marker_label())
        by={}
        for task in doc["tasks"]:by.setdefault(task["subject"],Counter())[task["status"]]+=1
        for a in doc["subjects"]:
            counts=by.get(a["id"],Counter())
            self.tree.item(a["id"],values=(a["name"],a["role"] or "待补",a["period"] or "待补",counts[core.STATUS_PENDING],counts[core.STATUS_MARKER],counts[core.STATUS_ANNOTATED]))

    def accept(self):
        if self.source is None:return
        folder=filedialog.askdirectory(parent=self.window,title="选择保存新网核项目的文件夹",mustexist=True)
        if not folder:return
        doc=deepcopy(self.doc)
        if self.mark_na.get():core.confirm_exclusions(doc)
        try:
            source=Path(self.source)
            safe_stem=Path(doc.get("source_name") or "原始清单").stem[:70]
            root=Path(folder)/(safe_stem+"-网核项目")
            core.save(root,doc,source)
        except (ValueError,OSError,core.core.InputError) as exc:
            messagebox.showerror("导入未完成",str(exc),parent=self.window);return
        self.destroy();MatrixView(self.window,doc,root=root)

    def refresh(self,task_id=None):
        if not hasattr(self,"tree"):return
        if self.root and not self.observed_loaded:
            self.observed=matrix_auto.receipts(self.root);self.observed_loaded=True
        if self.root and task_id:
            self.observed.pop(task_id,None);self.observed.update(matrix_auto.receipts(self.root,only_id=task_id))
        previous=self.tree.selection()
        if task_id is None:
            for iid in self.tree.get_children():self.tree.delete(iid)
        elif self.tree.exists(task_id):self.tree.delete(task_id)
        value=self.filter.get()
        counts=Counter(x[0]["status"] for x in self.observed.values())
        pending=sum(t["status"]==core.STATUS_PENDING and t["id"] not in self.observed for t in self.doc["tasks"])
        c=core.counts(self.doc)
        captured=sum(counts[k] for k in (matrix_auto.STATUS_CAPTURED,matrix_auto.STATUS_PARTIAL,matrix_auto.STATUS_EMPTY))
        required=max(0,len(self.doc["tasks"])-c[core.STATUS_NA])
        coverage=round(captured*100/required,1) if required else 0
        self.summary_text.set(f"已自动留存 {captured}/{required} 项 ({coverage:g}%) · 其中部分取证 {counts[matrix_auto.STATUS_PARTIAL]} · 未自动留存 {required-captured} · 无需核查 {c[core.STATUS_NA]}")
        if hasattr(self,"auto_btn") and self.worker is None:
            remaining=len(matrix_auto.batch_tasks(self.doc,self.observed)); retry_count=len(matrix_auto.batch_tasks(self.doc,self.observed,retry=True))
            pinned=core.is_pinned(self.root)
            self.auto_btn.configure(state="normal" if remaining and pinned else "disabled")
            self.retry_btn.configure(state="normal" if retry_count and pinned else "disabled")
            assisted=sum(t["status"]==core.STATUS_PENDING and t["id"] not in self.observed and not matrix_auto.supported(self.channels[t["channel"]]["name"]) and bool(link.route_for(self.channels[t["channel"]]["name"])) for t in self.doc["tasks"])
            self.auto_scope.set(f"{remaining} 可自动执行 · {retry_count} 可重试 · {assisted} 可辅助核查 · {max(0,pending-remaining-assisted)} 其他补核；全部结果仍待复核" if pinned else "旧清单需从原 Excel 重新导入后启用自动核查")
        for t in ([self.tasks[task_id]] if task_id else self.doc["tasks"]):
            status=self.observed[t["id"]][0]["status"] if t["id"] in self.observed else t["status"]
            a=self.subjects[t["subject"]];c=self.channels[t["channel"]]
            label=core.display_status(status);tag=""
            if status==core.STATUS_PENDING:
                label,tag=("可自动核查","ready") if matrix_auto.supported(c["name"]) else (("可辅助核查","manual") if link.route_for(c["name"]) else ("未接入 · 需补核","manual"))
            elif status==matrix_auto.STATUS_STOPPED:tag="stopped"
            elif status in (matrix_auto.STATUS_CAPTURED,matrix_auto.STATUS_PARTIAL,matrix_auto.STATUS_EMPTY):tag="evidence"
            elif status in (core.STATUS_NA,core.STATUS_MARKER):tag="excluded"
            if value!="全部" and value!=label and not (value=="待核" and status==core.STATUS_PENDING):continue
            self.tree.insert("","end",iid=t["id"],values=(a["name"],a["role"] or "待补",a["period"] or "待补",c["name"],label),tags=(tag,) if tag else ())
        if hasattr(self,"progress"):
            self.progress.configure(maximum=max(1,required),value=captured)
        if hasattr(self,"site_btn"):
            if previous and self.tree.exists(previous[0]):self.tree.selection_set(previous[0]);self.select()
            elif self.tree.selection():self.select()
            else:self.clear_inspector()

    def clear_inspector(self):
        self.detail_title.set("请选择核查事项");self.detail_state.set("选择左侧一行")
        self.selected.set("选择一项以查看源表位置和网址")
        for btn in self.action_buttons:btn.configure(state="disabled")
        self.pack_actions()

    def select(self):
        sel=self.tree.selection()
        if len(sel)!=1:self.clear_inspector();return
        t=self.tasks[sel[0]];a=self.subjects[t["subject"]];c=self.channels[t["channel"]]
        url=core.http_url(c.get("url",""));status=self.tree.item(sel[0],"values")[-1]
        self.detail_title.set(a["name"]);self.detail_state.set(str(status))
        lines=[c["name"],a["role"] or "身份待补","期间："+(a["period"] or "待确认"),"",f'原表第 {t["row"]} 行 · 第 {t["column"]} 列',url or "原表未提供唯一网址"]
        has_auto=False
        if t["id"] in self.observed:
            r,_=self.observed[t["id"]];has_auto=bool(r["artifacts"]);lines += ["",f'已取得 {len(r["artifacts"])} 份 PDF',r["scope"]]
            if r.get("notes"):lines += ["原因："+"；".join(str(n) for n in r["notes"][:3])]
        elif not matrix_auto.supported(c["name"]):lines+=["","此网站尚未自动接入；需本人办理或补充查询。"]
        pinned=core.is_pinned(self.root);route=link.route_for(c["name"]);receipts=link.valid_receipts(self.root,t["id"])
        if receipts:lines+=["",f"人工PDF候选 {len(receipts)} 份 · 独立待复核，不计自动取证或导出底稿。"]
        eligible=sse_option.eligible(t,a,c,self.doc) and pinned
        if eligible:lines+=["","上交所补充查询仅限当前自然月监管措施首屏，不代表完成原任务。"]
        self.selected.set("\n".join(lines))
        idle=self.worker is None
        self.site_btn.configure(state="normal" if url and idle and t["status"]!=core.STATUS_NA else "disabled")
        self.evidence_btn.configure(state="normal" if has_auto and idle else "disabled")
        self.assist_btn.configure(state="normal" if route and pinned and idle and t["status"]!=core.STATUS_NA else "disabled")
        self.manual_btn.configure(state="normal" if receipts and idle else "disabled")
        self.sse_btn.configure(state="normal" if eligible and idle else "disabled")
        try:has_sse=bool(eligible and idle and sse_option.recent(self.root,t,a,c,self.doc))
        except Exception:has_sse=False
        self.sse_view_btn.configure(state="normal" if has_sse else "disabled")
        self.pack_actions()

    def assist_selected(self):
        from . import matrix_handoff_link as link, credential_handoff as handoff
        from .handoff_card import HandoffCard
        chosen=self.tree.selection()
        if self.root is None or self.worker is not None or len(chosen)!=1:return
        task=self.tasks[chosen[0]];channel=self.channels[task["channel"]]
        route=link.route_for(channel["name"])
        if not route:return
        anchor=simpledialog.askstring("确认核查截止基准日","用于核对这一个事项的期间（YYYY-MM-DD）：",initialvalue=date.today().isoformat(),parent=self.window)
        if not anchor:return
        try:
            binding=handoff.bound_matrix(self.root,task["id"],route,anchor,confirmed=True)
            root=link.candidate_root(self.root)
            if not messagebox.askyesno("当前单项人工核查",f"{binding.name}\n{binding.channel}\n请求期间 {binding.start_date} 至 {binding.end_date}\n本人正常操作官网；人工PDF候选独立保存在项目外，不计自动取证或导出底稿。确认？",parent=self.window,default="no"):return
            root.mkdir(exist_ok=True)
            win=tk.Toplevel(self.window);win.title("辅助核查（本人操作）")
            card=HandoffCard(win,self.root,binding,root);card.pack(fill="both",expand=True)
            self.handoff_window=win;self.handoff_card=card
            def done():
                win.destroy()
                # Recheck the presently selected row, not the prior one.
                self.select()
            win.protocol("WM_DELETE_WINDOW",done)
        except Exception:
            messagebox.showerror("辅助核查待确认","当前事项/固定来源/主体或期间未通过核对，不能开启。",parent=self.window)

    def open_manual_receipts(self):
        from . import matrix_handoff_link as link
        sel=self.tree.selection()
        if not sel:return
        items=link.valid_receipts(self.root,sel[0])
        if not items:
            self.select();return
        # List only receipt folders for the one currently selected validated task.
        messagebox.showinfo("人工PDF候选 · 待复核","独立候选（未登记、未验证、未自动导出）：\n"+"\n".join(str(x[0]) for x in items),parent=self.window)

    def start_auto(self,retry=False):
        if self.worker is not None:return
        if not core.is_pinned(self.root):
            messagebox.showinfo("重新导入","旧清单请从原Excel重新导入后再自动核查。",parent=self.window);return
        tasks=matrix_auto.batch_tasks(self.doc,self.observed,retry=retry)
        if not tasks:return
        missing=[x for x in ("playwright","pypdf") if importlib.util.find_spec(x) is None]
        if missing:
            messagebox.showinfo("自动核查组件未安装","当前版本缺少自动查询组件，请使用含自动化组件的安装包，或按使用说明安装 automation 选配组件。",parent=self.window);return
        anchor=simpledialog.askstring("查询基准日","相对核查期间（如最近三年）从哪一天计算？",initialvalue=date.today().isoformat(),parent=self.window)
        if not anchor:return
        try:date.fromisoformat(anchor)
        except ValueError:messagebox.showerror("日期格式","请输入 YYYY-MM-DD",parent=self.window);return
        ok=messagebox.askyesno("重试取证失败项" if retry else "开始自动核查",f"当前匹配 {len(tasks)} 项"+("可重试的本地取证失败；旧回执保留。" if retry else "已接入路线，")+f"本轮最多执行 {matrix_auto.MAX_BATCH} 项；期间不明不会提交。将向官网提交查询对象名称及确认的期间，下载公开PDF；不上传证件号。结果仍待律师复核。确认开始？",parent=self.window,default="no")
        if not ok:return
        self.stop_signal.clear();self.auto_btn.configure(state="disabled");self.retry_btn.configure(state="disabled");self.cancel_btn.configure(state="normal");self.export_btn.configure(state="disabled")
        self.progress_text.set("正在启动本机浏览器；窗口可继续使用。")
        def work():
            try:
                n=matrix_auto.run_batch(self.root,self.doc,anchor,lambda *x:self.events.put(("progress",x)),self.stop_signal.is_set,**({"retry":True} if retry else {}))
                self.events.put(("done",n))
            except Exception as e:self.events.put(("error",type(e).__name__+": "+str(e)[:180]))
        self.worker=threading.Thread(target=work,daemon=False);self.worker.start();self.select()
        self.window.after(100,self.poll)

    def poll(self):
        finished=False
        while True:
            try:kind,val=self.events.get_nowait()
            except queue.Empty:break
            if kind=="progress":
                i,n,tid,status=val;self.progress_text.set(f"自动核查 {i}/{n} · {status}");self.refresh(None if status=="正在核查" else tid)
            elif kind=="done":
                self.progress_text.set("本轮结束。已取得的PDF和受限项均已记录；其他网站仍待核。");finished=True
            elif kind=="sse_done":
                receipt,folder=val;self.progress_text.set("上交所补充查询："+receipt["result"]["status"]+"；原任务仍待核。")
                messagebox.showinfo("补充查询证据",f"保存于：{folder}\n本次仅监管措施首屏，原任务仍待核。",parent=self.window);finished=True
            elif kind=="exported":
                folder,count=val;self.progress_text.set(f"已导出核查底稿，{count}份证据；仍待律师复核。");messagebox.showinfo("底稿已生成",f"已保存到：{folder}",parent=self.window);finished=True
            elif kind=="error":
                self.progress_text.set("未完成："+val);finished=True
        if finished:
            self.worker=None;self.cancel_btn.configure(state="disabled");self.export_btn.configure(state="normal")
            if self.close_pending:self.window.destroy();return
            self.filter.set("全部");self.refresh()
        else:self.window.after(100,self.poll)

    def export(self):
        if self.worker is not None:return
        self.auto_btn.configure(state="disabled");self.retry_btn.configure(state="disabled");self.export_btn.configure(state="disabled")
        self.progress_text.set("正在生成Excel底稿及PDF证据卷宗…")
        def work():
            try:self.events.put(("exported",matrix_auto.export_workpaper(self.root,self.doc)))
            except Exception as exc:self.events.put(("error",str(exc)[:300]))
        self.worker=threading.Thread(target=work,daemon=False);self.worker.start();self.select();self.window.after(100,self.poll)

    def close(self):
        if self.worker is None:self.window.destroy();return
        if messagebox.askyesno("正在处理","先停止新增查询，等待当前查询或底稿写入完成后关闭？",parent=self.window,default="no"):
            self.close_pending=True;self.stop_signal.set();self.progress_text.set("正在安全收尾，完成当前任务后关闭。")

    def open_evidence(self):
        selection=self.tree.selection()
        if not selection:return
        item=matrix_auto.receipts(self.root,only_id=selection[0]).get(selection[0])
        if not item or not item[0]["artifacts"]:
            messagebox.showinfo("证据", "现有文件未通过完整性校验，请重新核对。",parent=self.window);return
        if hasattr(os,"startfile"):os.startfile(str(item[1]))
        else:messagebox.showinfo("证据文件夹",str(item[1]),parent=self.window)

    def view_sse(self):
        if self.worker is not None:return
        sel=self.tree.selection()
        if len(sel)!=1:return
        t=self.tasks[sel[0]];a=self.subjects[t["subject"]];c=self.channels[t["channel"]]
        try:result=sse_option.recent(self.root,t,a,c,self.doc)
        except Exception:messagebox.showinfo("补充证据","补充证据校验失败，请人工核对。",parent=self.window);return
        if not result:messagebox.showinfo("补充证据","没有通过校验的补充记录。",parent=self.window);return
        receipt,folder=result
        if hasattr(os,"startfile"):os.startfile(str(folder))
        else:messagebox.showinfo("补充证据",str(folder),parent=self.window)
    def start_sse(self):
        if self.worker is not None:return
        sel=self.tree.selection()
        if len(sel)!=1:return
        t=self.tasks[sel[0]];a=self.subjects[t["subject"]];c=self.channels[t["channel"]]
        if not sse_option.eligible(t,a,c,self.doc) or not core.is_pinned(self.root):
            messagebox.showinfo("补充查询","请选择上交所待核事项并固定原清单。",parent=self.window);return
        code=simpledialog.askstring("确认证券代码",f"请核实 {a['name']} 是相应上市公司，输入准确六位证券代码。非上市公司或自然人请取消。",parent=self.window)
        if not code:return
        today=date.today();start=simpledialog.askstring("补充查询起始日","只支持当前自然月：YYYY-MM-DD",initialvalue=today.replace(day=1).isoformat(),parent=self.window)
        if not start:return
        end=simpledialog.askstring("补充查询结束日","只支持当前自然月：YYYY-MM-DD",initialvalue=today.isoformat(),parent=self.window)
        if not end:return
        if not messagebox.askyesno("确认上交所补充查询",f"{a['name']} / {code}\n{start} 至 {end}\n本人确认证券代码准确，仅提交上交所监管措施首屏查询，非整个原核查期间、不构成查无、原任务仍待核。",parent=self.window,default="no"):return
        try:ticket=sse_option.approve(t,a,c,self.doc,code,start,end,True)
        except Exception as e:messagebox.showerror("不能查询",str(e),parent=self.window);return
        self.stop_signal.clear();self.auto_btn.configure(state="disabled");self.retry_btn.configure(state="disabled");self.export_btn.configure(state="disabled");self.cancel_btn.configure(state="normal")
        self.progress_text.set("正在上交所补充查询；原任务仍待核。")
        def work():
            try:self.events.put(("sse_done",sse_option.run(self.root,t,a,c,self.doc,ticket,self.stop_signal.is_set)))
            except Exception as e:self.events.put(("error",type(e).__name__+": "+str(e)[:180]))
        self.worker=threading.Thread(target=work,daemon=False);self.worker.start();self.select();self.window.after(100,self.poll)
    def open_site(self):
        if self.worker is not None:return
        sel=self.tree.selection()
        if not sel:return
        t=self.tasks[sel[0]];c=self.channels[t["channel"]]
        url=core.http_url(c.get("url",""))
        if url and messagebox.askyesno("打开原表网站",f'原表提供的地址（尚未核实）：\n{url}\n确认在浏览器打开？',parent=self.window,default="no"):
            webbrowser.open(url)

def open_project(parent,folder):
    data=core.load(folder)
    return MatrixView(tk.Toplevel(parent),data,root=Path(folder))
