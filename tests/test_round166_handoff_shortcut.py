"""Focused R166 UI regression; controls invoked on fictional local projects."""
from pathlib import Path
import tempfile,re,hashlib,tkinter as tk
from tkinter import ttk
from unittest import TestCase
from unittest.mock import patch
from lztcore import desktop,bridge

class ShortcutTests(TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix="r166-fictional-");self.addCleanup(self.tmp.cleanup);self.base=Path(self.tmp.name)
        self.root=tk.Tk();self.root.withdraw();self.addCleanup(self.root.destroy)
        self.a=desktop.Workbench(self.root);self.root.geometry("1440x900")
        self.root.deiconify();self.root.update()
        p=patch.object(desktop.webbrowser,"open",side_effect=AssertionError("unexpected navigation"));self.nav=p.start();self.addCleanup(p.stop)
    def cli(self,*args,rc=0):
        result=self.a.cli(*args);self.assertEqual(result.code,rc,result.detail);return result.data
    def click(self,w,visible=True):
        if visible:self.assertTrue(w.winfo_ismapped(),str(w))
        w.invoke();self.root.update()
    def check(self,var):
        def tree(w):
            yield w
            for c in w.winfo_children():yield from tree(c)
        b=next(w for w in tree(self.a) if isinstance(w,ttk.Checkbutton) and str(w.cget("variable"))==str(var))
        self.click(b)
        self.assertTrue(var.get())
    def fresh(self,name):
        a=self.a
        if not a.home.visible:self.click(a.overview_button)
        a.home._other_entries()
        menu=a.home.other_menu
        index=next(i for i in range(menu.index("end")+1) if str(menu.entrycget(i,"label"))=="合成演练（非真实核查）")
        with patch.object(desktop.filedialog,"askdirectory",return_value=str(self.base)),patch.object(desktop.simpledialog,"askstring",return_value=name):
            menu.invoke(index);self.root.update()
        self.assertEqual(a.p,self.base/name)
        self.assertTrue(a.run.get());self.assertEqual(a.tabs.index("current"),1)
    def return_to_workbench(self,wrong=False,code=None):
        a=self.a
        if a.auth_card_state["state"]=="WAITING_OPERATOR" and a.auth_show_return.winfo_ismapped():
            self.click(a.auth_show_return)
        if code is None:
            html=(a.run_paths[a.run.get()]/"open.html").read_text(encoding="utf8")
            code=re.search('out.textContent = "([a-f0-9]{32})"',html)[1]
        a.origin.set("https://wrong.example" if wrong else "https://office.example");a.token.set(code);self.root.update()
        self.check(a.confirm_return);self.click(a.buttons["resume"])
    def state(self):
        g=self.cli("queue","list",self.a.p)["sites"]["demo"];return g,next(j for j in g["jobs"] if j["matter_id"]=="M01")
    def db(self,p=None):
        p=p or self.a.p
        return {n:hashlib.sha256((p/n).read_bytes()).hexdigest() for n in ("workflow.db","queueplan.db")}
    def assert_shortcut(self,label=None):
        a=self.a
        if label:
            self.assertTrue(a.auth_next.winfo_ismapped());self.assertEqual(a.auth_next.cget("text"),label);self.assertFalse(a.auth_next.instate(["disabled"]))
        else:
            self.assertFalse(a.auth_next.winfo_ismapped());self.assertTrue(a.auth_next.instate(["disabled"]))
    def test_explicit_two_actions_cancel_then_submit_once(self):
        a=self.a;self.fresh("normal")
        self.assert_shortcut()
        self.return_to_workbench()
        self.assert_shortcut("认领本项");self.assertFalse(a.auth_card_state["authenticated_verified"])
        self.click(a.auth_next);self.assertEqual(self.state()[1]["state"],"claimed")
        self.assert_shortcut("登记已提交断点")
        before=self.db()
        with patch.object(desktop.messagebox,"askyesno",return_value=False) as confirm:
            self.click(a.auth_next);self.assertEqual(confirm.call_count,1)
        self.assertEqual(self.db(),before);self.assertEqual(self.state()[1]["step"],"opened")
        with patch.object(desktop.messagebox,"askyesno",return_value=True) as confirm:
            self.click(a.auth_next);self.assertEqual(confirm.call_count,1)
        self.assertEqual(self.state()[1]["step"],"submitted")
        self.assert_shortcut()
        before=self.db()
        with patch.object(desktop.messagebox,"askyesno") as confirm:
            self.click(a.auth_next,visible=False);confirm.assert_not_called()
        self.assertEqual(self.db(),before)
        self.click(a.auth_to_evidence);self.assertEqual(a.tabs.index("current"),2);self.assertFalse(self.nav.called)
    def test_wrong_origin_no_shortcut_then_corrupted_source_blocks(self):
        a=self.a;self.fresh("source")
        before=self.db();self.return_to_workbench(wrong=True)
        self.assertEqual(before,self.db());self.assert_shortcut();self.assertEqual(a.auth_card_state["state"],"WAITING_OPERATOR")
        self.return_to_workbench();self.assert_shortcut("认领本项")
        path=a.run_paths[a.run.get()]/"bridge.json";original=path.read_bytes()
        import json
        data=json.loads(original);data["origin"]="https://wrong.example";path.write_text(json.dumps(data),encoding="utf8")
        try:
            before=self.db();self.click(a.auth_next)
            self.assertEqual(before,self.db());self.assertIn("未执行",a.status.get());self.assert_shortcut()
        finally:path.write_bytes(original)
        self.assertFalse(self.nav.called)
    def test_source_mutation_during_submission_confirmation_blocks(self):
        a=self.a;self.fresh("after-dialog");self.return_to_workbench();self.click(a.auth_next)
        self.assert_shortcut("登记已提交断点")
        path=a.run_paths[a.run.get()]/"bridge.json";original=path.read_bytes()
        import json
        data=json.loads(original);data["origin"]="https://wrong.example"
        def changed(*args,**kwargs):
            path.write_text(json.dumps(data),encoding="utf8")
            return True
        before=self.db()
        try:
            with patch.object(desktop.messagebox,"askyesno",side_effect=changed) as confirm:
                self.click(a.auth_next);self.assertEqual(confirm.call_count,1)
            self.assertEqual(before,self.db());self.assertIn("未执行",a.status.get());self.assert_shortcut()
            self.assertEqual(self.state()[1]["step"],"opened")
        finally:path.write_bytes(original)
        self.assertFalse(self.nav.called)
    def test_scope_switch_and_old_return_do_not_reenable(self):
        a=self.a;self.fresh("old");self.return_to_workbench()
        self.assert_shortcut("认领本项");old=a.p
        self.click(a.nav[0])
        iid=next(i for i,(s,j) in a.rows.items() if j["matter_id"]=="M05")
        a.tree.selection_set(iid);self.root.update()
        self.assertFalse(a._auth_continue_pin)
        iid=next(i for i,(s,j) in a.rows.items() if s=="demo" and j["matter_id"]=="M01")
        a.tree.selection_set(iid);self.root.update();self.click(a.nav[1])
        self.assertTrue(a.run.get());self.assert_shortcut()
        self.check(a.auth_all)  # old re-return only visible under advanced controls
        self.return_to_workbench(code="")
        # RETURNED_ALREADY must not expose a new shortcut.
        self.assert_shortcut()
        self.fresh("other");before=self.db();old_before=self.db(old)
        self.assert_shortcut()
        self.click(a.auth_next,visible=False)
        self.assertEqual(before,self.db());self.assertEqual(old_before,self.db(old));self.assertFalse(self.nav.called)
    def test_stale_review_and_intervening_pause_block_visible_shortcut(self):
        a=self.a;self.fresh("revision");self.return_to_workbench();self.assert_shortcut("认领本项")
        self.cli("workflow","pause",a.p,"M01","虚构暂停旧审核")
        self.cli("workflow","approve",a.p,"M01","虚构新版复核")
        before=self.db();self.click(a.auth_next)
        self.assertEqual(before,self.db());self.assertShortcut_if_hidden_or_unclickable()
        self.fresh("new_pause");self.return_to_workbench();self.assert_shortcut("认领本项")
        # Adversarial fixture simulates a later pause, independently resumed.
        # Those CLI calls are not counted as actual GUI clicks.
        claim=self.cli("queue","claim",a.p,"demo","M01")["claim_id"]
        pause=self.cli("queue","pause",a.p,"demo",claim,"captcha")["pause_id"]
        self.cli("queue","resume",a.p,"demo",pause,"--confirmed")
        before=self.db();self.click(a.auth_next)
        self.assertEqual(before,self.db());self.assert_shortcut();self.assertIn("未执行",a.status.get())
    def assertShortcut_if_hidden_or_unclickable(self):
        self.assertTrue(not self.a.auth_next.winfo_ismapped() or self.a.auth_next.instate(["disabled"]))
