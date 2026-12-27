"""Real local guided controls; no website navigation/credentials.
Optional capture callback is only set by external isolated-desktop QA.
"""
import hashlib
import re
import tempfile
import tkinter as tk
from tkinter import ttk
import unittest
from pathlib import Path
from unittest.mock import patch
from lztcore import desktop,proof

capture=None

class GuidedTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(prefix="r132-guided-")
        self.addCleanup(tmp.cleanup); self.folder=Path(tmp.name)
        try: self.root=tk.Tk()
        except tk.TclError: self.skipTest("Tk unavailable")
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        self.errors=[]
        self.root.report_callback_exception=lambda t,e,b:self.errors.append(str(e))
        self.app=desktop.Workbench(self.root)
        self.app.root.update_idletasks()
        self.nav=patch.object(desktop.webbrowser,"open",side_effect=AssertionError("No external navigation"))
        self.navigation=self.nav.start(); self.addCleanup(self.nav.stop)
        if capture:
            self.root.overrideredirect(True); self.root.geometry("1280x800+0+0")
            self.root.deiconify()
        self.root.update()

    def cli(self,*args,rc=0):
        r=self.app.cli(*args)
        self.assertEqual(r.code,rc,(r.detail,r.data))
        return r.data

    def call(self,key):
        self.app.buttons[key].invoke()
        self.root.update()

    def page(self,index):
        self.app.nav[index].invoke(); self.root.update()
        self.assertEqual(self.app.tabs.index("current"),index)

    def select(self,site,matter):
        rows=[(i,s) for i,(s,j) in self.app.rows.items() if j["matter_id"]==matter]
        iid,actual=next(((iid,s) for iid,s in rows if s==site),rows[0])
        self.app.tree.selection_set(iid); self.root.update(); self.app.on_select()
        if site!=actual:
            self.app.site_combo.set(next(label for label,key in self.app.site_labels.items() if key==site))
            self.app.on_site_combo()
        self.root.update()
        return self.app.auth_card_state

    def panel(self,w,visible):
        self.assertEqual(w.winfo_manager()=="grid",visible,(str(w),w.winfo_manager()))
        if capture:
            self.assertEqual(bool(w.winfo_ismapped()),visible,(str(w),w.winfo_ismapped()))

    def children(self,w):
        yield w
        for child in w.winfo_children():
            yield from self.children(child)

    def check(self,var):
        # Actual rendered checkbox, identified by its variable; do not set
        # consent/advanced state directly as a proxy for a user click.
        control=next(w for w in self.children(self.app) if isinstance(w,ttk.Checkbutton)
                     and str(w.cget("variable"))==str(var))
        control.invoke()
        self.root.update()

    def shot(self,name):
        if capture:
            capture(self.root,name)
        self.assertFalse(self.errors,self.errors)

    def file_hashes(self,p):
        return {name:hashlib.sha256((p/name).read_bytes()).hexdigest() for name in ("workflow.db","queueplan.db")}

    def test_empty_and_prepare_corporate_then_return(self):
        a=self.app
        self.assertEqual(tuple(a.pages[:3]),("核查清单","待我处理","证据与底稿"))
        self.assertEqual(a.nav[3].winfo_manager(),"")
        self.assertEqual(a.nav[4].winfo_manager(),"")
        a.advanced_nav_button.invoke();self.root.update()
        self.assertEqual(a.nav[3].winfo_manager(),"grid")
        a.advanced_nav_button.invoke();self.root.update()
        self.assertEqual(a.nav[3].winfo_manager(),"")
        self.page(3); self.assertTrue(a.advanced_nav_open)
        self.page(0); a.advanced_nav_button.invoke();self.root.update()
        self.assertEqual(a.nav[3].winfo_manager(),"")
        self.page(1)
        self.assertEqual(a.auth_card_state["state"],"NO_SELECTION")
        self.panel(a.auth_prepare_panel,False);self.panel(a.auth_run_panel,False);self.panel(a.auth_return_panel,False)
        self.assertTrue(a.buttons["prepare"].instate(["disabled"]))
        self.shot("auth-empty")
        self.check(a.auth_all)
        for panel in (a.auth_prepare_panel,a.auth_run_panel,a.auth_return_panel,a.auth_company_fields,a.auth_timing_fields):
            self.panel(panel,True)
        self.assertTrue(a.buttons["prepare"].instate(["disabled"]))
        self.check(a.auth_all)
        self.page(2)
        self.panel(a.evidence_capture_panel,False); self.panel(a.evidence_select_panel,False)
        self.assertTrue(a.buttons["receipt"].instate(["disabled"]))
        self.shot("evidence-empty")
        self.check(a.evidence_all)
        for panel in (a.evidence_capture_panel,a.evidence_select_panel,a.evidence_confirm_panel,a.evidence_audit_panel):
            self.panel(panel,True)
        self.assertTrue(a.buttons["accept"].instate(["disabled"]))
        self.check(a.evidence_all)

        p=self.folder/"fixture"
        self.cli("workflow","demo",p)
        self.cli("queue","add",p,"M01","sh_special")
        claim=self.cli("queue","claim",p,"sh_special","M01")["claim_id"]
        self.cli("queue","checkpoint",p,"sh_special",claim,"opened")
        self.cli("queue","pause",p,"sh_special",claim,"authority")
        with patch.object(desktop.filedialog,"askdirectory",return_value=str(p)):
            self.call("open_project")
        self.page(0)
        self.assertEqual(self.select("sh_special","M01")["state"],"PREPARE_HANDOFF")
        self.page(1)
        self.panel(a.auth_prepare_panel,True); self.panel(a.auth_company_fields,True)
        self.panel(a.auth_timing_fields,False); self.panel(a.auth_return_panel,False)
        self.assertEqual(a.ttl.get(),"900")
        before=self.file_hashes(p)
        self.check(a.auth_all)
        self.panel(a.auth_timing_fields,True); self.panel(a.auth_return_panel,True)
        self.check(a.auth_all)
        self.assertEqual(self.file_hashes(p),before)
        self.shot("auth-prepare")
        a.category.set("Synthetic category")
        self.call("prepare");self.assertEqual(a.run.get(),"")
        self.check(a.consent);self.call("prepare")
        self.assertEqual(a.run.get(),"")
        self.assertEqual(self.file_hashes(p),before)
        fake="00000000000000000"
        a.uscc.set(fake+proof.USCC_ALPHABET[(31-sum(proof.USCC_ALPHABET.index(c)*w for c,w in zip(fake,proof.USCC_WEIGHTS))%31)%31])
        self.check(a.consent);self.call("prepare")
        run=a.run.get()
        self.assertRegex(run,r"^[0-9a-f]{32}$")
        self.assertEqual(a.auth_card_state["state"],"WAITING_OPERATOR")
        self.panel(a.auth_prepare_panel,False);self.panel(a.auth_run_panel,True);self.panel(a.auth_return_panel,False)
        self.panel(a.auth_run_raw,False);self.panel(a.run_combo,False)
        self.assertFalse(a.consent.get());self.assertFalse(a.auth_card_state["authenticated_verified"])
        self.shot("auth-waiting")
        self.page(2);self.panel(a.evidence_capture_panel,False)
        self.shot("evidence-waiting")
        self.page(1)
        page=a.run_paths[run]/"open.html"
        with patch.object(desktop.webbrowser,"open",return_value=True) as nav:
            self.call("open_local")
            nav.assert_called_once_with(page.as_uri())
        self.panel(a.auth_return_panel,True)
        token=re.search('out.textContent = "([a-f0-9]{32})"',page.read_text(encoding="utf8"))[1]
        state=self.file_hashes(p)
        a.origin.set("https://credit.fgw.sh.gov.cn");a.token.set(token)
        self.call("resume")
        self.assertEqual(self.cli("bridge","status",p,run)["handoff"],"WAITING")
        self.assertEqual(self.file_hashes(p),state)
        a.origin.set("https://wrong.example");a.token.set(token)
        self.check(a.confirm_return);self.call("resume")
        self.assertEqual(self.cli("bridge","status",p,run)["handoff"],"WAITING")
        self.assertFalse(a.confirm_return.get())
        a.origin.set("https://credit.fgw.sh.gov.cn");a.token.set(token)
        self.check(a.confirm_return);self.call("resume")
        self.assertEqual(a.auth_card_state["state"],"OPERATOR_REPORTED_PENDING")
        self.assertFalse(a.auth_card_state["authenticated_verified"])
        self.assertFalse(a.confirm_return.get());self.assertFalse(a.token.get())
        self.panel(a.auth_return_panel,False)
        self.shot("auth-reported")
        self.page(2)
        self.assertIn("断点",a.evidence_stage.get())
        self.panel(a.evidence_capture_panel,False)
        self.shot("evidence-before-submit")
        # No actual corporate query occurs, no submission is asserted.
        self.assertFalse(self.navigation.called)

    def test_complete_demo_and_visual_scope_reset(self):
        a=self.app
        with patch.object(desktop.filedialog,"askdirectory",return_value=str(self.folder)), \
             patch.object(desktop.simpledialog,"askstring",return_value="demo"):
            self.call("new_demo")
        p=a.p;run=a.run.get()
        self.assertTrue(run and a.auth_card_state["state"]=="WAITING_OPERATOR")
        self.page(1)
        self.panel(a.auth_prepare_panel,False);self.panel(a.auth_return_panel,False)
        a.auth_show_return.invoke();self.root.update();self.panel(a.auth_return_panel,True)
        self.page(2);self.panel(a.evidence_capture_panel,False)
        self.page(1)
        token=re.search('out.textContent = "([a-f0-9]{32})"',(a.run_paths[run]/"open.html").read_text(encoding="utf8"))[1]
        a.token.set(token);a.origin.set("https://office.example")
        self.check(a.confirm_return)
        # Switching matters must preserve original context invalidation logic.
        self.page(0); self.select("","M05")
        self.assertFalse(a.token.get());self.assertFalse(a.confirm_return.get());self.assertFalse(a.run.get())
        self.page(1);self.panel(a.auth_return_panel,False)
        self.page(0);self.select("demo","M01")
        self.page(1);self.panel(a.auth_return_panel,False)
        a.auth_show_return.invoke();self.root.update();self.panel(a.auth_return_panel,True)
        self.assertFalse(a.confirm_return.get());self.assertFalse(a.token.get())
        a.token.set(token);a.origin.set("https://office.example")
        self.check(a.confirm_return);self.call("resume")
        self.assertFalse(a.auth_card_state["authenticated_verified"])
        self.assertFalse(a.token.get())
        self.page(2)
        self.panel(a.evidence_capture_panel,True);self.panel(a.evidence_select_panel,True)
        self.panel(a.evidence_confirm_panel,False)
        self.panel(a.evidence_path_fields,False)
        self.shot("demo-collect")
        self.call("demo_evidence")
        self.assertTrue(Path(a.manifest.get()).is_file())
        self.panel(a.evidence_confirm_panel,True)
        self.shot("demo-ready-confirm")
        state=self.file_hashes(p)
        self.call("accept")
        self.assertEqual(self.file_hashes(p),state)
        self.check(a.confirm_evidence);self.call("accept")
        view=self.cli("queue","list",p)
        self.assertEqual(view["sites"]["demo"]["jobs"][0]["step"],"handed_off")
        self.assertEqual(len(self.cli("workflow","list",p)["M01"]["evidence"]),4)
        self.panel(a.evidence_capture_panel,False);self.panel(a.evidence_select_panel,False)
        self.panel(a.evidence_confirm_panel,False);self.panel(a.evidence_audit_panel,True)
        self.shot("demo-archived")
        self.call("audit")
        self.assertIn("待人工复核",a.status.get())
        # Every original control remains reachable, even after this record.
        self.check(a.evidence_all)
        for panel in (a.evidence_capture_panel,a.evidence_select_panel,a.evidence_confirm_panel,a.evidence_audit_panel):
            self.panel(panel,True)
        self.check(a.evidence_all)
        self.shot("demo-archived-compact")
        self.assertFalse(self.navigation.called)
