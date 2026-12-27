"""Exercise actual CLI subprocesses. Explicit synthetic project and local page only."""
import hashlib
import json
from datetime import datetime,timezone
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

BASE=Path(__file__).resolve().parent.parent

class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(dir=BASE/"tests")
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.input=self.root/"inputs";self.p=self.root/"project"
        self.run_cli("workflow","demo",self.input)
        self.run_cli("workflow","import",self.p,self.input/"subjects.csv",self.input/"matters.csv")
        self.run_cli("workflow","approve",self.p,"M01","合成安全生产查询审核")
        self.run_cli("workflow","approve",self.p,"M05","合成许可查询审核")
    
    def run_cli(self,*args,rc=0,stdin=None):
        res=subprocess.run([sys.executable,"-B","-X","utf8","-m","lztcore",*map(str,args)],
                           cwd=BASE,capture_output=True,encoding="utf8",input=stdin,timeout=20)
        self.assertEqual(res.returncode,rc,(args,res.stdout,res.stderr))
        return json.loads(res.stdout) if res.stdout else {}

    def pause(self, site="demo",reason="captcha",matter="M01",step="opened"):
        self.run_cli("queue","add",self.p,matter,site)
        claim=self.run_cli("queue","claim",self.p,site,matter)["claim_id"]
        self.run_cli("queue","checkpoint",self.p,site,claim,"opened")
        if step=="submitted":
            self.run_cli("queue","checkpoint",self.p,site,claim,"submitted")
        return self.run_cli("queue","pause",self.p,site,claim,reason)

    def prep(self,**kw):
        return self.run_cli("bridge","prepare",self.p,"demo","M01","行政处罚",
                            "--consent","--demo",**kw)

    def return_code(self,session):
        page=Path(session["local_page"])
        if shutil.which("node"):
            return subprocess.check_output(["node",str(BASE/"tests"/"click.cjs"),str(page)],
                                           encoding="utf8",timeout=15)
        return re.search('out.textContent = "([a-f0-9]{32})"', page.read_text(encoding="utf8"))[1]+"\n"

    def resume(self,s,**kw):
        return self.run_cli("bridge","resume",self.p,s["run"],"--origin","https://office.example","--confirm",**kw)
    
    def begin(self):
        self.pause()
        session=self.prep()
        code=self.return_code(session)
        self.run_cli("bridge","resume",self.p,session["run"],"--origin","https://wrong.example","--confirm",rc=3,stdin=code)
        self.assertEqual(self.run_cli("bridge","status",self.p,session["run"])["handoff"],"WAITING")
        self.resume(session,stdin=code)
        claim=self.run_cli("queue","claim",self.p,"demo","M01")["claim_id"]
        self.run_cli("queue","checkpoint",self.p,"demo",claim,"submitted")
        return session

    def manifest(self,s,state="results",pdf=False):
        expected=json.loads(Path(s["expected"]).read_text(encoding="utf8"))
        dest=self.root/"bundle";dest.mkdir(exist_ok=True)
        pages=[]
        for i in (1,2):
            suffix=".pdf" if pdf and i==1 else ".txt"
            fn=f"p{i}"+suffix
            # Shape-only fixture, no extractable text. Must remain human review.
            payload=b"%PDF-1.7\n% synthetic blank or scanned fixture\n%%EOF\n" if suffix==".pdf" else f"synthetic P{i} independent evidence".encode()
            (dest/fn).write_bytes(payload)
            pages.append(dict(number=i,url="https://office.example/results",
                captured_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                records=[dict(id=f"P{i}",name=expected["name"],category=expected["category"],date=f"2025-01-0{i}",entity_identifier=expected["entity_identifier"])],
                files=[dict(name=fn,bytes=len(payload),sha256=hashlib.sha256(payload).hexdigest())]))
        obj=dict(binding=expected,state=state,total=2,page_size=1,page_count=2,pages=pages)
        if state=="zero":
            obj.update(total=0,page_count=1,pages=[dict(pages[0],records=[])])
        if state in ("login","unknown","pending_generation"):
            obj=dict(binding=expected,state=state)
        path=dest/"result.json";path.write_text(json.dumps(obj,ensure_ascii=False),encoding="utf8")
        return path,obj

    def accept(self,s,f,**kw):
        return self.run_cli("bridge","accept",self.p,s["run"],f,"--confirm",**kw)

    def test_workflow_roundtrip_two_page_archive(self):
        self.pause()
        # Another independent site's queue proceeds during pause.
        self.run_cli("queue","add",self.p,"M05","other")
        self.run_cli("queue","claim",self.p,"other","M05")
        self.run_cli("bridge","prepare",self.p,"demo","M01","行政处罚","--demo",rc=3)
        s=self.prep()
        code=self.return_code(s)
        self.resume(s,stdin=code)
        self.assertEqual(self.resume(s)["state"],"RETURNED_ALREADY")
        c=self.run_cli("queue","claim",self.p,"demo","M01")["claim_id"]
        self.run_cli("queue","checkpoint",self.p,"demo",c,"submitted")
        path,obj=self.manifest(s,pdf=True)
        result=self.accept(s,path)
        self.assertEqual(result["state"],"HANDED_OFF_PENDING_REVIEW")
        self.assertFalse(result["verified"])
        self.assertIsNone(result["legal_conclusion"])
        self.assertEqual(result["registered"],3)
        self.assertTrue(any("OCR" in h for h in result["human_checks"]))
        archive=Path(result["archive"])
        for name in ("result-manifest.json","p1.pdf","p2.txt"):
            self.assertTrue((archive/name).is_file())
            self.run_cli("workflow","recheck",self.p,"M01",archive/name)
        self.accept(s,path) # idempotent
        t=self.run_cli("workflow","list",self.p)["M01"]
        self.assertEqual(len(t["evidence"]),3)
        self.assertTrue(all("SYNTHETIC DEMO" in item["note"] for item in t["evidence"]))
        out=self.root/"final";self.run_cli("workflow","export",self.p,out)
        self.assertIn("全部未核", (out/"workpaper.md").read_text(encoding="utf8"))
        self.assertIn("待复核", (out/"evidence.csv").read_text(encoding="utf-8-sig"))

    def test_auth_route_denied_and_wrong_matter(self):
        self.pause("credit_china","login")
        self.run_cli("bridge","prepare",self.p,"credit_china","M01","信用报告","--consent",rc=3)
        self.pause("demo","authority")
        self.run_cli("queue","add",self.p,"M05","demo")
        self.run_cli("bridge","prepare",self.p,"demo","M05","许可","--consent","--demo",rc=3)
        s=self.prep()
        self.run_cli("bridge","resume",self.p,s["run"],"--origin","https://office.example",rc=3)
        self.assertEqual(self.run_cli("bridge","status",self.p,s["run"])["handoff"],"WAITING")

    def test_stale_review_and_reentry(self):
        self.pause();s=self.prep()
        self.run_cli("workflow","pause",self.p,"M01","改范围")
        self.run_cli("workflow","approve",self.p,"M01","新版")
        self.resume(s,rc=3,stdin=self.return_code(s))
        view=self.run_cli("queue","list",self.p)
        self.assertIsNotNone(view["sites"]["demo"]["pause"])

    def test_zero_unknown_partial_wrong_binding(self):
        s=self.begin()
        for state in ("zero","unknown","pending_generation"):
            f,_=self.manifest(s,state)
            r=self.accept(s,f,rc=3);self.assertFalse(r["verified"])
        f,obj=self.manifest(s)
        obj["pages"].pop()
        f.write_text(json.dumps(obj),encoding="utf8")
        self.accept(s,f,rc=3)
        f,obj=self.manifest(s)
        obj["pages"][1]["records"][0]["name"]="虚构乙发行人"
        f.write_text(json.dumps(obj),encoding="utf8")
        self.accept(s,f,rc=2)
        f,obj=self.manifest(s)
        obj["pages"][1]["records"][0]["entity_identifier"]="DEMO-WRONG"
        f.write_text(json.dumps(obj),encoding="utf8")
        self.accept(s,f,rc=2)
        self.assertEqual(self.run_cli("workflow","list",self.p)["M01"]["evidence"],[])

    def test_hash_wrong_and_incomplete_pdf(self):
        s=self.begin()
        f,obj=self.manifest(s,pdf=True)
        (f.parent/"p1.pdf").write_bytes(b"not pdf")
        self.accept(s,f,rc=2)
        content=b"%PDF-1.7\ntruncated"
        (f.parent/"p1.pdf").write_bytes(content)
        obj["pages"][0]["files"][0].update(bytes=len(content),sha256=hashlib.sha256(content).hexdigest())
        f.write_text(json.dumps(obj),encoding="utf8")
        self.accept(s,f,rc=2)
        self.assertEqual(self.run_cli("workflow","list",self.p)["M01"]["evidence"],[])

    def test_duplicate_handoff_cancel_then_replace(self):
        self.pause();s=self.prep()
        self.prep(rc=3)
        self.run_cli("bridge","cancel",self.p,s["run"])
        second=self.prep()
        self.assertNotEqual(s["run"],second["run"])
        self.resume(s,rc=2,stdin=self.return_code(s))
        self.resume(second,stdin=self.return_code(second))

    def test_corporate_approval_and_same_host_pause(self):
        # Only construct a local page. Never open the real website or claim auth.
        self.pause("sh_special","authority")
        args=("bridge","prepare",self.p,"sh_special","M01","专项信用报告","--consent")
        self.run_cli(*args,rc=3)
        self.run_cli(*args,"--entity-identifier","INVALID","--identity-source","official_register",rc=2)
        # Mathematically valid synthetic checksum test value, NOT actual registered enterprise.
        from lztcore.proof import USCC_ALPHABET,USCC_WEIGHTS
        fake="00000000000000000"
        identifier=fake+USCC_ALPHABET[(31-sum(USCC_ALPHABET.index(c)*w for c,w in zip(fake,USCC_WEIGHTS))%31)%31]
        state=self.run_cli(*args,"--entity-identifier",identifier,"--identity-source","official_register")
        self.assertFalse(state["demo"])
        self.assertEqual(state["state"],"WAITING")
        self.assertIn('href="https://credit.fgw.sh.gov.cn/"',Path(state["local_page"]).read_text(encoding="utf8"))
        self.assertNotIn(identifier,Path(state["local_page"]).read_text(encoding="utf8"))
        self.run_cli("bridge","cancel",self.p,state["run"])
        self.pause("exec_debtor","captcha")
        self.pause("exec_dishonest","denied","M05")
        self.run_cli("bridge","prepare",self.p,"exec_debtor","M01","执行信息","--entity-identifier",identifier,"--identity-source","official_register","--consent",rc=3)

    def test_pending_generation_wait_does_not_resubmit(self):
        self.pause("demo","pending_generation",step="submitted")
        self.prep(rc=3)
        status=self.run_cli("queue","list",self.p)
        g=status["sites"]["demo"]
        self.assertEqual(g["jobs"][0]["step"],"submitted")
        self.run_cli("queue","resume",self.p,"demo",g["pause"]["pause_id"],"--confirmed")
        claim=self.run_cli("queue","claim",self.p,"demo","M01")
        self.assertEqual(claim["step"],"submitted")
        self.assertIn("禁止自动重提",claim["next"])

if __name__=="__main__":
    unittest.main()

