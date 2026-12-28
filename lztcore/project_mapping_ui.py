"""Tk local mapping preview: each row explicitly assigned, no prefilled guesses."""
from . import display
from pathlib import Path
import tkinter as tk
from queue import Queue, Empty
from threading import Thread, Event
from tkinter import ttk, filedialog, messagebox
from . import project_mapping as pm, wide, workflow, project_roles as pr, scoped_zero

GENERIC_FORMAT='通用四表（无需模板）'
HISTORICAL_FORMAT='历史模板（使用已授权空表）'

class MappingWindow(ttk.Frame):
    def __init__(self, parent, project, *, notify=None, confirm=None, background=False):
        super().__init__(parent,padding=display.dp(10));self.project=Path(project);self.parent=parent
        self.notify=notify or messagebox.showinfo;self.confirm=confirm or messagebox.askyesno
        self.background=background;self.data=None;self.mapping={};self.rows={}
        self._active=None;self._cancel=None;self._finished=None;self._progress=None;self._poll=None
        self.last_result=None;self.last_error=None;self._destroyed=False
        self.bind("<Destroy>",self._on_destroy,add="+")
        self.pack(fill='both',expand=True);self.columnconfigure(0,weight=1);self.rowconfigure(2,weight=1)
        ttk.Label(self,text='本机事项 → 历史四表：每行必须明确选择表/分组；材料来自有效绑定登记或经明确关联的限定观察候选，不改变原项目、核查状态与法律结论。',wraplength=display.dp(1000)).grid(row=0,column=0,sticky='w')
        self.status=tk.StringVar(value='尚未确认任何映射');ttk.Label(self,textvariable=self.status,foreground='#1f6080').grid(row=1,column=0,sticky='w')
        cols=('id','matter','subject','role','period','site','approval','state','files','excluded','destination')
        titles=('行','事项','主体','角色','期间','站点','审批','状态','材料/旁证','排除','已选分组')
        frame=ttk.Frame(self);frame.grid(row=2,column=0,sticky='nsew');frame.columnconfigure(0,weight=1);frame.rowconfigure(0,weight=1)
        self.tree=ttk.Treeview(frame,columns=cols,show='headings',selectmode='extended',height=13)
        for c,title,width in zip(cols,titles,(75,150,150,80,165,170,90,100,75,70,180)):
            self.tree.heading(c,text=title);self.tree.column(c,width=width,minwidth=display.dp(50),stretch=False)
        self.tree.grid(row=0,column=0,sticky='nsew');ys=ttk.Scrollbar(frame,orient='vertical',command=self.tree.yview);xs=ttk.Scrollbar(frame,orient='horizontal',command=self.tree.xview)
        ys.grid(row=0,column=1,sticky='ns');xs.grid(row=1,column=0,sticky='ew');self.tree.configure(yscrollcommand=ys.set,xscrollcommand=xs.set)
        choices=self._profile_choices(None)
        self.choices=choices;self.dest=tk.StringVar();self.combo=ttk.Combobox(self,textvariable=self.dest,values=list(choices),state='readonly',width=65);self.combo.grid(row=3,column=0,sticky='w',pady=display.dp(6))
        formats=ttk.Frame(self);formats.grid(row=4,column=0,sticky='w',pady=display.dp((0,6)))
        ttk.Label(formats,text='报告格式：').pack(side='left')
        self.output_format=tk.StringVar(value=GENERIC_FORMAT)
        self.format_combo=ttk.Combobox(formats,textvariable=self.output_format,values=(GENERIC_FORMAT,),state='readonly',width=34)
        self.format_combo.pack(side='left')
        buttons=ttk.Frame(self);buttons.grid(row=5,column=0,sticky='w')
        self.assign_button=ttk.Button(buttons,text='确认选中行的分组',command=self.assign);self.assign_button.pack(side='left')
        self.unassign_button=ttk.Button(buttons,text='取消所选映射',command=self.unassign);self.unassign_button.pack(side='left',padx=display.dp(5))
        self.details_button=ttk.Button(buttons,text='查看所选行详情/排除原因',command=self.details);self.details_button.pack(side='left',padx=display.dp(5))
        self.export_button=ttk.Button(buttons,text='确认并导出四表',command=self.export);self.export_button.pack(side='left',padx=display.dp(5))
        ttk.Label(self,text='多选行可批量明确确认同一分组；无法确定请暂不导出。导出前重新检查项目、审批和原文件；未确认映射不会静默跳过。',wraplength=display.dp(1000)).grid(row=6,column=0,sticky='w',pady=display.dp(5))
        self.cancel_button=ttk.Button(buttons,text='取消任务',command=self.cancel_task)
        self.cancel_button.pack(side='left',padx=display.dp(5))
        self.refresh_button=ttk.Button(buttons,text='刷新预览',command=self.refresh_preview)
        self.refresh_button.pack(side='left',padx=display.dp(5))
        if self.background:
            self.start_preview()
        else:
            self._set_data(pm.preview(self.project))
            self._controls()

    def _controls(self):
        ready=self._active is None and self.data is not None
        for b in (self.assign_button,self.unassign_button,self.details_button,self.export_button):
            b.configure(state='normal' if ready else 'disabled')
        self.combo.configure(state='readonly' if ready else 'disabled')
        self.format_combo.configure(state='readonly' if ready else 'disabled')
        self.cancel_button.configure(state='normal' if self._active else 'disabled')
        self.refresh_button.configure(state='disabled' if self._active else 'normal')

    @staticmethod
    def _profile_choices(profile):
        return {f'{s}.{g}  {wide.view_names(profile)[s-1]} / {name}':(s,g)
                for s,groups in enumerate(wide.view_groups(profile),1) for g,name in enumerate(groups,1)}

    def _historical_supported(self):
        return bool(self.rows) and all(r['project_type'] in pr.LEGACY for r in self.rows.values())

    def _set_data(self,data):
        self.data=data;self.mapping={};self.rows={r['row_id']:r for r in self.data['rows']}
        self.output_format.set(GENERIC_FORMAT)
        self.format_combo.configure(values=(GENERIC_FORMAT,HISTORICAL_FORMAT) if self._historical_supported() else (GENERIC_FORMAT,))
        profile=pr.layout_profile(next(iter(self.rows.values()))['project_type']) if self.rows else None
        self.choices=self._profile_choices(profile);self.dest.set('');self.combo.configure(values=list(self.choices))
        self.tree.delete(*self.tree.get_children())
        for key,r in self.rows.items():self.tree.insert('','end',iid=key,values=self.values(r))
        self.update_status()

    def _start(self,what,job):
        if self._active:return None
        self._active=what;self._cancel=Event();self._finished=Queue(maxsize=1);self._progress=[(what,0,0)]
        self.last_result=None;self.last_error=None;self._controls()
        cancel=self._cancel;finished=self._finished;progress_box=self._progress
        def worker():
            def progress(phase,done,total):progress_box[0]=(phase,done,total)
            try:
                result=job(cancel.is_set,progress);finished.put((True,result))
            except pm.ExportPermissionError as exc:
                finished.put((False,exc.output_state))
            except Exception as exc:
                code=str(exc) if isinstance(exc,ValueError) and str(exc)=="MAPPING_CANCELLED" else "MAPPING_FAILED"
                finished.put((False,code))
        self._thread=Thread(target=worker,name='local-project-map',daemon=False)
        self._thread.start();self._poll=self.after(80,self._poll_worker)
        return None

    def _poll_worker(self):
        self._poll=None
        if self._destroyed or self._active is None:return
        if self._cancel.is_set():
            self.status.set('已请求取消，正在结束当前安全文件操作……')
        else:
            phase,done,total=self._progress[0]
            labels={'preview':'正在检查已审批证据','export_review':'正在复核映射证据',
                    'copy':'正在复制已绑定原件','pre_archive_integrity':'正在检查归档前完整性',
                    'workbook':'正在生成工作簿与归档','final_integrity':'正在最终核对项目和证据字节',
                    'commit':'正在完成本地导出'}
            self.status.set(labels.get(phase,'正在准备本地底稿')+(f' {done}/{total}' if total else '...'))
        try:ok,answer=self._finished.get_nowait()
        except Empty:
            self._poll=self.after(80,self._poll_worker);return
        what=self._active;self._active=None;self._controls()
        if ok:
            if what=='preview':
                self._set_data(answer);self._controls()
            else:
                self.last_result=answer;self.update_status()
                self.notify('导出完成',f"已映射 {answer['mapped_rows']} 行；排除 {answer['excluded_registrations']} 条登记。全部仍未核。")
        else:
            self.last_error=answer
            permission=pm.PERMISSION_FEEDBACK.get(answer) if what=='export' else None
            self.status.set('已取消，未生成半成品报告。' if answer=="MAPPING_CANCELLED" else '导出结果未确认，请先检查目标目录。' if permission else '操作失败，请刷新预览后重试。')
            if what=='export' and answer!='MAPPING_CANCELLED':
                self.data=None;self._controls()
            if permission:self.notify('导出结果未确认',permission)
            elif answer!="MAPPING_CANCELLED":self.notify('未导出','项目或证据已变化，或本地创建失败。请刷新预览。')

    def cancel_task(self):
        if self._cancel is not None and self._active:self._cancel.set()

    def _on_destroy(self,event):
        if event.widget is not self:return
        self._destroyed=True
        if self._cancel is not None:self._cancel.set()
        if self._poll is not None:
            try:self.after_cancel(self._poll)
            except tk.TclError:pass

    def start_preview(self):
        self.data=None;self.mapping={};self.rows={};self.tree.delete(*self.tree.get_children())
        project=self.project
        return self._start('preview',lambda cancel,progress:pm.preview(project,cancel=cancel,progress=progress))

    def refresh_preview(self):
        if self._active:return
        if self.mapping and not self.confirm('刷新预览','刷新会清除已确认映射。继续吗？'):return
        if self.background:self.start_preview()
        else:
            self._set_data(pm.preview(self.project));self._controls()

    def values(self,r):
        m=self.mapping.get(r['row_id'])
        scope=r['scope']=='scoped_public_zero_observation_unregistered'
        period='无期间筛选（非历史）' if scope else r['period']
        state='限定观察·未登记' if scope else r['queue_state']
        site='信用上海·名称显示0条' if scope else r['site']
        return (r['row_id'],r['matter_id']+' '+r['matter'],r['subject_id']+' '+r['subject'],workflow.ROLES[r['role']],period,site,r['approval'],state,len(r['evidence']),len(r['excluded']),f'{m[0]}.{m[1]}' if m else '待确认')
    def update_status(self):self.status.set(f'已明确映射 {len(self.mapping)} / {len(self.rows)} 行；结论全部未核')
    def assign(self):
        if self._active or self.data is None:return
        sel=self.tree.selection();dest=self.choices.get(self.dest.get())
        if not sel or dest is None:self.notify('待确认','请先选择行与表/分组');return
        if dest!=(3,3) and any(self.rows[key]['scope']=='scoped_public_zero_observation_unregistered' for key in sel):
            self.notify('限定观察候选','当前名称显示0条的未登记旁证仅可映射第3表第3组（信用）；无期间筛选，不是历史结论。')
            return
        if not self.confirm('映射确认',f'确认将选中的 {len(sel)} 行映射至 {self.dest.get()}？不会更改核查状态。'):return
        for key in sel:self.mapping[key]=dest;self.tree.item(key,values=self.values(self.rows[key]))
        self.update_status()
    def unassign(self):
        if self._active or self.data is None:return
        for key in self.tree.selection():self.mapping.pop(key,None);self.tree.item(key,values=self.values(self.rows[key]))
        self.update_status()
    def details(self):
        if self._active or self.data is None:return
        sel=self.tree.selection()
        if len(sel)!=1:self.notify('详情','请选中一行');return
        r=self.rows[sel[0]]
        dialog=tk.Toplevel(self);dialog.title(r['row_id']+' 当前绑定详情');dialog.geometry(display.geometry(dialog, 830, 420));box=tk.Text(dialog,wrap='word');box.pack(fill='both',expand=True)
        if r['scope']=='scoped_public_zero_observation_unregistered':
            box.insert('end',scoped_zero.LABEL+'\n仅当前公开列表显示，最多200条；名称查询，未用统一代码筛选；打印PDF/截图为候选旁证，未登记、未核，不代表全站或历史核验。\n')
            box.insert('end','项目批准拟查期间（非本次查询条件）：'+r['period']+'\n')
        for k in ('matter_id','subject_id','subject','role','period','matter','site_id','scope','approval','revision','queue_state'):box.insert('end',f'{k}: {r[k]}\n')
        for e in r['evidence']:box.insert('end',f"材料：{e['path']} | sha {e['sha256']} | 来源登记 {e.get('source_url','未提供')} | 采集 {e.get('captured_at','未提供')}\n")
        for e in r['excluded']:box.insert('end',f"未归档：{e['reason']} | sha {e['registered_sha256']}\n")
        box.configure(state='disabled')
    def export(self):
        if self._active or self.data is None:return
        if len(self.mapping)!=len(self.rows):self.notify('待确认','尚有未明确映射的行，不能导出');return
        historical=None
        chosen=self.output_format.get()
        if chosen==HISTORICAL_FORMAT:
            if not self._historical_supported():
                self.notify('未导出','当前项目类型不支持历史模板；请选择通用四表。');return
            historical=filedialog.askopenfilename(title='选择经授权历史空表（取消则不导出）',filetypes=[('Excel','*.xlsx')],parent=self)
            if not historical:return
        elif chosen!=GENERIC_FORMAT:
            self.notify('未导出','请选择有效报告格式。');return
        base=filedialog.askdirectory(title='选报告父目录（不应位于原项目内）',parent=self)
        if not base:return
        from tkinter.simpledialog import askstring
        name=askstring('新目录','输入新的报告目录名称',parent=self)
        if not name:return
        if Path(name).name!=name or name in ('.','..'):self.notify('错误','目录名称无效');return
        self.export_to(Path(base)/name,Path(historical) if historical else None)
    def export_to(self,out,historical=None):
        if self._active or self.data is None:return None
        if len(self.mapping)!=len(self.rows):self.notify('待确认','尚有未明确映射的行，不能导出');return None
        label=HISTORICAL_FORMAT if historical is not None else GENERIC_FORMAT
        if not self.confirm('私有报告导出',label+'\n'+'确认按已选择的映射导出新本机目录？只归档有效绑定的已登记PDF/PNG及明确关联的限定观察旁证；未登记候选不改变核查状态，结论全部未核。'):return None
        if self.background:
            # Copy the confirmed mapping so the worker never touches Tk mutable state.
            saved=self.data;mapping=dict(self.mapping);project=self.project
            return self._start('export',lambda cancel,progress:pm.export(project,saved,mapping,out,historical=historical,confirm=True,cancel=cancel,progress=progress))
        try:
            result=pm.export(self.project,self.data,self.mapping,out,historical=historical,confirm=True)
            self.notify('完成',f"已映射 {result['mapped_rows']} 行；排除 {result['excluded_registrations']} 项登记；全部结论待核");return result
        except pm.ExportPermissionError as exc:
            self.last_result=None;self.last_error=exc.output_state;self.data=None;self._controls()
            self.status.set('导出结果未确认，请先检查目标目录。')
            self.notify('导出结果未确认',pm.PERMISSION_FEEDBACK[exc.output_state]);return None
        except Exception:
            self.notify('未导出','项目、审批、文件或输出条件已变化/不符合要求，请重新打开预览；原项目未更改。');return None

def open_window(parent,project,**kw):
    win=tk.Toplevel(parent);win.title('项目映射到历史四表');win.geometry(display.geometry(win, 1180, 650));display.minsize(win, 850, 420)
    try:return MappingWindow(win,project,background=True,**kw)
    except Exception:win.destroy();raise

def main(project):
    display.enable_native_dpi();root=tk.Tk();display.configure(root);root.title('事项四表映射');root.geometry(display.geometry(root, 1180, 650));MappingWindow(root,project,background=True);root.mainloop();return 0
