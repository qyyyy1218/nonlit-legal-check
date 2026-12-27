"""Hidden real Tk window tests with synthetic workbooks and actual button invocations."""
import csv
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from datetime import datetime
from pathlib import Path
import tkinter as tk
try:
    import openpyxl
except ImportError:
    raise unittest.SkipTest("optional openpyxl unavailable")

BASE=Path(__file__).resolve().parent
if (BASE.parent/"lztcore"/"case_import_ui.py").is_file():
    from lztcore.case_import_ui import open_window
    CORE=BASE.parent
else:
    from case_import_ui import open_window
    CORE=BASE.parent/"round29-dot-integration"/"candidate"

def records(path):
    with path.open(encoding="utf-8-sig",newline="") as f:return list(csv.DictReader(f))

class GuiCaseTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.p=Path(self.temp.name)
        self.source=self.p/"synthetic.xlsx";self.out=self.p/"result"
        self.make_source()
        self.root=tk.Tk();self.root.withdraw();self.notifications=[];self.confirmations=[]
        def ask(text):self.confirmations.append(text);return True
        self.app=open_window(self.root,notify=lambda level,msg:self.notifications.append((level,msg)),confirm=ask)
        self.app.window.withdraw();self.root.update()
        self.app.source_var.set(str(self.source));self.app.output_var.set(str(self.out))
        self.app.inspect_btn.invoke();self.root.update()
        self.assertIsNotNone(self.app.plan)
    def tearDown(self):
        self.app.window.destroy();self.root.destroy();self.temp.cleanup()
    def make_source(self):
        wb=openpyxl.Workbook();a=wb.active;a.title="发行人"
        a.append(["名称","保密备注表头XYZ"]);a.append(["虚构发行人甲","虚构不要显示数据ABC"])
        p=wb.create_sheet("虚构敏感表名QRS")
        p.append(["姓名","职务","所属公司","报告期起始日","报告期截止日"])
        p.append(["虚构同名人员","董事","虚构发行人甲",datetime(2024,1,1),datetime(2025,12,31)])
        p.append(["虚构同名人员","监事","虚构发行人甲","2024/01/01","2025/12/31"])
        c=wb.create_sheet("子公司")
        c.append(["公司名称","所属企业","持股比例"])
        c.append(["虚构子公司乙","虚构发行人甲",.3]);c["C2"].number_format="0.00%"
        wb.save(self.source)
    def settext(self,w,text):
        w.delete("1.0","end");w.insert("1.0",text);self.root.update()
    def select(self,ix):
        self.app.tree.selection_set(str(ix));self.root.update()
        self.assertEqual(self.app.current,ix)
    def project(self):
        for k,v in {"project_type":"IPO","board":"主板","start_date":"2024-01-01","end_date":"2025-12-31"}.items():
            self.app.project_vars[k].set(v)
    def configure(self):
        a=self.app;self.project()
        self.select(1);a.include_var.set(True);a.fixed_role_var.set("issuer");a.parent_var.set("none")
        self.settext(a.matters_text,"合成基础核查")
        self.select(2);a.include_var.set(True);a.fixed_role_var.set("");a.parent_var.set("column_name")
        self.settext(a.roles_text,"董事=director\n监事=supervisor")
        self.settext(a.matters_text,"合成任职核查")
        self.select(3);a.include_var.set(True);a.fixed_role_var.set("subsidiary");a.parent_var.set("column_name")
        self.settext(a.matters_text,"合成许可核查\n合成信用核查")
        self.root.update()
    def test_actual_buttons_and_workflow(self):
        a=self.app;sha=hashlib.sha256(self.source.read_bytes()).hexdigest()
        self.assertFalse(a.confirm_var.get());self.assertTrue(all(not s["include"] for s in a.plan["sheets"]))
        # Real generate button while unconfirmed must refuse, without creating a directory.
        a.convert_btn.invoke();self.root.update();self.assertFalse(self.out.exists())
        self.assertEqual(self.notifications[-1][0],"error")
        self.configure()
        # Choose output with explicit checkbox and second local confirm dialog.
        a.confirm_var.set(True);a.convert_btn.invoke();self.root.update()
        self.assertEqual(self.notifications[-1][0],"info",self.notifications[-1][1])
        self.assertEqual(a.last_result["subjects"],4);self.assertEqual(a.last_result["matters"],5)
        self.assertFalse(a.last_result["verified"]);self.assertFalse(a.confirm_var.get())
        self.assertEqual(hashlib.sha256(self.source.read_bytes()).hexdigest(),sha)
        data=records(self.out/"subjects.csv")
        self.assertEqual(data[-1]["holding_pct"],"30")
        self.assertEqual(data[1]["name"],data[2]["name"]);self.assertNotEqual(data[1]["subject_id"],data[2]["subject_id"])
        audit=json.loads((self.out/"import-review.json").read_text(encoding="utf8"));self.assertFalse(audit["verified"])
        self.assertEqual(len(audit["source_locations"]),5)
        self.assertNotIn("虚构同名人员",json.dumps(audit,ensure_ascii=False))
        project=self.p/"project"
        r=subprocess.run([sys.executable,"-B","-X","utf8","-m","lztcore","workflow","import",str(project),str(self.out/"subjects.csv"),str(self.out/"matters.csv")],
                         cwd=CORE,capture_output=True,encoding="utf8")
        self.assertEqual(r.returncode,0,r.stderr)
        r=subprocess.run([sys.executable,"-B","-X","utf8","-m","lztcore","workflow","list",str(project)],
                         cwd=CORE,capture_output=True,encoding="utf8")
        self.assertEqual(r.returncode,0,r.stderr);tasks=json.loads(r.stdout)
        self.assertEqual(len(tasks),5);self.assertTrue(all(t["status"]=="pending" for t in tasks.values()))
    def test_wrong_mapping_and_confirm_invalidation(self):
        a=self.app;self.configure()
        a.confirm_var.set(True);a.col_vars["name"].set("");self.root.update()
        self.assertFalse(a.confirm_var.get())
        self.assertIn("未指定名称",a.gaps_var.get())
        a.confirm_var.set(True);a.convert_btn.invoke();self.root.update()
        self.assertEqual(self.notifications[-1][0],"error")
        self.assertFalse(self.out.exists());self.assertFalse(a.confirm_var.get())
        a.col_vars["name"].set("1");a.confirm_var.set(True)
        a.convert_btn.invoke();self.root.update()
        self.assertEqual(self.notifications[-1][0],"info",self.notifications[-1][1]);self.assertTrue(self.out.exists())
    def test_privacy_opt_in_and_source_changed(self):
        a=self.app
        self.assertNotIn("保密备注表头",a.raw_preview.get("1.0","end"))
        self.assertNotIn("虚构不要显示数据ABC",a.raw_preview.get("1.0","end"))
        a.show_raw_var.set(True);a.show_headers();self.root.update()
        self.assertIn("保密备注表头XYZ",a.raw_preview.get("1.0","end"))
        self.assertNotIn("虚构不要显示数据ABC",a.raw_preview.get("1.0","end"))
        self.select(2)
        self.assertIn("虚构敏感表名QRS",a.raw_preview.get("1.0","end"))
        self.assertNotIn("虚构同名人员",a.raw_preview.get("1.0","end"))
        a.show_raw_var.set(False);a.show_headers();self.assertNotIn("虚构敏感表名QRS",a.raw_preview.get("1.0","end"))
        self.configure()
        wb=openpyxl.load_workbook(self.source);wb["发行人"]["B2"]="合成变更";wb.save(self.source)
        a.confirm_var.set(True);a.convert_btn.invoke();self.root.update()
        self.assertEqual(self.notifications[-1][0],"error")
        self.assertFalse(self.out.exists())
        self.assertTrue(all("虚构同名人员" not in msg and "虚构敏感表名QRS" not in msg for _,msg in self.notifications))
    def test_repropose_clears_sheet_and_confirmation(self):
        a=self.app;self.configure();a.confirm_var.set(True);a.header_var.set("1")
        a.repropose();self.root.update()
        self.assertFalse(a.confirm_var.get());self.assertFalse(a.include_var.get())
        self.assertFalse(self.out.exists())

    def test_local_draft_save_and_load(self):
        a=self.app;self.configure()
        draft=self.p/"draft.json"
        with patch("tkinter.filedialog.asksaveasfilename",return_value=str(draft)):
            a.save_proposal()
        obj=json.loads(draft.read_text(encoding="utf8"))
        self.assertFalse(obj["confirmed"]);self.assertTrue(all(s["include"] for s in obj["sheets"]))
        self.assertFalse(self.out.exists())
        a.include_var.set(False)
        with patch("tkinter.filedialog.askopenfilename",return_value=str(draft)):
            a.load_proposal()
        self.root.update()
        self.assertFalse(a.confirm_var.get());self.assertTrue(a.plan["sheets"][2]["include"])
        self.assertFalse(self.out.exists())
        a.confirm_var.set(True);a.convert_btn.invoke();self.root.update()
        self.assertTrue(self.out.exists(),self.notifications[-1])

if __name__=="__main__":unittest.main(verbosity=2)
