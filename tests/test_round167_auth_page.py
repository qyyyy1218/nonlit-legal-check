"""Lawyer-friendly staged authorization UI. Tests use only synthetic projects."""
import hashlib,re,tempfile,tkinter as tk
from tkinter import ttk
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
from lztcore import desktop,proof

class AuthPageTests(TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix="r167-fictional-");self.addCleanup(self.tmp.cleanup);self.base=Path(self.tmp.name)
        self.root=tk.Tk();self.root.withdraw();self.addCleanup(self.root.destroy)
        self.a=desktop.Workbench(self.root);self.root.geometry("1440x900");self.root.deiconify();self.root.update()
    def click(self,w):
        self.assertTrue(w.winfo_ismapped(),str(w));self.assertNotEqual(str(w.cget("state")),"disabled")
        w.invoke();self.root.update()
    def byvar(self,var):
        def tree(w):
            yield w
            for c in w.winfo_children():yield from tree(c)
        return next(w for w in tree(self.a) if isinstance(w,ttk.Checkbutton) and str(w.cget("variable"))==str(var))
    def db(self):
        return {n:hashlib.sha256((self.a.p/n).read_bytes()).hexdigest() for n in ("workflow.db","queueplan.db")}
    def fresh(self):
        a=self.a
        a.home._other_entries()
        m=a.home.other_menu
        ix=next(i for i in range(m.index("end")+1) if str(m.entrycget(i,"label"))=="合成演练（非真实核查）")
        with patch.object(desktop.filedialog,"askdirectory",return_value=str(self.base)),patch.object(desktop.simpledialog,"askstring",return_value="demo"):
            m.invoke(ix);self.root.update()
        self.assertEqual(a.tabs.index("current"),1);self.assertEqual(a.auth_card_state["state"],"WAITING_OPERATOR")
    def primary_count(self):
        a=self.a
        return sum(w.winfo_ismapped() and str(w.cget("style"))=="Action.TButton" for w in
                   (a.buttons["prepare"],a.buttons["open_local"],a.buttons["resume"],a.auth_back,a.auth_next,a.auth_to_evidence))
    def test_default_waiting_reveal_no_write_and_context_reset(self):
        a=self.a;self.fresh()
        self.assertIn("官网验证码",a.auth_stage.get())
        self.assertFalse(a.auth_return_panel.winfo_ismapped());self.assertFalse(a.auth_card_url.winfo_ismapped())
        self.assertFalse(a.auth_run_raw.winfo_ismapped());self.assertEqual(self.primary_count(),1)
        before=self.db();self.click(a.auth_show_return)
        self.assertTrue(a.auth_return_panel.winfo_ismapped());self.assertEqual(self.primary_count(),1)
        self.assertFalse(a.confirm_return.get());self.assertFalse(a.token.get());self.assertEqual(before,self.db())
        # A fresh context must fold the form and clear any unfinished input.
        self.click(a.nav[0]);iid=next(i for i,(s,j) in a.rows.items() if j["matter_id"]=="M05")
        a.tree.selection_set(iid);self.root.update()
        self.assertIsNone(a._auth_return_view_pin)
        iid=next(i for i,(s,j) in a.rows.items() if s=="demo" and j["matter_id"]=="M01")
        a.tree.selection_set(iid);self.root.update();self.click(a.nav[1])
        self.assertFalse(a.auth_return_panel.winfo_ismapped());self.assertFalse(a.confirm_return.get())
        self.assertEqual(before,self.db())
        self.click(self.byvar(a.auth_all));self.assertTrue(a.auth_return_panel.winfo_ismapped())
        self.assertTrue(a.auth_details_panel.winfo_ismapped());self.assertEqual(str(a.auth_card_url.cget("state")),"readonly")
        self.click(self.byvar(a.auth_all));self.assertFalse(a.auth_return_panel.winfo_ismapped())
    def test_open_local_reveals_without_claim_and_exact_return(self):
        a=self.a;self.fresh();before=self.db();run=a.run.get();html=a.run_paths[run]/"open.html"
        self.assertEqual(str(a.buttons["open_local"].cget("text")),"打开办理页（含官网入口）")
        with patch.object(desktop.webbrowser,"open",return_value=True) as nav:
            self.click(a.buttons["open_local"]);nav.assert_called_once_with(html.as_uri())
        self.assertEqual(str(a.buttons["open_local"].cget("text")),"重新打开办理页")
        self.assertTrue(a.auth_return_panel.winfo_ismapped());self.assertEqual(self.primary_count(),1)
        self.assertFalse(a.confirm_return.get());self.assertEqual(before,self.db())
        self.assertEqual(a.auth_card_state["state"],"WAITING_OPERATOR")
        token=re.search('out.textContent = "([a-f0-9]{32})"',html.read_text(encoding="utf8"))[1]
        a.origin.set("https://wrong.example");a.token.set(token);self.click(self.byvar(a.confirm_return));self.click(a.buttons["resume"])
        self.assertEqual(before,self.db());self.assertFalse(a.confirm_return.get())
        self.assertTrue(a.auth_return_panel.winfo_ismapped())
        a.origin.set("https://office.example");a.token.set(token);self.click(self.byvar(a.confirm_return));self.click(a.buttons["resume"])
        self.assertFalse(a.auth_return_panel.winfo_ismapped());self.assertEqual(str(a.auth_next.cget("text")),"认领本项")
        self.assertEqual(self.primary_count(),1);self.assertFalse(a.auth_card_state["authenticated_verified"])
        self.assertFalse(a.token.get());self.assertFalse(a.confirm_return.get())
        self.click(a.auth_next);self.assertEqual(a.auth_next.cget("text"),"登记已提交断点")
        self.assertEqual(self.primary_count(),1)
