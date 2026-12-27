"""Actual local CLI corporate handoff role/USCC guard, synthetic only. No websites."""
from pathlib import Path
import tempfile,unittest,subprocess,sys,re,json,hashlib
from types import SimpleNamespace as NS
from unittest.mock import patch
from lztcore import bridge,proof
BASE=Path(__file__).resolve().parent.parent
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
class CorporateHandoffGuardTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix="r96r1-corp-");self.addCleanup(self.tmp.cleanup)
        self.p=Path(self.tmp.name)/"p";self.cli("workflow","demo",self.p)
    def cli(self,*args,rc=0,stdin=None):
        r=subprocess.run([sys.executable,"-B","-X","utf8","-m","lztcore",*map(str,args)],cwd=BASE,capture_output=True,encoding="utf8",input=stdin,timeout=30)
        self.assertEqual(r.returncode,rc,(r.returncode,r.stdout,r.stderr))
        return json.loads(r.stdout)
    def pause(self,site,matter,reason="authority"):
        if matter!="M01":self.cli("workflow","approve",self.p,matter,"Synthetic scope review")
        self.cli("queue","add",self.p,matter,site)
        cid=self.cli("queue","claim",self.p,site,matter)["claim_id"]
        self.cli("queue","checkpoint",self.p,site,cid,"opened")
        self.cli("queue","pause",self.p,site,cid,reason)
    def fake_id(self):
        body="00000000000000000"
        return body+proof.USCC_ALPHABET[(31-sum(proof.USCC_ALPHABET.index(c)*w for c,w in zip(body,proof.USCC_WEIGHTS))%31)%31]
    def before(self):return {n:sha(self.p/n) for n in ("workflow.db","queueplan.db")}
    def token(self,s):
        return re.search('out.textContent = "([a-f0-9]{32})"',Path(s["local_page"]).read_text(encoding="utf8"))[1]+"\n"
    def test_direct_cli_director_corporate_handoff_rejected_before_reservation(self):
        self.pause("wuxi_special","M02")
        before=self.before()
        r=self.cli("bridge","prepare",self.p,"wuxi_special","M02","Synthetic corporate report","--consent",rc=3)
        self.assertIn("CORPORATE_ROLE_REQUIRED",r["error"])
        self.assertFalse((self.p/"_handoffs").exists())
        self.assertEqual(before,self.before())
        self.assertFalse(r["verified"])
    def test_issuer_and_subsidiary_valid_id_source_legacy_manual_flow_preserved(self):
        for site,matter,origin in (("sh_special","M01","https://credit.fgw.sh.gov.cn"),("wuxi_special","M05","https://ggfw.wuxicredit.wuxi.gov.cn")):
            self.pause(site,matter)
            before=self.before()
            r=self.cli("bridge","prepare",self.p,site,matter,"Synthetic corporate report","--consent",rc=3)
            self.assertIn("CORPORATE_USCC_SOURCE_REQUIRED",r["error"]);self.assertEqual(before,self.before())
            s=self.cli("bridge","prepare",self.p,site,matter,"Synthetic corporate report","--consent","--entity-identifier",self.fake_id(),"--identity-source","official_register")
            self.assertEqual(s["state"],"WAITING");self.assertFalse(s["verified"])
            d=self.cli("bridge","resume",self.p,s["run"],"--origin",origin,"--confirm",stdin=self.token(s))
            self.assertEqual(d["state"],"RETURNED");self.assertFalse(d["verified"])
    def test_existing_unsafe_director_run_rejected_on_load_status_resume(self):
        self.pause("wuxi_special","M02")
        # Construct exact legacy behavior synthetically by disabling only the newly added guard while preparing.
        # No protected website; this deliberately generates a stale pre-fix local RUN to exercise central load.
        with patch("lztcore.bridge.corporate_handoff_gate",return_value=None):
            rc,s=bridge.prepare(NS(root=self.p,site="wuxi_special",matter="M02",category="Synthetic corporate report",
                                     consent=True,demo=False,entity_identifier=None,identity_source=None,ttl=900))
        self.assertEqual(rc,0);self.assertEqual(s["state"],"WAITING")
        before=self.before()
        bad=self.cli("bridge","status",self.p,s["run"],rc=3)
        self.assertIn("CORPORATE_ROLE_REQUIRED",bad["error"])
        bad=self.cli("bridge","resume",self.p,s["run"],"--origin","https://ggfw.wuxicredit.wuxi.gov.cn","--confirm",stdin=self.token(s),rc=3)
        self.assertIn("CORPORATE_ROLE_REQUIRED",bad["error"])
        self.assertEqual(before,self.before());self.assertIsNotNone(self.cli("queue","list",self.p)["sites"]["wuxi_special"]["pause"])
        self.assertTrue(Path(s["local_page"]).is_file()) # stale local evidence retained, not accepted
    def test_public_captcha_person_and_synthetic_demo_unchanged(self):
        self.pause("exec_debtor","M02",reason="captcha")
        s=self.cli("bridge","prepare",self.p,"exec_debtor","M02","Synthetic public person check","--consent")
        self.assertFalse(s["verified"]);self.assertEqual(s["state"],"WAITING")
        r=self.cli("bridge","resume",self.p,s["run"],"--origin","https://zxgk.court.gov.cn","--confirm",stdin=self.token(s))
        self.assertFalse(r["verified"])
        self.pause("demo","M01",reason="captcha")
        s=self.cli("bridge","prepare",self.p,"demo","M01","Synthetic","--consent","--demo")
        self.assertFalse(s["verified"])
        r=self.cli("bridge","resume",self.p,s["run"],"--origin","https://office.example","--confirm",stdin=self.token(s))
        self.assertFalse(r["verified"])
if __name__=="__main__":unittest.main(verbosity=2)
