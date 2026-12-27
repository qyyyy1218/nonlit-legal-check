"""Actual local lawyer homepage walkthrough; no browser or real credentials."""
from pathlib import Path
from hashlib import sha256
import tempfile,unittest
from unittest.mock import patch
import tkinter as tk
from datetime import datetime
import openpyxl
from lztcore.desktop import Workbench
from lztcore.lawyer_home import home_facts
from lztcore import workflow

def h(p):return sha256(p.read_bytes()).hexdigest()
def db_hashes(project):
    return {n:h(project/n) if (project/n).is_file() else None for n in ("workflow.db","queueplan.db")}

def ordinary(path):
    wb=openpyxl.Workbook()
    a=wb.active;a.title="发行人";a.append(["名称"]);a.append(["虚构发行人甲"])
    a=wb.create_sheet("董事");a.append(["姓名","职务","所属公司","报告期开始日","报告期截止日"])
    a.append(["虚构董事","董事","虚构发行人甲",datetime(2024,1,1),datetime(2025,12,31)])
    a=wb.create_sheet("子公司");a.append(["公司名称","上级企业","持股比例"])
    a.append(["虚构子公司","虚构发行人甲",.6]);a["C2"].number_format="0.00%";wb.save(path)

class LawyerHomeTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix="lawyer-home-synthetic-")
        self.addCleanup(self.tmp.cleanup)
        self.base=Path(self.tmp.name)
        self.root=tk.Tk();self.root.withdraw();self.addCleanup(self.root.destroy)
        self.app=Workbench(self.root);self.home=self.app.home;self.root.update()
        self.no_network=patch("lztcore.desktop.webbrowser.open",side_effect=AssertionError("unexpected navigation"))
        self.no_network.start();self.addCleanup(self.no_network.stop)

    def click(self,b):
        b.invoke();self.root.update()

    def test_empty_entry_and_failed_open_does_not_advance(self):
        self.assertTrue(self.home.visible)
        self.assertEqual(len(self.app.tabs.tabs()),5)
        self.assertIsNone(self.app.p)
        self.assertTrue(all(not w.winfo_manager() for w in self.home.layers))
        self.assertFalse(self.home.go(2))
        self.assertFalse(self.home.dispatch("export"))
        self.assertFalse(self.home.evidence.grid_info())
        self.assertFalse(self.home.todo.grid_info())
        self.assertFalse(self.home.advanced.grid_info())
        with patch("lztcore.desktop.filedialog.askdirectory",return_value=str(self.base)):
            self.click(self.home.open_button)
        self.assertIsNone(self.app.p)
        self.assertTrue(self.home.visible)
        self.assertIn("操作未完成",self.home.status_label.cget("text"))
        self.assertEqual(list(self.base.iterdir()),[])

    def test_real_home_workbook_to_review_and_evidence(self):
        source=self.base/"fictional.xlsx";stage=self.base/"staging"
        ordinary(source);before=h(source)
        self.click(self.home.primary)
        w=self.app.case_window;w.window.withdraw()
        self.assertIsNone(self.app.p)
        w.source_var.set(str(source));w.output_var.set(str(stage));self.click(w.inspect_btn)
        for k,v in {"project_type":"IPO","board":"主板","start_date":"2024-01-01","end_date":"2025-12-31"}.items():
            w.project_vars[k].set(v)
        for ix,role,mode,scope in [(1,"issuer","none","合成处罚核查"),(2,"","column_name","合成任职核查"),(3,"subsidiary","column_name","合成许可核查")]:
            w.tree.selection_set(str(ix));self.root.update()
            w.include_var.set(True);w.fixed_role_var.set(role);w.parent_var.set(mode)
            if ix==2:
                w.roles_text.delete("1.0","end");w.roles_text.insert("1.0","董事=director")
            w.matters_text.delete("1.0","end");w.matters_text.insert("1.0",scope);self.root.update()
        with patch("lztcore.case_import_ui.messagebox.showerror") as err:
            self.click(w.convert_btn)
            self.assertTrue(err.called)
        self.assertFalse(stage.exists())
        self.assertTrue(self.home.visible)
        with patch("lztcore.case_import_ui.messagebox.askyesno",return_value=True),patch("lztcore.case_import_ui.messagebox.showinfo"),patch("lztcore.case_import_ui.messagebox.showerror") as err:
            w.confirm_var.set(True);self.click(w.convert_btn)
            self.assertFalse(err.called,w.status_var.get())
        self.assertEqual(w.last_result["subjects"],3)
        self.assertEqual(w.last_result["matters"],3)
        with patch("lztcore.desktop.messagebox.askyesno",return_value=False),patch("lztcore.desktop.filedialog.askdirectory") as choose:
            self.click(w.continue_btn)
            self.assertFalse(choose.called)
        self.assertIsNone(self.app.p)
        self.assertTrue(self.home.visible)
        with patch("lztcore.desktop.messagebox.askyesno",return_value=True),patch("lztcore.desktop.filedialog.askdirectory",return_value=str(self.base)),patch("lztcore.desktop.simpledialog.askstring",return_value="合成IPO项目"):
            self.click(w.continue_btn)
        project=self.base/"合成IPO项目"
        self.assertEqual(self.app.p,project)
        self.assertFalse(self.home.visible)
        self.assertTrue(all(x.winfo_manager()=="grid" for x in self.home.layers))
        self.assertEqual(h(source),before)
        tasks=workflow.snapshot(project)
        self.assertEqual(len(tasks),3)
        self.assertTrue(all(t["status"]=="pending" and not t["history"] and not t["evidence"] for t in tasks.values()))
        prior=db_hashes(project)
        self.click(self.app.overview_button)
        self.assertTrue(self.home.visible)
        self.assertEqual(self.home.title.cget("text"),project.name)
        self.assertIn("IPO",self.home.subtitle.cget("text"))
        self.assertIn("虚构发行人甲",self.home.subtitle.cget("text"))
        self.assertIn("3 项清单 · 3 项待审核",self.home.steps[1].cget("text"))
        self.assertFalse(self.home.todo.grid_info())
        self.assertEqual(self.home.steps[3].cget("text"),"")
        self.click(self.home.primary);self.assertEqual(self.app.tabs.index("current"),0)
        self.assertEqual(len(self.app.tree.get_children()),3)
        self.click(self.app.overview_button);self.click(self.home.evidence)
        self.assertEqual(self.app.tabs.index("current"),2)
        self.assertEqual(prior,db_hashes(project))

    def test_open_existing_and_genuine_waiting_handoff(self):
        project=self.base/"offline-demo"
        r=self.app.cli("bridge","demo-start",project)
        self.assertEqual(r.code,0,r.detail)
        with patch("lztcore.desktop.filedialog.askdirectory",return_value=str(project)):
            self.click(self.home.open_button)
        self.assertTrue(self.home.visible)
        self.assertEqual(self.app.p,project)
        self.assertTrue(self.home.todo.grid_info())
        self.assertIn("1 项需本人处理",self.home.steps[2].cget("text"))
        before={n:h(project/n) for n in ("workflow.db","queueplan.db")}
        self.click(self.home.todo)
        # No selected business matter: never silently operate on another one.
        self.assertEqual(self.app.tabs.index("current"),0)
        iid=next(i for i,(s,j) in self.app.rows.items() if s=="demo" and j["review"]=="approved")
        self.app.tree.selection_set(iid);self.root.update();self.app.on_select()
        self.click(self.app.overview_button);self.click(self.home.todo)
        self.assertEqual(self.app.tabs.index("current"),1)
        self.assertEqual(before,{n:h(project/n) for n in before})

    def test_home_counts_unique_matters_and_no_false_handoff(self):
        a={"matter_id":"M1","role":"issuer","name":"合成公司","project_type":"IPO","review":"pending","state":"blocked"}
        b={**a,"review":"approved","state":"blocked"}
        c={**a,"matter_id":"M2","state":"handed_off","review":"approved"}
        facts=home_facts({"x":("site1",a),"y":("site2",a.copy()),"z":("site3",b),"w":("site1",c)},
                         {"sites":{"site1":{"pause":{"reason":"login"}},"site2":{"pause":{"reason":"captcha"}},"site3":{"pause":{"reason":"denied"}}}})
        self.assertEqual(facts,{"types":["IPO"],"subjects":["合成公司"],"matters":2,"pending":1,"waiting":0,"handed_off":1})

if __name__=="__main__":unittest.main()

