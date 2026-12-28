"""Operator-selected local technical reports; no saved report is automatically trusted."""
from . import display
from pathlib import Path
import tkinter as tk
from tkinter import ttk,filedialog,messagebox,simpledialog
from . import technical_review as tech,mcp_adapter
from .technical_product import field_label,reason_label

class TechnicalWindow:
    def __init__(self,parent,report):
        self.report=report
        self.window=tk.Toplevel(parent);self.window.title("本次字段级技术核验 · 非法律核验")
        self.window.geometry(display.geometry(self.window, 1080, 760));display.minsize(self.window, 850, 600)
        box=ttk.Frame(self.window,padding=display.dp(10));box.pack(fill="both",expand=True);box.columnconfigure(0,weight=1);box.rowconfigure(3,weight=1)
        counts=report.get("technical_counts",{})
        self.status=tk.StringVar(self.window,"本次实际技术检查点：MATCH "+str(counts.get("MATCH",0))+" / FAIL "+str(counts.get("FAIL",0))+" / UNKNOWN "+str(counts.get("UNKNOWN",0)))
        ttk.Label(box,textvariable=self.status,font=("Microsoft YaHei UI",14,"bold"),foreground="#204A64").grid(row=0,column=0,sticky="w")
        ttk.Label(box,text="MATCH仅表示本机机械匹配，不证明官方出处、实际查询范围、主体法律身份或法律结论。已MATCH不再列人工重复项。",foreground="#9c3f22",wraplength=display.dp(1000)).grid(row=1,column=0,sticky="w",pady=display.dp(5))
        bar=ttk.Frame(box);bar.grid(row=2,column=0,sticky="we")
        self.save_button=ttk.Button(bar,text="保存本次私有技术报告",command=self.save);self.save_button.pack(side="left")
        ttk.Label(bar,text="默认不输出实际提取原文；保存报告不能替代后续实时核验。").pack(side="left",padx=display.dp(8))
        tabs=ttk.Notebook(box);tabs.grid(row=3,column=0,sticky="nsew")
        self.checks=self.tree(tabs,"全部技术检查点",("scope","field","state","reason"),("范围","检查字段","状态","理由"),(140,215,90,560))
        self.todos=self.tree(tabs,"明确人工待办（合并）",("scope","field","action","reason"),("对应位置","字段","动作","理由"),(180,200,135,480))
        def insert(scope,x):self.checks.insert("","end",values=(scope,field_label(x["field"]),x["status"],reason_label(x["reason"])))
        for x in report.get("binding_checks",[]):insert("绑定",x)
        for f in report.get("files",[]):
            for x in f["checks"]:insert(f["file_id"],x)
        for d in report.get("documents",[]):
            for x in d["checks"]:insert(d["document_id"],x)
        grouped={}
        for t in report.get("human_todos",[]):
            key=(t["field"],t["action"],t["reason"]);grouped.setdefault(key,[]).append(t["scope"])
        for (field,action,reason),scopes in grouped.items():
            self.todos.insert("","end",values=("、".join(dict.fromkeys(scopes)),field_label(field),action,reason_label(reason)))
    def tree(self,tabs,title,cols,heads,widths):
        frame=ttk.Frame(tabs,padding=display.dp(5));tabs.add(frame,text=title);frame.columnconfigure(0,weight=1);frame.rowconfigure(0,weight=1)
        tree=ttk.Treeview(frame,columns=cols,show="headings",selectmode="browse")
        for c,h,w in zip(cols,heads,widths):tree.heading(c,text=h);tree.column(c,width=w)
        tree.grid(row=0,column=0,sticky="nsew");scroll=ttk.Scrollbar(frame,orient="vertical",command=tree.yview)
        scroll.grid(row=0,column=1,sticky="ns");tree.configure(yscrollcommand=scroll.set)
        return tree
    def save(self):
        raw=filedialog.askdirectory(parent=self.window,title="选择本机私有输出父目录")
        if not raw:return
        name=simpledialog.askstring("报告目录名","新的报告目录（不得已存在）",parent=self.window)
        if not name:return
        try:
            if Path(name).name!=name or name in (".","..") or any(x in name for x in ":<>|?*\\/"):raise ValueError()
        except Exception:self.status.set("非法新目录名");return
        if not messagebox.askyesno("保存私有技术核验","确认生成本机技术报告到新目录？不外发、不覆盖、不修改项目。",parent=self.window):return
        try:
            dest=Path(raw)/name
            mcp_adapter.path_check(dest,directory=True,optional=True)
            tech.save_report(self.report,dest)
            self.status.set("本次技术报告已本机保存；未改变原项目、法律结论未核。")
        except Exception:self.status.set("报告未保存：核对输出目录与本机权限。")

def show_report(parent,report):
    return TechnicalWindow(parent,report)

def review_selected(parent,project,matter):
    paths=filedialog.askopenfilenames(parent=parent,title="明确选择本事项已登记的PDF/图片（只读）",initialdir=project,filetypes=[("PDF/图片","*.pdf *.png *.jpg *.jpeg")])
    if not paths:return None
    expected=None
    if messagebox.askyesno("独立预期字段","是否选用已人工核准、绑定当前审核版本的本机独立预期JSON？否：仅对照项目主体/期间，其余未知。",parent=parent):
        expected=filedialog.askopenfilename(parent=parent,initialdir=project,title="选择当前项目内预期字段JSON",filetypes=[("JSON","*.json")])
        if not expected:return None
    report=tech.review_ledger(project,matter,[Path(p) for p in paths],expected_path=Path(expected) if expected else None,ocr=False,max_ocr_pages=4,timeout=90,show_values=False)
    return show_report(parent,report)
