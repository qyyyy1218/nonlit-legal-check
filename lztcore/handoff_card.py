"""Standalone R208 manual handoff card; prototype only, not a production registration flow."""
import tkinter as tk
from tkinter import ttk,messagebox,filedialog
from pathlib import Path
import webbrowser
from uuid import uuid4
from .credential_handoff import Assist,ROUTES,attach_pdf,Refused,pdf_parser_present

class HandoffCard(ttk.Frame):
    def __init__(self,parent,project_root,binding,receipts_root,*,opener=webbrowser.open,clipboard_writer=None,approved_page_provider=None):
        super().__init__(parent,padding=10)
        self.root=parent;self.assist=Assist(project_root,binding);self.receipts_root=Path(receipts_root)
        self.opener=opener;self.clipboard_writer=clipboard_writer or self._copy_local
        # Only an explicitly authorized existing browser provider may be supplied by a later integration.
        # No browser attachment, credentials, or page provider lookup in this prototype.
        self.page_provider=approved_page_provider
        self.last_receipt=None;self.last_candidate=None
        self.term=tk.StringVar(value=binding.name);self.entry=tk.StringVar(value=binding.entry)
        self.state=tk.StringVar(value="待本人正常查看；不自动登录、查询或判定查无")
        self.source=tk.StringVar(value=binding.entry);self.kind=tk.StringVar(value="USER_PRINTED_QUERY_PAGE")
        self.when=tk.StringVar(value="");self.actual=tk.StringVar(value="NOT_CONFIRMED")
        self.result=tk.StringVar(value="UNKNOWN")
        self.columnconfigure(1,weight=1)
        ttk.Label(self,text="单项人工取证 · 待复核",font=("Microsoft YaHei UI",14,"bold")).grid(row=0,column=0,columnspan=3,sticky="w")
        ttk.Label(self,text=f"事项 {binding.task_id} ｜ {binding.channel} ｜ 请求期间 {binding.start_date} 至 {binding.end_date}",
                  wraplength=760).grid(row=1,column=0,columnspan=3,sticky="w")
        ttk.Label(self,text="查询词（仅公司全称）").grid(row=2,column=0,sticky="w")
        ttk.Entry(self,textvariable=self.term,state="readonly",width=45).grid(row=2,column=1,sticky="we")
        self.copy_button=ttk.Button(self,text="复制此项查询词",command=self.copy)
        self.copy_button.grid(row=2,column=2,padx=3)
        ttk.Label(self,text="固定官网入口").grid(row=3,column=0,sticky="w")
        ttk.Entry(self,textvariable=self.entry,state="readonly",width=58).grid(row=3,column=1,sticky="we")
        self.open_button=ttk.Button(self,text="本人打开官网",command=self.open)
        self.open_button.grid(row=3,column=2,padx=3)
        r=ROUTES[binding.route_id]
        if r["mode"]=="BLOCKED_REFERENCE":self.open_button.configure(state="disabled")
        ttk.Label(self,text=r["scope"]+"\n"+r["challenge"]+" 网站密码、验证码、会话不输入本工具。",foreground="#9c3f22",wraplength=760).grid(row=4,column=0,columnspan=3,sticky="we",pady=4)
        self.done_button=ttk.Button(self,text="本人已完成原站验证（待核）",command=self.done)
        self.done_button.grid(row=5,column=0,columnspan=2,sticky="w")
        self.verify_button=ttk.Button(self,text="核对公开查询页",command=self.verify_ui,state="normal" if self.page_provider else "disabled")
        self.verify_button.grid(row=5,column=2)
        ttk.Separator(self).grid(row=6,column=0,columnspan=3,sticky="we",pady=8)
        ttk.Label(self,text="本人保存的PDF（独立候选；不登记官方证据）",font=("Microsoft YaHei UI",10,"bold")).grid(row=7,column=0,columnspan=3,sticky="w")
        ttk.Label(self,text="实际来源网址（无凭据/令牌）").grid(row=8,column=0,sticky="w")
        ttk.Entry(self,textvariable=self.source,width=45).grid(row=8,column=1,columnspan=2,sticky="we")
        ttk.Label(self,text="PDF类型").grid(row=9,column=0,sticky="w")
        ttk.Combobox(self,textvariable=self.kind,values=("USER_PRINTED_QUERY_PAGE","USER_SUPPLIED_ORIGINAL_DOCUMENT"),state="readonly",width=36).grid(row=9,column=1,sticky="w")
        ttk.Label(self,text="本人打印/下载日期 YYYY-MM-DD").grid(row=10,column=0,sticky="w")
        ttk.Entry(self,textvariable=self.when,width=20).grid(row=10,column=1,sticky="w")
        ttk.Label(self,text="实际页面期间").grid(row=11,column=0,sticky="w")
        ttk.Combobox(self,textvariable=self.actual,values=("NOT_CONFIRMED","NOT_SUPPORTED"),state="readonly",width=24).grid(row=11,column=1,sticky="w")
        ttk.Label(self,text="本人观察（不据此查无）").grid(row=12,column=0,sticky="w")
        ttk.Combobox(self,textvariable=self.result,values=("UNKNOWN","POSITIVE","ZERO_REPORTED"),state="readonly",width=24).grid(row=12,column=1,sticky="w")
        self.attach_button=ttk.Button(self,text="选择PDF并生成待复核候选",command=self.attach)
        self.attach_button.grid(row=13,column=0,columnspan=2,sticky="w",pady=4)
        self.pdf_available=pdf_parser_present()
        if not self.pdf_available:
            self.attach_button.configure(state="disabled")
            ttk.Label(self,text="此版未包含人工 PDF 候选解析器；可在源码版按上游许可安装 manual-pdf。官网辅助仍可用。",foreground="#9b620d",wraplength=760).grid(row=15,column=0,columnspan=3,sticky="we")
        ttk.Label(self,textvariable=self.state,foreground="#174b6a",wraplength=760).grid(row=14,column=0,columnspan=3,sticky="we")
    def _copy_local(self,word):
        self.root.clipboard_clear();self.root.clipboard_append(word)
        # Do not read existing or resulting clipboard.
    def _run(self,fn):
        try:return fn()
        except Refused as e:self.state.set("停止/待复核："+str(e))
        except Exception:self.state.set("操作未完成，保持待复核；请检查本机文件或入口。")
    def copy(self):
        if messagebox.askyesno("复制一项","仅复制当前已绑定公司的全称？不复制账号、身份号码或其他事项。"):
            self._run(lambda:(self.assist.copy_query(True,self.clipboard_writer),self.state.set("已复制这一项公司全称；请自行在官网粘贴。")))
    def open(self):
        if messagebox.askyesno("本人打开官网","仅打开这一项官方正常入口，不代填、登录、提交或重试？"):
            def go():
                d=self.assist.open_once(True,self.opener);self.state.set(d["state"]+"；本人在原站完成正常操作。")
            self._run(go)
    def done(self):
        if messagebox.askyesno("本人报告","本人已按原站合法完成所需验证？这不是程序确认登录成功。"):
            self._run(lambda:(self.assist.user_verification_done(True),self.state.set("本人报告完成；仍待独立核对公开查询页，不自动继续。")))
    def verify_ui(self):
        if self.page_provider and messagebox.askyesno("确认当前页面","仅核对本人已打开的公开查询表单，不读取凭据或会话？"):
            self._run(lambda:self.state.set(self.assist.confirm_public_ui(self.page_provider(),True)["state"]+"；本人填写并提交，结果仍待复核。"))
    def attach(self):
        if not pdf_parser_present():
            self.state.set("此版未包含可选 PDF 解析器；人工候选未附加。")
            return
        f=filedialog.askopenfilename(title="本人保存的同项PDF",filetypes=[("PDF","*.pdf")])
        if not f:return
        if not messagebox.askyesno("独立候选","确认PDF属于当前公司、任务与来源，已获本地使用授权？原始文件不改；候选不证明查无、登录、真实性或完整期间。"):
            return
        def go():
            out=self.receipts_root/(self.assist.b.task_id+"-"+uuid4().hex[:12])
            self.last_receipt=attach_pdf(self.assist.root,self.assist.b,f,out,source_url=self.source.get().strip(),kind=self.kind.get(),
                user_reported_print_or_download_date=self.when.get().strip(),actual_period=self.actual.get(),operator_reported_result=self.result.get(),confirmed=True)
            self.last_candidate=out
            self.state.set("已保存独立PDF候选及绑定收据；未验证，仍待人工复核。")
        self._run(go)
