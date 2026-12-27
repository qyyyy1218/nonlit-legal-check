"""Real native checklist controls, synthetic local projects only."""
import hashlib,json,shutil,sqlite3,tempfile,tkinter as tk,unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from lztcore.desktop import Workbench
from lztcore import workflow,batch_review,queueplan

NOTE="Fictional operator confirmed the displayed draft scope."
def H(p):return hashlib.sha256(p.read_bytes()).hexdigest()
class BatchReviewUi(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix="r151-fictional-")
        self.addCleanup(self.tmp.cleanup)
        self.base=Path(self.tmp.name)
        self.root=tk.Tk();self.root.withdraw();self.addCleanup(self.root.destroy)
        self.app=Workbench(self.root)
        self.project=self.base/"fictional-project"
        workflow.demo(self.project)
        self.app.open_project(self.project)
        self.root.update()
        self.w=self.app.batch_panel
        self.no_browser=patch("lztcore.desktop.webbrowser.open",side_effect=AssertionError("No network"))
        self.no_browser.start();self.addCleanup(self.no_browser.stop)
    def click(self,button):
        button.invoke();self.root.update()
    def open(self):
        self.click(self.app.buttons["batch_review"])
        self.assertTrue(self.w.active)
        self.assertFalse(self.w.selected)
        self.assertFalse(self.w.checked.get())
        self.assertTrue(self.w.commit_btn.instate(["disabled"]))
        return self.w
    def choose(self,*ids):
        for key in ids:
            self.w.tree.focus(key)
            self.w.space(None)
        self.root.update()
    def preview(self,*ids):
        self.choose(*ids)
        self.w.note.set(NOTE);self.root.update()
        self.click(self.w.preview_btn)
        self.assertIsNotNone(self.w.fresh,self.w.state.get())
    def mutate(self,key,fn):
        with closing(workflow.connect(self.project)) as db,db:
            db.execute("BEGIN IMMEDIATE")
            obj=json.loads(db.execute("SELECT body FROM tasks WHERE id=?",(key,)).fetchone()[0])
            fn(obj)
            db.execute("UPDATE tasks SET body=? WHERE id=?",(workflow.dump(obj),key))
    def test_default_none_cancel_and_focus_not_selection(self):
        old=H(self.project/"workflow.db");w=self.open()
        w.tree.selection_set("M03");self.root.update()
        self.assertFalse(w.selected)
        self.choose("M01","M02")
        self.assertFalse(w.selected)
        self.preview("M03","M05")
        self.assertEqual(list(w.selected),["M03","M05"])
        self.assertFalse(w.checked.get())
        self.click(w.confirm)
        self.assertTrue(w.checked.get())
        self.click(w.back)
        self.assertFalse(w.active)
        self.assertEqual(H(self.project/"workflow.db"),old)
        self.open()
    def test_actual_preview_and_confirmation_only_bound_items(self):
        old=H(self.project/"workflow.db")
        self.open();self.preview("M03","M05")
        f=self.w.fresh
        self.assertEqual(H(self.project/"workflow.db"),old)
        content=self.w.details.get("1.0","end")
        for i in f["items"]:
            for v in (i["subject_name"],i["subject_id"],i["role_label"],i["matter"],i["start_date"],i["end_date"],i["revision"]):
                self.assertIn(v,content)
            for flag in i["flags"]:self.assertIn(flag,content)
            for suggestion in i["reference_suggestions"]:self.assertIn(suggestion["source"],content)
        self.assertIn(f["digest"],content)
        self.assertTrue(self.w.commit_btn.instate(["disabled"]))
        self.click(self.w.commit_btn)
        self.assertEqual(H(self.project/"workflow.db"),old)
        self.click(self.w.confirm)
        with patch.object(batch_review,"commit",wraps=batch_review.commit) as c:
            self.click(self.w.commit_btn)
            c.assert_called_once_with(self.project,["M03","M05"],note=NOTE,digest=f["digest"],confirm=True)
        tasks=workflow.snapshot(self.project)
        self.assertEqual(tasks["M03"]["status"],"approved")
        self.assertEqual(tasks["M05"]["status"],"approved")
        self.assertEqual(tasks["M04"]["status"],"pending")
        self.assertFalse(tasks["M03"]["evidence"])
        self.assertIn("2 / 2",self.w.details.get("1.0","end"))
        self.assertTrue(self.w.commit_btn.instate(["disabled"]))
        self.click(self.w.back)
        self.open()
        self.choose("M03")
        self.assertFalse(self.w.selected)
    def test_reason_and_selection_invalidate(self):
        self.open();old=H(self.project/"workflow.db")
        self.preview("M03","M04");self.click(self.w.confirm)
        self.w.note.set("Changed reason");self.root.update()
        self.assertIsNone(self.w.fresh);self.assertFalse(self.w.checked.get())
        self.click(self.w.preview_btn);self.click(self.w.confirm)
        self.choose("M05")
        self.assertIsNone(self.w.fresh);self.assertFalse(self.w.checked.get())
        self.click(self.w.commit_btn)
        self.assertEqual(H(self.project/"workflow.db"),old)
    def test_refresh_and_project_change_drop_selection(self):
        self.open();self.preview("M03");self.click(self.w.confirm)
        self.app.refresh();self.root.update();self.assertFalse(self.w.active)
        self.open();self.preview("M03");self.click(self.w.confirm)
        second=self.base/"other";workflow.demo(second)
        self.app.open_project(second);self.root.update()
        self.assertFalse(self.w.active);self.assertIsNone(self.w.fresh);self.assertFalse(self.w.selected)
        self.assertEqual(workflow.snapshot(self.project)["M03"]["status"],"pending")
        self.assertEqual(workflow.snapshot(second)["M03"]["status"],"pending")
    def test_stale_external_pause_does_not_write(self):
        self.open();self.preview("M03","M04")
        self.click(self.w.confirm)
        workflow.update(self.project,"M04","pause","Fictional other reviewer")
        self.click(self.w.commit_btn)
        self.assertEqual(workflow.snapshot(self.project)["M03"]["status"],"pending")
        self.assertEqual(workflow.snapshot(self.project)["M04"]["status"],"paused")
        self.assertIn("未开始保存",self.w.details.get("1.0","end"))
    def test_preexisting_risk_refuses_preview(self):
        self.open();self.choose("M05");self.w.note.set(NOTE)
        self.mutate("M05",lambda o:o.update(flags=[]))
        old=H(self.project/"workflow.db")
        self.click(self.w.preview_btn)
        self.assertIsNone(self.w.fresh);self.assertTrue(self.w.commit_btn.instate(["disabled"]))
        self.assertEqual(H(self.project/"workflow.db"),old)
    def test_real_partial_mid_commit_and_no_retry(self):
        self.open();self.preview("M03","M04","M05");self.click(self.w.confirm)
        normal=workflow.update
        def interrupt(root,key,action,note,*a,**kw):
            if key=="M04":normal(root,key,"pause","Fictional other reviewer")
            return normal(root,key,action,note,*a,**kw)
        with patch.object(workflow,"update",side_effect=interrupt):
            self.click(self.w.commit_btn)
        t=workflow.snapshot(self.project)
        self.assertEqual([t[k]["status"] for k in ["M03","M04","M05"]],["approved","paused","pending"])
        detail=self.w.details.get("1.0","end")
        self.assertIn("1 / 3",detail);self.assertIn("失败或未确认",detail);self.assertIn("未尝试",detail)
        self.assertTrue(self.w.commit_btn.instate(["disabled"]))
        old=H(self.project/"workflow.db");self.click(self.w.commit_btn)
        self.assertEqual(H(self.project/"workflow.db"),old)
    def test_old_version_before_preview_refused(self):
        self.open();self.choose("M03");self.w.note.set(NOTE)
        # Change a structurally valid selected field while retaining pending state.
        self.mutate("M03",lambda o:o["matter"].update(end_date="2025-11-30"))
        self.click(self.w.preview_btn)
        self.assertIsNone(self.w.fresh)
        self.assertTrue(self.w.commit_btn.instate(["disabled"]))

    def assert_empty_batch(self):
        self.assertFalse(self.w.active)
        self.assertFalse(self.w.selected)
        self.assertIsNone(self.w.fresh)
        self.assertFalse(self.w.checked.get())
        self.assertEqual(self.w.note.get(),"")
        self.assertIsNone(self.w.project)
        self.assertTrue(self.w.commit_btn.instate(["disabled"]))
    def test_real_overview_button_and_same_tab_return_drop_consent(self):
        self.open();self.preview("M03","M05");self.click(self.w.confirm)
        old=H(self.project/"workflow.db")
        self.assertEqual(self.app.tabs.index("current"),0)
        with patch.object(batch_review,"commit",wraps=batch_review.commit) as c:
            self.click(self.app.overview_button)
            self.assertTrue(self.app.home.visible)
            self.assert_empty_batch()
            # Same notebook tab; no NotebookTabChanged is required.
            self.click(self.app.home.primary)
            self.assertFalse(self.app.home.visible)
            self.assertEqual(self.app.tabs.index("current"),0)
            self.assert_empty_batch()
            self.open()
            self.click(self.w.commit_btn)
            c.assert_not_called()
        self.assertEqual(H(self.project/"workflow.db"),old)
    def test_rail_same_tab_and_keyboard_navigation_drop_consent(self):
        old=H(self.project/"workflow.db")
        self.open();self.preview("M03");self.click(self.w.confirm)
        self.click(self.app.nav[0])
        self.assert_empty_batch()
        self.open();self.preview("M04");self.click(self.w.confirm)
        self.app.navigate(0);self.root.update()
        self.assert_empty_batch()
        self.open();self.preview("M05");self.click(self.w.confirm)
        self.click(self.app.nav[1]);self.assert_empty_batch()
        self.click(self.app.nav[0]);self.assert_empty_batch()
        self.assertEqual(H(self.project/"workflow.db"),old)
    def test_direct_home_reentry_and_same_project_open_reset(self):
        old=H(self.project/"workflow.db")
        self.open();self.preview("M03");self.click(self.w.confirm)
        # Defence for an existing direct Home.show caller: navigate() on
        # reentry must invalidate the entire batch even on tab zero.
        self.app.home.show();self.root.update()
        self.click(self.app.home.primary)
        self.assert_empty_batch()
        self.open();self.preview("M05");self.click(self.w.confirm)
        with patch("lztcore.desktop.filedialog.askdirectory",return_value=str(self.project)):
            self.click(self.app.buttons["open_project"])
        self.assert_empty_batch()
        self.assertEqual(H(self.project/"workflow.db"),old)
    def test_clone_project_identity_and_return_never_reuse_preview(self):
        self.open();self.preview("M03");self.click(self.w.confirm)
        p=self.w.fresh
        other=self.base/"clone"
        shutil.copytree(self.project,other)
        old=(H(self.project/"workflow.db"),H(other/"workflow.db"))
        self.click(self.app.overview_button);self.assert_empty_batch()
        with patch("lztcore.desktop.filedialog.askdirectory",return_value=str(other)):
            self.click(self.app.home.open_button)
        self.assert_empty_batch()
        self.assertTrue(self.app.home.visible)
        self.click(self.app.home.primary)
        self.open();self.preview("M03")
        self.assertNotEqual(self.w.fresh["project_identity"],p["project_identity"])
        self.assertNotEqual(self.w.fresh["digest"],p["digest"])
        self.assertFalse(self.w.checked.get())
        self.click(self.app.overview_button);self.assert_empty_batch()
        with patch("lztcore.desktop.filedialog.askdirectory",return_value=str(self.project)):
            self.click(self.app.home.open_button)
        self.click(self.app.home.primary)
        self.assert_empty_batch()
        self.assertEqual((H(self.project/"workflow.db"),H(other/"workflow.db")),old)

if __name__=="__main__":unittest.main(verbosity=2)

