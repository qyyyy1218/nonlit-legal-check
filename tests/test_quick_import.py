import tempfile,unittest,json
from pathlib import Path
from unittest.mock import patch
import openpyxl
from lztcore import case_import as c,quick_import as q

def sample(path):
    w=openpyxl.Workbook();t=w.active;t.title="网络核查清单"
    t.append(["序号","查询对象","身份 / 职务","统一社会信用代码/身份证号","核查期间","信用中国","中国执行信息公开网","备注"])
    t.append([1,"虚构企业甲","发行人","SYNTHETIC-CODE","最近三年",None,"——",None])
    t.append([2,"虚构人员乙","控股股东、实际控制人；董事长、总经理","SYNTHETIC-PERSON-SECRET","最近一年",None,None,None])
    t.append([3,"虚构对象丙",None,None,None,"原表已有记录",None,None])
    a=w.create_sheet("核查网站");a.append(["序号","网站","网址"]);a.append([1,"信用中国","https://example.com/credit"]);a.append([2,"中国执行信息公开网","https://example.com/court"])
    w.save(path)

def parse(path):
    b,sha=c.read_source(path);t,links=c.workbook(path,b);return q.read(t,sha,links,path.name)

class QuickImportTests(unittest.TestCase):
    def test_direct_read_save_reopen(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"case.xlsx";sample(p);before=p.read_bytes();d=parse(p)
            self.assertEqual((len(d["subjects"]),len(d["channels"]),len(d["tasks"])),(3,2,6))
            self.assertEqual(q.counts(d),{q.STATUS_PENDING:4,q.STATUS_MARKER:1,q.STATUS_ANNOTATED:1,q.STATUS_NA:0})
            self.assertEqual(d["subjects"][1]["period"],"最近一年")
            self.assertEqual(d["subjects"][1]["role"],"控股股东、实际控制人；董事长、总经理")
            self.assertEqual(d["channels"][0]["url"],"https://example.com/credit")
            self.assertEqual(len(d["warnings"]),2)
            root=q.save(Path(tmp)/"out",d,p);self.assertEqual(q.load(root),d)
            self.assertNotIn("SYNTHETIC-PERSON-SECRET",(root/q.FILE).read_text(encoding="utf-8"))
            self.assertNotIn("SYNTHETIC-CODE",(root/"checklist-tasks.csv").read_text(encoding="utf-8-sig"))
            self.assertEqual(before,p.read_bytes())
            with self.assertRaises(c.InputError):q.save(root,d,p)
    def test_mutated_source_and_hidden_or_formula(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"case.xlsx";sample(p);d=parse(p)
            w=openpyxl.load_workbook(p);w.active["F2"]="=1+1";w.save(p)
            with self.assertRaises(c.InputError):q.save(Path(tmp)/"out",d,p)
            with self.assertRaises(c.InputError):parse(p)
            w.active["F2"]=None;w.active.column_dimensions["F"].hidden=True;w.save(p)
            with self.assertRaises(c.InputError):parse(p)
    def test_original_mark_is_not_a_result(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"case.xlsx";sample(p);d=parse(p)
            self.assertTrue(all("查无" not in t["status"] for t in d["tasks"]))
            self.assertEqual(d["tasks"][1]["status"],q.STATUS_MARKER)

class QuickGuiTests(unittest.TestCase):
    def test_main_import_click_and_reopen(self):
        import tkinter as tk
        from lztcore.desktop import Workbench
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/"case.xlsx";sample(path)
            root=tk.Tk();self.addCleanup(root.destroy)
            app=Workbench(root);app.home.primary.invoke();root.update()
            wizard=app.case_window;wizard.source_var.set(str(path));wizard.inspect_btn.invoke();root.update()
            v=wizard.matrix_view
            self.assertTrue(v.winfo_ismapped());self.assertFalse(wizard.outer.winfo_ismapped())
            self.assertEqual(len(v.tree.get_children()),3)
            with patch("lztcore.quick_import_ui.filedialog.askdirectory",return_value=tmp):
                v.import_btn.invoke();root.update()
            dest=Path(tmp)/"case-网核项目";self.assertTrue((dest/q.FILE).exists())
            self.assertEqual(len(q.load(dest)["tasks"]),6)
            app.open_project(dest);root.update()
            v=app.matrix_window
            self.assertEqual(len(v.tree.get_children()),4)
            v.filter.set("全部");root.update();self.assertEqual(len(v.tree.get_children()),6)
