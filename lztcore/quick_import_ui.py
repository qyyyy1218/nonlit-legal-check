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
from . import matrix_auto
from . import display,quick_import as core

class MatrixView(ttk.Frame):
    def __init__(self,window,doc,source=None,root=None,back=None):
        super().__init__(window,padding=display.dp(24))
        self.window=window;self.doc=doc;self.source=source;self.root=root;self.back=back
        self.subjects={x["id"]:x for x in doc["subjects"]}
        self.channels={x["id"]:x for x in doc["channels"]}
        self.tasks={x["id"]:x for x in doc["tasks"]}
        self.worker=None;self.events=queue.Queue();self.stop_signal=threading.Event();self.observed={};self.observed_loaded=False;self.close_pending=False
        self.window.protocol("WM_DELETE_WINDOW",self.close)
        self.columnconfigure(0,weight=1);self.rowconfigure(3,weight=1)
        self.pack(fill="both",expand=True)
        self.window.title("非诉网核助手｜已有核查清单")
        self.window.geometry(display.geometry(window,1180,780));display.minsize(window,800,570)
        self.build()

    def table(self,columns,widths):
        frame=ttk.Frame(self);frame.grid(row=3,column=0,sticky="nsew",pady=display.dp((8,10)))
        frame.columnconfigure(0,weight=1);frame.rowconfigure(0,weight=1)
        style=ttk.Style(self);style.configure("Matrix.Treeview",rowheight=display.dp(30),font=display.font("Microsoft YaHei UI",14))
        tree=ttk.Treeview(frame,columns=columns,show="headings",selectmode="browse",style="Matrix.Treeview")
        for name,width in zip(columns,widths):
            tree.heading(name,text=name);tree.column(name,width=display.dp(width),minwidth=display.dp(65),stretch=True)
        tree.grid(row=0,column=0,sticky="nsew");bar=ttk.Scrollbar(frame,orient="vertical",command=tree.yview)
        bar.grid(row=0,column=1,sticky="ns");tree.configure(yscrollcommand=bar.set)
        return tree

    def build(self):
        d=self.doc; c=core.counts(d)
        ttk.Label(self,text="已有核查清单" if self.root is None else "核查任务",font=display.font("Microsoft YaHei UI",25,"bold")).grid(row=0,column=0,sticky="w")
        ttk.Label(self,text=d["source_name"]+"  ·  "+d["sheet_name"],foreground="#596778",wraplength=display.dp(930)).grid(row=1,column=0,sticky="w",pady=display.dp((5,12)))
        summary=ttk.Frame(self);summary.grid(row=2,column=0,sticky="ew")
        summary.columnconfigure(0,weight=1)
        ttk.Label(summary,text=f'{len(d["subjects"])} 个查询对象    {len(d["channels"])} 个网站    {len(d["tasks"])} 个核查组合',font=display.font("Microsoft YaHei UI",16,"bold")).grid(row=0,column=0,sticky="w")
        self.summary_text=tk.StringVar(self,f'{c[core.STATUS_PENDING]} 待核  ·  {c[core.STATUS_MARKER]} 原表短横线待确认  ·  {c[core.STATUS_ANNOTATED]} 已有记录待复核'+(f'  ·  {c[core.STATUS_NA]} 本人确认不适用' if c[core.STATUS_NA] else ""))
        ttk.Label(summary,textvariable=self.summary_text,foreground="#536477").grid(row=1,column=0,sticky="w",pady=display.dp((4,2)))
        warnings=d.get("warnings",[])
        ttk.Label(summary,text=("需要确认："+ "；".join(warnings[:8])) if warnings else "已识别对象、身份、期间及网站。原表证件号码不复制。",foreground="#8A4B0F" if warnings else "#536477",wraplength=display.dp(970)).grid(row=2,column=0,sticky="w",pady=display.dp(4))
        actions=ttk.Frame(self);actions.grid(row=4,column=0,sticky="ew");actions.columnconfigure(0,weight=1)
        if self.root is None:
            self.tree=self.table(("查询对象","身份 / 职务","核查期间","待核","短横线 / 已有记录"),(220,260,140,80,165))
            by_subject={}
            for t in d["tasks"]:by_subject.setdefault(t["subject"],Counter())[t["status"]]+=1
            for a in d["subjects"]:
                by=by_subject.get(a["id"],Counter())
                self.tree.insert("","end",iid=a["id"],values=(a["name"],a["role"] or "待补",a["period"] or "待补",by[core.STATUS_PENDING],by[core.STATUS_MARKER]+by[core.STATUS_ANNOTATED]))
            self.mark_na=tk.BooleanVar(self,False)
            ttk.Checkbutton(actions,text="确认原表短横线表示不适用（可不选）",variable=self.mark_na).grid(row=0,column=0,sticky="w")
            if self.back:ttk.Button(actions,text="换一份表",command=self.back).grid(row=0,column=1,padx=display.dp(8))
            self.import_btn=ttk.Button(actions,text="确认导入并进入待核清单",style="Action.TButton",command=self.accept)
            self.import_btn.grid(row=0,column=2,sticky="e")
            ttk.Label(actions,text="不必重新填写业务类型、列号或核查事项；仍需律师确认范围。",foreground="#596778").grid(row=1,column=0,columnspan=3,sticky="w",pady=display.dp((8,0)))
        else:
            self.filter=tk.StringVar(self,"全部" if matrix_auto.receipts(self.root) else "待核")
            ttk.Combobox(summary,values=("待核","全部","已取证 · 待复核","部分取证 · 待复核","已留存查询页 · 待复核","暂停 · 待处理","原表短横线 · 待确认","原表有记录 · 待复核","不适用 · 本人确认"),textvariable=self.filter,state="readonly",width=22).grid(row=0,column=1,sticky="e")
            bar=ttk.Frame(summary);bar.grid(row=3,column=0,columnspan=2,sticky="ew",pady=display.dp((7,0)))
            self.auto_btn=ttk.Button(bar,text="开始自动核查",style="Action.TButton",command=self.start_auto);self.auto_btn.pack(side="left",padx=(0,display.dp(8)))
            self.cancel_btn=ttk.Button(bar,text="停止",state="disabled",command=self.stop_signal.set);self.cancel_btn.pack(side="left",padx=display.dp(5))
            self.export_btn=ttk.Button(bar,text="导出核查底稿",command=self.export);self.export_btn.pack(side="left",padx=display.dp(5))
            self.auto_scope=tk.StringVar(self,"")
            ttk.Label(bar,textvariable=self.auto_scope,foreground="#596778").pack(side="left",padx=display.dp(12))
            self.filter.trace_add("write",lambda *_:self.refresh())
            self.tree=self.table(("查询对象","身份 / 职务","核查期间","核查网站","状态"),(205,230,185,205,160))
            self.refresh()
            self.tree.bind("<<TreeviewSelect>>",lambda e:self.select())
            self.selected=tk.StringVar(self,"选择一项以查看源表位置和网址")
            ttk.Label(actions,textvariable=self.selected,wraplength=display.dp(760),foreground="#596778").grid(row=0,column=0,sticky="w")
            self.site_btn=ttk.Button(actions,text="手动补核网站",state="disabled",command=self.open_site)
            self.site_btn.grid(row=0,column=2,sticky="e")
            self.evidence_btn=ttk.Button(actions,text="查看已取得PDF",state="disabled",command=self.open_evidence)
            self.evidence_btn.grid(row=0,column=1,sticky="e",padx=display.dp(8))
            self.progress_text=tk.StringVar(self,"自动核查仅执行已接入官网；未接入、受限、期间不明的任务仍待处理。")
            ttk.Label(actions,textvariable=self.progress_text,foreground="#596778",wraplength=display.dp(1050)).grid(row=1,column=0,columnspan=2,sticky="w",pady=display.dp((8,0)))

    def accept(self):
        if self.source is None:return
        folder=filedialog.askdirectory(parent=self.window,title="选择保存新网核项目的文件夹",mustexist=True)
        if not folder:return
        doc=deepcopy(self.doc)
        if self.mark_na.get():
            if not messagebox.askyesno("确认原表范围","将原表短横线项目标记为本人确认不适用？这不是查询结果。",parent=self.window,default="no"):return
            for t in doc["tasks"]:
                if t["status"]==core.STATUS_MARKER:t["status"]=core.STATUS_NA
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
        if task_id is None:
            for iid in self.tree.get_children():self.tree.delete(iid)
        elif self.tree.exists(task_id):self.tree.delete(task_id)
        value=self.filter.get()
        counts=Counter(x[0]["status"] for x in self.observed.values())
        pending=sum(t["status"]==core.STATUS_PENDING and t["id"] not in self.observed for t in self.doc["tasks"])
        c=core.counts(self.doc)
        self.summary_text.set(f"{pending} 待核 · {sum(counts[k] for k in (matrix_auto.STATUS_CAPTURED,matrix_auto.STATUS_PARTIAL,matrix_auto.STATUS_EMPTY))} 已留存待复核 · {counts[matrix_auto.STATUS_STOPPED]} 暂停 · {c[core.STATUS_MARKER]} 短横线待确认")
        if hasattr(self,"auto_btn") and self.worker is None:
            remaining=sum(t["id"] not in self.observed for t,_,_ in matrix_auto.pending_for(self.doc))
            pinned=core.is_pinned(self.root)
            self.auto_btn.configure(state="normal" if remaining and pinned else "disabled")
            self.auto_scope.set(f"{remaining} 项匹配已接入路线 · {max(0,pending-remaining)} 项待适配/补核" if pinned else "旧清单需从原 Excel 重新导入后启用自动核查")
        for t in ([self.tasks[task_id]] if task_id else self.doc["tasks"]):
            status=self.observed[t["id"]][0]["status"] if t["id"] in self.observed else t["status"]
            if value!="全部" and status!=value:continue
            a=self.subjects[t["subject"]];c=self.channels[t["channel"]]
            self.tree.insert("","end",iid=t["id"],values=(a["name"],a["role"] or "待补",a["period"] or "待补",c["name"],status))
        if hasattr(self,"site_btn"):
            self.site_btn.configure(state="disabled");self.evidence_btn.configure(state="disabled");self.selected.set("选择一项以查看源表位置和网址")

    def select(self):
        sel=self.tree.selection()
        if not sel:return
        t=self.tasks[sel[0]];c=self.channels[t["channel"]]
        url=core.http_url(c.get("url",""))
        if t["id"] in self.observed:
            r,folder=self.observed[t["id"]]
            self.selected.set(f'源表第 {t["row"]} 行 / 第 {t["column"]} 列 · {len(r["artifacts"])} 份PDF · {r["scope"]}')
        else:self.selected.set(f'源表第 {t["row"]} 行 / 第 {t["column"]} 列 · '+(url or "原表未提供唯一网址"))
        self.site_btn.configure(state="normal" if url else "disabled")
        self.evidence_btn.configure(state="normal" if t["id"] in self.observed and self.observed[t["id"]][0]["artifacts"] else "disabled")

    def start_auto(self):
        if self.worker is not None:return
        if not core.is_pinned(self.root):
            messagebox.showinfo("重新导入","旧清单请从原Excel重新导入后再自动核查。",parent=self.window);return
        tasks=[x for x in matrix_auto.pending_for(self.doc) if x[0]["id"] not in self.observed]
        if not tasks:return
        missing=[x for x in ("playwright","pypdf") if importlib.util.find_spec(x) is None]
        if missing:
            messagebox.showinfo("自动核查组件未安装","当前版本缺少自动查询组件，请使用含自动化组件的安装包，或按使用说明安装 automation 选配组件。",parent=self.window);return
        anchor=simpledialog.askstring("查询基准日","相对核查期间（如最近三年）从哪一天计算？",initialvalue=date.today().isoformat(),parent=self.window)
        if not anchor:return
        try:date.fromisoformat(anchor)
        except ValueError:messagebox.showerror("日期格式","请输入 YYYY-MM-DD",parent=self.window);return
        ok=messagebox.askyesno("开始自动核查",f"当前匹配 {len(tasks)} 项已接入路线，本轮最多执行 {matrix_auto.MAX_BATCH} 项；期间不明不会提交。将向官网提交查询对象名称及确认的期间，下载公开PDF；不上传证件号。结果仍待律师复核。确认开始？",parent=self.window,default="no")
        if not ok:return
        self.stop_signal.clear();self.auto_btn.configure(state="disabled");self.cancel_btn.configure(state="normal");self.export_btn.configure(state="disabled")
        self.progress_text.set("正在启动本机浏览器；窗口可继续使用。")
        def work():
            try:
                n=matrix_auto.run_batch(self.root,self.doc,anchor,lambda *x:self.events.put(("progress",x)),self.stop_signal.is_set)
                self.events.put(("done",n))
            except Exception as e:self.events.put(("error",type(e).__name__+": "+str(e)[:180]))
        self.worker=threading.Thread(target=work,daemon=False);self.worker.start()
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
        self.auto_btn.configure(state="disabled");self.export_btn.configure(state="disabled")
        self.progress_text.set("正在生成Excel底稿及PDF证据卷宗…")
        def work():
            try:self.events.put(("exported",matrix_auto.export_workpaper(self.root,self.doc)))
            except Exception as exc:self.events.put(("error",str(exc)[:300]))
        self.worker=threading.Thread(target=work,daemon=False);self.worker.start();self.window.after(100,self.poll)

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

    def open_site(self):
        sel=self.tree.selection()
        if not sel:return
        t=self.tasks[sel[0]];c=self.channels[t["channel"]]
        url=core.http_url(c.get("url",""))
        if url and messagebox.askyesno("打开原表网站",f'原表提供的地址（尚未核实）：\n{url}\n确认在浏览器打开？',parent=self.window,default="no"):
            webbrowser.open(url)

def open_project(parent,folder):
    data=core.load(folder)
    return MatrixView(tk.Toplevel(parent),data,root=Path(folder))
