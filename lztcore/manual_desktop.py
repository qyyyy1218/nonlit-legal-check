"""Local single-document intake; no browsing, login, request or credential collection."""
from __future__ import annotations
from . import display
from datetime import datetime,timezone
from pathlib import Path
import tkinter as tk
from tkinter import ttk,filedialog,messagebox
from . import manual_public,workflow

KIND_LABELS={"ORIGINAL_PDF":"经办人声明原件PDF（来源字节未证明）",
             "HOSTED_RENDER_SCREENSHOT":"托管渲染截图旁证","LOCAL_SCREENSHOT":"本机浏览器截图旁证",
             "PRINTED_PDF":"浏览器打印PDF旁证","OTHER_PUBLIC_SUPPORT":"其他公开支持材料"}

class ManualWindow:
    def __init__(self,parent,project,matter,on_change=None):
        self.project=project;self.matter=matter;self.on_change=on_change
        self.window=tk.Toplevel(parent);self.window.title("官网单篇公开候选 · 本机人工录入")
        self.window.geometry(display.geometry(self.window, 1060, 860));display.minsize(self.window, 900, 740)
        self.status=tk.StringVar(self.window,"请先根据独立审核的官网文书核定预期；不启动浏览器，不发出任何请求。")
        self.binding=tk.StringVar(self.window);self.capture_id=tk.StringVar(self.window)
        self.approval_id=tk.StringVar(self.window);self.approval_site=tk.StringVar(self.window);self.approval_note=tk.StringVar(self.window)
        self.synthetic=tk.BooleanVar(self.window,False);self.consent=tk.BooleanVar(self.window,False)
        self.capture_consent=tk.BooleanVar(self.window,False);self.prior=tk.BooleanVar(self.window,False);self.missing_identifier=tk.BooleanVar(self.window,False)
        self.expected={k:tk.StringVar(self.window) for k in ("official_host","official_url","entity_identifier","identity_source","category","document_no","decision_date","source_verification_note")}
        self.expected["identity_source"].set("official_register")
        self.observed={k:tk.StringVar(self.window) for k in ("official_url","name","entity_identifier","category","document_no","decision_date","publication_date","captured_at","declared_document_pages","prior_reason")}
        self.kind=tk.StringVar(self.window,"HOSTED_RENDER_SCREENSHOT");self.page_from=tk.StringVar(self.window,"1");self.page_to=tk.StringVar(self.window,"1")
        self.files=[];self.buttons={};self._draft_applied=None;self.draft_dialog=None
        for value in self.expected.values():value.trace_add("write",lambda *_:self.consent.set(False))
        for value in list(self.observed.values())+[self.binding,self.prior,self.missing_identifier]:value.trace_add("write",lambda *_:self.capture_consent.set(False))
        self.synthetic.trace_add("write",lambda *_:self.consent.set(False))
        self.binding.trace_add("write",self.draft_binding_changed)
        self.observed["official_url"].trace_add("write",self.profile_url_changed)
        outer=ttk.Frame(self.window,padding=display.dp(12));outer.pack(fill="both",expand=True);outer.columnconfigure(0,weight=1);outer.rowconfigure(2,weight=1)
        task=workflow.snapshot(project)[matter]
        self.extended=task["subject"]["role"] in manual_public.NEW_CORPORATE
        self.task_scope=(task["subject"]["subject_id"],task["subject"]["name"],task["subject"]["role"],task["matter"]["matter"],task["matter"]["start_date"],task["matter"]["end_date"])
        ttk.Label(outer,text="单篇公开材料人工核对 · "+matter+" / "+task["subject"]["name"],font=("Microsoft YaHei UI",15,"bold"),wraplength=display.dp(990)).grid(row=0,column=0,sticky="w")
        ttk.Label(outer,text="单篇候选并非全站结果；截图/打印/清单均是旁证，官方原始PDF字节/身份/来源不由程序证明。",
                  foreground="#9c3f22",wraplength=display.dp(990)).grid(row=1,column=0,sticky="w",pady=display.dp(5))
        self.tabs=ttk.Notebook(outer);self.tabs.grid(row=2,column=0,sticky="nsew")
        first=ttk.Frame(self.tabs,padding=display.dp(10));second=ttk.Frame(self.tabs,padding=display.dp(10))
        self.tabs.add(first,text="1 独立核准预期");self.tabs.add(second,text="2 实际文书与附件")
        self.build_expected(first);self.build_observed(second)
        ttk.Label(outer,textvariable=self.status,foreground="#174b6a",wraplength=display.dp(990)).grid(row=3,column=0,sticky="we",pady=display.dp(7))
    def field(self,parent,label,var,row,col=0,width=47):
        ttk.Label(parent,text=label).grid(row=row,column=col,sticky="w",pady=display.dp(3),padx=display.dp(3))
        ttk.Entry(parent,textvariable=var,width=width).grid(row=row,column=col+1,sticky="we",pady=display.dp(3),padx=display.dp(3))
    def button(self,parent,key,text,fn,row,col):
        b=ttk.Button(parent,text=text,command=lambda:self.action(fn));b.grid(row=row,column=col,sticky="w",pady=display.dp(4),padx=display.dp(3));self.buttons[key]=b
    def action(self,fn):
        try:fn()
        except manual_public.Refused as e:
            self.consent.set(False);self.capture_consent.set(False);self.status.set("未完成："+str(e))
        except Exception:
            self.consent.set(False);self.capture_consent.set(False);self.status.set("未完成：请核对本机输入、项目审核、源文件和候选状态。")
    def build_expected(self,f):
        f.columnconfigure(1,weight=1)
        ttk.Label(f,text="预期字段依据独立审核，不能从未经核实的供应商/结果倒推。仅普通官方 HTTPS 单篇洁净 URL。").grid(row=0,column=0,columnspan=2,sticky="w",pady=display.dp(6))
        labels=[("official_host","官方主域（精确）"),("official_url","官方单篇URL"),("entity_identifier","独立核准统一代码"),("category","文书类别"),("document_no","文号"),("decision_date","决定日期 YYYY-MM-DD"),("source_verification_note","来源人工核对说明")]
        for i,(key,label) in enumerate(labels,1):self.field(f,label,self.expected[key],i)
        ttk.Label(f,text="独立身份来源").grid(row=8,column=0,sticky="w")
        ttk.Combobox(f,textvariable=self.expected["identity_source"],state="readonly",values=("official_register","business_license","reviewed_project_record")).grid(row=8,column=1,sticky="w")
        ttk.Checkbutton(f,text="仅已明确标记的隔离虚构项目可合成演练（真实业务勿选）",variable=self.synthetic).grid(row=9,column=0,columnspan=2,sticky="w")
        ttk.Checkbutton(f,text="已人工核对真实主体、官方来源、期间、文号、事项及正常访问权限",variable=self.consent).grid(row=10,column=0,columnspan=2,sticky="w",pady=display.dp(6))
        self.button(f,"prepare","创建/核对独立预期绑定",self.prepare,11,0)
        self.field(f,"绑定 ID（可选已有）",self.binding,12)
        ttk.Label(f,text="绑定完成后进入第2页，逐项填写实际观察字段；不会自动填成预期值，不自动打开网址。",foreground="#9c3f22").grid(row=13,column=0,columnspan=2,sticky="w",pady=display.dp(6))
        if self.extended:
            ttk.Label(f,text="新增企业角色：先逐篇明确批准实际身份/文书及来源类型，再以批准ID创建绑定。新PDF类型不授权查询。").grid(row=14,column=0,columnspan=2,sticky="w")
            ttk.Label(f,text="目录站点／单篇原文类型").grid(row=15,column=0,sticky="w")
            ttk.Combobox(f,textvariable=self.approval_site,state="readonly",values=tuple(manual_public.APPROVAL_ROUTES)+tuple(manual_public.SINGLE_DOCUMENT_ROUTES)+("demo",)).grid(row=15,column=1,sticky="w")
            self.field(f,"身份、范围及来源审批说明",self.approval_note,16)
            self.button(f,"approve_corporate","明确批准本篇及身份（本机）",self.approve_corporate,17,0)
            self.field(f,"逐篇批准 ID",self.approval_id,18)
            self.button(f,"correct_corporate","预览身份更正 / 撤销旧批准",self.correct_corporate,19,0)
            ttk.Label(f,text="更正仅用上述新代码、独立身份来源和审批说明；会冻结该主体所有已核准事项，必须重新审核。",
                      foreground="#9c3f22",wraplength=display.dp(850)).grid(row=20,column=0,columnspan=2,sticky="w")
            for var in (self.approval_site,self.approval_note):
                var.trace_add("write",lambda *_:self.consent.set(False))
    def build_observed(self,f):
        f.columnconfigure(1,weight=1);f.columnconfigure(3,weight=1);f.rowconfigure(8,weight=1)
        labels=[("official_url","实际单篇URL"),("name","实际文书主体全名称"),("entity_identifier","实际核对统一代码"),("category","实际文书类别"),("document_no","实际文号"),("decision_date","实际决定日期"),("publication_date","公示日期（未知留空）"),("captured_at","实际取得时间（带时区）"),("declared_document_pages","声明文书总页数"),("prior_reason","旧档/时间不明说明")]
        for i,(key,label) in enumerate(labels):
            col=0 if i%2==0 else 2;row=i//2
            self.field(f,label,self.observed[key],row,col,width=32)
        ttk.Checkbutton(f,text="为旧档/时间不明（非本次新查询）",variable=self.prior).grid(row=5,column=0,columnspan=2,sticky="w")
        self.button(f,"now","填当前时间（仅实际此刻取得）",lambda:self.observed["captured_at"].set(datetime.now(timezone.utc).isoformat()),5,2)
        ttk.Label(f,text="添加已在本机正常取得文件：").grid(row=6,column=0,sticky="w")
        ttk.Combobox(f,textvariable=self.kind,state="readonly",values=tuple(KIND_LABELS),width=30).grid(row=6,column=1,sticky="w")
        self.field(f,"实际文书页从",self.page_from,7,0,10);self.field(f,"至",self.page_to,7,2,10)
        self.file_tree=ttk.Treeview(f,columns=("name","kind","pages"),show="headings",height=5)
        for c,t,w in [("name","本机选取文件（仅文件名）",240),("kind","类别",330),("pages","页",90)]:
            self.file_tree.heading(c,text=t);self.file_tree.column(c,width=w)
        self.file_tree.grid(row=8,column=0,columnspan=4,sticky="nsew",pady=display.dp(5))
        self.button(f,"add","选择本机PDF/PNG/JPEG",self.add_file,9,0);self.button(f,"remove","移除选项（不删源文件）",self.remove_file,9,1)
        self.button(f,"draft","从选中PDF提取字段草稿",self.preview_draft,9,2)
        self.button(f,"clear_draft","清除PDF草稿",self.clear_draft,9,3)
        self.button(f,"approved_profile","按已批准原文类型预览",lambda:self.preview_draft(profile_opt_in=True),10,0)
        ttk.Label(f,text="仅湛江环评批复、上交所纪律处分原件；先核对并录入实际来源URL。",wraplength=display.dp(675)).grid(row=10,column=1,columnspan=3,sticky="w")
        ttk.Checkbutton(f,text="已对照实际单篇文书及页号、主体、类别、文号、决定日期、文件类型与来源，明确同意本机暂存",
                        variable=self.capture_consent).grid(row=11,column=0,columnspan=4,sticky="w",pady=display.dp(5))
        ttk.Checkbutton(f,text="仅原PDF：允许嵌入文本无统一代码时按身份待核候选保存（必须确切名称及文号）",variable=self.missing_identifier).grid(row=12,column=1,columnspan=3,sticky="w")
        self.button(f,"capture","生成单篇待核候选",self.capture,12,0)
        self.field(f,"候选捕获 ID",self.capture_id,13,0,34)
        self.button(f,"check","检查本机副本摘要",self.check,13,2)
        self.button(f,"register","人工确认登记候选",self.register,14,0)
        self.button(f,"technical","字段级核验（可选本机OCR）",self.technical,14,2)
        ttk.Label(f,text="登记不改变分站队列；所有材料均未核，单篇不能代表全部官网结果。",foreground="#9c3f22").grid(row=15,column=0,columnspan=4,sticky="w")
    def approve_corporate(self):
        if not self.extended or not self.consent.get():
            self.status.set("先核准所有预期字段并勾选确认。");return
        expected={k:v.get().strip() for k,v in self.expected.items()}
        summary=" / ".join(self.task_scope)+"\n"+self.approval_site.get()+" / "+expected["official_url"]+"\n"+expected["entity_identifier"]+" / "+expected["category"]+" / "+expected["document_no"]+" / "+expected["decision_date"]
        if not messagebox.askyesno("确认逐篇身份及事项审批",summary+"\n仅批准本机候选单篇，不证明官方身份、不授权网络访问。",parent=self.window):
            self.consent.set(False);return
        try:
            result=manual_public.approve_corporate(self.project,self.matter,expected,self.approval_site.get(),self.approval_note.get().strip(),confirm=True,synthetic=self.synthetic.get())
        finally:self.consent.set(False)
        self.approval_id.set(result["approval_id"])
        self.status.set("逐篇批准已保存；重新勾选确认并创建绑定。")
    def correct_corporate(self):
        if not self.extended or self.synthetic.get():
            self.status.set("仅实际企业身份更正；虚构项目不适用。");return
        code=self.expected["entity_identifier"].get().strip()
        source=self.expected["identity_source"].get().strip()
        note=self.approval_note.get().strip()
        preview=manual_public.preview_correction(self.project,self.matter,code,source,note)
        # Scrollable exact preview; no silent truncation of approvals/tasks.
        dialog=tk.Toplevel(self.window);dialog.title("身份更正：逐项核对影响");dialog.geometry(display.geometry(dialog, 760, 570));dialog.transient(self.window)
        ttk.Label(dialog,text="更正后旧审批、旧绑定及旧材料不能按新主体引用；原审计保留。").pack(padx=display.dp(12),pady=display.dp(8))
        preview_frame=ttk.Frame(dialog);preview_frame.pack(fill="both",expand=True,padx=display.dp(12))
        text=tk.Text(preview_frame,wrap="word");text.pack(side="left",fill="both",expand=True)
        scroll=ttk.Scrollbar(preview_frame,orient="vertical",command=text.yview);scroll.pack(side="right",fill="y")
        text.configure(yscrollcommand=scroll.set)
        text.insert("1.0","主体：{} / {} / {} / {}\n旧代码：{}\n更正：{}\n来源：{}\n说明：{}\n\n受影响事项及审核版本：\n".format(
            preview["subject_id"],preview["name"],preview["role"],preview["project_type"],"、".join(preview["old_identifiers"]),code,source,note))
        for item in preview["affected_tasks"]:text.insert("end",f'{item["matter_id"]} / {item["review"]} / {item["review_revision"]}\n')
        text.insert("end","\n将撤销全部下列批准ID：\n"+"\n".join(preview["revoked_approval_ids"]))
        text.configure(state="disabled")
        def apply():
            if not messagebox.askyesno("确认撤销及更正","确认全部以上批准及事项，旧登记原件不重标；须返回工作台重新审核该主体事项？",parent=dialog):return
            try:
                manual_public.correct_corporate(self.project,self.matter,code,source,note,preview["fingerprint"],confirm=True)
            except manual_public.Refused as e:
                self.status.set("更正未完成："+str(e));dialog.destroy();return
            except Exception:
                self.status.set("更正未完成：请重查本机审批状态。");dialog.destroy();return
            self.approval_id.set("");self.binding.set("");self.capture_id.set("");self.consent.set(False)
            self.status.set("已保存更正/撤销事件；先返回工作台重新审核，旧归档不得继续使用。")
            dialog.destroy()
            if self.on_change:self.on_change()
        ttk.Button(dialog,text="明确确认撤销并冻结",command=apply).pack(side="left",padx=display.dp(12),pady=display.dp(8))
        ttk.Button(dialog,text="取消",command=dialog.destroy).pack(side="right",padx=display.dp(12),pady=display.dp(8))
        self.correction_dialog=dialog
    def prepare(self):
        if not self.consent.get():
            self.status.set("须明确核准预期并勾选确认。");return
        try:
            result=manual_public.prepare(self.project,self.matter,{k:v.get().strip() for k,v in self.expected.items()},confirm=True,synthetic=self.synthetic.get(),approval_id=self.approval_id.get().strip() if self.extended else None)
        finally:self.consent.set(False)
        self.binding.set(result["binding_id"]);self.capture_id.set("");self.tabs.select(1)
        self.status.set("本机独立预期绑定已创建/核对；请本人录入实际文书，不是查询成功。")
    def add_file(self):
        a,b=int(self.page_from.get()),int(self.page_to.get())
        paths=filedialog.askopenfilenames(parent=self.window,title="明确选择同次本机文书材料",filetypes=[("PDF/截图","*.pdf *.png *.jpg *.jpeg")])
        for p in paths:
            self.files.append(dict(path=p,kind=self.kind.get(),page_from=a,page_to=b))
        self.refresh_file_tree()
        self.capture_consent.set(False)
    def refresh_file_tree(self):
        self.file_tree.delete(*self.file_tree.get_children())
        for i,f in enumerate(self.files):
            self.file_tree.insert("","end",iid=str(i),values=(Path(f["path"]).name,KIND_LABELS.get(f["kind"],f["kind"]),str(f["page_from"])+"–"+str(f["page_to"])))
    def remove_file(self):
        for key in sorted(self.file_tree.selection(),key=int,reverse=True):self.files.pop(int(key))
        self.refresh_file_tree();self.capture_consent.set(False)
        if self._draft_applied and (not self.draft_file_present(self._draft_applied["pin"]) or (self._draft_applied.get("profile") and len(self.files)!=1)):
            self.clear_draft("选中PDF已移除，草稿作废；请手工填写或重新提取。")

    def draft_file_present(self,pin):
        return any(Path(f["path"])==Path(pin["path"]) and f["kind"]==pin["kind"]
                   and f["page_from"]==pin["page_from"] and f["page_to"]==pin["page_to"] for f in self.files)

    def draft_binding_changed(self,*_):
        if self._draft_applied and self.binding.get().strip()!=self._draft_applied["binding"]:
            self.clear_draft("已更换预期绑定，此前PDF草稿作废。")

    def clear_draft(self,message=None):
        if self.draft_dialog is not None:
            try:self.draft_dialog.destroy()
            except tk.TclError:pass
            self.draft_dialog=None
        old=self._draft_applied;self._draft_applied=None
        if old:
            # Do not erase values subsequently edited by the operator.
            for key,value in old["inserted"].items():
                if self.observed[key].get()==value:self.observed[key].set("")
        self.capture_consent.set(False)
        self.status.set(message or "已清除未改动的草稿字段和绑定；人工编辑值保留。")

    def profile_url_changed(self,*_):
        if self._draft_applied and self._draft_applied.get("profile") and self.observed["official_url"].get().strip()!=self._draft_applied["profile_url"]:
            self.clear_draft("实际来源URL变化，已清除原文类型草稿。")

    def approved_profile(self,expected,task,chosen):
        # Only a current, independently approved, exact local single-document type.
        # The operator must separately record the actual source URL, not copy from this binding.
        if (expected.get("schema")!="public-single-binding-3" or expected.get("synthetic") is not False
            or task["matter_id"]!=self.matter or len(self.files)!=1 or chosen.get("kind")!="ORIGINAL_PDF"
            or chosen.get("page_from")!=1 or self.observed["official_url"].get().strip()!=expected["official_url"]):
            raise ValueError("PROFILE_APPROVED_ORIGINAL_REQUIRED")
        return manual_public.single_document_source_gate(expected["single_document_route"],expected["official_host"],expected["official_url"],expected["category"])

    def preview_draft(self,profile_opt_in=False):
        from . import observed_draft as od
        if self._draft_applied:
            self.status.set("已有已确认PDF草稿。请先清除旧草稿，或继续人工核对。");return
        selection=self.file_tree.selection()
        if len(selection)!=1:
            self.status.set("请先在附件列表明确选中一份原件或打印PDF。");return
        chosen=dict(self.files[int(selection[0])])
        if chosen["kind"] not in ("ORIGINAL_PDF","PRINTED_PDF") or Path(chosen["path"]).suffix.lower()!=".pdf" or chosen["page_from"]!=1:
            self.status.set("仅从选中、自第1页起的原件/打印PDF提取；截图、支持材料和部分页请人工填写。");return
        key=self.binding.get().strip()
        _,_,expected,expected_sha,t=manual_public.load(self.project,key)
        if t["matter_id"]!=self.matter:
            self.status.set("当前绑定并非此事项，拒绝提取。");return
        self.capture_consent.set(False)
        self.status.set("正在本机读取选定PDF的嵌入文字；不启用OCR。")
        self.window.update_idletasks()
        profile=None
        if profile_opt_in:
            from . import source_profiles as sp
            try:profile=self.approved_profile(expected,t,chosen)
            except (ValueError,KeyError,manual_public.Refused):
                self.status.set("仅限已批准的两类原始PDF，且须本人录入与批准绑定完全相同的实际来源URL；请选择唯一原件。");return
            draft=sp.extract(chosen["path"],profile,expected["official_url"],confirmed=True)
            # No identifier draft, no partial profile/generic fallback.
            if set(draft["fields"])!=set(od.FIELDS) or "value" in draft["fields"]["entity_identifier"] or any("value" not in draft["fields"][k] for k in od.FIELDS if k!="entity_identifier"):
                self.status.set("原文类型缺少完整独立锚点；本次不填任何字段，请人工核对。");return
        else:draft=od.extract(chosen["path"],allow_demo=expected["synthetic"])
        draft["pin"].update({k:chosen[k] for k in ("kind","page_from","page_to")})
        if draft["physical_pages"] is not None and draft["physical_pages"]!=chosen["page_to"]:
            self.status.set("选中PDF的物理页数与声明附件页范围不符，不能填草稿；请人工核对。");return
        n=self.observed["declared_document_pages"].get().strip()
        if draft["physical_pages"] is not None and n and (not n.isdigit() or int(n)!=draft["physical_pages"]):
            self.status.set("声明文书总页数与选中PDF不符；请人工核对，不自动填草稿。");return
        wrong=od.mismatches(draft,expected)
        if self.draft_dialog is not None:
            try:self.draft_dialog.destroy()
            except tk.TclError:pass
        dialog=tk.Toplevel(self.window);dialog.title("选中PDF的实际文字草稿 · 本地预览")
        dialog.geometry(display.geometry(dialog, 760, 560));dialog.transient(self.window);self.draft_dialog=dialog
        ttk.Label(dialog,text="仅实际嵌入文本的明确字段；不替代人工核对，不填预期值，不证明原件/身份。",wraplength=display.dp(700)).pack(padx=display.dp(10),pady=display.dp(8))
        box=tk.Text(dialog,wrap="word",height=16);box.pack(fill="both",expand=True,padx=display.dp(10))
        box.insert("end",Path(chosen["path"]).name+" / 物理PDF页数："+str(draft["physical_pages"] if draft["physical_pages"] is not None else "未确认")+"\nSHA256："+draft["pin"]["sha256"]+"\n\n")
        for k,v in draft["fields"].items():
            label=od.HUMAN_LABELS[k]
            if "value" in v:
                box.insert("end",f'{label}：{v["value"]}（PDF第{v["page"]}页第{v["line"]}行，仅草稿）\n')
            else:box.insert("end",f'{label}：留空，人工核对（{od.REASONS.get(v["reason"],"待核")}）\n')
        if wrong:box.insert("end","\n以下实际字段与独立绑定不一致，本次不填入，请检查原PDF："+"、".join(od.HUMAN_LABELS[k] for k in wrong))
        else:box.insert("end","\n已有非空人工录入不被覆盖；缺失/歧义字段请本人填写。")
        if profile:box.insert("end","\n已选批准原文类型；未取得独立统一信用代码。来源URL由本人录入，不证明来源真实性、法律结论或全站覆盖。")
        box.configure(state="disabled")
        ok=tk.BooleanVar(dialog,False)
        ttk.Checkbutton(dialog,text="我已独立打开此PDF核对以上实际字段，明确同意仅填入空白草稿字段。",variable=ok).pack(padx=display.dp(10),pady=display.dp(7))
        def close():
            dialog.destroy()
            if self.draft_dialog is dialog:self.draft_dialog=None
        def apply():
            if not ok.get():self.status.set("须本人核对并确认本次实际草稿。");return
            if wrong or self.binding.get().strip()!=key or not self.draft_file_present(draft["pin"]):
                self.status.set("草稿不再适用，请重新选择PDF及绑定。");close();return
            try:
                _,_,current,digest,task=manual_public.load(self.project,key)
                if digest!=expected_sha or task["matter_id"]!=self.matter or od.mismatches(draft,current):
                    self.status.set("绑定或来源已改变，草稿作废。");close();return
                if profile and self.approved_profile(current,task,draft["pin"])!=profile:
                    raise ValueError("PROFILE_APPROVAL_CHANGED")
                od.verify_pin(draft["pin"])
            except Exception:self.status.set("PDF字节或审批已改变，草稿作废，请重新提取。");close();return
            values={k:v["value"] for k,v in draft["fields"].items() if "value" in v}
            if any(self.observed[k].get().strip() and self.observed[k].get().strip()!=v for k,v in values.items()):
                self.status.set("已有非空字段与实际草稿不同；不覆盖，请手工核对。");close();return
            inserted={}
            for k,v in values.items():
                if not self.observed[k].get().strip():self.observed[k].set(v);inserted[k]=v
            if inserted:
                self._draft_applied={"pin":draft["pin"],"binding":key,"expected_sha256":expected_sha,"inserted":inserted}
                if profile:self._draft_applied.update(profile=profile,profile_url=expected["official_url"])
            self.capture_consent.set(False)
            self.status.set(f"已由本人确认填入 {len(inserted)} 项实际PDF草稿；全部字段可编辑，仍需人工核对及单独确认暂存。")
            close()
        apply_button=ttk.Button(dialog,text="确认填入空白草稿字段",command=apply)
        apply_button.pack(side="left",padx=display.dp(12),pady=display.dp(8))
        if wrong or not any("value" in v for v in draft["fields"].values()):apply_button.configure(state="disabled")
        ttk.Button(dialog,text="关闭（不填入）",command=close).pack(side="right",padx=display.dp(12),pady=display.dp(8))
        dialog.protocol("WM_DELETE_WINDOW",close)
        self.draft_confirm=ok;self.draft_apply_button=apply_button
        if wrong:self.status.set("实际PDF字段与独立预期不一致，本次草稿不可填入；请检查所选原件。")
        elif not any("value" in v for v in draft["fields"].values()):self.status.set("未获得可安全填入的字段草稿；请本人核对原件。")
        else:self.status.set("已提取实际PDF字段预览；尚未填入、未暂存或登记。")
    def capture(self):
        if not self.capture_consent.get():
            self.status.set("须本人实际核对后确认单篇材料。");return
        source_pin=None
        if self._draft_applied:
            from . import observed_draft as od
            old=self._draft_applied
            try:
                if self.binding.get().strip()!=old["binding"] or not self.draft_file_present(old["pin"]):raise ValueError()
                _,_,current,digest,t=manual_public.load(self.project,old["binding"])
                if digest!=old["expected_sha256"] or t["matter_id"]!=self.matter:raise ValueError()
                if old.get("profile") and self.approved_profile(current,t,old["pin"])!=old["profile"]:raise ValueError("PROFILE_APPROVAL_CHANGED")
                od.verify_pin(old["pin"])
                source_pin={k:old["pin"][k] for k in ("path","bytes","sha256")}
                source_pin["expected_sha256"]=old["expected_sha256"]
            except Exception:self.clear_draft("PDF字节、附件或审批已改变，此前草稿作废；请重新提取。");return
        obs={k:v.get().strip() for k,v in self.observed.items()}
        obs.update(date_basis="decision",declared_document_pages=int(obs["declared_document_pages"]),prior_review=self.prior.get(),files=list(self.files))
        try:
            result=manual_public.capture(self.project,self.binding.get().strip(),obs,confirm=True,allow_missing_identifier=self.missing_identifier.get(),**({"draft_source":source_pin} if source_pin is not None else {}))
        except manual_public.Refused as exc:
            if self._draft_applied and str(exc) in ("DRAFT_SOURCE_CHANGED","DRAFT_SOURCE_BINDING","SOURCE_CHANGED_DURING_COPY","SOURCE_CHANGED_BEFORE_COPY","SOURCE_STILL_CHANGING"):
                self.clear_draft("PDF字节或绑定在暂存期间改变，草稿作废。");return
            raise
        except Exception:
            if self._draft_applied:
                try:od.verify_pin(self._draft_applied["pin"])
                except Exception:self.clear_draft("PDF字节在暂存期间改变，草稿作废。");return
            raise
        finally:self.capture_consent.set(False);self.missing_identifier.set(False)
        self.capture_id.set(result["capture_id"])
        self.status.set("单篇候选 "+result["state"]+"，附件 "+str(result["file_count"])+"；官方原始字节、真实性未证明。")
        if manual_public.MISSING_IDENTIFIER_FLAG in result["flags"]:self.status.set(self.status.get()+" 统一代码未见于嵌入文本，仅身份待核候选。")

    def check(self):
        result=manual_public.check(self.project,self.binding.get().strip(),self.capture_id.get().strip())
        self.status.set("副本检查："+result["state"]+"；附件 "+str(result["file_count"])+"；仍待人工复核。")
        if manual_public.MISSING_IDENTIFIER_FLAG in result["flags"]:self.status.set(self.status.get()+" 统一代码未见于嵌入文本，仅身份待核候选。")

    def technical(self):
        from . import technical_review
        from .technical_desktop import show_report
        if not self.binding.get().strip() or not self.capture_id.get().strip():
            self.status.set("请选择已生成的绑定及候选采集ID。");return
        report=technical_review.review_manual(self.project,self.binding.get().strip(),self.capture_id.get().strip(),
                         ocr=False,max_ocr_pages=4,timeout=90,show_values=False)
        self.technical_window=show_report(self.window,report)
        self.status.set("技术检查点完成：MATCH "+str(report["technical_counts"]["MATCH"])+"，具体待办见技术窗口；官方及法律核验仍未完成。")

    def register(self):
        if not messagebox.askyesno("登记单篇候选","确认已独立阅读及核对实际出处、主体、代码、文号、决定日期、材料页和类型？只登记待核单篇材料，不是官网查询结果或全站核查。",parent=self.window):
            return
        result=manual_public.register(self.project,self.binding.get().strip(),self.capture_id.get().strip(),confirm=True)
        self.status.set("单篇候选已登记待核；新增 "+str(result["new_registrations"])+"，不改变分站队列。")
        if manual_public.MISSING_IDENTIFIER_FLAG in result["flags"]:self.status.set(self.status.get()+" 统一代码未见于嵌入文本，仅身份待核候选。")
        if self.on_change:self.on_change()


def open_window(parent,project,matter,on_change=None):
    return ManualWindow(parent,project,matter,on_change)
