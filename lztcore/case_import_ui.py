"""Local Tkinter case mapping confirmation window. No network or legal inference."""
from . import display
import argparse
import datetime
import sys
from pathlib import Path
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

if __package__:
    from . import case_import as core
    from .mcp_adapter import path_check as checked_path
else:
    # Standalone development directory; integrated package uses relative import.
    sibling=Path(__file__).resolve().parent.parent/"round32-dot-case-import"
    if sibling.is_dir(): sys.path.insert(0,str(sibling))
    import case_import as core
    checked_path=None

FIELDS={
    "name":"名称/姓名（必填）","subject_id":"内部主体ID","role":"角色/职务",
    "parent_id":"所属主体ID","parent_name":"所属企业名称","holding_pct":"持股比例",
    "company_code":"统一社会信用代码（企业）","start_date":"事项起始日",
    "end_date":"事项截止日","matter":"核查事项",
}
ROLE_LABELS={"":"按列","issuer":"发行人","director":"董事","supervisor":"监事",
    "executive":"高级管理人员","subsidiary":"子公司","listed_company":"上市公司（项目主主体）","target_company":"标的企业","counterparty_company":"交易对方（企业）","bond_issuer":"可转债发行人（沪深上市公司）","incentive_candidate":"激励对象候选（待资格审查）","acquired_company":"被收购上市公司","acquirer_company":"收购人（企业，待身份确认）","supervised_company":"受持续督导上市公司","sponsor_company":"保荐机构（项目关联主体）"}
PARENT_LABELS={"":"未明确（请人工选择）","none":"无（独立项目主体）","issuer_explicit":"全部明确属于项目主主体",
    "column_id":"按所属ID列","column_name":"按唯一所属名称列"}
PERCENT_LABELS={"require_explicit_unit":"必须带%或Excel%的格式",
    "percent_points":"数字是百分数（25→25%）","fraction":"数字是小数（0.25→25%）"}
def choice_value(text):
    text=text.strip()
    for labels in (ROLE_LABELS,PARENT_LABELS,PERCENT_LABELS):
        for value,label in labels.items():
            if text==label:return value
    return text.split("｜",1)[0].strip()

def choice_label(value,labels):
    return labels.get(value,value)

def choices(labels):
    return [choice_label(k,labels) for k in labels]

SAFE_TYPE_LABELS={"text":"文本","number":"数字","date":"日期","percent_styled":"百分样式",
    "formula":"公式","error":"错误","blank":"空白","boolean":"布尔"}

def ordinary_path(value,*,output=False):
    path=Path(value).absolute()
    if checked_path is not None:
        try:
            checked_path(path,directory=output,optional=output)
        except (ValueError,OSError):
            raise core.InputError("只允许明确选择的普通本机文件或新暂存目录，不通过链接、硬链接或重解析点") from None
    return path

class CaseImportWindow:
    def __init__(self,window,source=None,output=None,notify=None,confirm=None,on_continue=None):
        self.window=window
        self.notify=notify or self._notify
        self.ask_confirm=confirm or self._ask
        self.tabs=[];self.plan=None;self.sha=None;self.loaded_source=None;self.current=None;self.loading=False
        self.last_result=None;self._staged=None;self.on_continue=on_continue
        self.source_var=tk.StringVar(window,str(source or ""))
        self.output_var=tk.StringVar(window,str(output or ""))
        self.status_var=tk.StringVar(window,"请选择已经获授权的本机案例工作簿。")
        self.project_vars={k:tk.StringVar(window,"") for k in ("project_type","board","start_date","end_date")}
        self.confirm_var=tk.BooleanVar(window,False)
        self.show_raw_var=tk.BooleanVar(window,False)
        self.manual_columns_var=tk.BooleanVar(window,False)
        self.header_context=None;self.header_options={};self.header_by_column={}
        self.include_var=tk.BooleanVar(window,False);self.hidden_var=tk.BooleanVar(window,False)
        self.truncated_var=tk.BooleanVar(window,False);self.reason_var=tk.StringVar(window,"")
        self.generated_var=tk.BooleanVar(window,True)
        self.header_var=tk.StringVar(window,"1");self.first_var=tk.StringVar(window,"2");self.last_var=tk.StringVar(window,"2")
        self.fixed_role_var=tk.StringVar(window,"");self.parent_var=tk.StringVar(window,"none")
        self.pct_var=tk.StringVar(window,"require_explicit_unit")
        self.col_vars={k:tk.StringVar(window,"") for k in FIELDS}
        self.sheet_summary=tk.StringVar(window,"尚未读取工作簿。")
        self.gaps_var=tk.StringVar(window,"")
        self.advanced_summary=tk.StringVar(window,"")
        self.scope_summary=tk.StringVar(window,"")
        self._build()
        for var in [self.source_var,self.output_var,*self.project_vars.values(),self.include_var,self.hidden_var,
                    self.truncated_var,self.reason_var,self.generated_var,self.header_var,self.first_var,self.last_var,
                    self.fixed_role_var,self.parent_var,self.pct_var,*self.col_vars.values()]:
            var.trace_add("write",self._invalidate)
        self.show_raw_var.trace_add("write",self._header_input_changed)
        self.header_var.trace_add("write",self._header_input_changed)
        self.source_var.trace_add("write",self._header_input_changed)
        for k in self.header_pickers:
            self.col_vars[k].trace_add("write",lambda *_args,key=k:self._sync_picker(key))
        if self.on_continue is not None:
            self.project_box.grid_remove();self.body_box.grid_remove();self.controls_box.grid_remove()
        if source: self.inspect_btn.invoke()
    def _notify(self,kind,text):
        if kind=="error":messagebox.showerror("案例导入",text,parent=self.window)
        else:messagebox.showinfo("案例导入",text,parent=self.window)
    def _ask(self,text):
        return messagebox.askyesno("确认本机导入",text,parent=self.window)
    def _invalidate(self,*args):
        if not self.loading:
            self.confirm_var.set(False)
            self._clear_stage()
            self._show_gaps()
    def _text_modified(self,event):
        w=event.widget
        if w.edit_modified():
            w.edit_modified(False)
            if not self.loading:self._invalidate()
    def _button(self,frame,text,command,**kw):
        b=ttk.Button(frame,text=text,command=command,**kw);return b
    def _build(self):
        self.window.title("非诉网核助手｜从工作簿新建项目")
        self.window.geometry(display.geometry(self.window, 1180, 850));display.minsize(self.window, 910, 650)
        outer=ttk.Frame(self.window,padding=display.dp((24,16,24,14)));outer.pack(fill="both",expand=True);self.outer=outer
        outer.columnconfigure(0,weight=1);outer.rowconfigure(4,weight=1)
        ttk.Label(outer,text="从工作簿新建网核项目",font=("Microsoft YaHei UI",17,"bold")).grid(row=0,column=0,sticky="w")
        ttk.Label(outer,text="选择 Excel：已有核查清单直接导入，只有主体名单时才需要生成拟查范围。",foreground="#285997",
                  wraplength=display.dp(1050)).grid(row=1,column=0,sticky="ew",pady=display.dp((4,10)))
        project=ttk.Frame(outer,padding=display.dp((0,10,0,4)))
        project.grid(row=2,column=0,sticky="ew");self.project_box=project
        ttk.Label(project,text="01  核查项目范围",font=("Microsoft YaHei UI",11,"bold")).grid(row=0,column=0,columnspan=8,sticky="w",pady=display.dp((0,8)))
        ttk.Label(project,text="项目类型").grid(row=1,column=0,sticky="w")
        ttk.Combobox(project,textvariable=self.project_vars["project_type"],values=core.pr.PROJECT_TYPES,state="readonly",width=15).grid(row=1,column=1,padx=display.dp((6,14)))
        for i,(k,label,width) in enumerate((("board","上市板块",14),("start_date","核查起始日",15),("end_date","核查截止日",15)),1):
            ttk.Label(project,text=label).grid(row=1,column=2*i,sticky="w")
            if k=="board":
                ttk.Combobox(project,textvariable=self.project_vars[k],values=core.pr.SHSZ_BOARDS,state="normal",width=width).grid(row=1,column=2*i+1,padx=display.dp((6,14)))
            else:ttk.Entry(project,textvariable=self.project_vars[k],width=width).grid(row=1,column=2*i+1,padx=display.dp((6,14)))
        ttk.Label(project,text="日期格式：YYYY-MM-DD。以本项目实际核查期间为准；可转债、激励、收购及持续督导仅支持沪深四板。",foreground="#536477",wraplength=display.dp(860)).grid(row=2,column=0,columnspan=8,sticky="w",pady=display.dp((6,0)))
        pathframe=ttk.Frame(outer,padding=display.dp((0,8,0,8)))
        pathframe.grid(row=3,column=0,sticky="ew",pady=display.dp((9,8)));pathframe.columnconfigure(1,weight=1);self.source_box=pathframe
        ttk.Label(pathframe,text="02  选择发行人、董监高、子公司等工作簿",font=("Microsoft YaHei UI",11,"bold")).grid(row=0,column=0,columnspan=4,sticky="w",pady=display.dp((0,8)))
        ttk.Label(pathframe,text="本机工作簿").grid(row=1,column=0,sticky="w",padx=display.dp((0,4)))
        ttk.Entry(pathframe,textvariable=self.source_var).grid(row=1,column=1,sticky="ew",padx=display.dp(4))
        self.source_btn=self._button(pathframe,"选择 Excel / CSV",self.choose_source)
        self.source_btn.grid(row=1,column=2,padx=display.dp(3))
        self.inspect_btn=self._button(pathframe,"读取表格",self.inspect_source)
        self.inspect_btn.grid(row=1,column=3,padx=display.dp(3))
        ttk.Label(pathframe,text="只读源表：建议仅供核对，不会自动确认，也不会自动查询。",foreground="#536477").grid(row=2,column=0,columnspan=4,sticky="w",pady=display.dp((6,0)))
        self.scope_box=ttk.Frame(outer,padding=display.dp((6,3,6,7)));self.scope_box.grid(row=2,column=0,sticky="ew")
        self.scope_box.columnconfigure(0,weight=1)
        ttk.Label(self.scope_box,textvariable=self.scope_summary,wraplength=display.dp(900),foreground="#536477").grid(row=0,column=0,sticky="ew")
        self.scope_edit_btn=self._button(self.scope_box,"修改范围 / 工作簿",self._edit_scope)
        self.scope_edit_btn.grid(row=0,column=1,sticky="e",padx=display.dp((8,0)))
        self.scope_box.grid_remove()
        body=ttk.Panedwindow(outer,orient="horizontal");body.grid(row=4,column=0,sticky="nsew");self.body_box=body
        left=ttk.Frame(body,padding=display.dp((0,5,16,5)));right=ttk.Frame(body)
        body.add(left,weight=0);body.add(right,weight=1)
        ttk.Label(left,text="03  选择纳入核查的工作表",font=("Microsoft YaHei UI",11,"bold")).pack(anchor="w")
        ttk.Label(left,text="逐表核对；默认均不纳入。",foreground="#536477").pack(anchor="w",pady=display.dp((2,3)))
        table=ttk.Frame(left);table.pack(fill="x",pady=display.dp((5,10)))
        style=ttk.Style(self.window);style.configure("CaseImport.Treeview",rowheight=display.dp(28))
        self.tree=ttk.Treeview(table,columns=("kind","size","include"),show="tree headings",selectmode="browse",height=4,style="CaseImport.Treeview")
        self.tree.heading("#0",text="表编号");self.tree.column("#0",width=display.dp(60),stretch=False)
        for col,title,size in (("kind","建议主体",108),("size","行×列",62),("include","纳入",48)):
            self.tree.heading(col,text=title);self.tree.column(col,width=size,stretch=True)
        tree_scroll=ttk.Scrollbar(table,orient="vertical",command=self.tree.yview)
        self.tree.configure(yscrollcommand=tree_scroll.set)
        self.tree.pack(side="left",fill="x",expand=True);tree_scroll.pack(side="right",fill="y")
        self.tree.bind("<<TreeviewSelect>>",self._on_select)
        self.raw_btn=ttk.Checkbutton(left,text="本机查看表名和表头",variable=self.show_raw_var,command=self.show_headers)
        self.raw_btn.pack(anchor="w")
        self.refresh_headers_btn=self._button(left,"刷新本表表头",self.show_headers)
        self.refresh_headers_btn.pack(anchor="w",pady=display.dp((5,2)))
        ttk.Label(left,text="仅显示所选表的表头。开启后可按表头名称选列；不显示数据行，先确认表头位置。",
                  wraplength=display.dp(295),foreground="#536477").pack(anchor="w",pady=display.dp((4,6)))
        self.raw_preview=tk.Text(left,width=30,height=6,wrap="word",state="disabled",font=("Microsoft YaHei UI",10),relief="flat",highlightthickness=1,highlightbackground="#D8DFE7",padx=display.dp(6),pady=display.dp(4))
        canvas=tk.Canvas(right,highlightthickness=0,background="#ffffff");scroll=ttk.Scrollbar(right,orient="vertical",command=canvas.yview)
        canvas.configure(yscrollcommand=scroll.set)
        canvas.pack(side="left",fill="both",expand=True);scroll.pack(side="right",fill="y")
        form=ttk.Frame(canvas,padding=display.dp((14,6,10,8)));win=canvas.create_window((0,0),window=form,anchor="nw")
        form.bind("<Configure>",lambda _e:canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>",lambda e:canvas.itemconfigure(win,width=e.width))
        def focus_scroll(event):
            w=event.widget
            try:
                y=w.winfo_rooty()-form.winfo_rooty()
                top=canvas.canvasy(0)
                if y<top or y+w.winfo_height()>top+canvas.winfo_height():
                    canvas.yview_moveto(max(0,y-14)/max(1,form.winfo_height()))
            except tk.TclError:pass
        self.form_canvas=canvas;self.guide_form=form
        form.columnconfigure(1,weight=1);form.columnconfigure(3,weight=1)
        self.empty_label=ttk.Label(form,text="先选择工作簿。读取后，左侧会显示每张表的建议主体类型。",foreground="#546778",wraplength=display.dp(550))
        self.empty_label.grid(row=0,column=0,columnspan=4,sticky="ew",pady=display.dp(12))
        self.sheet_panel=ttk.Frame(form);self.sheet_panel.grid(row=1,column=0,columnspan=4,sticky="ew")
        form.columnconfigure(0,weight=1)
        panel=self.sheet_panel;panel.columnconfigure(1,weight=1);panel.columnconfigure(3,weight=1)
        ttk.Label(panel,textvariable=self.sheet_summary,wraplength=display.dp(680),foreground="#536477").grid(row=0,column=0,columnspan=4,sticky="ew",pady=display.dp((0,5)))
        self.gaps_label=ttk.Label(panel,textvariable=self.gaps_var,foreground="#536477",wraplength=display.dp(680))
        self.gaps_label.grid(row=1,column=0,columnspan=4,sticky="ew",pady=display.dp((0,6)))
        self.include_btn=ttk.Checkbutton(panel,variable=self.include_var,text="纳入本表核查（未勾选即排除）")
        self.include_btn.grid(row=2,column=0,columnspan=4,sticky="w",pady=display.dp((2,6)))
        ttk.Label(panel,text="本表主体与关系",font=("Microsoft YaHei UI",11,"bold")).grid(row=3,column=0,columnspan=4,sticky="w",pady=display.dp((5,3)))
        for r,label,var,values in ((4,"主体类型",self.fixed_role_var,choices(ROLE_LABELS)),(5,"与项目主主体的关系",self.parent_var,choices(PARENT_LABELS)),(6,"持股比例在表中的写法",self.pct_var,choices(PERCENT_LABELS))):
            ttk.Label(panel,text=label).grid(row=r,column=0,sticky="w",pady=1,padx=display.dp((0,8)))
            ttk.Combobox(panel,textvariable=var,values=values,state="readonly",width=36).grid(row=r,column=1,columnspan=3,sticky="w",pady=1)
        self.column_heading=tk.StringVar(self.window,"核对建议列（开启左侧表头显示，即可按名称选择）")
        ttk.Label(panel,textvariable=self.column_heading,font=("Microsoft YaHei UI",10,"bold")).grid(row=7,column=0,columnspan=4,sticky="w",pady=display.dp((7,3)))
        normal_fields=("name","company_code","role","parent_name","holding_pct","matter")
        self.column_entries={};self.header_pickers={}
        for i,k in enumerate(normal_fields):
            r=8+i//2;c=2*(i%2)
            ttk.Label(panel,text=FIELDS[k]).grid(row=r,column=c,sticky="w",padx=(0 if c==0 else 12,7),pady=display.dp(2))
            self.column_entries[k]=ttk.Entry(panel,textvariable=self.col_vars[k],width=7)
            self.column_entries[k].grid(row=r,column=c+1,sticky="w",pady=display.dp(2))
            picker=ttk.Combobox(panel,state="readonly",width=14,values=())
            picker.grid(row=r,column=c+1,sticky="ew",pady=display.dp(2),padx=display.dp((0,5)));picker.grid_remove()
            picker.bind("<<ComboboxSelected>>",lambda event,key=k:self._choose_header(key,event.widget))
            self.header_pickers[k]=picker
        ttk.Label(panel,text="本表需核查哪些事项？",font=("Microsoft YaHei UI",10,"bold")).grid(row=11,column=0,columnspan=4,sticky="w",pady=display.dp((8,2)))
        ttk.Label(panel,text="例如行政处罚、失信被执行人，每行一个；已指定事项列时此处留空。请按业务实际范围填写。",wraplength=display.dp(680),foreground="#536477").grid(row=12,column=0,columnspan=4,sticky="ew",pady=display.dp((0,4)))
        self.matters_text=tk.Text(panel,height=2,width=36,wrap="word",font=("Microsoft YaHei UI",10),relief="flat",highlightthickness=1,highlightbackground="#D8DFE7",padx=display.dp(5),pady=display.dp(2));self.matters_text.grid(row=13,column=0,columnspan=4,sticky="ew")
        self.matters_text.bind("<<Modified>>",self._text_modified)
        self.advanced_var=tk.BooleanVar(self.window,False)
        self.advanced_btn=ttk.Checkbutton(panel,text="高级核对 · 数据行、例外、编号及职务明细",variable=self.advanced_var,command=self._advanced)
        self.advanced_btn.grid(row=15,column=0,columnspan=4,sticky="w",pady=display.dp((5,4)))
        self.advanced_panel=ttk.Frame(panel);self.advanced_panel.grid(row=16,column=0,columnspan=4,sticky="ew")
        adv=self.advanced_panel;adv.columnconfigure(1,weight=1);adv.columnconfigure(3,weight=1)
        ttk.Label(adv,text="数据范围与特殊情况",font=("Microsoft YaHei UI",10,"bold")).grid(row=0,column=0,columnspan=2,sticky="w")
        self.manual_columns_btn=ttk.Checkbutton(adv,text="手填列号（A=1）",variable=self.manual_columns_var,command=self._refresh_picker_visibility)
        self.manual_columns_btn.grid(row=0,column=2,columnspan=2,sticky="w")
        rowbox=ttk.Frame(adv);rowbox.grid(row=1,column=0,columnspan=4,sticky="ew")
        for j,(v,label) in enumerate(((self.header_var,"表头行"),(self.first_var,"数据首行"),(self.last_var,"数据末行"))):
            ttk.Label(rowbox,text=label).grid(row=0,column=j*2,padx=display.dp((0,2)));ttk.Entry(rowbox,textvariable=v,width=5).grid(row=0,column=j*2+1,padx=display.dp((0,7)))
        self._button(rowbox,"重新识别",self.repropose).grid(row=0,column=6)
        ttk.Checkbutton(adv,variable=self.hidden_var,text="明确允许隐藏表/行").grid(row=2,column=0,columnspan=4,sticky="w")
        ttk.Checkbutton(adv,text="明确排除范围外非空行",variable=self.truncated_var).grid(row=3,column=0,columnspan=2,sticky="w")
        ttk.Entry(adv,textvariable=self.reason_var,width=22).grid(row=3,column=2,columnspan=2,sticky="ew")
        ttk.Label(adv,text="排除范围时需填写理由。隐藏列、歧义、公式及外链仍按原导入规则检查。",wraplength=display.dp(600)).grid(row=4,column=0,columnspan=4,sticky="ew")
        for i,k in enumerate(("subject_id","parent_id","start_date","end_date")):
            r=5+i//2;c=2*(i%2);ttk.Label(adv,text=FIELDS[k]).grid(row=r,column=c,sticky="w",pady=display.dp(2))
            self.column_entries[k]=ttk.Entry(adv,textvariable=self.col_vars[k],width=7)
            self.column_entries[k].grid(row=r,column=c+1,sticky="w",pady=display.dp(2))
        ttk.Checkbutton(adv,text="生成内部编号（无原编号列）",variable=self.generated_var).grid(row=7,column=0,columnspan=4,sticky="w")
        ttk.Label(adv,text="职务列对应规则（仅使用职务列时；每行 原表职务=标准角色）\n示例：董事=director，监事=supervisor，高管=executive",wraplength=display.dp(620)).grid(row=8,column=0,columnspan=4,sticky="w",pady=display.dp((5,2)))
        self.roles_text=tk.Text(adv,height=4,wrap="word");self.roles_text.grid(row=9,column=0,columnspan=4,sticky="ew")
        self.roles_text.bind("<<Modified>>",self._text_modified)
        files=ttk.Frame(adv);files.grid(row=10,column=0,columnspan=4,sticky="ew",pady=display.dp(5))
        self._button(files,"保存本机核对草稿",self.save_proposal).pack(side="left",padx=display.dp((0,6)))
        self._button(files,"读取本机核对草稿",self.load_proposal).pack(side="left")
        ttk.Label(panel,textvariable=self.advanced_summary,wraplength=display.dp(620),foreground="#536477").grid(row=14,column=0,columnspan=4,sticky="ew",pady=display.dp((5,0)))
        self.advanced_panel.grid_remove();self.sheet_panel.grid_remove()
        def bind_descendants(w):
            for child in w.winfo_children():
                child.bind("<FocusIn>",focus_scroll,add="+");bind_descendants(child)
        bind_descendants(form)
        controls=ttk.Frame(outer,padding=display.dp((0,0,0,4)));self.controls_box=controls
        controls.grid(row=5,column=0,sticky="ew",pady=display.dp((8,4)));controls.columnconfigure(1,weight=1)
        ttk.Separator(controls).grid(row=0,column=0,columnspan=3,sticky="ew",pady=display.dp((0,8)))
        ttk.Label(controls,text="04  确认并新建项目",font=("Microsoft YaHei UI",11,"bold")).grid(row=1,column=0,columnspan=3,sticky="w",pady=display.dp((0,8)))
        ttk.Label(controls,text="核对文件保存位置").grid(row=2,column=0,sticky="w",padx=display.dp((0,5)))
        ttk.Entry(controls,textvariable=self.output_var).grid(row=2,column=1,sticky="ew",padx=display.dp(4))
        self.output_btn=self._button(controls,"选择本机文件夹",self.choose_output)
        self.output_btn.grid(row=2,column=2,sticky="e")
        self.confirm_btn=ttk.Checkbutton(controls,text="本人已逐表核对源表、主体、关系、日期、比例和事项，确认生成本机核查清单",variable=self.confirm_var)
        self.confirm_btn.grid(row=3,column=0,columnspan=3,sticky="w",pady=display.dp((8,6)))
        self.convert_btn=self._button(controls,"生成待核查清单",self.convert)
        self.convert_btn.grid(row=4,column=1,sticky="e",pady=display.dp(3),padx=display.dp((0,8)))
        self.continue_btn=self._button(controls,"确认并新建项目",self.continue_import,state="disabled")
        self.continue_btn.grid(row=4,column=2,sticky="e",pady=display.dp(3))
        ttk.Label(controls,text="仍需单独确认新项目目录；当前均待核查。",wraplength=display.dp(520),foreground="#536477").grid(row=4,column=0,columnspan=1,sticky="w")
        ttk.Label(outer,textvariable=self.status_var,wraplength=display.dp(1050),foreground="#536477").grid(row=6,column=0,sticky="ew",pady=display.dp((3,0)))
    def _show_scope(self):
        if self.plan is None:return
        values=self.project_vars
        scope=" / ".join(values[k].get().strip() or "待填写" for k in ("project_type","board"))
        period=" 至 ".join(values[k].get().strip() or "待填写" for k in ("start_date","end_date"))
        name=Path(self.source_var.get()).name
        self.scope_summary.set(f"01–02  {scope}  ·  {period}  ·  {name}（{len(self.tabs)}张表）")
    def _collapse_scope(self):
        self._show_scope()
        self.project_box.grid_remove();self.source_box.grid_remove();self.scope_box.grid()
    def _edit_scope(self):
        self.scope_box.grid_remove();self.project_box.grid();self.source_box.grid()
    def _advanced(self):
        if self.advanced_var.get():self.advanced_panel.grid()
        else:self.advanced_panel.grid_remove()
    def _sheet_ready(self):
        if self.current is not None:
            self.empty_label.grid_remove();self.sheet_panel.grid()
        else:
            self.sheet_panel.grid_remove();self.empty_label.grid()
        self.form_canvas.yview_moveto(0)
    def choose_source(self):
        path=filedialog.askopenfilename(parent=self.window,filetypes=[("案例工作簿","*.xlsx *.csv"),("XLSX","*.xlsx"),("CSV","*.csv")])
        if path:self.source_var.set(path);self.inspect_btn.invoke()
    def choose_output(self):
        parent=filedialog.askdirectory(parent=self.window,mustexist=True)
        if parent:self.output_var.set(str(Path(parent)/("case-import-"+datetime.datetime.now().strftime("%Y%m%d-%H%M%S"))))
    def inspect_source(self):
        try:
            if self.plan is not None and not self.ask_confirm("重新分析会重置当前拟映射，是否继续？"):return
            if not self.source_var.get().strip():raise core.InputError("请明确选择本机源文件")
            source=ordinary_path(self.source_var.get())
            data,sha=core.read_source(source);tabs,links=core.workbook(source,data)
            from . import quick_import,quick_import_ui
            if quick_import.detect(tabs):
                doc=quick_import.read(tabs,sha,links,source.name)
                self.outer.pack_forget()
                def back():
                    self.matrix_view.destroy();self.outer.pack(fill="both",expand=True)
                    self.source_var.set("");self.status_var.set("请选择新的本机工作簿。")
                self.matrix_view=quick_import_ui.MatrixView(self.window,doc,source=source,back=back)
                return
            self.body_box.grid();self.controls_box.grid();self.project_box.grid()
            plan=core.inspect_data(tabs,sha,links,{})
            self.tabs=tabs;self.sha=sha;self.plan=plan;self.loaded_source=source
            self.last_result=None;self._clear_stage();self.current=None;self.confirm_var.set(False);self.show_raw_var.set(False)
            self._fill_tree()
            if tabs:self.select_sheet(tabs[0].index)
            self._collapse_scope()
            self.status_var.set(f"已读取 {len(tabs)} 张工作表。请逐表核对建议列、勾选纳入并填写事项。"+(" 检测到外链，转换会阻断。" if links else ""))
        except core.InputError as exc:self._error(str(exc))
        except Exception as exc:self._error("无法读取源文件："+type(exc).__name__)
    def _fill_tree(self):
        for item in self.tree.get_children():self.tree.delete(item)
        if self.plan:
            for s in self.plan["sheets"]:
                ix=s["sheet"];dims=s["dimensions"]
                self.tree.insert("","end",iid=str(ix),text=str(ix),values=(ROLE_LABELS.get(s.get("sheet_kind_suggestion"),"未识别"),f'{dims["rows"]}×{dims["columns"]}',"是" if s["include"] else "否"))
    def _sheet(self,ix=None):
        ix=self.current if ix is None else ix
        if self.plan is None or ix is None:raise core.InputError("请先分析工作簿并选择工作表")
        return next(s for s in self.plan["sheets"] if s["sheet"]==ix)
    def _tab(self,ix=None):
        ix=self.current if ix is None else ix
        return next(t for t in self.tabs if t.index==ix)
    def _set_text(self,widget,text):
        widget.delete("1.0","end");widget.insert("1.0",text);widget.edit_modified(False)
    def _load_sheet(self,ix):
        s=self._sheet(ix);self.loading=True
        try:
            self.current=ix
            for v,key in ((self.include_var,"include"),(self.hidden_var,"include_hidden"),(self.truncated_var,"allow_truncated_rows"),(self.generated_var,"generated_ids")):v.set(s.get(key,False))
            self.reason_var.set(s.get("exclusion_reason",""))
            self.header_var.set(str(s["header_row"]));self.first_var.set(str(s["first_data_row"]));self.last_var.set(str(s["last_data_row"]))
            self.fixed_role_var.set(choice_label(s.get("fixed_role") or "",ROLE_LABELS))
            self.parent_var.set(choice_label(s["parent_mode"],PARENT_LABELS));self.pct_var.set(choice_label(s["percentage_mode"],PERCENT_LABELS))
            for k,v in self.col_vars.items():v.set(str(s["columns"].get(k,"")))
            # Only generic role aliases are emitted by core.inspect; user can edit local values.
            generic={k:v for k,v in s.get("role_values",{}).items() if k in ("董事","监事","高级管理人员","高管","发行人","子公司","issuer","director","supervisor","executive","subsidiary","上市公司","标的企业","标的公司","交易对方（企业）","listed_company","target_company","counterparty_company","可转债发行人","bond_issuer","激励对象候选","incentive_candidate","被收购上市公司","acquired_company","企业收购人","acquirer_company","受持续督导上市公司","supervised_company","保荐机构","sponsor_company")}
            vals=s.get("_user_role_values",generic)
            self._set_text(self.roles_text,"\n".join(f"{k}={v}" for k,v in vals.items()))
            self._set_text(self.matters_text,"\n".join(s.get("fixed_matters",[])))
            dims=s["dimensions"];counts="、".join(f"{SAFE_TYPE_LABELS.get(k,k)}{v}" for k,v in sorted(s["types_below_header"].items()))
            unknown=",".join(map(str,s["unrecognized_columns"][:30])) or "无"
            dup="、".join(f"{FIELDS.get(k,k)}:{','.join(map(str,v))}" for k,v in s["ambiguous_header_candidates"].items()) or "无"
            self.sheet_summary.set(f"表 {ix}｜{dims['rows']}行×{dims['columns']}列｜建议{ROLE_LABELS.get(s.get('sheet_kind_suggestion'),'未识别')}｜未识别列号：{unknown}｜重复候选：{dup}\n数据类型：{counts}；表{'隐藏' if s.get('hidden_sheet') else '可见'}、合并区域{ s['merged_range_count']}、隐藏数据行{s['hidden_data_rows']}、隐藏列号{s.get('hidden_columns',[])}、表头{'隐藏' if s.get('hidden_header') else '可见'}。")
        finally:self.loading=False
        self._show_gaps();self.show_headers();self._sheet_ready()
    def _number(self,v,label,optional=False):
        raw=v.get().strip()
        if optional and not raw:return None
        if not raw.isascii() or not raw.isdecimal() or int(raw)<1:raise core.InputError(f"{label}：应填写从1开始的整数列/行号")
        return int(raw)
    def _save_current(self):
        if self.current is None:return
        s=self._sheet()
        cols={k:n for k,v in self.col_vars.items() if (n:=self._number(v,FIELDS[k],True)) is not None}
        vals={}
        for line in self.roles_text.get("1.0","end-1c").splitlines():
            if not line.strip():continue
            if "=" not in line:raise core.InputError("角色值映射每行须为 原角色=标准角色")
            key,value=map(str.strip,line.split("=",1))
            if not key or key in vals or value not in core.ROLES:raise core.InputError("角色映射有空值、重复或不支持的标准角色")
            vals[key]=value
        matters=[line.strip() for line in self.matters_text.get("1.0","end-1c").splitlines() if line.strip()]
        s.update(include=self.include_var.get(),include_hidden=self.hidden_var.get(),allow_truncated_rows=self.truncated_var.get(),
                 exclusion_reason=self.reason_var.get(),generated_ids=self.generated_var.get(),
                 header_row=self._number(self.header_var,"表头行"),first_data_row=self._number(self.first_var,"数据首行"),
                 last_data_row=self._number(self.last_var,"数据末行"),columns=cols,
                 fixed_role=choice_value(self.fixed_role_var.get()) or None,parent_mode=choice_value(self.parent_var.get()),
                 percentage_mode=choice_value(self.pct_var.get()),role_values=vals,_user_role_values=vals,fixed_matters=matters)
        item=str(self.current)
        if self.tree.exists(item):self.tree.set(item,"include","是" if s["include"] else "否")
    def select_sheet(self,ix):
        if self.plan is None:return
        if ix==self.current:return
        if self.current is not None:
            try:self._save_current()
            except core.InputError as exc:
                self._error(str(exc));self.tree.selection_set(str(self.current));return
        self.confirm_var.set(False);self._load_sheet(ix)
        if self.tree.selection()!=(str(ix),):self.tree.selection_set(str(ix))
    def _on_select(self,_e):
        if self.loading:return
        sel=self.tree.selection()
        if sel and self.plan is not None:self.select_sheet(int(sel[0]))
    def _show_gaps(self):
        if self.loading or self.current is None:return
        self._show_scope()
        if self.tree.exists(str(self.current)):
            self.tree.set(str(self.current),"include","是" if self.include_var.get() else "否")
        fields="、".join(f"{FIELDS[k]}第{self.col_vars[k].get()}列" for k in ("subject_id","parent_id","start_date","end_date") if self.col_vars[k].get()) or "没有独立编号/期间列"
        self.advanced_summary.set(f"数据范围：第{self.header_var.get()}行为表头，第{self.first_var.get()}–{self.last_var.get()}行为数据；{fields}。"
                                  + (" 已明确允许隐藏表/行。" if self.hidden_var.get() else "")
                                  + (" 已勾选排除范围外非空行。" if self.truncated_var.get() else ""))
        if not self.include_var.get():self.gaps_label.configure(foreground="#536477");self.gaps_var.set("未纳入：本表将排除。");return
        gaps=[]
        if any(not v.get().strip() for v in self.project_vars.values()):gaps.append("项目类型/板块/期间未填")
        if not self.col_vars["name"].get().strip():gaps.append("未指定名称")
        role=choice_value(self.fixed_role_var.get())
        project=self.project_vars["project_type"].get();board=self.project_vars["board"].get()
        if project in core.pr.PROJECT_TYPES and board and not core.pr.board_allowed(project,board):gaps.append("新项目须明确选择沪深四板之一")
        if project in core.pr.PROJECT_TYPES and role and not core.pr.allowed(project,role):gaps.append("固定角色不适用当前项目")
        if bool(role)==bool(self.col_vars["role"].get().strip()):gaps.append("固定角色/角色列须二选一")
        if self.generated_var.get()==bool(self.col_vars["subject_id"].get().strip()):gaps.append("内部ID列与生成选项冲突")
        if not choice_value(self.parent_var.get()):gaps.append("所属关系列存在歧义，须人工明确模式和列")
        if choice_value(self.parent_var.get())=="column_id" and not self.col_vars["parent_id"].get().strip():gaps.append("缺所属ID列")
        if choice_value(self.parent_var.get())=="column_name" and not self.col_vars["parent_name"].get().strip():gaps.append("缺所属名称列")
        if choice_value(self.parent_var.get())=="none" and role and role not in core.pr.root_roles(project):gaps.append("非独立项目主体需要所属关系")
        if not self.col_vars["matter"].get().strip() and not self.matters_text.get("1.0","end-1c").strip():gaps.append("缺核查事项")
        if self.col_vars["matter"].get().strip() and self.matters_text.get("1.0","end-1c").strip():gaps.append("事项列与固定事项冲突")
        self.gaps_label.configure(foreground="#8A4B0F" if gaps else "#536477")
        self.gaps_var.set("待补充核对："+"；".join(gaps) if gaps else "可见基本字段已填写，仍需核对原表及主体身份。")
    @staticmethod
    def _excel_column(number):
        label=""
        while number:
            number,remainder=divmod(number-1,26)
            label=chr(65+remainder)+label
        return label
    def _current_header_context(self):
        if not self.show_raw_var.get() or self.current is None or self.loaded_source is None:return None
        if Path(self.source_var.get()).absolute()!=self.loaded_source:return None
        return (self.current,self.loaded_source,self.sha,self.header_var.get())
    def _clear_picker(self):
        self.header_context=None;self.header_options={};self.header_by_column={}
        for picker in self.header_pickers.values():
            picker.configure(values=());picker.set("")
        self._refresh_picker_visibility()
    def _header_input_changed(self,*args):
        if self.loading:return
        if self.header_context!=self._current_header_context() or not self.show_raw_var.get():
            self._clear_picker()
            self.raw_preview.configure(state="normal");self.raw_preview.delete("1.0","end")
            if self.show_raw_var.get():
                self.raw_preview.insert("1.0","表头位置或工作簿已变更。请确认范围后刷新本表表头。")
            else:self.raw_preview.pack_forget()
            self.raw_preview.configure(state="disabled")
    def _refresh_picker_visibility(self):
        valid=bool(self.header_context and self.header_context==self._current_header_context())
        use_picker=valid and not self.manual_columns_var.get()
        for k,picker in self.header_pickers.items():
            if use_picker:
                self.column_entries[k].grid_remove();picker.grid()
            else:
                picker.grid_remove();self.column_entries[k].grid()
        if use_picker:self.column_heading.set("核对来源表头（含列坐标；空白及隐藏列有标记）")
        elif self.manual_columns_var.get():self.column_heading.set("核对列号（第1列即Excel A列；留空为未提供）")
        else:self.column_heading.set("核对建议列（开启左侧表头显示，即可按名称选择）")
    def _sync_picker(self,k):
        if self.loading or not self.header_context or self.header_context!=self._current_header_context():return
        raw=self.col_vars[k].get().strip()
        if not raw:self.header_pickers[k].set("未提供此列")
        elif raw.isascii() and raw.isdecimal() and int(raw) in self.header_by_column:
            self.header_pickers[k].set(self.header_by_column[int(raw)])
        else:self.header_pickers[k].set("列号待核对："+raw[:16])
    def _choose_header(self,k,picker):
        if not self.header_context or self.header_context!=self._current_header_context():
            self._clear_picker();return
        label=picker.get()
        if label not in self.header_options:return
        col=self.header_options[label]
        raw=str(col) if col is not None else ""
        # Only explicit selection writes the existing numeric mapping. Existing
        # trace invalidates previous confirmation and any generated stage.
        if raw!=self.col_vars[k].get():self.col_vars[k].set(raw)
    def show_headers(self):
        self._clear_picker()
        self.raw_preview.configure(state="normal");self.raw_preview.delete("1.0","end")
        context=self._current_header_context()
        if self.show_raw_var.get() and self.current is not None:
            self.raw_preview.pack(fill="x")
            if context is None:
                self.raw_preview.insert("1.0","工作簿选择已改变，请先读取新的表格。")
            else:
                tab=self._tab()
                try:
                    row=self._number(self.header_var,"表头行")
                    if row>tab.max_row:raise core.InputError("表头行超界")
                    title=tab.sheet.title if tab.sheet is not None else "CSV"
                    # Same opt-in and already loaded in-memory sheet as before.
                    text=f"本机显示｜表名：{title}\n"
                    options={"未提供此列":None}
                    by_column={}
                    for c in range(1,tab.max_col+1):
                        cell=tab.cell(row,c);v=cell.value
                        if v is not None:text+=f"C{c}: {str(v)[:100]}\n"
                        name=" ".join(str(v).split())[:45] if v is not None else ""
                        if getattr(cell,"data_type",None)=="f":name="公式表头（需核对）"
                        if not name:name="空白表头"
                        suffix="（隐藏列）" if c in tab.hidden_cols else ""
                        label=f"{self._excel_column(c)} · {name}{suffix}"
                        options[label]=c;by_column[c]=label
                    self.raw_preview.insert("1.0",text)
                    self.header_context=context;self.header_by_column=by_column;self.header_options=options
                    for k,picker in self.header_pickers.items():
                        picker.configure(values=tuple(options));self._sync_picker(k)
                    self._refresh_picker_visibility()
                except core.InputError:self.raw_preview.insert("1.0","表头行超界或无效。")
        else:
            self.raw_preview.pack_forget();self.raw_preview.insert("1.0","实际表名和表头原文已隐藏。")
        self.raw_preview.configure(state="disabled")
    def repropose(self):
        try:
            if self.current is None:raise core.InputError("请选择工作表")
            row=self._number(self.header_var,"表头行")
            if not self.ask_confirm("重新识别表头会重置当前表的人工映射和纳入状态，确认继续吗？"):return
            tab=self._tab()
            proposal=core.inspect_data([tab],self.sha,self.plan["external_links_detected"],{tab.index:row})["sheets"][0]
            i=self.plan["sheets"].index(self._sheet());self.plan["sheets"][i]=proposal
            self.confirm_var.set(False);self._clear_stage();self._load_sheet(tab.index);self.tree.set(str(tab.index),"include","否")
        except core.InputError as exc:self._error(str(exc))
    def collect_plan(self,confirmed=False):
        if self.plan is None:raise core.InputError("请先分析工作簿")
        self._save_current()
        self.plan["project"]={k:v.get().strip() for k,v in self.project_vars.items()}
        self.plan["confirmed"]=bool(confirmed)
        # _user_role_values are UI state only, kept local and unnecessary in core plan.
        result={**self.plan,"sheets":[{k:v for k,v in s.items() if k!="_user_role_values"} for s in self.plan["sheets"]]}
        return result
    def save_proposal(self):
        try:
            plan=self.collect_plan(False)
            path=filedialog.asksaveasfilename(parent=self.window,defaultextension=".json",filetypes=[("拟映射","*.json")])
            if path:
                core.write_json(Path(path),plan);self.status_var.set("人工填写的未确认拟映射已保存到本机。")
        except core.InputError as exc:self._error(str(exc))
        except Exception as exc:self._error("保存拟映射失败："+type(exc).__name__)
    def load_proposal(self):
        try:
            if self.plan is None:raise core.InputError("请先选择源表并分析表头")
            path=filedialog.askopenfilename(parent=self.window,filetypes=[("本机拟映射","*.json")])
            if not path:return
            saved=core.json_read(Path(path))
            if saved.get("schema")!=core.VERSION or saved.get("source_sha256")!=self.sha:
                raise core.InputError("拟映射与当前源SHA256不匹配")
            if not self.ask_confirm("载入将以拟映射替换当前设置，但仍需要逐表复核；确认载入吗？"):return
            sheets=saved.get("sheets",[])
            ids=[s.get("sheet") for s in sheets]
            if len(set(ids))!=len(ids) or set(ids)!=set(t.index for t in self.tabs):
                raise core.InputError("拟映射表编号缺失、重复或不符")
            by={s["sheet"]:s for s in sheets}
            editable={"include","include_hidden","allow_truncated_rows","exclusion_reason","header_row","first_data_row","last_data_row",
                      "columns","fixed_role","role_values","generated_ids","parent_mode","percentage_mode","fixed_matters"}
            # Recompute display metadata from the current workbook; do not trust saved arbitrary display text.
            headers={s["sheet"]:s["header_row"] for s in sheets}
            proposal=core.inspect_data(self.tabs,self.sha,self.plan["external_links_detected"],headers)
            for s in proposal["sheets"]:
                values={k:v for k,v in by[s["sheet"]].items() if k in editable}
                s.update(values)
                s["_user_role_values"]=s.get("role_values",{})
            self.plan=proposal;self.current=None;self._clear_stage();self.confirm_var.set(False);self.show_raw_var.set(False)
            for k,v in self.project_vars.items():v.set(str(saved.get("project",{}).get(k,"")))
            self._fill_tree();self.select_sheet(self.tabs[0].index)
            self.status_var.set("拟映射已从本机载入（未确认）。仍需逐表核对后勾选确认。")
        except core.InputError as exc:self._error(str(exc))
        except Exception as exc:self._error("载入拟映射失败："+type(exc).__name__)
    def _clear_stage(self):
        self._staged=None
        self.continue_btn.configure(state="disabled")
    def continue_import(self):
        try:
            if self.on_continue is None or self._staged is None:
                raise core.ReviewRequired("请先确认并生成当前本机暂存文件，之后才可继续导入")
            token=self._staged
            stage,fingerprint,source,source_sha,mapping_sha=token
            def still_current():
                try:
                    proposed=self.collect_plan(False)
                    # Reconstruct the already-confirmed payload for digest comparison only;
                    # this read does not confirm or convert a new mapping.
                    approved_payload={**proposed,"confirmed":True}
                    valid=(self._staged==token and ordinary_path(self.source_var.get())==source and
                           core.read_source(source)[1]==source_sha and Path(self.output_var.get()).absolute()==stage and
                           core.mapping_semantic_digest(approved_payload)==mapping_sha)
                except (core.InputError,OSError,ValueError):valid=False
                if not valid:self._clear_stage()
                return valid
            if not still_current():
                raise core.ReviewRequired("源文件、拟映射或暂存目录选择已变化，请重新分析并确认")
            if self.on_continue(stage,fingerprint,source_guard=still_current):
                self._clear_stage();self.window.destroy()
            else:self.status_var.set("未导入新项目；暂存本机保留。检查工作台提示，可在原材料未变化时重试。")
        except core.InputError as exc:self._error(str(exc))
        except Exception as exc:self._error("继续导入失败："+type(exc).__name__)
    def convert(self):
        self.last_result=None;self._clear_stage()
        try:
            if not self.confirm_var.get():raise core.ReviewRequired("请先逐表核对并勾选人工确认，不能直接转换")
            plan=self.collect_plan(True)
            if not self.ask_confirm("生成的新本机 CSV 会保留已确认的主体姓名、公司代码等必要字段，全部仍待核。确认不外传、继续创建新目录？"):
                self.confirm_var.set(False);return
            if not self.output_var.get().strip():raise core.InputError("请指定不存在的新暂存目录")
            source=ordinary_path(self.source_var.get())
            if source!=self.loaded_source:raise core.InputError("源文件选择已改变；请重新分析和确认")
            data,sha=core.read_source(source)
            if sha!=self.sha:raise core.InputError("原源文件已变化；请重新分析")
            tabs,links=core.workbook(source,data)
            product=core.build(tabs,plan,sha,links)
            if core.read_source(source)[1]!=sha:raise core.InputError("转换期间源文件变化，已拒绝写入")
            stage=ordinary_path(self.output_var.get(),output=True)
            self.last_result=core.save_output(stage,product)
            self.confirm_var.set(False)
            s=self.last_result
            self.status_var.set(f"已生成本机暂存：{s['subjects']}主体、{s['matters']}事项、{s['pending_issues']}待复核提示；尚未核查，不代表查无。")
            if self.on_continue is not None:
                self._staged=(stage,s["fingerprint"],source,sha,s["mapping_semantic_sha256"])
                self.continue_btn.configure(state="normal")
                self.status_var.set(self.status_var.get()+" 点击「继续导入新项目」可进入独立二次确认。")
            else:self.status_var.set(self.status_var.get()+" 可回工作台选择「导入已确认暂存目录」。")
            self.notify("info",self.status_var.get())
        except core.InputError as exc:self.confirm_var.set(False);self._error(str(exc))
        except Exception as exc:self.confirm_var.set(False);self._error("转换失败："+type(exc).__name__)
    def _error(self,text):
        self.status_var.set(text);self.notify("error",text)

def open_window(parent,source=None,output=None,**kwargs):
    """Return a Toplevel-backed app without starting a nested event loop."""
    return CaseImportWindow(tk.Toplevel(parent),source,output,**kwargs)

def main(argv=None):
    p=argparse.ArgumentParser(prog="case_import_ui")
    p.add_argument("--source");p.add_argument("--output")
    args=p.parse_args(argv)
    root=tk.Tk();CaseImportWindow(root,args.source,args.output);root.mainloop()
    return 0

if __name__=="__main__":sys.exit(main())

