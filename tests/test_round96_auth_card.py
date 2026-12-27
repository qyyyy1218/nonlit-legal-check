"""R96 hidden Tk user-entry tests; actual local CLI/ledger, no website access."""
import hashlib, json, re, tempfile, tkinter as tk, unittest
from pathlib import Path
from unittest.mock import patch
from lztcore.desktop import Workbench
from lztcore import proof,bridge,manual_auth_card

BASE=Path(__file__).resolve().parent.parent
def hash_file(p):return hashlib.sha256(p.read_bytes()).hexdigest()
class AuthCardTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix="r96-card-")
        self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
        try:self.tk=tk.Tk()
        except tk.TclError:self.skipTest("Tk display unavailable")
        self.tk.withdraw();self.addCleanup(self.tk.destroy)
        self.app=Workbench(self.tk);self.tk.update_idletasks();self.app.tabs.select(1);self.tk.update_idletasks()
        self.nav=patch("lztcore.desktop.webbrowser.open",side_effect=AssertionError("No browser navigation in R96"))
        self.mock_nav=self.nav.start();self.addCleanup(self.nav.stop)
    def cli(self,*args,rc=0):
        r=self.app.cli(*args)
        self.assertEqual(r.code,rc,(r.detail,r.data))
        return r.data
    def fresh(self):
        p=self.root/"project";self.cli("workflow","demo",p);self.app.open_project(p);return p
    def select(self,site,matter,run=None):
        matches=[(iid,s) for iid,(s,j) in self.app.rows.items() if j["matter_id"]==matter]
        self.assertTrue(matches)
        iid,actual=next(((iid,s) for iid,s in matches if s==site),matches[0])
        self.app.tree.selection_set(iid);self.tk.update();self.app.on_select()
        if actual!=site:
            self.app.site_combo.set(next(label for label,key in self.app.site_labels.items() if key==site));self.app.on_site_combo()
        # Deliberate malformed run assignment in stale-run regression remains possible as a test adversary.
        if run is not None:self.app.run.set(run)
        self.app.update_route_label();self.tk.update_idletasks()
        return self.app.auth_card_state
    def pause(self,p,site,matter="M01",reason="captcha",already_approved=False):
        if matter!="M01" and not already_approved:self.cli("workflow","approve",p,matter,"Synthetic local review")
        self.cli("queue","add",p,matter,site)
        claim=self.cli("queue","claim",p,site,matter)["claim_id"]
        self.cli("queue","checkpoint",p,site,claim,"opened")
        self.cli("queue","pause",p,site,claim,reason)
    def fake_uscc(self):
        # Mathematically valid synthetic checksum; no real enterprise identity.
        fake="00000000000000000"
        return fake+proof.USCC_ALPHABET[(31-sum(proof.USCC_ALPHABET.index(c)*w for c,w in zip(fake,proof.USCC_WEIGHTS))%31)%31]
    def prepare(self,p,site="sh_special",matter="M01"):
        self.app.category.set("Synthetic category");self.app.uscc.set(self.fake_uscc())
        self.app.identity_source.set("official_register");self.app.consent.set(True)
        self.app.buttons["prepare"].invoke();self.tk.update_idletasks()
        self.assertRegex(self.app.run.get(),r"^[0-9a-f]{32}$")
        return self.app.run.get()
    def test_card_visible_readonly_no_project_entry(self):
        self.assertEqual(self.app.auth_card_state["state"],"NO_SELECTION")
        self.assertEqual(self.app.auth_card_entry.get(),"")
        self.assertEqual(str(self.app.auth_card_url.cget("state")),"readonly")
        self.assertIn("本人",self.app.buttons["resume"].cget("text"))
        self.assertGreater(self.app.auth_card_url.winfo_reqwidth(),100)
        self.assertFalse(self.mock_nav.called)
    def test_corporate_card_prepare_and_return_is_operator_only(self):
        p=self.fresh();self.pause(p,"sh_special",reason="authority")
        self.app.refresh();d=self.select("sh_special","M01",run="")
        self.assertEqual(d["state"],"PREPARE_HANDOFF")
        self.assertEqual(d["entry"],"https://credit.fgw.sh.gov.cn/")
        self.assertIn("实际具备该企业权限",self.app.auth_card_detail.get())
        self.assertFalse(d["authenticated_verified"])
        # Missing independent corporate USCC/authorization still blocked by original bridge prepare gate.
        self.app.category.set("Synthetic category");self.app.uscc.set("");self.app.consent.set(True)
        self.app.buttons["prepare"].invoke();self.assertEqual(self.app.run.get(),"")
        run=self.prepare(p);self.assertEqual(self.app.auth_card_state["state"],"WAITING_OPERATOR")
        self.assertEqual(self.app.auth_card_entry.get(),"https://credit.fgw.sh.gov.cn/")
        before={f:hash_file(p/f) for f in ("workflow.db","queueplan.db")}
        self.app.refresh_auth_card();self.assertEqual(before,{f:hash_file(p/f) for f in before})
        token=re.search('out.textContent = "([a-f0-9]{32})"',(self.app.run_paths[run]/"open.html").read_text(encoding="utf8"))[1]
        self.app.origin.set("https://wrong.example");self.app.token.set(token);self.app.confirm_return.set(True)
        self.app.buttons["resume"].invoke()
        self.assertEqual(self.cli("bridge","status",p,run)["handoff"],"WAITING")
        self.assertEqual(self.app.token.get(),"")
        self.app.origin.set("https://credit.fgw.sh.gov.cn");self.app.token.set(token);self.app.confirm_return.set(True)
        self.app.buttons["resume"].invoke();self.tk.update_idletasks()
        self.assertEqual(self.app.auth_card_state["state"],"OPERATOR_REPORTED_PENDING")
        self.assertTrue(self.app.auth_card_state["operator_reported_only"])
        self.assertFalse(self.app.auth_card_state["authenticated_verified"])
        self.assertIn("程序未验证",self.app.auth_card_detail.get())
        self.assertNotIn(token,self.app.auth_card_detail.get())
        self.assertFalse(self.mock_nav.called)
    def test_unapproved_missing_route_and_prior_block_never_show_entry(self):
        p=self.fresh()
        d=self.select("sh_special","M02",run="")
        self.assertEqual(d["state"],"BLOCKED_PENDING");self.assertEqual(self.app.auth_card_entry.get(),"")
        # A proposed/display-only route is correctly absent from the real combo.
        # To exercise the defensive card gate, deliberately tamper the variable.
        missing="mee_permit_enterprise_login_reference"
        self.assertNotIn(missing,self.app.site_labels.values())
        self.select("","M01",run="")
        self.app.site.set(missing);self.app.update_route_label();self.tk.update_idletasks()
        d=self.app.auth_card_state
        self.assertEqual(d["state"],"BLOCKED_PENDING");self.assertEqual(d["entry"],"")
        self.pause(p,"credit_china",reason="login")
        self.app.refresh()
        d=self.select("credit_china","M01",run="")
        self.assertEqual(d["state"],"BLOCKED_PENDING");self.assertEqual(d["entry"],"")
        self.assertIn("不得",d["detail"])
    def test_mismatched_run_and_stale_review_clear_entry(self):
        p=self.fresh();self.pause(p,"sh_special",reason="authority");self.app.refresh();self.select("sh_special","M01",run="")
        run=self.prepare(p)
        original_run_path=self.app.run_paths[run]
        self.pause(p,"wuxi_special",matter="M05",reason="authority")
        self.app.refresh()
        d=self.select("wuxi_special","M05",run=run)
        self.assertEqual(d["state"],"BLOCKED_PENDING");self.assertEqual(d["entry"],"")
        # Actual old button path reproduced before fix: wrong selected current task could open/resume prior run.
        self.app.buttons["open_local"].invoke()
        self.assertFalse(self.mock_nav.called)
        token=re.search('out.textContent = "([a-f0-9]{32})"',(original_run_path/"open.html").read_text(encoding="utf8"))[1]
        self.assertNotIn(run,self.app.run_paths)
        self.assertEqual(str(self.app.buttons["resume"].cget("state")),"disabled")
        self.app.origin.set("https://credit.fgw.sh.gov.cn");self.app.token.set(token);self.app.confirm_return.set(True)
        # Deliberate programmatic stale invocation also refuses and clears input.
        self.app.action(self.app.resume)
        self.assertEqual(self.app.token.get(),"");self.assertFalse(self.app.confirm_return.get())
        q=self.cli("queue","list",p)
        self.assertIsNotNone(q["sites"]["sh_special"]["pause"])
        self.assertIsNotNone(q["sites"]["wuxi_special"]["pause"])
        self.assertEqual(self.cli("bridge","status",p,run)["handoff"],"WAITING")
        d=self.select("wuxi_special","M05",run="")
        self.assertEqual(d["state"],"PREPARE_HANDOFF");self.assertEqual(d["entry"],"https://ggfw.wuxicredit.wuxi.gov.cn/")
        self.cli("workflow","pause",p,"M01","Synthetic changed scope")
        self.cli("workflow","approve",p,"M01","Synthetic new revision")
        self.app.refresh()
        d=self.select("sh_special","M01",run=run)
        self.assertEqual(d["state"],"BLOCKED_PENDING");self.assertEqual(d["entry"],"")
        self.assertNotIn(run,self.app.run_paths)
        self.assertEqual(tuple(self.app.run_combo["values"]),())
        self.assertEqual(str(self.app.buttons["resume"].cget("state")),"disabled")
        with self.assertRaises(ValueError):self.app.get_run()
        self.assertEqual(self.app.run.get(),"");self.assertFalse(self.app.consent.get())
    def test_corporate_role_and_wrong_pause_gate(self):
        p=self.fresh()
        self.pause(p,"sh_special",reason="login")
        self.app.refresh();d=self.select("sh_special","M01",run="")
        self.assertEqual(d["state"],"BLOCKED_PENDING");self.assertEqual(d["entry"],"")
        # Natural-person director's approved synthetic matter must not receive corporate login entry.
        self.cli("workflow","approve",p,"M02","Synthetic director review")
        r=self.app.cli("queue","add",p,"M02","wuxi_special")
        if r.code==0:
            claim=self.cli("queue","claim",p,"wuxi_special","M02")["claim_id"]
            self.app.refresh();d=self.select("wuxi_special","M02",run="")
            with patch("lztcore.desktop.messagebox.askyesno",return_value=True):
                self.app.buttons["open_site"].invoke()
            self.assertFalse(self.mock_nav.called)
            self.cli("queue","checkpoint",p,"wuxi_special",claim,"opened")
            self.cli("queue","pause",p,"wuxi_special",claim,"authority")
        self.app.refresh();d=self.select("wuxi_special","M02",run="")
        self.assertEqual(d["state"],"BLOCKED_PENDING");self.assertEqual(d["entry"],"")
        self.app.category.set("Synthetic category");self.app.uscc.set("");self.app.consent.set(True)
        self.app.buttons["prepare"].invoke()
        self.assertEqual(self.app.run.get(),"")
        self.assertFalse((p/"_handoffs").exists())
    def test_captcha_handoff_card_is_readonly_event_based(self):
        p=self.fresh();self.pause(p,"national_credit_service",reason="captcha")
        self.app.refresh();d=self.select("national_credit_service","M01",run="")
        self.assertEqual(d["state"],"PREPARE_HANDOFF")
        self.assertEqual(d["entry"],"https://app.gjzwfw.gov.cn/jmopen/webapp/html5/fgwxyxxpc/index.html")
        self.assertIn("原站输入验证码",d["detail"])
        before={f:hash_file(p/f) for f in ("workflow.db","queueplan.db")}
        self.app.refresh_auth_card()
        self.assertEqual(before,{f:hash_file(p/f) for f in before})
        self.assertFalse(d["queue_changed"]);self.assertFalse(self.mock_nav.called)
if __name__=="__main__":unittest.main(verbosity=2)
