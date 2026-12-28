"""Minimal local desktop workbench; uses existing CLI and on-disk ledgers.
All website navigation requires an explicit button click. No network logic or credential storage.
"""
from __future__ import annotations
from . import display
import argparse
from dataclasses import dataclass
import importlib.util
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
from urllib.parse import urlsplit
import webbrowser

import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog

from . import bridge, runtime_process

AUTH_REASONS=("login","captcha","authority")
PAUSE_OPTIONS=AUTH_REASONS+("pending_generation","limited","denied","failed")
PAUSE_LABELS={"login":"本人登录","captcha":"本人验证码","authority":"企业授权",
              "pending_generation":"报告待生成","limited":"限流停止","denied":"拒绝停止","failed":"故障待核"}
GATE_LABELS={
 "REVIEW_ONLY":"公开入口线索 · 仍需本人核验", "HOLD_CAPTCHA":"需本人验证码",
 "HOLD_CORPORATE":"需企业法人/代理授权", "HOLD_403":"先前403 · 停止",
 "HOLD_521":"先前521 · 停止", "HOLD_SOURCE":"官方来源未核 · 停止",
 "HOLD_SITE":"同站已暂停 · 停止", "DEMO":"合成离线演练",
}
STATE_LABELS={
 "ready":"可认领","claimed":"已认领","blocked":"暂停待处理",
 "waiting":"等候同站","stale":"审核已变更","review":"待审核",
 "handed_off":"证据已交还 · 待复核","approved":"拟查已审核",
 "paused":"暂停/待核","pending":"待审核","unassigned":"未分站",
}
STEP_LABELS={"start":"未打开","opened":"已本人打开","submitted":"已提交；勿重复",
             "captured":"原件待复核","handed_off":"交还待复核"}

@dataclass
class Reply:
    code:int
    data:dict
    detail:str


class ReceiptWindow:
    """One local single-document candidate, independent of the site queue."""

    def __init__(self, app):
        from . import manual_public as mp
        self.app = app
        self.context = app.selected()
        self.project, _, self.matter = self.context
        self.keys = {}
        home = self.project / "_manual_public_candidates"
        if home.exists():
            for folder in sorted(mp.folder(self.project).glob("bind-*")):
                key = folder.name[5:]
                try:
                    info = mp.load(self.project, key)[2]
                except (mp.Refused, bridge.NeedReview, ValueError, OSError, KeyError, TypeError):
                    continue  # stale/invalid entries are never selectable
                if info["matter_id"] == self.matter and "single_document_route" in info:
                    label = f'{info["document_no"]} · {info["name"]} · {info["decision_date"]} · {key}'
                    self.keys[label] = key
        w = self.window = tk.Toplevel(app.root)
        w.title("原件回执 · 单篇候选 / " + self.matter)
        w.geometry(display.geometry(w, 900, 590))
        display.minsize(w, 760, 510)
        w.transient(app.root)
        self.binding = tk.StringVar(w)
        self.files = {ext: tk.StringVar(w) for ext in ("json", "pdf")}
        self.identifier = tk.StringVar(w)
        self.reason = tk.StringVar(w)
        self.prior, self.missing, self.consent = (tk.BooleanVar(w) for _ in range(3))
        self.status = tk.StringVar(w)
        self.buttons = {}
        self.result = None
        f = ttk.Frame(w, padding=display.dp(12))
        f.pack(fill="both", expand=True)
        f.columnconfigure(1, weight=1)
        f.rowconfigure(3, weight=1)
        ttk.Label(f, text="已核准绑定").grid(row=0, column=0)
        box = ttk.Combobox(f, textvariable=self.binding, values=list(self.keys), state="readonly", width=45)
        box.grid(row=0, column=1, sticky="ew")
        for row, ext in enumerate(self.files, 1):
            b = ttk.Button(f, text="选回执 JSON" if row == 1 else "选原件 PDF",
                           command=lambda e=ext: self.choose(e))
            self.buttons[ext] = b
            b.grid(row=row, column=0, pady=display.dp(3))
            ttk.Entry(f, textvariable=self.files[ext], state="readonly").grid(row=row, column=1, sticky="ew")
        self.buttons["preview"] = ttk.Button(f, text="核对预览", command=lambda: self.run(False))
        self.buttons["preview"].grid(row=2, column=2, padx=display.dp(5))
        self.details = tk.Text(f, height=8, width=58, wrap="char", state="disabled", font=display.font("Microsoft YaHei UI", 14), bg="#F8FAFD", fg="#1D2632", relief="flat", padx=display.dp(10), pady=display.dp(8))
        self.details.grid(row=3, column=0, columnspan=2, sticky="nsew", pady=display.dp(6))
        scroll = ttk.Scrollbar(f, command=self.details.yview)
        scroll.grid(row=3, column=2, sticky="nsw")
        self.details.configure(yscrollcommand=scroll.set)
        ttk.Label(f, text="独立核对信用代码").grid(row=4, column=0)
        ttk.Entry(f, textvariable=self.identifier).grid(row=4, column=1, sticky="ew")
        for row, key, var, text in (
            (5, "missing", self.missing, "仅缺码：允许暂存身份 UNKNOWN 候选，不视为主体已核实"),
            (6, "prior", self.prior, "已核旧件，理由"),
            (7, "consent", self.consent, "本人已核对主体、代码、来源、时间、文号、页数及原件；仅暂存待人工复核"),
        ):
            b = ttk.Checkbutton(f, text=text, variable=var)
            self.buttons[key] = b
            b.grid(row=row, column=0, columnspan=2, sticky="w", pady=display.dp(3))
        ttk.Entry(f, textvariable=self.reason, width=32).grid(row=6, column=1, sticky="ew", padx=display.dp((12, 0)))
        self.buttons["save"] = ttk.Button(f, text="确认暂存候选", command=lambda: self.run(True), style="Action.TButton")
        self.buttons["save"].grid(row=8, column=0, pady=display.dp(4))
        self.buttons["check"] = ttk.Button(f, text="复核副本", command=self.check)
        self.buttons["check"].grid(row=8, column=2, padx=display.dp(5))
        ttk.Label(f, textvariable=self.status, foreground="#884311", wraplength=display.dp(460)).grid(
            row=8, column=1, sticky="w")
        for var in (self.identifier, self.reason, self.prior, self.missing):
            var.trace_add("write", lambda *_: self.consent.set(False))
        for var in (self.binding, *self.files.values()):
            var.trace_add("write", self.reset)
        self.consent.trace_add("write", self.enable)
        if len(self.keys) == 1:
            box.current(0)
        self.reset()

    def display(self, text):
        self.details.configure(state="normal")
        self.details.delete("1.0", "end")
        self.details.insert("1.0", text)
        self.details.configure(state="disabled")

    def enable(self, *_):
        ready = self.fingerprint and self.consent.get()
        self.buttons["save"].configure(state="normal" if ready else "disabled")

    def reset(self, *_):
        self.fingerprint = None
        self.result = None
        self.consent.set(False)
        self.buttons["save"].configure(state="disabled")
        self.buttons["check"].configure(state="disabled")
        self.identifier.set("")
        self.reason.set("")
        self.prior.set(False)
        self.missing.set(False)
        self.buttons["missing"].configure(state="disabled")
        self.display("单篇材料不是全站结果。回执只供本地核对，不随候选归档；一致不证明官网来源或主体身份。")
        self.status.set("选择同次回执与 PDF，先预览，不写入。" if self.keys else
                        "无可用单篇绑定。请先在「单篇公开材料」核准并准备，再重新打开。")

    def choose(self, ext):
        path = filedialog.askopenfilename(parent=self.window, title="选择本机文件",
                                          filetypes=[(ext.upper(), "*." + ext)])
        if path:
            self.files[ext].set(path)

    def check(self):
        from . import manual_public as mp
        try:
            mp.need(self.app.selected() == self.context and self.result, "TASK_CHANGED")
            result = mp.check(self.project, self.result["binding_id"], self.result["capture_id"])
            self.status.set("副本复核：" + result["state"] + " · 身份 UNKNOWN，仍待人工复核")
        except Exception:
            self.status.set("无法复核副本，请核对事项、核准状态与归档文件。")

    def run(self, save):
        from . import manual_public as mp, receipt_handoff as handoff, observed_draft
        try:
            if save:
                mp.need(self.fingerprint and self.consent.get(), "CONFIRM_REQUIRED")
                self.consent.set(False)
            else:
                self.reset()
            mp.need(self.app.selected() == self.context, "TASK_CHANGED")
            key = self.keys.get(self.binding.get())
            mp.need(key and all(v.get() for v in self.files.values()), "SELECT_BINDING_JSON_PDF")
            info = mp.load(self.project, key)[2]
            mp.need(info["matter_id"] == self.matter, "TASK_CHANGED")
            if save:
                if self.needs_missing and not self.missing.get():
                    self.status.set("未见嵌入代码，须单独允许缺码候选后再确认。")
                    return
                if not self.identifier.get().strip() or self.prior.get() != bool(self.reason.get().strip()):
                    self.status.set("请独立填写信用代码；旧件需同时勾选复核并填写理由。")
                    return
                if self.old and not self.prior.get():
                    self.status.set("旧件或时间差：请复核、填写理由并重新确认。")
                    return
            pdf = Path(self.files["pdf"].get())
            d, pin = handoff.preview(self.project, key, Path(self.files["json"].get()), pdf)
            values = {k: item["value"] for k, item in d["fields"].items()}
            pages = d["pages"]
            if not save:
                inspection = mp.inspect(pdf, mp.hints(info, True))
                observed_draft.verify_pin(pin)
                captured = mp.ensure_time(d["captured_at"]).timestamp()
                prepared = mp.ensure_time(info["prepared_at"]).timestamp()
                modified = pdf.stat().st_mtime_ns / 1e9
                old = modified + 1 < max(captured, prepared) or captured + 1 < prepared
                item = dict(kind="ORIGINAL_PDF", filename="source.pdf", page_from=1,
                            prior_or_timestamp_mismatch=old,
                            page_to=pages, inspection=inspection)
                flags, _, ok = mp.review_flags([item], pages, False, True,
                                               mp.SINGLE_DOCUMENT_ROUTES[info["single_document_route"]][3])
                self.needs_missing = mp.MISSING_IDENTIFIER_FLAG in flags
                self.buttons["missing"].configure(state="normal" if self.needs_missing else "disabled")
                identity = "未见嵌入代码" if self.needs_missing else "未独立核实"
                self.display(
                    f'{values["name"]}  /  {values["category"]}  /  {values["document_no"]}\n'
                    f'决定日期 {values["decision_date"]}  ·  {pages} 页  ·  回执时间 {d["observed_at_raw"]}\n'
                    f'身份 UNKNOWN（{identity}） · 非全站查询 · 来源及真实性待人工复核\n'
                    f'{d["official_url"]}\nPDF SHA256  {d["pdf_sha256"]}\n回执 SHA256（仅本地核对，不归档）  {d["receipt_sha256"]}')
                if not ok:
                    self.status.set("内容、身份或页数冲突，待人工核对；不允许暂存。")
                    return
                self.old = old
                self.fingerprint = d["fingerprint"]
                self.status.set(("缺码需单独确认。" if self.needs_missing else "") +
                                ("存在时间差，请核对旧件并填写理由。" if old else "请独立核对信用代码。"))
                return
            mp.need(d["fingerprint"] == self.fingerprint, "REVIEW_PREVIEW_AGAIN")
            values.update(entity_identifier=self.identifier.get().strip(), prior_review=self.prior.get(),
                          prior_reason=self.reason.get().strip(), official_url=d["official_url"],
                          captured_at=d["captured_at"], date_basis="decision", publication_date="",
                          declared_document_pages=pages, files=[dict(path=pin["path"], kind="ORIGINAL_PDF",
                                                                    page_from=1, page_to=pages)])
            # Receipt remains local review input; recheck its confirmed bytes just before saving.
            mp.need(mp.proof.read(Path(self.files["json"].get()))[1] == d["receipt_sha256"], "RECEIPT_CHANGED")
            result = mp.capture(self.project, key, values, confirm=True,
                                allow_missing_identifier=self.needs_missing and self.missing.get(),
                                draft_source=dict(pin, expected_sha256=d["expected_sha256"]))
            self.result = result
            self.buttons["check"].configure(state="normal")
            self.fingerprint = None
            self.buttons["save"].configure(state="disabled")
            state = "待人工复核" if result["state"] == "PENDING_HUMAN_REVIEW" else "内容或页数冲突，待人工处理"
            self.status.set(f'{state} · 未登记 · 身份 UNKNOWN · 候选 {result["capture_id"]}')
            self.app.status.set(self.status.get())
        except Exception as exc:
            code = str(exc) if re.fullmatch("[A-Z0-9_]{1,96}", str(exc)) else "LOCAL_REVIEW_REQUIRED"
            if code == "OLD_SOURCE_REQUIRES_PRIOR_REVIEW":
                self.status.set("旧件或时间差：请复核、填写理由并重新确认。")
                return
            self.reset()
            self.status.set("未完成，待人工核对并重新预览：" + code)


class Workbench(ttk.Frame):
    def __init__(self, root):
        super().__init__(root,padding=0)
        self.root=root
        root.title("非诉网核助手 · 本地工作台")
        root.geometry(display.geometry(root, 1280, 800))
        display.minsize(root, 950, 680)
        self.pack(fill="both",expand=True)
        self.p:Path|None=None
        self.view={}
        self.catalog=bridge.sites()
        self.catalog["demo"]={"id":"demo","name":"合成演练","gate":"DEMO","url":None}
        self.rows={}
        self.run_paths={}
        self._selection_context=None
        self.buttons={}
        self.make_vars()
        self.build()
        from .lawyer_home import LawyerHome
        self.home = LawyerHome(self)
        self.show_home()

    def make_vars(self):
        self.path=tk.StringVar(value="未选择项目")
        self.status=tk.StringVar(value="选择本机项目；所有政府登录与查询仍需本人操作。")
        self.site=tk.StringVar(); self.site_display=tk.StringVar(); self.matter=tk.StringVar()
        self.selection=tk.StringVar(value="未选择事项")
        self.pause_reason=tk.StringVar(value="本人验证码 | captcha")
        self.category=tk.StringVar(); self.uscc=tk.StringVar()
        self.identity_source=tk.StringVar(value="official_register")
        self.ttl=tk.StringVar(value="900")
        self.consent=tk.BooleanVar()
        self.run=tk.StringVar(); self.run_view=tk.StringVar(value="未选择交接")
        self.origin=tk.StringVar(); self.token=tk.StringVar(); self.confirm_return=tk.BooleanVar()
        self.mcp_binding=tk.StringVar(); self.mcp_status=tk.StringVar(value="默认关闭；不连接供应商、不启动服务器")
        self._commercial_preview=None
        self.mcp_binding.trace_add("write",self.mcp_selection_changed)
        self.matter.trace_add("write",self.mcp_selection_changed)
        self.manifest=tk.StringVar(); self.bundle=tk.StringVar(); self.confirm_evidence=tk.BooleanVar()

    def button(self,parent,text,fn,key=None,**grid):
        b=ttk.Button(parent,text=text,command=lambda: self.action(fn))
        b.grid(sticky="w",padx=display.dp(3),pady=display.dp(3),**grid)
        if key:
            self.buttons[key]=b
        return b

    def build(self):
        # Application-local styles. The notebook remains the authority for page order.
        style = ttk.Style(self)
        style.theme_use("clam")
        self.body = display.font("Microsoft YaHei UI", 14)
        self.small = display.font("Microsoft YaHei UI", 12)
        self.heading = display.font("Microsoft YaHei UI", 16, "bold")
        white, ink, muted = "#FFFFFF", "#1D2632", "#596778"
        line, light, blue = "#D8DFE7", "#F5F6F8", "#2456A6"
        style.configure(".", font=self.body, foreground=ink, background=white,
                        bordercolor=line, lightcolor=white, darkcolor=line, focuscolor=blue)
        style.configure("TButton", padding=display.dp((9, 5)), borderwidth=1, relief="solid", background="#FFFFFF",
                        bordercolor="#D8DFE7", lightcolor="#FFFFFF", darkcolor="#FFFFFF")
        style.configure("TMenubutton", arrowsize=display.dp(9), foreground=ink, padding=display.dp((8,5)))
        style.configure("Desk.TMenubutton", arrowsize=display.dp(5), arrowcolor=muted, foreground=ink,
                        background=white, padding=display.dp((8,5)), borderwidth=1)
        style.map("Desk.TMenubutton", background=[("active", light)],
                  bordercolor=[("focus", blue), ("active", "#9BAFC9")])
        style.configure("Desk.Command.TButton", padding=display.dp((8,5)), width=-1)
        style.configure("Action.TButton", background=blue, foreground=white, bordercolor=blue,
                        darkcolor=blue, lightcolor=blue, padding=display.dp((12,7)))
        style.map("Action.TButton", background=[("disabled", "#E9F0FC"), ("active", "#1B447F")],
                  foreground=[("disabled", muted), ("!disabled", white)],
                  bordercolor=[("disabled", line), ("focus", "#1B447F")])
        style.configure("Section.TLabelframe", background=white, bordercolor=white, borderwidth=0, relief="flat", padding=display.dp((0,7)))
        style.configure("Section.TLabelframe.Label", font=self.heading, foreground=ink, background=white)
        style.map("TButton", background=[("pressed", "#E9F0FC"), ("active", light)],
                  bordercolor=[("focus", blue), ("active", "#9BAFC9")])
        style.configure("TEntry", padding=display.dp(6), fieldbackground=white)
        style.configure("TCombobox", padding=display.dp(5), arrowsize=display.dp(12))
        style.map("TCombobox", fieldbackground=[("readonly", white)],
                  selectbackground=[("readonly", white)], selectforeground=[("readonly", ink)])
        style.configure("Desk.TNotebook", tabmargins=0, borderwidth=0, background=white,
                         bordercolor=white, lightcolor=white, darkcolor=white)
        style.layout("Desk.TNotebook.Tab", [])
        style.configure("Queue.Treeview", rowheight=display.dp(48), borderwidth=0, fieldbackground=white,
                        background=white, font=self.body)
        style.configure("Queue.Treeview.Heading", background=light, foreground=muted,
                        font=display.font("Microsoft YaHei UI", 13, "bold"), padding=display.dp((8, 9)), relief="flat")
        style.map("Queue.Treeview", background=[("selected", "#E9F0FC")],
                  foreground=[("selected", "#183E79")])
        style.configure("Vertical.TScrollbar", arrowsize=display.dp(12), background="#D8DFE7",
                        troughcolor=light, bordercolor=light, lightcolor=line, darkcolor=line)
        self.configure(style="Desk.TFrame")
        style.configure("Desk.TFrame", background=white)
        self.rowconfigure(1, weight=1)
        self.columnconfigure(1, weight=1)
        rail = tk.Frame(self, bg=white, width=display.dp(176))
        rail.grid(row=0, column=0, rowspan=3, sticky="ns", padx=display.dp((0, 1)))
        rail.grid_propagate(False)
        tk.Frame(rail, width=1, bg=line).place(relx=1, x=-1, rely=0, relheight=1)
        rail.columnconfigure(0, weight=1)
        rail.rowconfigure(12, weight=1)
        tk.Label(rail, text="非诉网核助手", bg=white, fg=ink,
                 font=display.font("Microsoft YaHei UI", 18, "bold")).grid(row=0, sticky="w", padx=display.dp(16), pady=display.dp((17, 20)))
        tk.Label(rail, text="当前项目", bg=white, fg=muted, font=self.small).grid(row=1, sticky="w", padx=display.dp(16))
        tk.Label(rail, textvariable=self.path, bg=white, fg=ink, wraplength=display.dp(140), justify="left",
                 font=self.body, anchor="w", height=2).grid(row=2, sticky="ew", padx=display.dp(16), pady=display.dp((2, 6)))
        self.button(rail, "打开项目", self.choose_project, "open_project", row=3, column=0).grid_configure(
            sticky="ew", padx=display.dp(16), pady=display.dp((0, 22)))
        tk.Frame(rail, height=1, bg=line).grid(row=4, sticky="ew", padx=display.dp(16), pady=display.dp((0, 12)))
        self.nav = []
        self.pages = ("核查清单", "待我处理", "证据与底稿", "商业数据设置", "核查渠道说明")
        for i, title in enumerate(self.pages):
            b = tk.Button(rail, text=f"{i+1}    {title}", anchor="w", padx=display.dp(11), pady=display.dp(10),
                          relief="flat", bd=0, bg=white, fg=muted, font=self.body,
                          highlightthickness=1, highlightbackground=white, highlightcolor=blue,
                          activebackground="#E9F0FC", activeforeground=blue,
                          command=lambda n=i: self.navigate(n))
            b.grid(row=5+i+(1 if i>=3 else 0), column=0, sticky="ew", padx=display.dp(9), pady=display.dp(2))
            b.bind("<Return>", lambda e: e.widget.invoke())
            self.root.bind(f"<Alt-Key-{i+1}>", lambda e, n=i: "break" if self.home.visible else self.navigate(n), add="+")
            self.nav.append(b)
        self.advanced_nav_open=False
        self.advanced_nav_button=tk.Button(rail,text="高级工具  ▸",anchor="w",font=self.small,bg=white,fg=muted,
            relief="flat",bd=0,padx=display.dp(14),pady=display.dp(8),highlightthickness=1,highlightbackground=white,
            highlightcolor=blue,activebackground="#E9F0FC",command=self.toggle_advanced_nav)
        self.advanced_nav_button.grid(row=8,column=0,sticky="ew",padx=display.dp(9),pady=display.dp((12,2)))
        for b in self.nav[3:]:b.grid_remove()
        tk.Label(rail, text="本机工作区   ·   F6 导航", font=self.small, bg=white, fg=muted).grid(
            row=13, sticky="w", padx=display.dp(18), pady=display.dp(16))
        head = tk.Frame(self, bg=white, padx=display.dp(16), pady=display.dp(10))
        head.grid(row=0, column=1, sticky="ew")
        head.columnconfigure(1, weight=1)
        self.title_label = tk.Label(head, bg=white, fg=ink, font=display.font("Microsoft YaHei UI", 20, "bold"))
        self.title_label.grid(row=0, column=0, sticky="w")
        self.header_context = tk.StringVar(value="未选择事项")
        self.context_label = tk.Label(head, textvariable=self.header_context, width=1, anchor="w",
                                      font=self.small, bg=white, fg=muted)
        self.context_label.grid(row=0, column=1, sticky="ew", padx=display.dp(16))
        self.button(head, "刷新", self.refresh, "refresh", row=0, column=2).configure(style="Desk.Command.TButton", width=6)
        # Keep command widgets and their state gates; folded menus invoke the same controls.
        self.commands = ttk.Frame(self)
        for key, label, action in (
            ("import", "导入标准两表", self.import_project), ("case_import", "导入多表案例", self.open_case_import),
            ("case_stage", "导入已确认暂存目录", self.import_stage), ("new_demo", "创建合成演练", self.new_demo),
            ("export", "导出底稿", self.export), ("export_office", "导出 Word / Excel", self.export_office),
            ("export_historical", "导出历史四表", self.export_historical),
            ("export_historical_json", "旧 JSON 四表", self.export_historical_json),
            ("technical_review", "字段核验", self.review_technical),
            ("manual_public", "单篇公开材料", self.open_manual)):
            self.button(self.commands, label, action, key, row=len(self.buttons), column=0)
        if importlib.util.find_spec("lztcore.case_import_ui") is None:
            self.buttons["case_import"].configure(state="disabled")
        self.import_menu = self.menu_button(head, "项目导入", ("import", "case_import", "case_stage", None, "new_demo"))
        self.import_menu.grid(row=0, column=3, padx=display.dp(6))
        self.export_menu = self.menu_button(head, "导出", ("export_office", "export", None,
                                                           "export_historical", "export_historical_json"))
        self.export_menu.grid(row=0, column=4)
        self.overview_button = ttk.Button(head, text="项目总览", command=self.show_home)
        self.overview_button.configure(style="Desk.Command.TButton", width=10)
        self.overview_button.grid(row=0, column=5, padx=display.dp((6, 0)))
        border = tk.Frame(self, bg=white)
        border.grid(row=1, column=1, sticky="nsew")
        self.tabs = ttk.Notebook(border, style="Desk.TNotebook", takefocus=False)
        self.tabs.pack(fill="both", expand=True)
        from .route_help_ui import build_tab
        for i, builder in enumerate((self.build_queue, self.build_auth, self.build_evidence, self.build_mcp, build_tab)):
            page = ttk.Frame(self.tabs, padding=0 if i == 0 else (20,8,20,8))
            self.tabs.add(page, text=f"{i+1} {self.pages[i]}")
            builder(self.form_view(page,compact=(i==1)) if i in (1, 2, 3) else page)
        self.tabs.bind("<<NotebookTabChanged>>", self.sync_nav)
        self.root.bind("<F6>", lambda e: self.nav[self.tabs.index("current")].focus_set(), add="+")
        self.sync_nav()
        footer = tk.Frame(self, bg=white)
        footer.grid(row=2, column=1, sticky="ew", padx=display.dp(16), pady=display.dp(8))
        footer.columnconfigure(0, weight=1)
        notice = tk.Label(footer, textvariable=self.status, anchor="w", justify="left",
                          font=self.small, bg=white, fg=muted, wraplength=display.dp(700))
        notice.grid(row=0, column=0, sticky="ew")
        notice.bind("<Configure>", lambda e: notice.configure(wraplength=max(150, e.width-8)))
        tk.Label(footer, text="本人认证  ·  拒绝或限流即停  ·  结果待复核",
                 font=self.small, bg=white, fg="#8A4B0F").grid(row=0, column=1, padx=display.dp((12, 0)))
        self.update_selection_controls()

    def set_advanced_nav(self, visible):
        self.advanced_nav_open=bool(visible)
        self.advanced_nav_button.configure(text="高级工具  ▾" if visible else "高级工具  ▸")
        for button in self.nav[3:]:
            if visible:button.grid()
            else:button.grid_remove()

    def toggle_advanced_nav(self):
        # Keep current-page navigation visible; a user can return to a core
        # page and collapse advanced entries without losing their inputs.
        if self.tabs.index("current")>=3:
            self.set_advanced_nav(True)
            return
        self.set_advanced_nav(not self.advanced_nav_open)

    def show_home(self):
        # Leaving the checklist always drops draft batch selection/consent,
        # even if returning later to the very same selected notebook tab.
        if self.batch_panel.active:self.batch_panel.close()
        self.home.show()

    def navigate(self, index):
        # Deliberate navigation, including reselecting tab 0, is a fresh entry.
        if hasattr(self,"batch_panel") and self.batch_panel.active:self.batch_panel.close()
        if index>=3:self.set_advanced_nav(True)
        self.tabs.select(index)
        self.nav[index].focus_set()
        return "break"

    def sync_nav(self, event=None):
        index = self.tabs.index("current")
        if index>=3:self.set_advanced_nav(True)
        if index!=0 and hasattr(self,"batch_panel") and self.batch_panel.active:
            self.batch_panel.close()
        self.title_label.configure(text=self.pages[index])
        if index != 0 and self.matter.get():
            sel = self.tree.selection()
            if sel and sel[0] in self.rows and self.rows[sel[0]][1]["matter_id"] == self.matter.get():
                j = self.rows[sel[0]][1]
                self.header_context.set(f'{j["matter_id"]}  ·  {j["matter"]}')
            else:
                self.header_context.set("未选择事项")
        for i, b in enumerate(self.nav):
            b.configure(bg="#E9F0FC" if i == index else "#FFFFFF",
                        fg="#2456A6" if i == index else "#596778",
                        font=display.font("Microsoft YaHei UI", 14, "bold" if i == index else "normal"))
        if index == 0:
            self.show_detail()

    def menu_button(self, parent, title, keys):
        button = ttk.Menubutton(parent, text=title, style="Desk.TMenubutton", padding=display.dp((8,5)), takefocus=True)
        menu = tk.Menu(button, tearoff=False, font=self.body)
        def populate():
            menu.delete(0, "end")
            for key in keys:
                if key is None:
                    menu.add_separator()
                else:
                    target = self.buttons[key]
                    menu.add_command(label=target.cget("text"), command=target.invoke,
                                     state="disabled" if target.instate(["disabled"]) else "normal")
        menu.configure(postcommand=populate)
        button.configure(menu=menu)
        button.bind("<Return>", lambda e: button.event_generate("<space>"))
        return button

    def form_view(self, page, *, compact=False):
        # Narrow screens retain keyboard access to every existing approval field.
        canvas = tk.Canvas(page, highlightthickness=0, bg="white", width=1, height=1)
        vertical = ttk.Scrollbar(page, command=canvas.yview)
        horizontal = ttk.Scrollbar(page, orient="horizontal", command=canvas.xview)
        page.columnconfigure(0, weight=1)
        page.rowconfigure(0, weight=1)
        canvas.grid(row=0, column=0, sticky="nsew")
        vertical.grid(row=0, column=1, sticky="ns")
        horizontal.grid(row=1, column=0, sticky="ew")
        form = ttk.Frame(canvas)
        item = canvas.create_window(0, 0, anchor="nw", window=form)
        def size(event):
            # Long explanatory text should wrap at the viewport, not force an
            # avoidable horizontal scrollbar on normal 1280-wide desktops.
            if canvas.winfo_width() > 100:
                limit = max(240, canvas.winfo_width()-36)
                def fit_labels(container):
                    for child in container.winfo_children():
                        if isinstance(child, ttk.Label):
                            wrap = child.winfo_pixels(child.cget("wraplength") or "0")
                            if wrap > 500:
                                target = min(1040, limit)
                                if wrap != target:
                                    child.configure(wraplength=target)
                        elif isinstance(child, ttk.LabelFrame):
                            fit_labels(child)
                fit_labels(form)
            width = max(canvas.winfo_width(), form.winfo_reqwidth())
            canvas.itemconfigure(item, width=width)
            height=form.winfo_reqheight()
            canvas.configure(scrollregion=(0, 0, width, height))
            # Only the redesigned task page suppresses empty scrolling
            # chrome. Real overflow still keeps both keyboard and scrollbar.
            if compact and canvas.winfo_width()>100 and canvas.winfo_height()>100:
                if width>canvas.winfo_width()+1:horizontal.grid()
                else:horizontal.grid_remove();canvas.xview_moveto(0)
                if height>canvas.winfo_height()+1:vertical.grid()
                else:vertical.grid_remove();canvas.yview_moveto(0)
        def reveal(event):
            w = event.widget
            if not str(w).startswith(str(form)+".") or not w.winfo_ismapped():
                return
            for pos, span, start, visible, total, move in (
                (w.winfo_rooty()-form.winfo_rooty(), w.winfo_height(), canvas.canvasy(0),
                 canvas.winfo_height(), form.winfo_reqheight(), canvas.yview_moveto),
                (w.winfo_rootx()-form.winfo_rootx(), w.winfo_width(), canvas.canvasx(0),
                 canvas.winfo_width(), form.winfo_width(), canvas.xview_moveto)):
                if pos < start or pos+span > start+visible:
                    move(max(0, pos-8)/max(1, total))
        self.root.bind("<FocusIn>", reveal, add="+")
        canvas.bind("<Configure>", size)
        form.bind("<Configure>", size)
        return form

    def build_queue(self, f):
        f.columnconfigure(0, weight=56, uniform="pane")
        f.columnconfigure(2, weight=44, uniform="pane")
        f.rowconfigure(0, weight=1)
        left = ttk.Frame(f)
        left.grid(row=0, column=0, sticky="nsew")
        left.columnconfigure(0, weight=1)
        left.rowconfigure(2, weight=1)
        ttk.Label(left, text="核查任务", font=self.heading).grid(row=0, column=0, sticky="w", padx=display.dp(16), pady=display.dp((15, 8)))
        self.count = ttk.Label(left, font=self.small, foreground="#596778")
        self.count.grid(row=0, column=0, sticky="e", padx=display.dp(16), pady=display.dp((15, 8)))
        search = ttk.Frame(left)
        search.grid(row=1, column=0, columnspan=2, sticky="ew", padx=display.dp(16), pady=display.dp((2, 14)))
        search.columnconfigure(1, weight=1)
        ttk.Label(search, text="搜索", foreground="#596778").grid(row=0, column=0)
        self.query = tk.StringVar()
        self.find = ttk.Entry(search, textvariable=self.query, width=10)
        self.find.grid(row=0, column=1, sticky="ew", padx=display.dp(8))
        self.state_filter = tk.StringVar(value="全部状态")
        choices = ["全部状态", "待审核", "待我处理", "待安排", "待查", "待取证", "待返还", "待复核", "暂停/待核"]
        picker = ttk.Combobox(search, values=choices, textvariable=self.state_filter, state="readonly", width=10)
        picker.grid(row=0, column=2)
        ttk.Button(search, text="重置", width=4, command=self.clear_filters).grid(row=0, column=3, padx=display.dp((8, 0)))
        cols = ("site","matter","name","review","state","step","next")
        self.tree = ttk.Treeview(left, columns=cols, displaycolumns=("name","site","review","state"),
                                show="headings", selectmode="browse", height=6, style="Queue.Treeview")
        for c, title, w in zip(("name","site","review","state"), ("主体与事项","核查渠道","拟查审核","核查阶段"), (220,110,86,116)):
            self.tree.heading(c, text=title, anchor="w")
            self.tree.column(c, width=w, minwidth=display.dp(62), stretch=c in ("name","site"))
        self.tree.grid(row=2, column=0, sticky="nsew")
        sc = ttk.Scrollbar(left, command=self.tree.yview)
        sc.grid(row=2, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=sc.set)
        self.tree.tag_configure("stripe", background="#F8FAFD")
        self.tree.bind("<<TreeviewSelect>>", self.on_select)
        self.tree.bind("<Return>", lambda e: self.details.focus_set())
        self.tree.bind("<FocusIn>", lambda e: style_focus(True))
        self.tree.bind("<FocusOut>", lambda e: style_focus(False))
        def style_focus(active):
            ttk.Style(self).configure("Queue.Treeview.Heading", foreground="#2456A6" if active else "#596778")
        self.find.bind("<Down>", self.focus_result)
        self.find.bind("<Escape>", lambda e: self.clear_filters())
        self.root.bind("<Control-f>", self.focus_filter, add="+")
        self.query.trace_add("write", self.filter_queue)
        self.state_filter.trace_add("write", self.filter_queue)
        self.empty = ttk.Label(left, font=self.body, foreground="#596778")
        ttk.Label(left, text="Ctrl+F  搜索主体、编号或事项     ↓  选任务     Enter  看详情",
                  font=self.small, foreground="#596778").grid(row=3, column=0, sticky="w", padx=display.dp(16), pady=display.dp(14))
        from .batch_review_ui import BatchReviewPanel
        self.batch_panel=BatchReviewPanel(f,self)
        self.button(left,"同批拟查范围复核",self.batch_panel.show,"batch_review",row=4,column=0)
        self.buttons["batch_review"].grid_configure(sticky="w",padx=display.dp(16),pady=display.dp((0,10)))
        tk.Frame(f, bg="#D8DFE7", width=1).grid(row=0, column=1, sticky="ns")
        right = ttk.Frame(f)
        right.grid(row=0, column=2, sticky="nsew")
        right.columnconfigure(0, weight=1)
        right.rowconfigure(0, weight=1)
        self.details = tk.Text(right, height=5, width=20, wrap="char", takefocus=True, state="disabled",
                               font=self.body, foreground="#1D2632", background="white", relief="flat",
                               padx=display.dp(18), pady=display.dp(14), spacing3=display.dp(4), highlightthickness=1, highlightbackground="white",
                               highlightcolor="#2456A6", selectbackground="#D6E6FA", selectforeground="#1D2632")
        self.details.grid(row=0, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(right, command=self.details.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        self.details.configure(yscrollcommand=scroll.set)
        self.details.bind("<Escape>", lambda e: self.tree.focus_set())
        self.details.bind("<Tab>", lambda e: self.focus_primary())
        self.details.tag_configure("title", font=display.font("Microsoft YaHei UI", 20, "bold"), spacing1=display.dp(3), spacing3=display.dp(6))
        self.details.tag_configure("longname", font=self.body, spacing1=display.dp(3), spacing3=display.dp(6))
        self.details.tag_configure("caption", font=self.small, foreground="#596778")
        self.details.tag_configure("section", font=self.heading, spacing1=display.dp(13), spacing3=display.dp(7))
        self.details.tag_configure("risk", foreground="#8A4B0F")
        self.details.tag_configure("muted", foreground="#596778")
        self.details.tag_configure("accent", foreground="#2456A6")
        self.details.tag_configure("fact", tabs=("84",), lmargin2=84)
        self.details.tag_configure("mono", font=display.font("Consolas", 13), foreground="#596778")
        tk.Frame(right, bg="#D8DFE7", height=1).grid(row=1, column=0, columnspan=2, sticky="ew")
        box = ttk.Frame(right, padding=display.dp((14,10)))
        box.grid(row=2, column=0, columnspan=2, sticky="ew")
        box.columnconfigure(1, weight=1)
        ttk.Label(box, text="核查渠道", foreground="#596778").grid(row=0,column=0)
        self.site_labels={info["name"]+" | "+key:key for key,info in self.catalog.items()}
        self.site_combo=ttk.Combobox(box,textvariable=self.site_display,values=sorted(self.site_labels),state="readonly",width=12)
        self.site_combo.grid(row=0,column=1,sticky="ew",padx=display.dp(8))
        self.site_combo.bind("<<ComboboxSelected>>",self.on_site_combo)
        self.route_label=tk.StringVar(value="")
        for key, title, fn in (
            ("approve","审核拟查",self.approve), ("add","安排至核查渠道",self.add),
            ("claim","认领",self.claim), ("open_site","本人打开官网",self.open_site),
            ("opened","确认已打开",lambda:self.checkpoint("opened")),
            ("submitted","确认已提交",lambda:self.checkpoint("submitted")),
            ("wait_resume","生成等待 / 故障恢复",self.resume_wait),
            ("refresh_binding","重新绑定新版审核",self.refresh_binding), ("release","释放认领",self.release)):
            self.button(self.commands,title,fn,key,row=len(self.buttons),column=0)
        self.expanded = False
        self.expand = ttk.Button(box, text="审核信息", command=self.toggle_revision)
        self.expand.grid(row=0, column=2)
        self.pause_panel = ttk.Frame(box)
        self.pause_panel.columnconfigure(0,weight=1)
        ttk.Combobox(self.pause_panel,textvariable=self.pause_reason,
                     values=[PAUSE_LABELS[k]+" | "+k for k in PAUSE_OPTIONS],
                     state="readonly",width=12).grid(row=0,column=0,sticky="ew")
        self.button(self.pause_panel,"暂停本站",self.pause,"pause",row=0,column=1)
        actions = ttk.Frame(box)
        actions.grid(row=2, column=0, columnspan=3, sticky="ew", pady=display.dp((10,0)))
        actions.columnconfigure(1,weight=1)
        self.more = self.menu_button(actions,"更多操作",("opened","submitted","open_site",None,"approve","add",
            "claim","release","refresh_binding","wait_resume",None,"manual_public","receipt","technical_review"))
        self.more.grid(row=0,column=0)
        self.more.bind("<Escape>", lambda e: self.tree.focus_set())
        self.primary=tk.Button(actions,bg="#2456A6",fg="white",activebackground="#1B447F",
                               activeforeground="white",font=display.font("Microsoft YaHei UI", 14, "bold"),
                               relief="flat",bd=0,padx=display.dp(13),pady=display.dp(8),highlightcolor="#1B447F",
                               highlightbackground="white",highlightthickness=2,command=self.do_primary)
        self.primary.grid(row=0,column=1,sticky="e")
        self.primary.bind("<Return>",lambda e:self.primary.invoke())
        self.primary.bind("<Escape>",lambda e:self.tree.focus_set())
        self.filter_queue()

    def toggle_revision(self):
        self.expanded = not self.expanded
        self.show_detail()
        if self.expanded:
            self.details.see("end")

    def clear_filters(self):
        self.state_filter.set("全部状态")
        self.query.set("")
        self.find.focus_set()

    def queue_state_display(self, site, job):
        # Display vocabulary only; queue state, permissions and operation
        # predicates remain the original values from the local workflow.
        state=job["state"]
        step=job.get("step")
        if state=="unassigned":return "待安排"
        if state=="ready":return "待查"
        if state=="claimed":
            return "待取证" if step=="submitted" else "待返还" if step=="captured" else "待查"
        if state=="handed_off":return "待复核"
        if state=="blocked":
            reason=(self.view.get("sites",{}).get(site,{}).get("pause") or {}).get("reason")
            return {"login":"需本人登录","captcha":"需本人验证","authority":"需企业授权",
                    "pending_generation":"等待报告","limited":"访问受限","denied":"拒绝访问",
                    "failed":"请求待核"}.get(reason,"暂停待核")
        return STATE_LABELS.get(state,state)

    def matches_state(self, site, j):
        key = self.state_filter.get()
        if key == "待审核":
            return j["review"] == "pending"
        if key in ("待我处理","待交接"):
            return j["state"] == "blocked" and j["review"] == "approved" and (
                self.view.get("sites",{}).get(site,{}).get("pause") or {}).get("reason") in AUTH_REASONS
        if key=="暂停/待核":
            return j["state"] in ("paused","stale") or (j["state"]=="blocked" and (
                self.view.get("sites",{}).get(site,{}).get("pause") or {}).get("reason") not in AUTH_REASONS)
        return (key=="全部状态" or key==self.queue_state_display(site,j)
                or key==STATE_LABELS.get(j["state"],"").split(" · ")[0])


    def focus_filter(self,event):
        if self.tabs.index("current")==0:
            self.find.focus_set()
            self.find.selection_range(0,"end")
            return "break"

    def focus_result(self,event):
        items=self.tree.get_children()
        if items:
            item=next(iter(self.tree.selection()),items[0])
            self.tree.focus_set()
            self.tree.focus(item)
            self.tree.selection_set(item)
            self.tree.see(item)
        return "break"

    def filter_queue(self,*_):
        term=self.query.get().strip().casefold()
        visible=[i for i,(site,j) in self.rows.items()
                 if self.matches_state(site,j) and (not term or term in (" ".join(map(str,self.tree.item(i,"values")))+" "+j["matter"]+" "+j["role"]).casefold())]
        if any(i not in visible for i in self.tree.selection()):
            self.tree.selection_remove(*self.tree.selection())
            self.tree.focus("")
            self.on_select()
        self.tree.set_children("",*visible)
        self.count.configure(text=f"{len(visible)} / {len(self.rows)} 项")
        self.empty.grid_remove()
        if not visible:
            self.empty.configure(text="未打开项目" if not self.p else "暂无任务" if not self.rows else "未找到匹配事项")
            self.empty.grid(row=2,column=0,pady=display.dp((100,0)),sticky="n")
        if not self.tree.selection():
            self.show_detail()

    def focus_primary(self):
        (self.primary if self._target else self.more).focus_set()
        return "break"

    def next_action(self,job,assigned):
        site=self.site.get()
        state=job["state"]
        auth=self.auth_card_state["state"]
        if job["review"]!="approved":
            return ("审核拟查","approve") if job["review"]=="pending" else ("审核状态待核",None)
        if site!=assigned:
            return ("安排至所选渠道","add") if site else ("请选择核查渠道",None)
        if not site:
            return "选择核查渠道","site"
        if state=="stale":
            return "核对新版审核","refresh_binding"
        if state=="handed_off":
            return "前往证据与底稿","evidence"
        if state=="blocked":
            reason=(self.view["sites"].get(assigned,{}).get("pause") or {}).get("reason")
            if reason in ("pending_generation","failed"):
                return "核对原请求并恢复","wait_resume"
            if auth in ("PREPARE_HANDOFF","WAITING_OPERATOR","OPERATOR_REPORTED_PENDING"):
                return "前往待我处理","auth"
            return "本站暂停 · 核对详情",None
        if state=="ready":
            return "认领本项","claim"
        if state=="claimed" and auth=="CLAIMED_MANUAL_ROUTE" and job["step"]=="start" and self.auth_card_state["entry"]:
            return "本人打开官网","open_site"
        if state=="claimed" and job["step"]=="opened" and auth=="CLAIMED_MANUAL_ROUTE":
            return "登记已提交断点","submitted"
        if state=="claimed" and job["step"] in ("submitted","captured"):
            return "查看返还证据 · 勿重复提交","evidence"
        return "按断点核对 · 不自动提交",None

    def do_primary(self):
        # Never dispatch a suggestion rendered for a previous row or site.
        key=self._target
        if not key or self._shown!=self.detail_binding():
            return
        if key in ("auth","evidence"):
            self.tabs.select(1 if key=="auth" else 2)
        elif key=="site":
            self.site_combo.focus_set()
        else:
            self.buttons[key].invoke()

    def detail_binding(self):
        return (self.tree.selection(),self._selection_context,self.site.get(),self.matter.get(),self.run.get())

    def show_detail(self):
        sel = self.tree.selection()
        label, key = "请选择事项", None
        d = self.details
        d.configure(state="normal")
        d.delete("1.0","end")
        def line(value, tag=""):
            d.insert("end", str(value)+"\n", (tag,) if tag else ())
        def fact(title, value, tag=""):
            d.insert("end", title+"\t", ("muted","fact"))
            d.insert("end", str(value)+"\n", ("fact",tag) if tag else ("fact",))
        self.pause_panel.grid_remove()
        active = bool(sel and sel[0] in self.rows and self.rows[sel[0]][1]["matter_id"]==self.matter.get())
        self.expand.configure(state="normal" if active else "disabled", text="收起版本" if self.expanded else "审核版本")
        self.header_context.set("未选择事项")
        if not active:
            line("事项详情", "title")
            line("打开本机项目，或从「项目导入」创建合成演练。" if not self.p else
                 "选择左侧任务，查看核查期间、来源和交接状态。" if self.tree.get_children()
                 else "没有可显示的任务，请检查项目或重置筛选。", "muted")
        else:
            assigned,j = self.rows[sel[0]]
            if assigned!=self.site.get():
                assigned,j=next(((s,x) for s,x in self.rows.values() if (s,x["matter_id"])==(self.site.get(),self.matter.get())),("",j))
            self.header_context.set(f'{j["project_type"]}  /  {j["board"]}')
            a=self.auth_card_state
            label,key=self.next_action(j,assigned)
            same=assigned==self.site.get()
            state=self.queue_state_display(assigned,j) if same else "拟安排渠道"
            reason=(self.view["sites"].get(assigned,{}).get("pause") or {}).get("reason") if same else None
            step=STEP_LABELS.get(j["step"],j["step"]) if same else "未分派"
            role={"issuer":"发行人","director":"董事","supervisor":"监事","executive":"高级管理人员",
                  "subsidiary":"子公司","listed_company":"上市公司"}.get(j["role"], j["role"])
            line(f'当前事项   /   {j["matter_id"]}   ·   {j["matter"]}',"caption")
            line(j["name"],"title" if len(j["name"]) <= 44 else "longname")
            line(f'{role}   ·   {j["subject_id"]}     /     {state}', "risk" if reason or j["state"] in ("blocked","stale") else "accent")
            line("核查范围","section")
            fact("核查期间",f'{j["start_date"]}  至  {j["end_date"]}')
            fact("拟查审核",STATE_LABELS.get(j["review"], j["review"])+"   ·   "+j["project_type"]+"  "+j["board"])
            line("核查渠道与来源","section")
            fact("核查渠道",self.catalog.get(self.site.get(),{}).get("name","未安排"))
            if self.site.get():
                fact("访问条件",self.route_label.get(),"risk")
            fact("预期源",a["origin"] or "待核","accent" if a["origin"] else "risk")
            fact("官方入口",a["entry"] or "未提供")
            line("办理与交接","section")
            fact("当前断点",step+("   ·   "+PAUSE_LABELS.get(reason,reason) if reason else ""),"risk" if reason else "")
            if self.run.get() in self.run_paths:
                handoff = {"WAITING_OPERATOR":"等待本人完成认证", "OPERATOR_REPORTED_PENDING":"本人已报告交还，身份待核",
                           "BLOCKED_PENDING":"当前交接不可用，待核"}.get(a["state"],"已选择，仍须核对原站状态")
                fact("本地交接", handoff)
            elif self.run_paths:
                fact("本地交接",f"有 {len(self.run_paths)} 项，请到本人认证交接页选择","risk")
            if not same:
                line("请先核对目标核查渠道及适用范围。","risk")
            elif j["review"]!="approved":
                line("先核对主体、同名风险、事项及期间，再审核拟查范围。","risk")
            elif reason in ("limited","denied"):
                line("拒绝或限流，保持暂停，不重复提交。","risk")
            elif reason in ("pending_generation","failed"):
                line("请核对原请求状态，确认允许继续后再恢复。","risk")
            elif a["state"] in ("WAITING_OPERATOR","PREPARE_HANDOFF","OPERATOR_REPORTED_PENDING"):
                line(a["detail"].replace("使用下方已有","在待我处理页使用").replace("在下方","在待我处理页").replace("本人打开本地交接页","打开办理页（本人）").replace("生成本地认证页","生成办理页"),"risk")
            elif self.site.get() and a["state"]=="BLOCKED_PENDING":
                line(a["detail"],"risk")
            elif j.get("next"):
                line(j["next"],"muted")
            if same and j["state"]=="claimed" and self.site.get():
                self.pause_panel.grid(row=1,column=0,columnspan=3,sticky="ew",pady=display.dp((6,0)))
            fact("事项登记",f'{j["registrations"]} 件   ·   未登记不代表查无',"muted")
            if self.expanded:
                line("审核版本","section")
                line(j["revision"],"mono")
                if self.run.get() in self.run_paths:
                    line("交接编号","caption")
                    line(self.run.get(),"mono")
        self._target=key
        self._shown=self.detail_binding()
        self.primary.configure(text=label,state="normal" if key else "disabled",
                               background="#2456A6" if key else "#E9F0FC",disabledforeground="#596778")
        d.configure(state="disabled")
        d.yview_moveto(0)

    def field(self,parent,label,var,row,width=48,state="normal",show=None):
        ttk.Label(parent,text=label).grid(row=row,column=0,sticky="w",pady=display.dp(3))
        entry=ttk.Entry(parent,textvariable=var,width=width,state=state,show=show or "")
        entry.grid(row=row,column=1,columnspan=2,sticky="we",pady=display.dp(3))
        return entry

    def guide_section(self, parent, title, row):
        sec=ttk.LabelFrame(parent,text=title,style="Section.TLabelframe")
        sec.grid(row=row,column=0,columnspan=4,sticky="ew",pady=display.dp((9,4)))
        sec.columnconfigure(1,weight=1)
        return sec

    def guide_header(self, f, title, all_var, stage_var, hint_var):
        f.columnconfigure(0,weight=1)
        top=ttk.Frame(f)
        top.grid(row=0,column=0,columnspan=4,sticky="ew",pady=display.dp((0,4)))
        top.columnconfigure(0,weight=1)
        ttk.Label(top,textvariable=stage_var,font=self.heading,foreground="#2456A6").grid(row=0,column=0,sticky="w")
        ttk.Checkbutton(top,text="高级选项 · 全部字段",variable=all_var,
                        command=self.update_guides).grid(row=0,column=1,sticky="e")
        ttk.Label(top,textvariable=hint_var,foreground="#596778",wraplength=display.dp(1040)).grid(
            row=1,column=0,columnspan=2,sticky="ew",pady=display.dp((3,2)))

    def build_auth(self,f):
        self.auth_all=tk.BooleanVar()
        self.auth_stage=tk.StringVar();self.auth_hint=tk.StringVar()
        self.auth_context_line=tk.StringVar(value="先选择一个核查事项")
        self.auth_context_meta=tk.StringVar()
        self.auth_risk=tk.StringVar()
        self._auth_return_view_pin=None
        style=ttk.Style(self)
        style.configure("AuthQuiet.TButton",background="#FFFFFF",foreground="#596778",
                        lightcolor="#FFFFFF",darkcolor="#FFFFFF",bordercolor="#FFFFFF",padding=display.dp((10,6)))
        style.map("AuthQuiet.TButton",bordercolor=[("focus","#2456A6"),("active","#D8DFE7")],
                  background=[("active","#F4F6F8"),("pressed","#E9F0FC")])
        f.columnconfigure(0,weight=1)
        body=ttk.Frame(f,padding=display.dp((20,30,20,10)));body.grid(row=0,column=0,sticky="n")
        body.columnconfigure(0,weight=1,minsize=display.dp(720))
        f.bind("<Configure>",lambda e:body.columnconfigure(0,minsize=max(400,min(720,e.width-52))),add="+")
        top=ttk.Frame(body);top.grid(row=0,column=0,sticky="ew",pady=display.dp((0,16)));top.columnconfigure(0,weight=1)
        ttk.Label(top,textvariable=self.auth_stage,font=display.font("Microsoft YaHei UI", 25, "bold"),
                  wraplength=display.dp(720),foreground="#1D2632").grid(row=0,column=0,sticky="w")
        ttk.Checkbutton(top,text="办理详情 / 高级",variable=self.auth_all,
                        command=self.update_guides).grid(row=0,column=1,sticky="ne",padx=display.dp((18,0)))
        ttk.Label(top,textvariable=self.auth_hint,foreground="#596778",wraplength=display.dp(760)).grid(
            row=1,column=0,columnspan=2,sticky="w",pady=display.dp((7,0)))

        card=ttk.Frame(body);card.grid(row=1,column=0,sticky="ew",pady=display.dp((0,12)))
        card.columnconfigure(0,weight=1)
        ttk.Label(card,textvariable=self.auth_context_line,font=display.font("Microsoft YaHei UI", 16),
                  wraplength=display.dp(710)).grid(row=0,column=0,sticky="w")
        ttk.Label(card,textvariable=self.auth_context_meta,foreground="#596778",wraplength=display.dp(710)).grid(row=1,column=0,sticky="w",pady=display.dp((4,0)))
        self.auth_card_origin=tk.StringVar(value="未选择")
        self.auth_card_entry=tk.StringVar(value="")
        self.auth_card_detail=tk.StringVar(value="请先选择并审核事项；网站凭据只由本人在原站处理。")
        ttk.Label(card,textvariable=self.auth_card_origin,foreground="#596778",wraplength=display.dp(710)).grid(row=2,column=0,sticky="w",pady=display.dp((6,0)))
        ttk.Separator(card,orient="horizontal").grid(row=3,column=0,sticky="ew",pady=display.dp((12,0)))
        ttk.Label(body,textvariable=self.auth_risk,foreground="#8A4B0F",wraplength=display.dp(760)).grid(row=2,column=0,sticky="w",pady=display.dp((0,14)))

        prep=ttk.Frame(body);prep.grid(row=3,column=0,sticky="ew",pady=display.dp((0,12)));prep.columnconfigure(1,weight=1)
        ttk.Label(prep,text="核对办理信息",font=self.heading).grid(row=0,column=0,columnspan=4,sticky="w",pady=display.dp((0,6)))
        self.field(prep,"查询类别",self.category,1,width=30)
        details=ttk.Frame(prep); details.grid(row=2,column=0,columnspan=4,sticky="ew")
        details.columnconfigure(1,weight=1)
        self.field(details,"统一社会信用代码（企业）",self.uscc,0,width=28)
        ttk.Label(details,text="代码独立来源（企业）").grid(row=1,column=0,sticky="w")
        identity_labels={"官方登记信息":"official_register","营业执照":"business_license","已核对项目记录":"reviewed_project_record"}
        identity_display=tk.StringVar()
        def sync_identity(*_):
            identity_display.set(next((label for label,key in identity_labels.items()
                                       if key==self.identity_source.get()),"来源待核"))
        self.identity_source.trace_add("write",sync_identity);sync_identity()
        identity_box=ttk.Combobox(details,textvariable=identity_display,values=list(identity_labels),state="readonly",width=20)
        identity_box.grid(row=1,column=1,sticky="w",pady=display.dp(3))
        identity_box.bind("<<ComboboxSelected>>",lambda e:self.identity_source.set(identity_labels[identity_display.get()]))
        self.auth_company_fields=details
        timing=ttk.Frame(prep);timing.grid(row=3,column=0,columnspan=4,sticky="ew")
        timing.columnconfigure(1,weight=1)
        self.field(timing,"一次性交接有效秒数 30–1800",self.ttl,0,18)
        self.auth_timing_fields=timing
        ttk.Checkbutton(prep,text="已独立审核主体、事项、期间、代码及本人正常访问的权限，明确同意该任务交接",
                        variable=self.consent).grid(row=4,column=0,columnspan=4,sticky="w",pady=display.dp((8,6)))
        row=ttk.Frame(prep);row.grid(row=5,column=0,columnspan=4,sticky="w")
        self.button(row,"生成办理页",self.prepare,"prepare",row=0,column=0).configure(style="Action.TButton")
        self.button(row,"恢复未完成办理",self.recover,"recover",row=0,column=1).configure(style="AuthQuiet.TButton")
        self.auth_prepare_panel=prep

        runs=ttk.Frame(body);runs.grid(row=4,column=0,sticky="ew",pady=display.dp((0,12)));runs.columnconfigure(1,weight=1)
        self.auth_run_label=ttk.Label(runs,text="选择办理记录")
        self.auth_run_label.grid(row=0,column=0,sticky="w")
        self.run_combo=ttk.Combobox(runs,textvariable=self.run,state="readonly",width=33)
        self.run_combo.grid(row=0,column=1,columnspan=2,sticky="w",padx=display.dp(6))
        self.run_combo.bind("<<ComboboxSelected>>",self.on_run)
        self.auth_run_summary=tk.StringVar()
        self.auth_run_note=ttk.Label(runs,textvariable=self.auth_run_summary,wraplength=display.dp(760),foreground="#596778")
        self.auth_run_note.grid(row=1,column=0,columnspan=4,sticky="w",pady=display.dp(3))
        self.auth_run_raw=ttk.Label(runs,textvariable=self.run_view,wraplength=display.dp(760),foreground="#596778")
        self.auth_run_raw.grid(row=2,column=0,columnspan=4,sticky="w",pady=display.dp(3))
        actions=ttk.Frame(runs);actions.grid(row=3,column=0,columnspan=4,sticky="w")
        self.button(actions,"打开办理页（含官网入口）",self.open_auth_page,"open_local",row=0,column=0).configure(style="Action.TButton")
        self.auth_show_return=ttk.Button(actions,text="我已办理，继续",command=lambda:self.action(self.show_auth_return))
        self.auth_show_return.grid(row=0,column=1,sticky="w",padx=display.dp((8,0)))
        self.auth_open_actions=actions
        admin=ttk.Frame(runs);admin.grid(row=4,column=0,columnspan=4,sticky="w",pady=display.dp((5,0)))
        self.button(admin,"取消待办理记录",self.cancel,"cancel",row=0,column=0).configure(style="AuthQuiet.TButton")
        self.button(admin,"刷新办理记录",self.refresh_runs,"refresh_runs",row=0,column=1).configure(style="AuthQuiet.TButton")
        self.auth_admin_actions=admin
        self.auth_run_panel=runs

        ret=ttk.Frame(body);ret.grid(row=5,column=0,sticky="ew",pady=display.dp((0,12)));ret.columnconfigure(1,weight=1)
        ttk.Label(ret,text="核对已完成的办理",font=self.heading).grid(row=0,column=0,columnspan=4,sticky="w",pady=display.dp((0,8)))
        self.field(ret,"官网地址（精确来源）",self.origin,1,width=40)
        self.field(ret,"本地办理确认字符串（非验证码）",self.token,2,40,show="*")
        ttk.Checkbutton(ret,text="本人已在官网完成实际办理，并核对主体及本项任务（非程序验证登录）",
                        variable=self.confirm_return).grid(row=3,column=0,columnspan=4,sticky="w",pady=display.dp((10,5)))
        self.button(ret,"本人已办理 · 继续本项",self.resume,"resume",row=4,column=0).configure(style="Action.TButton")
        self.auth_return_panel=ret

        nav=ttk.Frame(body);nav.grid(row=6,column=0,sticky="w",pady=display.dp((2,8)))
        self.auth_back=ttk.Button(nav,text="返回核查清单",style="AuthQuiet.TButton",command=lambda:self.navigate(0))
        self.auth_back.grid(row=0,column=1,sticky="w",padx=display.dp((12,0)))
        self.auth_to_evidence=ttk.Button(nav,text="前往证据与底稿",command=lambda:self.navigate(2))
        self.auth_to_evidence.grid(row=0,column=0,sticky="w")
        self._auth_continue_pin=None;self._auth_continue_rendered=None
        self.auth_next=ttk.Button(nav,text="认领本项",style="Action.TButton",command=lambda:self.action(self.auth_next_action))
        self.auth_next.grid(row=0,column=0,sticky="w");self.auth_next.grid_remove()

        advanced=ttk.Frame(body);advanced.grid(row=7,column=0,sticky="ew",pady=display.dp((10,0)))
        advanced.columnconfigure(1,weight=1)
        ttk.Separator(advanced,orient="horizontal").grid(row=0,column=0,columnspan=2,sticky="ew",pady=display.dp((0,10)))
        ttk.Label(advanced,text="办理来源与详细说明",font=self.heading).grid(row=1,column=0,columnspan=2,sticky="w",pady=display.dp((0,8)))
        self.auth_url_label=ttk.Label(advanced,text="官网入口（仅供核对）")
        self.auth_url_label.grid(row=2,column=0,sticky="w")
        self.auth_card_url=ttk.Entry(advanced,textvariable=self.auth_card_entry,state="readonly",width=48)
        self.auth_card_url.grid(row=2,column=1,sticky="ew",padx=display.dp((8,0)),pady=display.dp(3))
        ttk.Label(advanced,textvariable=self.auth_card_detail,foreground="#8A4B0F",wraplength=display.dp(760)).grid(row=3,column=0,columnspan=2,sticky="w",pady=display.dp((6,0)))
        self.auth_details_panel=advanced
        self.refresh_auth_card()

    def show_auth_return(self):
        # Presentation only. A user may already have the original site open.
        binding=self.auth_continue_binding()
        self.require(binding and self.auth_card_state.get("state")=="WAITING_OPERATOR",
                     "当前办理记录已变化，请先核对事项")
        self._auth_return_view_pin=binding
        self.update_guides()

    def open_auth_page(self):
        # The original command validates the binding and opens LOCAL handoff.
        # Showing the form afterward is not an assertion of browser success.
        self.open_local()
        self.show_auth_return()

    def build_evidence(self,f):
        self.evidence_all=tk.BooleanVar()
        self.evidence_stage=tk.StringVar()
        self.evidence_hint=tk.StringVar()
        self.guide_header(f,"证据与底稿",self.evidence_all,self.evidence_stage,self.evidence_hint)
        summary=self.guide_section(f,"当前事项与交接",1)
        ttk.Label(summary,textvariable=self.selection,wraplength=display.dp(1040)).grid(row=0,column=0,columnspan=4,sticky="w")
        self.evidence_run_summary=tk.StringVar()
        ttk.Label(summary,textvariable=self.evidence_run_summary,foreground="#174b6a",wraplength=display.dp(1040)).grid(row=1,column=0,columnspan=4,sticky="ew",pady=display.dp(3))
        self.evidence_run_raw=ttk.Label(summary,textvariable=self.run_view,foreground="#596778",wraplength=display.dp(1040))
        self.evidence_run_raw.grid(row=3,column=0,columnspan=4,sticky="ew",pady=display.dp(3))
        nav=ttk.Frame(summary);nav.grid(row=2,column=0,columnspan=4,sticky="w")
        self.evidence_to_auth=ttk.Button(nav,text="去待我处理",command=lambda:self.navigate(1))
        self.evidence_to_auth.grid(row=0,column=0,padx=display.dp((0,8)))
        self.evidence_to_queue=ttk.Button(nav,text="返回核查清单核对状态",command=lambda:self.navigate(0))
        self.evidence_to_queue.grid(row=0,column=1)

        capture=self.guide_section(f,"1  整理本次查询材料",2)
        ttk.Label(capture,text="选择本次查询原件，并记录实际发现的内容；不能以预期结果代替原件。",
                  wraplength=display.dp(1030)).grid(row=0,column=0,columnspan=4,sticky="w",pady=display.dp((0,4)))
        intake=self.button(capture,"添加查询材料",self.open_intake,"intake",row=1,column=0)
        intake.configure(style="Action.TButton")
        if importlib.util.find_spec("lztcore.intake") is None:
            intake.configure(state="disabled")
            ttk.Label(capture,text="录入组件未安装；可从下方选择已有材料清单",foreground="#8A4B0F").grid(row=1,column=1,sticky="w")
        self.evidence_demo=self.button(capture,"生成两页合成证据（仅演练）",self.demo_evidence,"demo_evidence",row=1,column=2)
        self.evidence_capture_panel=capture

        select=self.guide_section(f,"2  选择本次材料清单",3)
        ttk.Label(select,text="本次办理生成的材料清单").grid(row=0,column=0,sticky="w")
        self.bundles=ttk.Combobox(select,textvariable=self.bundle,state="readonly",width=34)
        self.bundles.grid(row=0,column=1,columnspan=2,sticky="ew",padx=display.dp(6))
        self.bundles.bind("<<ComboboxSelected>>",self.select_bundle)
        self.button(select,"刷新清单列表",self.refresh_bundles,"refresh_bundles",row=0,column=3)
        advanced_path=ttk.Frame(select);advanced_path.grid(row=1,column=0,columnspan=4,sticky="ew")
        advanced_path.columnconfigure(1,weight=1)
        self.field(advanced_path,"result.json 清单路径",self.manifest,0,width=36)
        self.evidence_path_fields=advanced_path
        self.evidence_chosen=tk.StringVar()
        ttk.Label(select,textvariable=self.evidence_chosen,foreground="#596778").grid(row=2,column=0,columnspan=3,sticky="w")
        self.button(select,"选择其他本机清单",self.choose_manifest,"choose_manifest",row=2,column=3)
        self.evidence_select_panel=select

        confirm=self.guide_section(f,"3  核对材料及范围，提交复核",4)
        ttk.Checkbutton(confirm,text="本人已核对真实查询主体、期间、类别、同次原始证据与页数；不推定真实性或查无",
                        variable=self.confirm_evidence).grid(row=0,column=0,columnspan=4,sticky="w",pady=display.dp(3))
        self.button(confirm,"确认材料并提交复核",self.accept,"accept",row=1,column=0).configure(style="Action.TButton")
        self.evidence_confirm_panel=confirm

        audit=self.guide_section(f,"现有归档复核",5)
        self.button(audit,"复核归档摘要",self.audit,"audit",row=0,column=0)
        self.evidence_audit_panel=audit
        ttk.Label(f,text="交还成功仍为待人工复核。扫描 PDF（本版不含OCR）、文件内容、报告名称、主体与领域、法规适用及实际执行时间须人工确认。",
                  foreground="#8A4B0F",wraplength=display.dp(1030)).grid(row=6,column=0,columnspan=4,sticky="ew",pady=display.dp((8,4)))

        receipt=self.guide_section(f,"高级 · 单篇公开文件",7)
        ttk.Label(receipt,text="对已核准单篇公开文件独立录入原件及回执；不改变核查清单状态，仅形成待人工复核候选。",
                  wraplength=display.dp(1000)).grid(row=0,column=0,columnspan=4,sticky="w",pady=display.dp((0,4)))
        self.button(receipt,"录入单篇公开文件",self.open_receipt,"receipt",row=1,column=0)
        self.manifest.trace_add("write",lambda *_:self.update_guides())

    def update_guides(self):
        """Present only the relevant controls by default; this neither evaluates
        authority nor changes a workflow field. The original commands and
        operation-specific gates are unchanged, including in full-fields mode.
        """
        if not hasattr(self,"auth_return_panel"):
            return
        state=self.auth_card_state.get("state","NO_SELECTION")
        has_run=self.run.get() in self.run_paths
        group=self.view.get("sites",{}).get(self.site.get(),{})
        job=next((x for x in group.get("jobs",[]) if x.get("matter_id")==self.matter.get()),{})
        step=job.get("step")
        returned=state=="OPERATOR_REPORTED_PENDING" and has_run
        reported_clear=returned and bool(job) and group.get("pause") is None
        waiting=state=="WAITING_OPERATOR" and has_run
        def show(widget, visible):
            if visible:widget.grid()
            else:widget.grid_remove()

        full=self.auth_all.get()
        reason=self.auth_card_state.get("reason")
        reason_labels={"login":"官网登录","captcha":"官网验证码","authority":"企业授权"}
        reason_label=reason_labels.get(reason,"官网办理")
        if job:
            self.auth_context_line.set(job.get("name",""))
            self.auth_context_meta.set(f'{job.get("matter","")}  ·  {job.get("start_date","")} 至 {job.get("end_date","")}')
        else:
            self.auth_context_line.set(self.selection.get() if self.matter.get() else "先选择一个核查事项")
            self.auth_context_meta.set("")
        return_open=(waiting and self._auth_return_view_pin is not None and
                     self._auth_return_view_pin==self.auth_continue_binding())
        return_form=return_open or (returned and not reported_clear)
        if state=="PREPARE_HANDOFF":
            phase=f"需要你处理：{reason_label}"
            hint="先核对本项资料及本人权限，再生成办理页。"
        elif waiting:
            phase="核对办理情况" if return_open else f"需要你处理：{reason_label}"
            hint=("办完后核对官网来源，填本地确认串并明确确认。" if return_open else
                  "请先打开本人办理页，按官网要求操作；完成后回来确认。")
        elif returned and not reported_clear:
            phase="本人已报告，需核对原办理"
            hint="核对本次来源与原暂停状态，再确认恢复；不要重复提交。"
        elif reported_clear:
            phase="本人已交还，继续本项"
            hint="按已发生的请求办理下一步；不要重复查询。"
        elif state=="CLAIMED_MANUAL_ROUTE":
            phase="本项可在核查清单处理"
            hint="不需新建办理记录。按原请求状态继续。"
        else:
            phase="暂无可继续的办理"
            hint="请先核对核查事项、渠道和本人权限；如需恢复旧记录，展开办理详情。"
        self.auth_stage.set(phase);self.auth_hint.set(hint)
        risk=("须实际具备企业法人或经办授权，个人账号不当然有权。" if reason=="authority" else
              "账号、密码和验证码只在官网处理；无权限或被拒绝、限流时停止。")
        if returned:risk="本人报告交还不等于程序核实登录、授权或查询结果。"
        if state=="BLOCKED_PENDING":risk="当前办理条件未通过核对，请保持停止，不要重复请求。"
        self.auth_risk.set(risk)
        self.auth_run_summary.set("已选择同一事项的办理记录；仍须核对实际情况。" if has_run else
                                  "请选择适用的办理记录。")
        show(self.auth_details_panel,full)
        show(self.auth_url_label,full)
        show(self.auth_card_url,full)
        show(self.auth_prepare_panel,full or state=="PREPARE_HANDOFF")
        show(self.auth_company_fields,full or self.site.get()!="demo")
        show(self.auth_timing_fields,full)
        pick=full or len(self.run_paths)>1 or not has_run and bool(self.run_paths)
        show(self.auth_run_panel,full or waiting or pick)
        show(self.auth_run_label,pick);show(self.run_combo,pick);show(self.auth_run_note,pick)
        show(self.auth_run_raw,full)
        show(self.auth_open_actions,full or waiting)
        show(self.auth_admin_actions,full or waiting)
        show(self.auth_show_return,waiting and not return_open)
        show(self.auth_return_panel,full or return_form)
        self.buttons["open_local"].configure(text="重新打开办理页" if return_open else "打开办理页（含官网入口）",
                                               style="AuthQuiet.TButton" if return_open or not waiting else "Action.TButton")
        self.buttons["resume"].configure(style="Action.TButton" if return_form else "TButton")
        self.buttons["prepare"].configure(style="Action.TButton" if state=="PREPARE_HANDOFF" else "TButton")
        next_action=self.auth_next_candidate(group,job) if reported_clear else None
        self._auth_continue_rendered=next_action
        self.auth_next.configure(state="normal" if next_action else "disabled")
        if next_action:
            self.auth_stage.set("本人已交还，认领本项" if next_action[1]=="claim" else "本人已交还，核对查询提交")
            self.auth_next.configure(text="认领本项" if next_action[1]=="claim" else "登记已提交断点")
            self.auth_hint.set("认领同一事项后继续，不自动查询。" if next_action[1]=="claim" else
                               "若本人实际提交过同一请求，可明确登记；不会替您提交。")
        show(self.auth_next,bool(next_action))
        self.auth_to_evidence.grid_configure(column=2 if next_action else 0)
        evidence_ready=reported_clear and step in ("submitted","captured","handed_off")
        show(self.auth_to_evidence,full or evidence_ready)
        self.auth_to_evidence.configure(style="Action.TButton" if evidence_ready and not next_action else "TButton")
        primary_exists=bool(next_action) or waiting or return_form or state=="PREPARE_HANDOFF" or evidence_ready
        self.auth_back.configure(style="AuthQuiet.TButton" if primary_exists else "Action.TButton")

        if not hasattr(self,"evidence_audit_panel"):
            return
        full=self.evidence_all.get()
        collecting=reported_clear and (step in ("submitted","captured") or self.site.get()=="demo" and step=="opened")
        archived=reported_clear and step=="handed_off"
        if archived:
            phase="待人工复核 · 本机已登记材料"
            hint="可复核现有归档摘要；这不代表实际登录、来源或法律结论已核实。"
        elif collecting and self.manifest.get():
            phase="步骤 3 / 3 · 已选清单，等待本人核实"
            hint="请明确核对真实材料与范围，再使用原有交还操作。"
        elif collecting:
            phase="步骤 1–2 / 3 · 整理本次查询材料"
            hint="选择本次查询的原件及材料清单，再明确核对并提交复核。"
        elif reported_clear:
            phase="先核对同一事项的原请求断点"
            hint="回到核查清单确认实际提交，不要重复请求；随后整理证据与底稿。"
        else:
            phase="先确认本次核查的办理情况"
            hint="先到待我处理核对授权和本人办理情况。单篇公开文件可从下方高级入口独立录入。"
        self.evidence_stage.set(phase);self.evidence_hint.set(hint)
        self.evidence_run_summary.set("本人已报告办理完成（不代表官网结果已核实）。" if reported_clear else
                                      "等待核对同一事项的本人办理状态。" if has_run else
                                      "尚未选择同一事项的办理记录。")
        self.evidence_chosen.set("已选择本机材料清单；仍须核对同次原件及范围。" if self.manifest.get() else
                                 "尚未选择材料清单。")
        show(self.evidence_run_raw,full)
        show(self.evidence_to_auth,full or not reported_clear)
        show(self.evidence_to_queue,full or not collecting and not archived)
        show(self.evidence_capture_panel,full or collecting)
        show(self.evidence_demo,full or self.site.get()=="demo")
        show(self.evidence_select_panel,full or collecting)
        show(self.evidence_path_fields,full)
        show(self.evidence_confirm_panel,full or collecting and bool(self.manifest.get()))
        show(self.evidence_audit_panel,full or archived)

    def auth_continue_binding(self):
        """In-memory selection identity; no authority or network assertion."""
        if self.p is None or self._selection_context is None:return None
        context=self._selection_context
        if context[:3]!=(self.p,self.site.get(),self.matter.get()):return None
        run=self.run.get()
        if not run or run not in self.run_paths:return None
        return (*context,run)

    def auth_next_candidate(self,group,job):
        """Render only a continuation that follows the fresh explicit return."""
        pin=getattr(self,"_auth_continue_pin",None)
        if not pin or self.auth_continue_binding()!=pin[:5]:return None
        if (group.get("pause") or self.auth_card_state.get("state")!="OPERATOR_REPORTED_PENDING"
            or job.get("review")!="approved" or job.get("revision")!=pin[3]
            or job.get("bound_revision")!=pin[3] or job.get("step")!="opened"):
            return None
        if job.get("state")=="ready" and not job.get("claim_id"):
            return (pin,"claim",None)
        if job.get("state")=="claimed" and job.get("claim_id"):
            return (pin,"submitted",job["claim_id"])
        return None

    def auth_next_action(self):
        """Execute only an explicit rendered operation on the fresh exact return.
        All real changes remain in the original claim/checkpoint methods.
        """
        rendered=self._auth_continue_rendered
        def validate():
            try:
                self.require(self.tabs.index("current")==1 and rendered is not None and
                             self.auth_continue_binding()==rendered[0][:5],
                             "办理事项已变化")
                p,run=self.get_run()
                _,meta,_,group,job,handoff=bridge.load(p,run)
                live_pin=(*self.auth_continue_binding(),meta["pause_id"],meta["origin"],meta["expected_sha256"])
                history=bridge.q(p,"history")["events"]
                last_pause=next((e for e in reversed(history) if e.get("action")=="pause" and e.get("site")==meta["site"]),None)
                received=any(e.get("action")=="resume" and e.get("site")==meta["site"] and
                             e.get("pause_id")==meta["pause_id"] for e in history)
                # An older returned run may still be visible for audit; never
                # use it for this continuation after a different site pause.
                self.require(live_pin==rendered[0] and handoff["state"]=="RETURNED"
                             and last_pause is not None and last_pause.get("event_id")==meta["pause_id"]
                             and last_pause.get("matter_id")==self.matter.get() and received
                             and not group.get("pause"),
                             "交接来源、版本或断点已变化")
                from .manual_auth_card import current
                self.require(current(p,self.site.get(),self.matter.get(),run)["state"]=="OPERATOR_REPORTED_PENDING"
                             and self.auth_next_candidate(group,job)==rendered,
                             "当前认领或提交断点已变化")
            except Exception:
                self._auth_continue_pin=None;self._auth_continue_rendered=None
                self.auth_next.configure(state="disabled");self.auth_next.grid_remove()
                raise ValueError("交接来源、事项、版本或断点已变化；请回核查清单重新核对，未执行。") from None
        validate()
        if rendered[1]=="claim":
            self.claim()  # Original explicit queue claim, not an automatic query.
        elif rendered[1]=="submitted":
            # Require the original separate actual-submission dialog. Repeat
            # the same binding check AFTER the operator answers the modal.
            self.checkpoint("submitted",guard=validate)

    def open_receipt(self):
        old=getattr(self,"receipt_window",None)
        if old is not None and old.window.winfo_exists():old.window.destroy()
        self.receipt_window=ReceiptWindow(self)

    def build_mcp(self,f):
        f.columnconfigure(1,weight=1)
        sdk=importlib.util.find_spec("mcp") is not None
        ttk.Label(f,text="可选只读 MCP · 默认不启动 · 供应商账号由操作者自己的授权 Host 管理",
                  foreground="#9c3f22",wraplength=display.dp(1040)).grid(row=0,column=0,columnspan=3,sticky="w",pady=display.dp(4))
        ttk.Label(f,text="本机 SDK " + ("可见（仍须自行验证兼容）" if sdk else "未安装；不影响核心工具") +
                  "。公共目录只读；如需项目状态，仅明确授权事项 ID。请勿把客户、凭证或候选文件发送给未获授权的 Host。",
                  wraplength=display.dp(1040)).grid(row=1,column=0,columnspan=3,sticky="w",pady=display.dp(4))
        self.button(f,"查看公开目录与配置示例",self.mcp_public,"mcp_public",row=2,column=0)
        self.button(f,"生成选中事项只读白名单示例",self.mcp_whitelist,"mcp_whitelist",row=2,column=1)
        textbox=ttk.Frame(f);textbox.grid(row=3,column=0,columnspan=3,sticky="nsew")
        textbox.columnconfigure(0,weight=1);textbox.rowconfigure(0,weight=1)
        # Separate scrolling for all normalized candidates (not just first page).
        self.mcp_text=tk.Text(textbox,width=70,height=12,wrap="word",state="disabled", font=display.font("Consolas", 13), bg="#F8FAFD", fg="#1D2632", relief="flat", padx=display.dp(10), pady=display.dp(8))
        self.mcp_text.grid(row=0,column=0,sticky="nsew")
        mcp_scroll=ttk.Scrollbar(textbox,orient="vertical",command=self.mcp_text.yview)
        mcp_scroll.grid(row=0,column=1,sticky="ns");self.mcp_text.configure(yscrollcommand=mcp_scroll.set)
        f.rowconfigure(3,weight=1)
        ttk.Separator(f).grid(row=4,column=0,columnspan=3,sticky="we",pady=display.dp(6))
        ttk.Label(f,textvariable=self.selection,wraplength=display.dp(1040)).grid(row=5,column=0,columnspan=3,sticky="w")
        ttk.Label(f,text="商业检索由你自己的授权 Host 执行。仅本机选取项目根目录的规范 JSON；不支持直接读取供应商原始文件或账户信息。",
                  wraplength=display.dp(1040)).grid(row=6,column=0,columnspan=3,sticky="w")
        self.button(f,"选择已核请求 JSON 并准备候选",self.mcp_prepare,"mcp_prepare",row=7,column=0)
        self.field(f,"商业绑定 ID（32位）",self.mcp_binding,8,40)
        self.button(f,"选择本机规范响应并预览",self.mcp_ingest,"mcp_ingest",row=9,column=0)
        commit=self.button(f,"确认当前预览并导入候选",self.mcp_commit,"mcp_commit",row=9,column=1)
        commit.configure(state="disabled", style="Action.TButton")
        ttk.Label(f,textvariable=self.mcp_status,wraplength=display.dp(1040),foreground="#174b6a").grid(row=10,column=0,columnspan=3,sticky="w")
        ttk.Label(f,text="任何商业候选独立保存，不登记为官方证据、不推进队列、不认定查无或法律结论。字段格式见 docs/guide/mcp.md。",
                  wraplength=display.dp(1040),foreground="#9c3f22").grid(row=11,column=0,columnspan=3,sticky="w",pady=display.dp(6))

    def mcp_clear_preview(self):
        self._commercial_preview=None
        if "mcp_commit" in self.buttons:self.buttons["mcp_commit"].configure(state="disabled")

    def mcp_selection_changed(self,*_):
        if self._commercial_preview is not None:
            p,binding,matter,_,_=self._commercial_preview
            if self.p!=p or self.mcp_binding.get()!=binding or self.matter.get()!=matter:
                self.mcp_display({});self.mcp_status.set("所选项目、事项或绑定已改变，请重新预览规范响应。")

    def mcp_display(self,data):
        previous=self._commercial_preview is not None
        self.mcp_clear_preview()
        if previous:self.mcp_status.set("此前商业预览已清除；如需导入请重新选择规范响应。")
        self.mcp_text.configure(state="normal")
        self.mcp_text.delete("1.0","end")
        self.mcp_text.insert("1.0",json.dumps(data,ensure_ascii=False,indent=2))
        self.mcp_text.configure(state="disabled")

    def mcp_public(self):
        from . import mcp_adapter
        self.mcp_display({"instructions":runtime_process.mcp_host_hint()+"示例不执行、无外发",
                          "host_example":runtime_process.mcp_host_example(),
                          "public_catalog":mcp_adapter.site_catalog()})

    def mcp_whitelist(self):
        from . import mcp_adapter
        p,site,matter=self.selected()
        mcp_adapter.task(mcp_adapter.project(p.parent,p.name),matter)
        if not messagebox.askyesno("事项白名单示例","仅生成本机示例，不会启动或写入 Host。可信 Host 如被启动，可读取此事项审核/队列/材料数量（包括项目位置配置）；请确认允许。"):
            return
        self.mcp_display({"instructions":"本机示例；路径和事项 ID 可能敏感。"+runtime_process.mcp_host_hint()+"仅自行配置已授权可信 Host；本产品不会启动它。",
                          "host_example":runtime_process.mcp_host_example("--root",str(p.parent),"--project",p.name,"--allow-matter",matter)})

    def mcp_file(self,title):
        from . import mcp_adapter
        p=self.root_path()
        chosen=filedialog.askopenfilename(title=title,initialdir=p,filetypes=[("JSON","*.json")])
        if not chosen:return None
        f=mcp_adapter.path_check(Path(chosen))
        self.require(f.parent==p and re.fullmatch(r"[A-Za-z0-9_-]{1,64}\.json",f.name),"请选择当前项目根目录内英文名 JSON 文件")
        return f.name

    def mcp_prepare(self):
        self.mcp_display({})
        p,site,matter=self.selected()
        request=self.mcp_file("选择已审核的商业请求配置 JSON")
        if not request:return
        if not messagebox.askyesno("准备商业候选","仅在本机绑定拟查已审核企业与用户确定的商业检索范围；不启动 MCP、不发送文件。已人工确认客户许可与配置？"):
            return
        r=self.invoke("mcp","prepare-commercial","--root",p.parent,"--project",p.name,"--matter",matter,"--request",request,"--confirm")
        if not r.code:
            self.mcp_binding.set(r.data["binding_id"])
            self.mcp_status.set("本机绑定已创建；尚未查询。请按 docs/guide/mcp.md 由自己的可信 Host 授权检索。")
        else:self.mcp_status.set("请求未通过："+r.detail)

    def mcp_ingest(self):
        self.mcp_display({})
        p,site,matter=self.selected()
        binding=self.mcp_binding.get()
        self.require(re.fullmatch(r"[0-9a-f]{32}",binding),"请输入准备步骤中的绑定 ID")
        response=self.mcp_file("选择已规范化商业查询响应 JSON")
        if not response:return
        r=self.invoke("mcp","preview-commercial","--root",p.parent,"--project",p.name,"--matter",matter,"--binding",binding,"--response",response)
        if r.code:
            self.mcp_status.set("预览未通过："+r.detail);return
        data=r.data
        self.require(data.get("state")=="PREVIEW_ONLY_NOT_IMPORTED" and data.get("matter_id")==matter
                     and data.get("binding_id")==binding and data.get("verified") is False
                     and re.fullmatch(r"[0-9a-f]{64}",data.get("preview_digest","")),
                     "本次预览绑定未确认")
        self.mcp_display(data)
        self._commercial_preview=(p,binding,matter,response,data["preview_digest"])
        self.buttons["mcp_commit"].configure(state="normal")
        self.mcp_status.set("仅本机预览，尚未保存候选。请滚动核对供应商、主体/事项、期间、版本、来源和全部记录后另行确认。")

    def mcp_commit(self):
        self.require(self._commercial_preview is not None,"请先预览本次输入")
        p,binding,matter,response,digest=self._commercial_preview
        current,site,current_matter=self.selected()
        self.require((current,current_matter,self.mcp_binding.get())==(p,matter,binding),"项目、事项或绑定已改变，请重新预览")
        if not messagebox.askyesno("确认已预览的商业线索",
              "确认已核对本次完整预览、商业检索授权、主体/期间/来源与记录，无无关字段或凭证？仅保存在本地待人工复核，不登记官方证据、不推进队列、不作查无。",default="no"):
            return
        # Every confirmation consumes the preview. The importer revalidates and pins bytes.
        self.mcp_display({})
        r=self.invoke("mcp","ingest-commercial","--root",p.parent,"--project",p.name,"--matter",matter,"--binding",binding,"--response",response,"--preview-digest",digest,"--confirm")
        if not r.code:
            self.mcp_display(r.data)
            self.mcp_status.set(f"商业候选已单独保存 {r.data['record_count']} 条（{r.data['query_state']}），待人工复核；未登记官方证据。")
        else:self.mcp_status.set("导入未通过："+r.detail+"；请重新预览。")

    def action(self,fn):
        try:
            fn()
        except Exception as exc:
            # Do not display exception details which could contain local codes.
            self.status.set("操作未完成："+ (str(exc) if isinstance(exc,(ValueError,RuntimeError)) else type(exc).__name__))

    def cli(self,*args,stdin=None,timeout=40):
        # Real CLI entry; stdout JSON. No shell, no credentials logged, no command echo.
        proc=subprocess.run(runtime_process.cli_command(*args),
                            capture_output=True,encoding="utf8",errors="replace",input=stdin,
                            timeout=timeout,**runtime_process.process_options())
        try:
            data=json.loads(proc.stdout) if proc.stdout else {}
        except ValueError:
            data={}
        detail=data.get("error") or (proc.stderr.strip()[:240] if proc.returncode else "")
        return Reply(proc.returncode,data,detail)

    def invoke(self,*args,stdin=None,timeout=40):
        result=self.cli(*args,stdin=stdin,timeout=timeout)
        if result.code:
            self.status.set("待处理/拒绝（退出"+str(result.code)+"）："+(result.detail or result.data.get("state","请核对")))
        return result

    def require(self,ok,msg):
        if not ok: raise ValueError(msg)

    def root_path(self):
        self.require(self.p is not None,"尚未选择项目")
        return self.p

    def choose_project(self):
        p=filedialog.askdirectory(title="选择已有本机项目")
        if p:self.open_project(Path(p))

    def open_project(self,p):
        from . import quick_import,quick_import_ui
        if (Path(p)/quick_import.FILE).is_file():
            try:
                self.matrix_window=quick_import_ui.open_project(self.root,p)
            except (ValueError,OSError,quick_import.core.InputError) as exc:
                self.require(False,"无法打开核查清单："+str(exc))
                return
            self.status.set("已打开已有核查清单；原表网站及事项均待核。")
            return
        p=bridge.project(p)
        trial=self.cli("queue","list",p)
        self.require(trial.code==0,"不是可用的本机网核项目："+trial.detail)
        self.p=p.resolve()
        self.path.set(self.p.name)
        self.state_filter.set("全部状态")
        self.query.set("")
        self._selection_context=None
        self.clear_task_context()
        self.site.set("");self.site_display.set("");self.matter.set("")
        self.selection.set("未选择事项")
        self.update_route_label()
        self.mcp_binding.set("");self.mcp_display({});self.mcp_status.set("默认关闭；不连接供应商、不启动服务器")
        self.refresh()
        self.home.hide()

    def choose_new_dir(self,title):
        parent=filedialog.askdirectory(title=title+"所在父目录")
        if not parent:return None
        name=simpledialog.askstring("目录名","新的项目文件夹名（必须不存在）")
        if not name:return None
        self.require(Path(name).name==name and name not in (".","..") and not any(c in name for c in ':<>|?*"/\\'),
                     "非法目录名")
        result=Path(parent)/name
        self.require(not result.exists(),"目录已存在")
        return result

    def open_case_import(self):
        self.require(importlib.util.find_spec("lztcore.case_import_ui") is not None,"多表映射窗口尚未接入")
        from . import case_import_ui
        self.case_window=case_import_ui.open_window(self.root,on_continue=self.adopt_stage)
        self.status.set("暂存转换完成后，可在向导继续导入新项目；仍须二次确认及选择新目录。也可单独导入已确认暂存目录。")

    def import_stage(self):
        raw=filedialog.askdirectory(title="选择多表案例转换生成的暂存目录")
        if not raw:return
        self.adopt_stage(Path(raw))

    def adopt_stage(self,stage,expected_fingerprint=None,*,source_guard=None):
        # The wizard passes the exact freshly generated digest, not a new unpinned preview.
        # The manual toolbar remains an explicit read-only stage selection and confirmation.
        checked=self.invoke("case-stage","check",stage)
        if checked.code:return False
        data=checked.data
        if expected_fingerprint is not None and data.get("fingerprint")!=expected_fingerprint:
            self.status.set("暂存文件或映射事项与向导生成版本不一致，拒绝继续；请重新分析并确认。")
            return False
        msg=f"核对{data['subjects']}个主体、{data['matters']}个事项、{data['pending_issues']}项待核、{data['identity_candidates']}个企业身份候选。此核验仅为本机摘要与范围一致性。确认导入新项目？"
        if not messagebox.askyesno("二次确认导入",msg,default="no"):return False
        dest=self.choose_new_dir("新建网核项目")
        if dest is None:return False
        if source_guard is not None and not source_guard():
            self.status.set("源文件或向导映射在确认期间变化，请重新分析；未导入新项目。")
            return False
        result=self.invoke("case-stage","import",stage,dest,"--fingerprint",data["fingerprint"],"--confirm")
        if result.code:return False
        self.open_project(dest)
        self.status.set("暂存数据已导入新项目，输入快照独立保存，所有事项、身份候选仍待人工审核。")
        return True

    def import_project(self):
        types=[("文本型表格","*.csv *.xlsx"),("CSV","*.csv"),("单表文本XLSX","*.xlsx")]
        subject=filedialog.askopenfilename(title="选择主体CSV或文本型Excel",filetypes=types)
        if not subject:return
        matter=filedialog.askopenfilename(title="选择事项CSV或文本型Excel",filetypes=types)
        if not matter:return
        p=self.choose_new_dir("新建项目")
        if p is None:return
        inputs=[bridge.proof.safe_path(Path(x)) for x in (subject,matter)]
        self.require(all(x.suffix.lower() in (".csv",".xlsx") for x in inputs),"仅支持本机CSV或单表文本XLSX")
        # Temporary local derivatives, never overwrite originals. Project imports the converted values.
        with tempfile.TemporaryDirectory(prefix="lzt-local-import-") as tmp:
            converted=[]
            for i,path in enumerate(inputs):
                if path.suffix.lower()==".xlsx":
                    temp=Path(tmp)/f"sheet{i}.csv"
                    r=self.invoke("excel",path,temp)
                    if r.code:return
                    converted.append(temp)
                else:
                    converted.append(path)
            r=self.invoke("workflow","import",p,*converted)
        if not r.code:self.open_project(p);self.status.set("项目导入完成，事项仍待拟查审核")

    def new_demo(self):
        p=self.choose_new_dir("合成演练")
        if p is None:return
        r=self.invoke("bridge","demo-start",p)
        if not r.code:
            self.open_project(p)
            iid=next((i for i,(site,job) in self.rows.items() if site=="demo" and job["matter_id"]=="M01"),None)
            self.require(iid,"合成演练事项未找到")
            self.tree.selection_set(iid);self.on_select()
            self.run.set(r.data["run"]);self.on_run()
            self.tabs.select(1)
            self.status.set("合成演练项目  ·  不访问真实官网，不作为查询结果。")

    def refresh(self):
        if hasattr(self,"batch_panel"):self.batch_panel.reset()
        p=self.root_path()
        r=self.invoke("queue","list",p)
        if r.code:return
        self.view=r.data
        selected=(self.site.get(),self.matter.get())
        if self.rows:self.tree.delete(*self.rows)
        self.rows={}
        for site,group in r.data["sites"].items():
            for job in group["jobs"]:
                self.insert(site,job)
        for job in r.data["unassigned"]:
            self.insert("",dict(job,state="unassigned",step="start"))
        self.filter_queue()
        for iid in self.tree.get_children():
            site,job=self.rows[iid]
            if (site,job["matter_id"])==selected or (not site and job["matter_id"]==selected[1]):
                self.tree.selection_set(iid);self.tree.focus(iid);self.tree.see(iid);break
        self.on_select()
        self.refresh_runs(set_status=False)
        self.refresh_auth_card()
        self.status.set("本地底账已刷新；站点真实登录及查询仍须本人确认。")

    def insert(self,site,job):
        site_label=self.catalog.get(site,{}).get("name",site) if site else "未安排"
        iid=self.tree.insert("", "end",tags=("stripe",) if len(self.rows)%2 else (),
            values=("  "+site_label,job["matter_id"],f'  {job["name"]}\n  {job["matter_id"]} · {job["subject_id"]} · {job["matter"]}', 
            "  "+STATE_LABELS.get(job["review"],job["review"]),"  "+self.queue_state_display(site,job),
            STEP_LABELS.get(job["step"],job["step"]),job.get("next","")))
        self.rows[iid]=(site,job)

    def clear_task_context(self):
        self._auth_return_view_pin=None
        self._auth_continue_pin=None;self._auth_continue_rendered=None
        # In-memory UI state only. Never cancel, delete or change any existing ledger/handoff.
        receipt=getattr(self,"receipt_window",None)
        if receipt is not None and receipt.window.winfo_exists():
            receipt.reset()
            receipt.status.set("事项或审核版本已切换；请重新预览并确认。")
        self.run.set("");self.run_paths={};self.run_combo.configure(values=())
        self.run_view.set("未选择交接；半完成预留可在第2页按事项恢复")
        self.manifest.set("");self.bundle.set("");self.bundle_paths={};self.bundles.configure(values=())
        self.category.set("");self.uscc.set("");self.identity_source.set("official_register");self.ttl.set("900")
        self.pause_reason.set("本人验证码 | captcha")
        self.token.set("");self.origin.set("");self.consent.set(False)
        self.confirm_return.set(False);self.confirm_evidence.set(False)
        self.mcp_binding.set("")
        self._commercial_preview=None
        self.mcp_display({});self.mcp_status.set("默认关闭；不连接供应商、不启动服务器")

    def update_selection_controls(self):
        matter=bool(self.matter.get());site=bool(self.site.get());run=self.run.get() in self.run_paths
        self.buttons["batch_review"].configure(state="normal" if self.p is not None and any(j.get("review")=="pending" for _,j in self.rows.values()) else "disabled")
        for key in ("approve","manual_public","technical_review","receipt"):
            self.buttons[key].configure(state="normal" if matter else "disabled")
        for key in ("add","claim","open_site","opened","submitted","pause","wait_resume","refresh_binding","release","prepare","recover"):
            self.buttons[key].configure(state="normal" if matter and site else "disabled")
        # These commands retain their existing operation-specific checks. Do not enable an action
        # merely because a run had once been selected on some other task.
        for key in ("open_local","cancel","resume","intake","demo_evidence","choose_manifest","accept","audit"):
            available=(key!="intake" or importlib.util.find_spec("lztcore.intake") is not None)
            self.buttons[key].configure(state="normal" if run and matter and site and available else "disabled")
        self.run_combo.configure(state="readonly" if matter and site else "disabled")
        self.update_guides()

    def apply_selection(self,site,job):
        matter=job["matter_id"] if job else ""
        context=(self.p,site,matter,job.get("revision") if job else None)
        changed=context!=self._selection_context
        if changed:
            self.expanded=False
            self.clear_task_context()
        self._selection_context=context
        self.site.set(site);self.matter.set(matter)
        self.selection.set(f'{matter} | {job["name"]} | {job["matter"]} | {job["start_date"]} 至 {job["end_date"]}' if job else "未选择事项")
        if changed:
            self.refresh_runs(set_status=False,restore_unique=True)
        self.update_route_label()
        self.update_selection_controls()

    def on_select(self,event=None):
        sel=self.tree.selection()
        if not sel or sel[0] not in self.rows:
            self.apply_selection("",None);return
        site,job=self.rows[sel[0]]
        self.apply_selection(site,job)

    def on_site_combo(self,event=None):
        sel=self.tree.selection()
        if not sel or sel[0] not in self.rows:
            self.apply_selection("",None);return
        _,job=self.rows[sel[0]]
        self.apply_selection(self.site_labels.get(self.site_display.get(),""),job)

    def update_route_label(self):
        site=self.catalog.get(self.site.get())
        self.site_display.set(site["name"]+" | "+site["id"] if site else "")
        self.route_label.set(GATE_LABELS.get(site["gate"],site["gate"]) if site else "请选择目录内站点")
        self.refresh_auth_card()

    def refresh_auth_card(self):
        # Event-based refresh only. Fresh local review/queue/bridge gates; no browser or network.
        from .manual_auth_card import current
        binding=(self.p,self.site.get(),self.matter.get(),self.run.get())
        data=current(self.p,binding[1],binding[2],binding[3] or None)
        if binding!=getattr(self,"_auth_card_binding",None) or data["state"]=="BLOCKED_PENDING":
            self.consent.set(False);self.confirm_return.set(False);self.token.set("");self.origin.set("")
        self._auth_card_binding=binding
        self.auth_card_state=data
        self.auth_card_origin.set("预期官方源："+(data["origin"] or "待核/不提供"))
        self.auth_card_entry.set(data["entry"])
        self.auth_card_detail.set(data["detail"].replace("本人打开本地交接页","打开办理页（本人）").replace("生成本地认证页","生成办理页"))
        self.show_detail()
        self.update_guides()

    def selected(self):
        p=self.root_path();site=self.site.get();matter=self.matter.get()
        self.require(matter,"请先选事项")
        return p,site,matter

    def current_job(self):
        p,site,matter=self.selected()
        r=self.cli("queue","list",p);self.require(r.code==0,"队列刷新失败")
        g=r.data["sites"].get(site)
        self.require(g,"事项未分配该站")
        j=next((j for j in g["jobs"] if j["matter_id"]==matter),None)
        self.require(j,"本站没有此事项")
        return p,site,matter,g,j

    def change(self,*args):
        r=self.invoke(*args)
        if not r.code:self.refresh()
        return r

    def approve(self):
        p,site,matter=self.selected()
        note=simpledialog.askstring("拟查审核（并非实际核查）","明确核对主体、期间及拟查条件的依据/说明")
        if note and note.strip():self.change("workflow","approve",p,matter,note.strip())

    def add(self):
        p,site,matter=self.selected()
        self.require(site in self.catalog,"请选择目录内站点")
        self.change("queue","add",p,matter,site)

    def claim(self):
        p,site,matter=self.selected()
        self.require(site in self.catalog,"请选择目录内站点")
        self.change("queue","claim",p,site,matter)

    def open_site(self):
        p,site,matter,g,j=self.current_job()
        info=self.catalog.get(site)
        self.require(info and info.get("url"),"没有可核验的公开站点URL（演练使用本地交接页）")
        self.require(info["gate"] in ("REVIEW_ONLY","HOLD_CAPTCHA","HOLD_CORPORATE"),"此前访问限制或未核入口，停止")
        from .manual_auth_card import current
        self.require(current(p,site,matter,None)["state"]=="CLAIMED_MANUAL_ROUTE","当前事项/企业角色/授权路线未通过本人交接核验")
        self.require(g["pause"] is None and j["state"]=="claimed" and j["step"]=="start","仅可对已认领未打开事项本人导航")
        # Same-host different alias stops before normal navigation. No bypass.
        view=self.cli("queue","list",p).data
        host=urlsplit(info["url"]).hostname
        for other,group in view.get("sites",{}).items():
            other_info=self.catalog.get(other,{})
            if other!=site and group["pause"] and urlsplit(other_info.get("url") or "").hostname==host:
                raise ValueError("同一官方域名已暂停，不可换别名访问")
        if messagebox.askyesno("本人操作","确认本人有权正常访问该官网？仅打开页面，不提交或输入凭据。"):
            webbrowser.open(info["url"])
            self.status.set("已请求本人浏览器打开；确认实际页面和权限后再登记已打开。")

    def checkpoint(self,step,*,guard=None):
        p,site,matter,g,j=self.current_job()
        self.require(j["state"]=="claimed" and j["claim_id"] and g["pause"] is None,"无当前有效认领")
        text=("确认实际官方页面已打开，核身份及权限？" if step=="opened" else
              "确认同一事项实际请求已经提交，而不是页面刚打开？提交后禁止重复请求。")
        if messagebox.askyesno("手动断点",text):
            if guard is not None:guard()
            self.change("queue","checkpoint",p,site,j["claim_id"],step)

    def pause(self):
        p,site,matter,g,j=self.current_job()
        self.require(j["state"]=="claimed" and j["claim_id"],"无当前有效认领")
        reason=self.pause_reason.get().split(" | ")[-1]
        self.require(reason in PAUSE_OPTIONS,"请选择暂停原因")
        self.change("queue","pause",p,site,j["claim_id"],reason)

    def resume_wait(self):
        p,site,matter,g,j=self.current_job()
        stop=g["pause"];self.require(stop and stop["reason"] in ("pending_generation","failed"),
                                     "登录/验证码/授权从交接页恢复；拒绝/限流不能恢复")
        if messagebox.askyesno("人工恢复","确认官方报告已生成或已明确原请求状态，并且允许继续？不自动重提。"):
            self.change("queue","resume",p,site,stop["pause_id"],"--confirmed")

    def release(self):
        p,site,matter,g,j=self.current_job()
        self.require(j["state"]=="claimed" and j["claim_id"],"无当前有效认领")
        if messagebox.askyesno("释放认领","释放不改变断点，也不重提请求。确认？"):
            self.change("queue","release",p,site,j["claim_id"])

    def refresh_binding(self):
        p,site,matter,g,j=self.current_job()
        self.require(j["state"]=="stale","仅旧审核版本可重新绑定")
        if messagebox.askyesno("重新绑定","仅在已确认旧提交与材料状态后重新绑定，切勿自动重提。"):
            self.change("queue","refresh",p,site,matter,"--confirmed")

    def prepare(self):
        p,site,matter=self.selected()
        from .manual_auth_card import current
        if current(p,site,matter,None)["state"]!="PREPARE_HANDOFF":
            self.consent.set(False)
            raise ValueError("当前事项、企业角色及暂停原因必须与本人认证交接一致")
        self.require(self.category.get().strip(),"必须明确查询类别")
        self.require(self.consent.get(),"需明确同意本次交接")
        args=["bridge","prepare",p,site,matter,self.category.get().strip(),"--ttl",self.ttl.get(),"--consent"]
        if site=="demo":args+=["--demo"]
        elif self.uscc.get().strip():args+=["--entity-identifier",self.uscc.get().strip(),"--identity-source",self.identity_source.get()]
        r=self.invoke(*args)
        self.consent.set(False)
        if not r.code:
            self.refresh_runs(set_status=False);self.run.set(r.data["run"]);self.on_run()
            self.status.set("本机交接页生成；并不证明真实登录，请本人打开。")

    def recover(self):
        p,site,matter=self.selected()
        if not messagebox.askyesno("恢复未完成预留","只恢复已完整的本地交接或保留旧文件并退休半完成预留，不会查询网站。确认？"):return
        r=self.invoke("bridge","recover",p,site,matter,"--confirm")
        if not r.code:
            self.refresh_runs(set_status=False)
            if r.data.get("run"):self.run.set(r.data["run"]);self.on_run()
            self.status.set(r.data["state"]+"；如需新交接，重新明确同意后准备。")

    def refresh_runs(self,set_status=True,restore_unique=False):
        if self.p is None:return
        root=self.p/"_handoffs"; self.run_paths={}
        if root.is_dir():
            for p in root.iterdir():
                if re.fullmatch("[0-9a-f]{32}",p.name) and p.is_dir() and not p.is_symlink():
                    try:
                        if not p.joinpath("bridge.json").is_file():continue
                        meta=bridge.get(p/"bridge.json")
                        if (meta.get("project")==str(self.p) and meta.get("run")==p.name and
                            meta.get("site")==self.site.get() and meta.get("matter")==self.matter.get() and
                            self._selection_context is not None and meta.get("revision")==self._selection_context[3]):
                            self.run_paths[p.name]=p
                    except (ValueError,OSError,TypeError,KeyError):continue
        self.run_combo.configure(values=sorted(self.run_paths))
        if self.run.get() not in self.run_paths:
            self.run.set("");self.manifest.set("");self.bundle.set("");self.confirm_evidence.set(False)
            self.consent.set(False);self.confirm_return.set(False);self.origin.set("");self.token.set("")
            self.run_view.set("未选择交接；半完成预留可在第2页按事项恢复")
            self.refresh_bundles(set_status=False)
            if restore_unique and len(self.run_paths)==1:
                self.run.set(next(iter(self.run_paths)));self.on_run()
        self.update_selection_controls()
        if set_status:
            self.refresh_auth_card()
            self.status.set("本机交接列表刷新")

    def get_run(self):
        p=self.root_path();run=self.run.get()
        try:
            self.require(run in self.run_paths,"请选择本机交接 RUN")
            meta=bridge.get(self.run_paths[run]/"bridge.json")
            self.require(meta.get("project")==str(p) and meta.get("run")==run and
                         meta.get("site")==self.site.get() and meta.get("matter")==self.matter.get() and
                         self._selection_context is not None and meta.get("revision")==self._selection_context[3],
                         "交接与当前事项、站点或审核版本不一致；停止")
        except (ValueError,OSError,TypeError,KeyError):
            self.run.set("");self.run_view.set("未选择交接；当前选择已失效")
            self.token.set("");self.origin.set("");self.consent.set(False);self.confirm_return.set(False)
            self.manifest.set("");self.bundle.set("");self.confirm_evidence.set(False)
            self.refresh_bundles(set_status=False);self.refresh_auth_card();self.update_selection_controls()
            raise ValueError("交接与当前事项、站点或审核版本不一致；停止") from None
        return p,run

    def on_run(self,event=None):
        self._auth_return_view_pin=None
        self._auth_continue_pin=None;self._auth_continue_rendered=None
        p,run=self.get_run()
        self.token.set("");self.origin.set("");self.confirm_return.set(False)
        self.confirm_evidence.set(False);self.manifest.set("")
        r=self.invoke("bridge","status",p,run)
        meta=bridge.get(self.run_paths[run]/"bridge.json")
        self.run_view.set(f'{meta["site"]} / {meta["matter"]} | 预期源 {meta["origin"]} | '+
                          (f'交接 {r.data.get("handoff")} / 队列 {r.data.get("queue")} / {r.data.get("step")}' if not r.code else "当前交接不可用，待核"))
        self.update_route_label()
        try:
            _,_,_,_,j=self.current_job()
            self.selection.set(f'{j["matter_id"]} | {j["name"]} | {j["matter"]} | {j["start_date"]} 至 {j["end_date"]}')
        except ValueError:
            self.selection.set(meta["site"]+" / "+meta["matter"]+" · 当前不可用")
        self.refresh_bundles(set_status=False)
        self.update_selection_controls()

    def open_local(self):
        p,run=self.get_run()
        from .manual_auth_card import current
        self.require(current(p,self.site.get(),self.matter.get(),run)["state"]=="WAITING_OPERATOR","仅可打开与当前事项和站点一致的有效等待交接")
        r=self.invoke("bridge","status",p,run)
        self.require(not r.code and r.data["handoff"]=="WAITING","仅等待中的交接可打开")
        page=bridge.proof.safe_path(self.run_paths[run]/"open.html")
        webbrowser.open(page.as_uri())
        self.status.set("本人打开本机认证页；请在正规官网完成认证，返回本机页交还。")

    def resume(self):
        p,run=self.get_run()
        from .manual_auth_card import current
        if current(p,self.site.get(),self.matter.get(),run)["state"] not in ("WAITING_OPERATOR","OPERATOR_REPORTED_PENDING"):
            self.token.set("");self.confirm_return.set(False);self.origin.set("")
            raise ValueError("当前事项、站点、版本和交接不一致；停止交还")
        self.require(self.confirm_return.get(),"需本人明确确认交还")
        token=self.token.get().strip()
        # Recovered already-returned state can be retried without the token.
        self.require(not token or re.fullmatch("[0-9a-f]{32}",token),"本地交接串格式错误；不是网站验证码")
        self.require(self.origin.get().strip(),"必须本人核对并输入精确源")
        try:
            r=self.invoke("bridge","resume",p,run,"--origin",self.origin.get().strip(),"--confirm",stdin=token+"\n")
        finally:
            self.token.set("");self.confirm_return.set(False)
        if not r.code:
            self.refresh();self.run.set(run);self.on_run()
            self.status.set("本人已交还；恢复的是同一事项，尚未证明实际登录或结果。")
            # Only a fresh explicit return in THIS window exposes the UI
            # shortcut. Historical RETURNED_ALREADY/reselected runs do not.
            if r.data.get("state")=="RETURNED":
                try:
                    _,meta,_,group,job,handoff=bridge.load(p,run)
                    binding=self.auth_continue_binding()
                    if (binding and handoff["state"]=="RETURNED" and not group.get("pause")
                        and job.get("step")=="opened"):
                        self._auth_continue_pin=(*binding,meta["pause_id"],meta["origin"],meta["expected_sha256"])
                except Exception:
                    self._auth_continue_pin=None
                self.update_guides()

    def cancel(self):
        p,run=self.get_run()
        if messagebox.askyesno("取消交接","确认作废本地等待交接？不会解除站点暂停。"):
            r=self.invoke("bridge","cancel",p,run)
            if not r.code:self.on_run()

    def refresh_bundles(self,set_status=True):
        self.bundle_paths={}
        if self.run.get() in self.run_paths:
            folder=self.run_paths[self.run.get()]
            for p in folder.iterdir():
                if not (p.name=="synthetic-incoming" or re.fullmatch(r"intake-[A-Za-z0-9_-]{1,64}",p.name)):
                    continue
                try:
                    path=bridge.proof.safe_path(p/"result.json")
                    self.bundle_paths[p.name]=path
                except (OSError,ValueError):
                    continue
        self.bundles.configure(values=sorted(self.bundle_paths))
        if self.bundle.get() not in self.bundle_paths:self.bundle.set("")
        if set_status:self.status.set("本地清单列表已刷新；请明确选择要归档的清单")

    def select_bundle(self,event=None):
        path=self.bundle_paths.get(self.bundle.get())
        if path:self.manifest.set(str(path))

    def choose_manifest(self):
        f=filedialog.askopenfilename(title="选择证据清单",filetypes=[("JSON","*.json")])
        if f:self.manifest.set(f)

    def demo_evidence(self):
        p,run=self.get_run()
        r=self.invoke("bridge","demo-evidence",p,run)
        if not r.code:
            self.refresh();self.refresh_bundles(set_status=False);self.manifest.set(r.data["result"])
            self.status.set("合成结果已生成；并非政府查询，下一步人工确认模拟归档。")

    def open_intake(self):
        p,run=self.get_run()
        self.require(importlib.util.find_spec("lztcore.intake") is not None,"证据录入组件尚未接入")
        # User explicitly opens this visible interactive GUI; no background service.
        from . import intake
        self.intake_window=intake.gui(p,run,parent=self.root,on_close=self.refresh_bundles)
        self.status.set("已打开本机证据录入窗口；完成后选择输出 result.json。")

    def accept(self):
        p,run=self.get_run()
        self.require(self.confirm_evidence.get(),"需本人确认查询主体、原件与范围")
        self.require(self.manifest.get(),"请选择本机 result.json")
        r=self.invoke("bridge","accept",p,run,self.manifest.get(),"--confirm")
        self.confirm_evidence.set(False)
        if not r.code:
            self.refresh()
            self.status.set("证据已登记至底稿，待人工复核。不能认定查无或实际登录已核。")

    def audit(self):
        p,run=self.get_run()
        r=self.invoke("bridge","audit",p,run)
        if not r.code:self.status.set(f"本机归档 {r.data['files']} 件摘要与账本一致，仍待人工复核。")
   
    def review_technical(self):
        p,site,matter=self.selected()
        from .technical_desktop import review_selected
        win=review_selected(self.root,p,matter)
        if win is not None:
            self.tech_window=win
            self.status.set("本次字段级机械核验完成；查看实际MATCH/FAIL/UNKNOWN及具体人工待办，不改变工作流。")

    def open_manual(self):
        p,site,matter=self.selected()
        from .manual_desktop import open_window
        self.manual_window=open_window(self.root,p,matter,on_change=self.refresh)
        self.status.set("单篇公开候选：不自动查官网、不改变分站队列，仍需本人填写真实观察。")

    def export_office(self,ocr=False):
        self.require(ocr is False,"PUBLIC_CORE_OCR_NOT_INCLUDED")
        p=self.root_path()
        word=importlib.util.find_spec("docx") is not None
        excel=importlib.util.find_spec("openpyxl") is not None
        self.require(word or excel,"本机缺可选Word/Excel依赖；仍可导出MD/CSV，不会自动安装")
        fmt="both" if word and excel else "word" if word else "excel"
        label={"both":"Word＋Excel","word":"Word（Excel组件不可用）","excel":"Excel（Word组件不可用）"}[fmt]
        if not messagebox.askyesno("本机私有工作底稿",f"确认导出{label}及原MD/CSV到新本机私有目录？"+"本版不含OCR，扫描件须本人核对。"+f"文件含项目主体及事项；将实时机械检查获授权项目的已绑定本机文书（默认仅嵌入文本）。不拷贝证据、商业原始响应，不外发。"):
            return
        out=self.choose_new_dir("导出Office底稿（与原项目分开）")
        if out is None:return
        r=self.invoke("office-export",p,out,"--format",fmt,"--confirm",timeout=240)
        if not r.code:self.status.set("Office底稿已保存到 "+str(out)+"；全部待人工复核，材料仅本机相对索引。")

    def export_historical(self):
        p=self.root_path()
        self.require(importlib.util.find_spec("openpyxl") is not None,"缺少可选Excel组件，未自动下载")
        from .project_mapping_ui import open_window
        open_window(self.root,p)

    def export_historical_json(self):
        self.require(importlib.util.find_spec("openpyxl") is not None,
                     "本机缺Excel依赖，不自动下载；请安装文档所列可选依赖")
        ledger=filedialog.askopenfilename(title="选择已确认的本机四表清单 JSON",filetypes=[("JSON","*.json")])
        if not ledger:return
        template=filedialog.askopenfilename(title="选择经核准的四表空白版式（禁止客户原表）",filetypes=[("Excel","*.xlsx")])
        if not template:return
        out=self.choose_new_dir("导出历史四表卷宗（使用新目录）")
        if out is None:return
        if not messagebox.askyesno("确认本机私有卷宗导出",
            "仅离线读取您选择的清单和经核准的空白模板，复制清单明确列出的证据至新目录；"
            "网址/时间只是提交者登记的来源元数据，不代表真实性已确认。"
            "所有未核、受阻、部分结果继续保留，不外发。确认执行？"):
            return
        r=self.invoke("wide","export",Path(ledger),out,"--historical",Path(template),"--confirm",timeout=900)
        if not r.code:
            self.status.set("四表卷宗已保存："+str(out)+"；已登记来源 "+str(r.data["source_reported"])+
                " 件，缺来源 "+str(r.data["source_missing"])+" 件；不等于网核通过。")

    def export(self):
        p=self.root_path();out=self.choose_new_dir("导出底稿")
        if out is None:return
        r=self.invoke("bridge","export",p,out)
        if not r.code:self.status.set("底稿已导出："+str(out)+"；全部事项仍待人工复核。")


def main(argv=None):
    parser=argparse.ArgumentParser(prog="lzt-review gui")
    parser.add_argument("project",nargs="?",type=Path)
    args=parser.parse_args(argv)
    display.enable_native_dpi()
    root=tk.Tk()
    display.configure(root)
    app=Workbench(root)
    if args.project:
        app.action(lambda:app.open_project(args.project))
        if app.p is not None:app.show_home()
    root.mainloop()
    return 0


if __name__=="__main__":
    sys.exit(main())

