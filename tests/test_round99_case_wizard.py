"""R99 input wizard: R98-equivalent ordinary fictional workbook; actual hidden Tk and CLI."""
import copy,json,shutil,tempfile,unittest
from pathlib import Path
from datetime import datetime
from hashlib import sha256
from unittest.mock import patch
import tkinter as tk
import openpyxl
from lztcore import case_import as core,case_stage,workflow
from lztcore.desktop import Workbench
from lztcore.case_import_ui import choice_value

def H(p):return sha256(p.read_bytes()).hexdigest()

def ordinary(path,ambiguous=False,changed=False):
    wb=openpyxl.Workbook();a=wb.active;a.title="发行人";a.append(["名称"]);a.append(["Fictional Issuer"])
    a=wb.create_sheet("董事");a.append(["姓名","职务","所属公司","报告期开始日","报告期截止日"])
    a.append(["Fictional Director","董事","Fictional Issuer",datetime(2024,1,1),datetime(2025,12,31)])
    a=wb.create_sheet("子公司")
    headers=["公司名称","上级企业","持股比例"]
    if ambiguous:headers.append("所属公司")
    a.append(headers);row=["Fictional Subsidiary B" if changed else "Fictional Subsidiary","Fictional Issuer",.6]
    if ambiguous:row.append("Fictional Issuer")
    a.append(row);a["C2"].number_format="0.00%";wb.save(path)

def set_plan(source):
    data,sha=core.read_source(source);tabs,links=core.workbook(source,data)
    plan=core.inspect_data(tabs,sha,links,{})
    plan["project"]=dict(project_type="IPO",board="主板",start_date="2024-01-01",end_date="2025-12-31")
    plan["confirmed"]=True
    for s,scope in zip(plan["sheets"],("Synthetic penalty","Synthetic director scope","Synthetic permit")):
        s["include"]=True;s["fixed_matters"]=[scope]
    return tabs,plan,sha,links

class WizardTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix="r99-fictional-");self.addCleanup(self.tmp.cleanup);self.base=Path(self.tmp.name)
        self.source=self.base/"ordinary.xlsx";ordinary(self.source);self.stage=self.base/"staging"
        self.root=tk.Tk();self.root.withdraw();self.addCleanup(self.root.destroy)
        self.app=Workbench(self.root);self.root.update()
    def click(self,b):b.invoke();self.root.update()
    def fill(self,source=None,stage=None,manual_override=False):
        self.click(self.app.buttons["case_import"]);w=self.app.case_window;w.window.withdraw()
        w.source_var.set(str(source or self.source));w.output_var.set(str(stage or self.stage));self.click(w.inspect_btn)
        for k,v in {"project_type":"IPO","board":"主板","start_date":"2024-01-01","end_date":"2025-12-31"}.items():w.project_vars[k].set(v)
        for ix,role,mode,scope in [(1,"issuer","none","Synthetic penalty"),(2,"","column_name","Synthetic director scope"),(3,"subsidiary","column_name","Synthetic permit")]:
            w.tree.selection_set(str(ix));self.root.update()
            if ix==3:
                if manual_override:
                    self.assertEqual(choice_value(w.parent_var.get()),"")
                    self.assertFalse(w.col_vars["parent_name"].get())
                    w.col_vars["parent_name"].set("2")
                else:
                    self.assertEqual(w.col_vars["parent_name"].get(),"2")
                    self.assertEqual(choice_value(w.parent_var.get()),"column_name")
            w.include_var.set(True);w.fixed_role_var.set(role);w.parent_var.set(mode)
            if ix==2:
                w.roles_text.delete("1.0","end");w.roles_text.insert("1.0","董事=director")
            w.matters_text.delete("1.0","end");w.matters_text.insert("1.0",scope);self.root.update()
        return w
    def convert(self,w):
        with patch("lztcore.case_import_ui.messagebox.askyesno",return_value=True),patch("lztcore.case_import_ui.messagebox.showinfo"),patch("lztcore.case_import_ui.messagebox.showerror") as err:
            w.confirm_var.set(True);self.click(w.convert_btn)
            self.assertFalse(err.called,w.status_var.get())
        self.assertEqual(w.last_result["subjects"],3);self.assertEqual(w.last_result["matters"],3)
        self.assertEqual(str(w.continue_btn.cget("state")),"normal")
        self.assertEqual(w.last_result["fingerprint"],case_stage.check_stage(Path(w.output_var.get()))["fingerprint"])
    def valid_different_stage(self):
        source=self.base/"other.xlsx";ordinary(source,changed=True)
        tabs,plan,sha,links=set_plan(source);out=self.base/"different"
        core.save_output(out,core.build(tabs,plan,sha,links))
        return out
    def test_actual_r98_equivalent_continue_no_stage_reselection(self):
        before=H(self.source);w=self.fill()
        self.assertEqual(str(w.continue_btn.cget("state")),"disabled")
        with patch("lztcore.case_import_ui.messagebox.showerror"),patch("lztcore.desktop.messagebox.askyesno") as confirm:
            w.continue_import();self.assertFalse(confirm.called)
        self.convert(w)
        # Cancel final (separate) approval, no project folder or stage picker.
        with patch("lztcore.desktop.messagebox.askyesno",return_value=False) as confirm,patch("lztcore.desktop.filedialog.askdirectory") as choose:
            self.click(w.continue_btn);self.assertTrue(confirm.called);self.assertFalse(choose.called)
        self.assertIsNone(self.app.p);self.assertTrue(self.stage.exists())
        with patch("lztcore.desktop.messagebox.askyesno",return_value=True) as confirm,patch("lztcore.desktop.filedialog.askdirectory",return_value=str(self.base)) as choose,patch("lztcore.desktop.simpledialog.askstring",return_value="new-project"):
            self.click(w.continue_btn);self.assertEqual(confirm.call_count,1);self.assertEqual(choose.call_count,1)
        project=self.base/"new-project";self.assertEqual(self.app.p,project)
        tasks=workflow.snapshot(project);self.assertEqual(len(tasks),3)
        self.assertTrue(all(t["status"]=="pending" and not t["history"] and not t["evidence"] for t in tasks.values()))
        issuer=next(t["subject"]["subject_id"] for t in tasks.values() if t["subject"]["role"]=="issuer")
        sub=next(t["subject"] for t in tasks.values() if t["subject"]["role"]=="subsidiary")
        self.assertEqual(sub["parent_id"],issuer);self.assertEqual(sub["holding_pct"],"60")
        self.assertEqual(H(self.source),before)
        self.assertTrue(all(H(project/"_case_import"/n)==H(self.stage/n) for n in case_stage.FILES))
        self.assertFalse(w.window.winfo_exists())
    def test_ambiguous_parent_headers_no_automatic_ownership(self):
        src=self.base/"ambiguous.xlsx";ordinary(src,ambiguous=True)
        tabs,plan,sha,links=set_plan(src);s=plan["sheets"][2]
        self.assertEqual(s["ambiguous_header_candidates"]["parent_name"],[2,4])
        self.assertNotIn("parent_name",s["columns"]);self.assertEqual(s["parent_mode"],"")
        with self.assertRaises(core.InputError):core.build(tabs,plan,sha,links)
        w=self.fill(src,self.stage,manual_override=True)
        self.convert(w)
        self.assertEqual(w.last_result["subjects"],3)
    def test_valid_different_stage_rejected_before_confirmation(self):
        w=self.fill();self.convert(w);original=w.last_result["fingerprint"];other=self.valid_different_stage()
        different=case_stage.check_stage(other)["fingerprint"];self.assertNotEqual(original,different)
        # Even self-consistent changed data in same directory cannot silently replace the wizard's pinned result.
        for n in case_stage.FILES:shutil.copyfile(other/n,self.stage/n)
        self.assertEqual(case_stage.check_stage(self.stage)["fingerprint"],different)
        with patch("lztcore.desktop.messagebox.askyesno") as confirm,patch("lztcore.desktop.filedialog.askdirectory") as choose:
            self.click(w.continue_btn);self.assertFalse(confirm.called);self.assertFalse(choose.called)
        self.assertIsNone(self.app.p);self.assertIn("不一致",self.app.status.get())
    def test_stage_change_after_final_confirm_and_existing_dir(self):
        w=self.fill();self.convert(w);other=self.valid_different_stage()
        def alter(*a,**k):
            for n in case_stage.FILES:shutil.copyfile(other/n,self.stage/n)
            return True
        with patch("lztcore.desktop.messagebox.askyesno",side_effect=alter),patch("lztcore.desktop.filedialog.askdirectory",return_value=str(self.base)),patch("lztcore.desktop.simpledialog.askstring",return_value="must-not-exist"):
            self.click(w.continue_btn)
        self.assertFalse((self.base/"must-not-exist").exists());self.assertIsNone(self.app.p)
        self.assertTrue(self.stage.exists())
    def test_source_edit_and_mapping_invalidate_continue(self):
        w=self.fill();self.convert(w)
        w.col_vars["holding_pct"].set("2")
        self.assertEqual(str(w.continue_btn.cget("state")),"disabled")
        with patch("lztcore.desktop.messagebox.askyesno") as confirm,patch("lztcore.case_import_ui.messagebox.showerror"):
            w.continue_import()
            self.assertFalse(confirm.called)
        w.window.destroy()
        second=self.base/"staging2";w=self.fill(stage=second);self.convert(w)
        ordinary(self.source,changed=True)
        with patch("lztcore.desktop.messagebox.askyesno") as confirm,patch("lztcore.case_import_ui.messagebox.showerror"):
            self.click(w.continue_btn);self.assertFalse(confirm.called)
        self.assertEqual(str(w.continue_btn.cget("state")),"disabled");self.assertIsNone(self.app.p)
    def test_source_changes_during_final_confirmation(self):
        w=self.fill();self.convert(w)
        def alter(*a,**k):ordinary(self.source,changed=True);return True
        with patch("lztcore.desktop.messagebox.askyesno",side_effect=alter),patch("lztcore.desktop.filedialog.askdirectory",return_value=str(self.base)),patch("lztcore.desktop.simpledialog.askstring",return_value="source-changed"):
            self.click(w.continue_btn)
        self.assertFalse((self.base/"source-changed").exists())
        self.assertIsNone(self.app.p);self.assertEqual(str(w.continue_btn.cget("state")),"disabled")
    def test_exact_ui_semantic_mapping_pin_even_without_trace(self):
        w=self.fill();self.convert(w)
        # Simulates a changed saved sheet mapping not delivered through a normal UI trace.
        w.plan["sheets"][0]["fixed_matters"]=["A different fictional scope"]
        self.assertEqual(str(w.continue_btn.cget("state")),"normal")
        with patch("lztcore.desktop.messagebox.askyesno") as confirm,patch("lztcore.case_import_ui.messagebox.showerror"):
            self.click(w.continue_btn);self.assertFalse(confirm.called)
        self.assertEqual(str(w.continue_btn.cget("state")),"disabled")
        self.assertIsNone(self.app.p)
    def test_audit_task_mismatch_and_no_overwrite(self):
        w=self.fill();self.convert(w)
        existing=self.base/"existing";existing.mkdir();(existing/"keep.txt").write_text("keep",encoding="utf8")
        with patch("lztcore.desktop.messagebox.askyesno",return_value=True),patch("lztcore.desktop.filedialog.askdirectory",return_value=str(self.base)),patch("lztcore.desktop.simpledialog.askstring",return_value="existing"),patch("lztcore.case_import_ui.messagebox.showerror"):
            self.click(w.continue_btn)
        self.assertEqual((existing/"keep.txt").read_text(encoding="utf8"),"keep");self.assertIsNone(self.app.p)
        a=self.stage/"import-review.json";data=json.loads(a.read_text(encoding="utf8"));data["source_locations"][0]["matter_id"]="WRONG"
        a.write_text(json.dumps(data,ensure_ascii=False),encoding="utf8")
        with patch("lztcore.desktop.messagebox.askyesno") as confirm:self.click(w.continue_btn);self.assertFalse(confirm.called)
        self.assertIsNone(self.app.p)

if __name__=="__main__":unittest.main()
