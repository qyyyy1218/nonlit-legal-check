"""Local business overview. Reuses the workbench's real commands; never executes a query."""
from . import display
from collections import defaultdict
import tkinter as tk
from tkinter import ttk

CANVAS="#FFFFFF"
WHITE="#FFFFFF"
INK="#1D2632"
MUTED="#596778"
LINE="#D8DFE7"
BLUE="#2456A6"
WARN="#8A4B0F"

MAIN_ROLES=frozenset(("issuer","listed_company","bond_issuer","acquired_company","supervised_company","target_company"))
AUTH_REASONS=frozenset(("login","captcha","authority"))

def home_facts(rows, view):
    """Read the most recently refreshed local view. Count distinct matters, not site rows."""
    matter=defaultdict(list)
    types=[]
    subjects=[]
    for site,job in rows.values():
        if not job.get("matter_id"):
            continue
        matter[job["matter_id"]].append((site,job))
        if job.get("project_type") and job["project_type"] not in types:
            types.append(job["project_type"])
        if job.get("role") in MAIN_ROLES and job.get("name") and job["name"] not in subjects:
            subjects.append(job["name"])
    pending=sum(any(j.get("review")=="pending" for _,j in items) for items in matter.values())
    sites=view.get("sites",{})
    waiting=sum(any(j.get("state")=="blocked" and j.get("review")=="approved" and
                    ((sites.get(s,{}).get("pause") or {}).get("reason") in AUTH_REASONS)
                    for s,j in items) for items in matter.values())
    handed=sum(any(j.get("state")=="handed_off" for _,j in items) for items in matter.values())
    return {"types":types,"subjects":subjects,"matters":len(matter),"pending":pending,
            "waiting":waiting,"handed_off":handed}


class LawyerHome(tk.Frame):
    """Business entry point; hidden workbench components are never invoked implicitly."""
    def __init__(self, app):
        super().__init__(app,bg=CANVAS)
        self.app=app
        self.visible=False
        self.layers=[w for w in app.winfo_children() if w is not self and w.winfo_manager()=="grid"]
        self.columnconfigure(0,weight=1)
        self.rowconfigure(1,weight=1)
        self._build()

    def _label(self,parent,text="",size=14,fg=INK,bg=WHITE,bold=False,**options):
        return tk.Label(parent,text=text,bg=bg,fg=fg,font=display.font("Microsoft YaHei UI", size, "bold" if bold else "normal"),
                        justify="left",anchor="w",**options)

    def _styles(self):
        # These styles are used only by this homepage. The workbench's styles
        # and actual native Button/Menubutton command bindings stay untouched.
        style=ttk.Style(self)
        common={"font":display.font("Microsoft YaHei UI", 14),"padding":display.dp((14,8)),"relief":"solid","borderwidth":1}
        for name,bg,fg,border in (
            ("HomePrimary.TButton",BLUE,WHITE,BLUE),
            ("HomeSecondary.TButton",WHITE,INK,"#CCD5DF"),
            ("HomeQuiet.TButton",WHITE,MUTED,WHITE),
            ("HomeMenu.TMenubutton",WHITE,MUTED,WHITE)):
            style.configure(name,**common,background=bg,foreground=fg,bordercolor=border,lightcolor=border,darkcolor=border)
            primary=name=="HomePrimary.TButton"
            style.map(name,background=[("disabled","#F1F3F5"),("pressed","#1B447F" if primary else "#E7EDF5"),("active","#1B447F" if primary else "#F4F6F8")],
                      foreground=[("disabled","#82909F")],
                      bordercolor=[("focus","#123F82" if not primary else "#172F59"),("active","#A8B8CD" if not primary else "#1B447F")],
                      lightcolor=[("focus","#123F82")],darkcolor=[("focus","#123F82")])
        # Keep the native menu widget and posting behavior. Its large theme
        # arrow is a decoration, not the menu itself; remove just that element.
        def menu_layout(nodes):
            return [(name,{**opts,**({"children":menu_layout(opts["children"])} if "children" in opts else {})})
                    for name,opts in nodes if not any(t in name.lower() for t in ("indicator","dropdown","arrow"))]
        style.layout("HomeMenu.TMenubutton",menu_layout(style.layout("TMenubutton")))

    def _build(self):
        self._styles()
        head=tk.Frame(self,bg=WHITE)
        head.grid(row=0,column=0,sticky="ew",padx=display.dp((64,64)),pady=display.dp((12,0)))
        self.head=head
        head.columnconfigure(0,weight=1)
        self._label(head,"非诉网核助手",size=17,bold=True).grid(row=0,column=0,sticky="w")
        self._label(head,"本机工作区",size=12,fg=MUTED).grid(row=0,column=1,sticky="e")
        tk.Frame(head,bg=LINE,height=1).grid(row=1,column=0,columnspan=2,sticky="ew",pady=display.dp((10,0)))
        viewport=tk.Frame(self,bg=WHITE)
        viewport.grid(row=1,column=0,sticky="nsew")
        viewport.columnconfigure(0,weight=1);viewport.rowconfigure(0,weight=1)
        self.canvas=tk.Canvas(viewport,bg=WHITE,highlightthickness=0,borderwidth=0,takefocus=0,width=display.dp(640),height=display.dp(420))
        self.canvas.grid(row=0,column=0,sticky="nsew")
        self.scroll=ttk.Scrollbar(viewport,orient="vertical",command=self.canvas.yview)
        self.scroll.grid(row=0,column=1,sticky="ns");self.scroll.grid_remove()
        self.canvas.configure(yscrollcommand=self.scroll.set)
        panel=tk.Frame(self.canvas,bg=WHITE)
        self.panel=panel
        self.panel_item=self.canvas.create_window(display.dp(64),display.dp(20),window=panel,anchor="nw",width=display.dp(960))
        self._margin=display.dp(64);self._reading_width=display.dp(960);self._narrow=False
        self.bind("<Configure>",self._fit_panel,add="+")
        self.canvas.bind("<Configure>",self._fit_panel,add="+")
        panel.bind("<Configure>",self._sync_scroll,add="+")
        panel.columnconfigure(0,weight=1)
        hero=tk.Frame(panel,bg=WHITE)
        hero.grid(row=0,column=0,sticky="ew")
        hero.columnconfigure(0,weight=1)
        # Preserve the original variable for the existing state update, but
        # visually omit the redundant eyebrow above the project headline.
        self.eyebrow=self._label(hero,"开始项目",size=12,fg=MUTED)
        self.title=self._label(hero,"开始网核",size=28,bold=True,wraplength=display.dp(720))
        self.title.grid(row=1,column=0,sticky="ew",pady=display.dp((0,6)))
        self.advanced=ttk.Button(hero,text="项目设置/高级",style="HomeQuiet.TButton",command=lambda:self.go(3))
        self.advanced.grid(row=1,column=1,sticky="ne",padx=display.dp((12,0)))
        self.subtitle=self._label(hero,"导入已有核查清单，或从主体名单生成拟查范围。",
                                  size=15,fg=MUTED,wraplength=display.dp(950))
        self.subtitle.grid(row=2,column=0,columnspan=2,sticky="ew")
        hero.bind("<Configure>",self._fit_hero,add="+")
        bar=tk.Frame(panel,bg=WHITE)
        bar.grid(row=1,column=0,sticky="ew",pady=display.dp((16,24)))
        self.primary=ttk.Button(bar,text="导入 Excel / CSV",style="HomePrimary.TButton",command=self._primary)
        self.primary.pack(side="left",padx=display.dp((0,8)))
        self.new_button=ttk.Button(bar,text="新建项目",style="HomeSecondary.TButton",command=lambda:self.dispatch("case_import"))
        self.open_button=ttk.Button(bar,text="打开已有项目",style="HomeSecondary.TButton",command=lambda:self.dispatch("open_project"))
        self.open_button.pack(side="left",padx=display.dp((0,8)))
        self.other=ttk.Menubutton(bar,text="其他导入方式  ▾",style="HomeMenu.TMenubutton",takefocus=True)
        self.other_menu=tk.Menu(self.other,tearoff=False,font=display.font("Microsoft YaHei UI", 14))
        self.other_menu.configure(postcommand=self._other_entries)
        self.other.configure(menu=self.other_menu)
        # Post through the actual menu, without simulating or invoking a query.
        self.other.bind("<Return>",self._post_other)
        self.other.bind("<Down>",self._post_other)
        self.other.pack(side="left")
        self.status_label=self._label(panel,size=13,fg=WARN,wraplength=display.dp(940))
        self.status_label.grid(row=2,column=0,sticky="ew",pady=display.dp((0,12)))
        self.status_label.grid_remove()
        self._label(panel,"核查流程",size=18,bold=True).grid(row=3,column=0,sticky="w",pady=display.dp((0,8)))
        guide=tk.Frame(panel,bg=WHITE)
        guide.grid(row=4,column=0,sticky="new")
        guide.columnconfigure(0,weight=1)
        self.steps=[];self.descriptions=[];self.home_rows=[]
        steps=(
            ("项目资料","选择本机 Excel；已有清单直接识别，普通主体名单按业务范围补充。"),
            ("核查清单","确认查询对象、期间及网站；只有不明确的字段需要补充。"),
            ("核查待办","已接入的网站自动查询并下载公开证据，受限事项单独提示。"),
            ("证据与底稿","查看实际 PDF 及来源、取证时间，导出 Excel 底稿和合并证据卷宗。")
        )
        for i,(title,text) in enumerate(steps):
            row=tk.Frame(guide,bg=WHITE)
            row.grid(row=i*2,column=0,sticky="ew",pady=display.dp((10,10)))
            row.columnconfigure(1,weight=1)
            number=self._label(row,f"{i+1:02}",size=13,fg="#768494",width=3)
            number.grid(row=0,column=0,sticky="nw",pady=display.dp((2,0)))
            info=tk.Frame(row,bg=WHITE)
            info.grid(row=0,column=1,sticky="nsew",padx=display.dp((8,24)))
            info.columnconfigure(0,weight=1)
            self._label(info,title,size=16,bold=True).grid(row=0,column=0,sticky="w")
            desc=self._label(info,text,size=14,fg=MUTED,wraplength=display.dp(680))
            desc.grid(row=1,column=0,sticky="ew",pady=display.dp((4,0)))
            self.descriptions.append((desc,text))
            info.bind("<Configure>",lambda e,w=desc:w.configure(wraplength=max(180,e.width-2)))
            right=tk.Frame(row,bg=WHITE)
            right.grid(row=0,column=2,sticky="nw")
            state=self._label(right,"",size=14,fg=MUTED,wraplength=display.dp(220))
            state.grid(row=0,column=0,sticky="w")
            state.grid_remove()
            self.steps.append(state);self.home_rows.append((row,right))
            if i==2:
                self.todo=ttk.Button(right,text="查看待我处理",style="HomeSecondary.TButton",command=self._open_todo)
                self.todo.grid(row=1,column=0,sticky="w",pady=display.dp((4,0)))
                self.todo.grid_remove()
            if i==3:
                self.evidence=ttk.Button(right,text="证据与底稿",style="HomeSecondary.TButton",command=lambda:self.go(2))
                self.evidence.grid(row=1,column=0,sticky="w",pady=display.dp((4,0)))
                self.evidence.grid_remove()
            if i!=3:tk.Frame(guide,bg=LINE,height=1).grid(row=i*2+1,column=0,sticky="ew")
        foot=tk.Frame(panel,bg=WHITE)
        foot.grid(row=5,column=0,sticky="ew",pady=display.dp((24,16)))
        foot.columnconfigure(0,weight=1)
        self.principle=self._label(foot,"真实查询须按站点授权；受限、空白或未复核不能作查无结论。",
                                    size=13,fg=MUTED,wraplength=display.dp(950))
        self.principle.grid(row=0,column=0,sticky="ew")
        self.privacy=self._label(foot,"资料保留在本机；密码和验证码仅在官方页面由本人完成。",size=13,fg=MUTED,wraplength=display.dp(950))
        self.privacy.grid(row=1,column=0,sticky="ew",pady=display.dp((4,0)))
        for widget in (self.primary,self.new_button,self.open_button,self.other,self.advanced,self.todo,self.evidence):
            widget.bind("<FocusIn>",self._scroll_focus,add="+")
        def wheel(event):
            if self.scroll.winfo_ismapped():
                self.canvas.yview_scroll(-int(event.delta/120),"units")
        def bind_wheel(w):
            w.bind("<MouseWheel>",wheel,add="+")
            for c in w.winfo_children():bind_wheel(c)
        bind_wheel(self.canvas)

    def _post_other(self,_event):
        self.other.event_generate("<space>")
        return "break"

    def _fit_hero(self,event=None):
        width=self._reading_width
        if self.advanced.grid_info():width-=self.advanced.winfo_reqwidth()+16
        self.title.configure(wraplength=max(220,width-2))
        self.subtitle.configure(wraplength=max(220,self._reading_width-2))

    def _sync_scroll(self,_event=None):
        content=self.canvas.bbox("all")
        if not content:return
        needed=content[3]+16
        self.canvas.configure(scrollregion=(0,0,self.canvas.winfo_width(),needed))
        if needed>self.canvas.winfo_height()+2:self.scroll.grid()
        else:
            self.scroll.grid_remove()
            self.canvas.yview_moveto(0)

    def _scroll_focus(self,event):
        if not self.scroll.winfo_ismapped():return
        widget=event.widget
        y=widget.winfo_rooty()-self.panel.winfo_rooty()+20
        top=self.canvas.canvasy(0)
        if y<top or y+widget.winfo_height()>top+self.canvas.winfo_height():
            height=max(1,self.panel.winfo_height()+36)
            self.canvas.yview_moveto(max(0,y-12)/height)

    def _fit_panel(self,_event=None):
        # Fixed reading origin; no artificial centered white container.
        width=self.winfo_width()
        if width<=1:return
        margin=display.dp(64) if width>=display.dp(1280) else display.dp(24)
        area=max(1,self.canvas.winfo_width())
        reading=min(display.dp(960),max(display.dp(380),area-2*margin))
        if area<=1:reading=min(display.dp(960),max(display.dp(380),width-2*margin))
        self._margin=margin;self._reading_width=reading
        self.head.grid_configure(padx=(margin,max(margin,width-margin-reading)))
        self.canvas.coords(self.panel_item,margin,display.dp(20));self.canvas.itemconfigure(self.panel_item,width=reading)
        self.status_label.configure(wraplength=max(220,reading-2))
        self.principle.configure(wraplength=max(220,reading-2));self.privacy.configure(wraplength=max(220,reading-2))
        self._fit_hero()
        narrow=width<display.dp(1050)
        loaded=self.app.p is not None
        for row,right in self.home_rows:
            if narrow and loaded:
                right.grid_configure(row=1,column=1,sticky="w",pady=display.dp((6,0)))
                row.columnconfigure(2,minsize=0)
            else:
                right.grid_configure(row=0,column=2,sticky="nw",pady=0)
                row.columnconfigure(2,minsize=display.dp(220) if loaded else 0)
        self._narrow=narrow
        self._sync_scroll()

    def _show_status(self,text):
        self.status_label.configure(text=text)
        if text:self.status_label.grid()
        else:self.status_label.grid_remove()

    def _other_entries(self):
        self.other_menu.delete(0,"end")
        for key,label in (("import","导入标准主体表与事项表"),("case_stage","导入之前已确认的资料"),("new_demo","合成演练（非真实核查）")):
            b=self.app.buttons[key]
            self.other_menu.add_command(label=label,command=lambda k=key:self.dispatch(k),
                                        state="disabled" if b.instate(["disabled"]) else "normal")

    def _primary(self):
        if self.app.p is None:return self.dispatch("case_import")
        return self.go(0)

    def dispatch(self,key):
        # Allow only four pre-existing project-entry commands; they have their own guards.
        if not self.visible or key not in ("open_project","case_import","import","case_stage","new_demo"):
            return False
        target=self.app.buttons[key]
        if target.instate(["disabled"]):
            self._show_status("当前无法启动该操作，请检查本机项目或使用其他导入方式。")
            return False
        self._show_status("")
        before=self.app.p
        previous=self.app.status.get()
        target.invoke()
        if key=="open_project" and self.app.p is not None and self.app.p!=before:
            self.show()
        elif self.visible and self.app.status.get()!=previous and (
                self.app.status.get().startswith(("操作未完成","待处理/拒绝"))):
            self._show_status("操作未完成，请核对所选项目或材料；未确认的导入不会建立新项目。")
        return True

    def _update(self):
        loaded=self.app.p is not None
        facts=home_facts(self.app.rows,self.app.view) if loaded else None
        self.eyebrow.configure(text="当前项目概览" if loaded else "开始项目")
        if loaded:
            self.title.configure(text=self.app.p.name)
            types="、".join(facts["types"]) or "项目类型待核"
            names=facts["subjects"]
            subject="、".join(names[:2]) if names else "项目主体待核"
            if len(names)>2:subject+=f" 等 {len(names)} 个项目主体"
            self.subtitle.configure(text=f"{types}  ·  {subject}（以上次刷新清单为准）")
            self.primary.configure(text="查看核查清单",state="normal")
            self.new_button.pack(side="left",before=self.open_button,padx=display.dp((0,8)))
            self.open_button.configure(text="打开其他项目")
            states=["已打开本机项目",
                    f"{facts['matters']} 项清单 · {facts['pending']} 项待审核" if facts["matters"] else "本地清单暂无事项",
                    f"{facts['waiting']} 项需本人处理" if facts["waiting"] else "",
                    f"{facts['handed_off']} 项已交还待复核" if facts["handed_off"] else ""]
            self.todo.grid() if facts["waiting"] else self.todo.grid_remove()
            self.evidence.grid();self.advanced.grid()
            descriptions=("本机项目已打开；新建或更换项目时核对主体资料。",
                          "先审核拟查范围，再办理各项核查。",
                          "选择对应事项；需要时在官网由本人登录或授权。",
                          "核对来源与原件，按当前项目导出底稿。")
            for (w,_),text in zip(self.descriptions,descriptions):w.configure(text=text)
        else:
            self.title.configure(text="开始网核")
            self.subtitle.configure(text="导入已有核查清单，或从主体名单生成拟查范围。")
            self.primary.configure(text="导入 Excel / CSV",state="disabled" if self.app.buttons["case_import"].instate(["disabled"]) else "normal")
            self.new_button.pack_forget()
            self.open_button.configure(text="打开已有项目")
            states=["","","",""]
            self.todo.grid_remove();self.evidence.grid_remove();self.advanced.grid_remove()
            for w,text in self.descriptions:w.configure(text=text)
        for i,(w,value) in enumerate(zip(self.steps,states)):
            w.configure(text=value,fg=WARN if i>=1 else MUTED)
            if value:w.grid()
            else:w.grid_remove()
        self._fit_panel()

    def show(self):
        self._update()
        self._show_status("")
        if not self.visible:
            for w in self.layers:w.grid_remove()
            self.grid(row=0,column=0,rowspan=3,columnspan=2,sticky="nsew")
            self.visible=True
        self.canvas.yview_moveto(0);self.primary.focus_set()

    def hide(self):
        if not self.visible:return
        self.grid_remove()
        for w in self.layers:w.grid()
        self.visible=False

    def _open_todo(self):
        # If a specific approved task is already selected and genuinely blocked for
        # user intervention, use its existing page; otherwise let the lawyer select a matter.
        if self.app.p is None:return False
        selection=self.app.tree.selection()
        if selection and selection[0] in self.app.rows:
            site,j=self.app.rows[selection[0]]
            if (j.get("state")=="blocked" and j.get("review")=="approved" and
                ((self.app.view.get("sites",{}).get(site,{}).get("pause") or {}).get("reason") in AUTH_REASONS) and
                j.get("matter_id")==self.app.matter.get() and site==self.app.site.get()):
                return self.go(1)
        return self.go(0)

    def go(self,index):
        if not self.visible or self.app.p is None or index not in (0,1,2,3,4):
            if self.visible:self._show_status("请先新建或打开项目。")
            return False
        self.hide()
        self.app.navigate(index)
        return True

