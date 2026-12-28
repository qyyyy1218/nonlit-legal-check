"""Read-only Tk tab. Text references never launch browser, submit or mutate state."""
from . import display
from tkinter import ttk
import tkinter as tk
from .route_help import registry, detail

def build_tab(parent):
    parent.columnconfigure(0,weight=1)
    parent.rowconfigure(2,weight=1)
    ttk.Label(parent,text="历史公开观察 / 人工接续指引（不是查询或可用性保证）",
              font=("Microsoft YaHei UI",12,"bold")).grid(row=0,column=0,columnspan=2,sticky="w")
    ttk.Label(parent,text="本页没有打开官网、提交、授权或更改事项功能。实际任务仍按第1页原授权与暂停门禁；新增建议不会加入分站。",
              foreground="#9c3f22",wraplength=display.dp(1020)).grid(row=1,column=0,columnspan=2,sticky="we",pady=display.dp(5))
    body=ttk.Frame(parent);body.grid(row=2,column=0,columnspan=2,sticky="nsew")
    body.columnconfigure(0,weight=1);body.columnconfigure(1,weight=2);body.rowconfigure(0,weight=1)
    tree=ttk.Treeview(body,columns=("name","relation"),show="headings",selectmode="browse")
    tree.heading("name",text="路线")
    tree.column("name",width=display.dp(240),minwidth=display.dp(160))
    tree.heading("relation",text="目录")
    tree.column("relation",width=display.dp(115),minwidth=display.dp(100))
    tree.grid(row=0,column=0,sticky="nsew",padx=display.dp((0,5)))
    box=ttk.Frame(body);box.grid(row=0,column=1,sticky="nsew");box.columnconfigure(0,weight=1);box.rowconfigure(0,weight=1)
    text=tk.Text(box,wrap="word",state="disabled",font=("Microsoft YaHei UI",10),height=22)
    text.grid(row=0,column=0,sticky="nsew")
    scroll=ttk.Scrollbar(box,orient="vertical",command=text.yview);scroll.grid(row=0,column=1,sticky="ns")
    text.configure(yscrollcommand=scroll.set)
    tree_scroll=ttk.Scrollbar(body,orient="vertical",command=tree.yview);tree_scroll.grid(row=0,column=2,sticky="ns")
    tree.configure(yscrollcommand=tree_scroll.set)
    def render(msg):
        text.configure(state="normal");text.delete("1.0","end");text.insert("1.0",msg);text.configure(state="disabled")
    try:
        rows=registry()
    except (ValueError,OSError,TypeError,KeyError):
        render("停止：路线指引未通过固定目录检查。");return
    for r in rows:
        tree.insert("", "end",iid=r["id"],values=(r["name"], "已登记 · 只读" if r["pinned_gate"] else "待审建议"))
    def on_select(_event=None):
        selection=tree.selection()
        if not selection:return
        try:
            row=detail(selection[0])
        except (ValueError,OSError,TypeError,KeyError):
            render("停止：路线指引未通过固定目录检查。");return
        lines=[row["name"],"历史观察日期："+row["observed_on"],"观察状态："+row["status"],
               "原分站门禁："+(row["pinned_gate"] or "未纳入目录，仅待审建议"),"", "已记录观察",row["observation"],
               "", "本人接续",row["handoff"],"", "不能据此认定",row["limit"],""]
        if row["manual_reference_url"]:
            lines.extend(["目录内已观察入口（纯文本，不打开；仍走原事项流程）",row["manual_reference_url"],""])
        if row["citations"]:
            lines.extend(["公开依据（纯文本；不是查询入口）",*row["citations"],""])
        lines.append(row["notice"])
        render("\n".join(lines))
    tree.bind("<<TreeviewSelect>>",on_select)
    first=tree.get_children()
    if first:
        tree.selection_set(first[0]);on_select()
    # Expose only widgets for accessibility and focused offline tests; no project data.
    parent.route_help_tree=tree
    parent.route_help_text=text
