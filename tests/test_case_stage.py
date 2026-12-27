import hashlib
import os
from datetime import datetime
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import tkinter as tk
import unittest
from unittest.mock import patch
from lztcore.desktop import Workbench
from lztcore import workflow

BASE=Path(__file__).resolve().parent.parent

class StageTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix="lzt-stage-")
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.source=self.root/"source.csv";self.plan=self.root/"plan.json";self.stage=self.root/"stage"
        self.source.write_text("名称,角色,所属企业,持股比例,核查事项\n虚构甲,发行人,,,基础核查\n虚构乙,子公司,虚构甲,30%,许可核查\n",encoding="utf-8-sig")
        self.before=self.source.read_bytes()
        self.run_cli("case-import","inspect",self.source,self.plan)
        plan=json.loads(self.plan.read_text(encoding="utf8"))
        self.assertFalse(plan["confirmed"]);self.assertNotIn("虚构甲",str(plan))
        plan["confirmed"]=True
        plan["project"]={"project_type":"再融资","board":"主板","start_date":"2024-01-01","end_date":"2025-12-31"}
        plan["sheets"][0]["include"]=True
        self.plan.write_text(json.dumps(plan,ensure_ascii=False),encoding="utf8")
        self.run_cli("case-import","convert",self.source,self.plan,self.stage,"--confirm")
        self.assertEqual(self.before,self.source.read_bytes())

    def run_cli(self,*args,code=0,no_site=False):
        flags=["-S"] if no_site else []
        r=subprocess.run([sys.executable,*flags,"-B","-X","utf8","-m","lztcore",*map(str,args)],cwd=BASE,capture_output=True,encoding="utf8",timeout=25)
        self.assertEqual(r.returncode,code,(r.stdout,r.stderr))
        self.assertNotIn("虚构甲",r.stderr)
        return json.loads(r.stdout) if not code else r.stderr

    def test_stage_to_project_immutable_snapshot_and_no_approval(self):
        preview=self.run_cli("case-stage","check",self.stage,no_site=True)
        self.assertEqual((preview["subjects"],preview["matters"]), (2,2))
        self.assertFalse(preview["verified"]);self.assertNotIn("虚构甲",str(preview))
        dest=self.root/"new_project"
        self.run_cli("case-stage","import",self.stage,dest,"--fingerprint",preview["fingerprint"],code=3)
        self.assertFalse(dest.exists())
        self.run_cli("case-stage","import",self.stage,dest,"--fingerprint",preview["fingerprint"],"--confirm",no_site=True)
        data=workflow.snapshot(dest)
        self.assertEqual(len(data),2)
        self.assertTrue(all(t["status"]=="pending" and not t["history"] and not t["evidence"] for t in data.values()))
        self.assertEqual({p.name:p.read_bytes() for p in self.stage.iterdir()},{p.name:p.read_bytes() for p in (dest/"_case_import").iterdir()})
        self.assertEqual(self.before,self.source.read_bytes())
        self.run_cli("case-stage","import",self.stage,dest,"--fingerprint",preview["fingerprint"],"--confirm",code=2)
        self.assertEqual(len(workflow.snapshot(dest)),2)

    def test_changed_stage_and_rehashed_cross_audit_refuse(self):
        preview=self.run_cli("case-stage","check",self.stage)
        source=self.stage/"matters.csv"
        original=source.read_bytes();source.write_bytes(original+b" ")
        self.run_cli("case-stage","check",self.stage,code=2)
        self.run_cli("case-stage","import",self.stage,self.root/"bad","--fingerprint",preview["fingerprint"],"--confirm",code=2)
        source.write_bytes(original)
        audit=self.stage/"import-review.json";obj=json.loads(audit.read_text(encoding="utf8"))
        obj["note"]="合成备注变更"
        audit.write_text(json.dumps(obj,ensure_ascii=False),encoding="utf8")
        second=self.run_cli("case-stage","check",self.stage)
        self.assertNotEqual(second["fingerprint"],preview["fingerprint"])
        self.run_cli("case-stage","import",self.stage,self.root/"stale","--fingerprint",preview["fingerprint"],"--confirm",code=2)
        self.assertFalse((self.root/"stale").exists())
        audit=self.stage/"import-review.json";obj=json.loads(audit.read_text(encoding="utf8"))
        obj["project"]["board"]="合成错误板块"
        audit.write_text(json.dumps(obj,ensure_ascii=False),encoding="utf8")
        self.run_cli("case-stage","check",self.stage,code=2)
        self.assertFalse((self.root/"bad").exists())

    def test_actual_workbench_stage_button(self):
        try:r=tk.Tk()
        except tk.TclError:self.skipTest("Tk display unavailable")
        r.withdraw();self.addCleanup(r.destroy)
        app=Workbench(r)
        with patch("lztcore.desktop.filedialog.askdirectory",side_effect=[str(self.stage),str(self.root)]), \
             patch("lztcore.desktop.messagebox.askyesno",return_value=True), \
             patch("lztcore.desktop.simpledialog.askstring",return_value="case_gui"):
            app.buttons["case_stage"].invoke();r.update()
        self.assertEqual(app.p,self.root/"case_gui")
        self.assertIn("仍待人工审核",app.status.get())
        actual=workflow.snapshot(app.p)
        self.assertTrue(all(t["status"]=="pending" and not t["evidence"] for t in actual.values()))


    def test_multisheet_mapping_window_to_workbench_actual(self):
        try:import openpyxl
        except ImportError:self.skipTest("optional openpyxl unavailable")
        try:r=tk.Tk()
        except tk.TclError:self.skipTest("Tk display unavailable")
        r.withdraw();self.addCleanup(r.destroy)
        app=Workbench(r)
        self.assertNotEqual(str(app.buttons["case_import"]["state"]),"disabled")
        app.buttons["case_import"].invoke()
        wiz=app.case_window;wiz.window.withdraw();r.update()
        workbook=self.root/"multisheet.xlsx";out=self.root/"multistage"
        wb=openpyxl.Workbook();a=wb.active;a.title="发行人"
        a.append(["名称","不展示原始表头"]);a.append(["虚构甲企业","虚构秘密值"])
        a=wb.create_sheet("人员");a.append(["姓名","职务","所属公司","报告期起始日","报告期截止日"])
        a.append(["虚构同名","董事","虚构甲企业",datetime(2024,1,1),datetime(2025,12,31)])
        a.append(["虚构同名","监事","虚构甲企业",datetime(2024,1,1),datetime(2025,12,31)])
        a=wb.create_sheet("子公司");a.append(["公司名称","所属企业","持股比例"])
        a.append(["虚构乙企业","虚构甲企业",.3]);a["C2"].number_format="0.00%"
        wb.save(workbook);before=workbook.read_bytes()
        with patch("lztcore.case_import_ui.messagebox.askyesno",return_value=True), \
             patch("lztcore.case_import_ui.messagebox.showinfo"), \
             patch("lztcore.case_import_ui.messagebox.showerror") as error:
            wiz.source_var.set(str(workbook));wiz.output_var.set(str(out));wiz.inspect_btn.invoke();r.update()
            self.assertIsNotNone(wiz.plan)
            self.assertNotIn("虚构秘密值",wiz.raw_preview.get("1.0","end"))
            self.assertTrue(all(not s["include"] for s in wiz.plan["sheets"]))
            for k,v in {"project_type":"IPO","board":"主板","start_date":"2024-01-01","end_date":"2025-12-31"}.items():
                wiz.project_vars[k].set(v)
            def edit(w,text):
                w.delete("1.0","end");w.insert("1.0",text);r.update()
            for ix,role,mode,matters in [(1,"issuer","none","合成基础核查"),(2,"","column_name","合成任职核查"),(3,"subsidiary","column_name","合成许可核查\n合成信用核查")]:
                wiz.tree.selection_set(str(ix));r.update()
                wiz.include_var.set(True);wiz.fixed_role_var.set(role);wiz.parent_var.set(mode)
                if ix==2:edit(wiz.roles_text,"董事=director\n监事=supervisor")
                edit(wiz.matters_text,matters)
            wiz.confirm_var.set(True);wiz.convert_btn.invoke();r.update()
            error.assert_not_called()
            self.assertEqual(wiz.last_result["subjects"],4);self.assertEqual(wiz.last_result["matters"],5)
            self.assertEqual(before,workbook.read_bytes())
        wiz.window.destroy()
        with patch("lztcore.desktop.filedialog.askdirectory",side_effect=[str(out),str(self.root)]), \
             patch("lztcore.desktop.messagebox.askyesno",return_value=True), \
             patch("lztcore.desktop.simpledialog.askstring",return_value="multicase"):
            app.buttons["case_stage"].invoke();r.update()
        self.assertEqual(app.p,self.root/"multicase")
        got=workflow.snapshot(app.p)
        self.assertEqual(len(got),5)
        self.assertTrue(all(t["status"]=="pending" and not t["evidence"] and not t["history"] for t in got.values()))
        self.assertTrue((app.p/"_case_import"/"identity_candidates.csv").is_file())
        self.assertEqual(before,workbook.read_bytes())

    def test_mapping_window_hardlink_change_refused(self):
        try:r=tk.Tk()
        except tk.TclError:self.skipTest("Tk display unavailable")
        r.withdraw();self.addCleanup(r.destroy)
        app=Workbench(r);app.buttons["case_import"].invoke();wiz=app.case_window;wiz.window.withdraw()
        with patch("lztcore.case_import_ui.messagebox.askyesno",return_value=True), \
             patch("lztcore.case_import_ui.messagebox.showinfo"), \
             patch("lztcore.case_import_ui.messagebox.showerror") as error:
            wiz.source_var.set(str(self.source));wiz.output_var.set(str(self.root/"newstage"));wiz.inspect_btn.invoke();r.update()
            self.assertIsNotNone(wiz.plan)
            for k,v in {"project_type":"IPO","board":"主板","start_date":"2024-01-01","end_date":"2025-12-31"}.items():
                wiz.project_vars[k].set(v)
            wiz.include_var.set(True)
            link=self.root/"link.csv"
            try:os.link(self.source,link)
            except OSError:self.skipTest("hardlink unavailable")
            wiz.source_var.set(str(link));wiz.confirm_var.set(True);wiz.convert_btn.invoke();r.update()
            self.assertFalse((self.root/"newstage").exists())
            self.assertIsNone(wiz.last_result);self.assertTrue(error.called)
            self.assertIn("链接",wiz.status_var.get())
