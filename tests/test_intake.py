"""Synthetic CLI end-to-end tests. No website/network, real client or credentials."""
import copy
import importlib.util
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timezone

HERE=Path(__file__).resolve().parent
CORE=HERE.parent
ENV=os.environ.copy()
ENV["PYTHONPATH"]=str(CORE)
INTAKE=CORE/"lztcore"/"intake.py"

def fixture_pdf(path, scan=False, label="Synthetic decision"):
    from reportlab.pdfgen import canvas
    c=canvas.Canvas(str(path))
    if scan:
        from PIL import Image,ImageDraw
        from reportlab.lib.utils import ImageReader
        im=Image.new("RGB",(200,120),"white")
        ImageDraw.Draw(im).text((10,20),label,fill="black")
        c.drawImage(ImageReader(im),72,600,width=200,height=120)
    else:
        c.drawString(72,700,label)
    c.showPage();c.save()

@unittest.skipUnless(all(importlib.util.find_spec(n) for n in ("reportlab","PIL","pypdf")), "PDF fixture/inspection dependencies unavailable")
class IntakeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp=tempfile.TemporaryDirectory(prefix="intake-synthetic-")
        cls.base=Path(cls.tmp.name)
    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()
    def cli(self,*args,rc=0,stdin=None, intake=False):
        argv=[sys.executable,"-B","-X","utf8","-m","lztcore"] + (["intake"] if intake else [])
        p=subprocess.run(argv+list(map(str,args)),cwd=CORE,env=ENV,
                         capture_output=True,encoding="utf8",input=stdin,timeout=90)
        self.assertEqual(p.returncode,rc,(argv,args,p.stdout,p.stderr))
        return json.loads(p.stdout)
    def setUp(self):
        self.p=self.base/(self._testMethodName+"-project")
        self.incoming=self.base/(self._testMethodName+"-originals");self.incoming.mkdir()
        self.s=self.cli("bridge","demo-start",self.p)
        self.run=self.s["run"]
        self.expected=json.loads(Path(self.s["expected"]).read_text(encoding="utf8"))
        self.folder=Path(self.s["expected"]).parent
        self.initial_evidence=self.cli("workflow","list",self.p)["M01"]["evidence"]
    def handover(self):
        # Existing project's synthetic fixture: extract only local demo handoff value.
        html=Path(self.s["local_page"]).read_text(encoding="utf8")
        token=re.search(r'out\.textContent = "([a-f0-9]{32})"',html)
        self.assertIsNotNone(token)
        self.cli("bridge","resume",self.p,self.run,"--origin","https://office.example",
                 "--confirm",stdin=token[1]+"\n")
        claim=self.cli("queue","claim",self.p,"demo","M01")["claim_id"]
        self.cli("queue","checkpoint",self.p,"demo",claim,"submitted")
    def make_form(self, pages=2, total=2, state="results"):
        from datetime import date,timedelta
        e=self.expected
        query={k:e[k] for k in ("name","category","start_date","end_date","entity_identifier")}
        query.update(date_basis="decision",scope_confirmed=True)
        form={"state":state,"confirm":True,"allow_prior":False,"query":query,"total":total,
              "page_size":1,"page_count":max(1,total),"pages":[],"zero_confirm":state=="zero"}
        for n in range(1,pages+1):
            stamp=datetime.now(timezone.utc).isoformat()
            source=self.incoming/f"synthetic{n}.pdf"
            fixture_pdf(source,scan=n==2,label=f"Synthetic page {n}")
            row={k:e[k] for k in ("name","category","entity_identifier")}
            row.update(record_key=f"虚构决字〔2025〕{n}号",date=(date.fromisoformat(e["start_date"])+timedelta(days=n)).isoformat())
            form["pages"].append(dict(number=n,url="https://office.example/results",
                          captured_at=stamp,records=[row] if total else [],files=[str(source)]))
        return form
    def write_form(self,f,name="form.json"):
        p=self.incoming/name;p.write_text(json.dumps(f,ensure_ascii=False),encoding="utf8")
        return p
    def build(self,f,name="intake-test",rc=0):
        return self.cli("build",self.p,self.run,self.write_form(f),name,intake=True,rc=rc)
    def assert_no_registration(self):
        self.assertEqual(self.cli("workflow","list",self.p)["M01"]["evidence"],self.initial_evidence)
    def test_roundtrip_text_pdf_scanned_pdf(self):
        self.handover();f=self.make_form()
        before=[hashlib.sha256(Path(p["files"][0]).read_bytes()).hexdigest() for p in f["pages"]]
        out=self.build(f);self.assertFalse(out["verified"])
        self.assertEqual(out["proof"]["records"],2)
        review=json.loads(Path(out["review"]).read_text(encoding="utf8"))
        observations=[p["files"][0]["inspection"] for p in review["selected_pages"]]
        self.assertEqual([o["page_count"] for o in observations],[1,1])
        self.assertEqual(observations[0]["state"],"text_present")
        self.assertEqual(observations[1]["state"],"no_embedded_text")
        self.assertIn("embedded_text_presence_hints",observations[0])
        self.assertIsNone(observations[1]["embedded_text_presence_hints"])
        checked=self.cli("check",self.p,self.run,Path(out["result"]).parent,intake=True)
        self.assertEqual(checked["stored_attachments"],2)
        self.assertEqual(review["selected_pages"][1]["record_keys"][0]["displayed_record_key"],"虚构决字〔2025〕2号")
        self.assertEqual(review["operator_actual_query"]["date_basis"],"decision")
        self.assert_no_registration()
        accepted=self.cli("bridge","accept",self.p,self.run,out["result"],"--confirm")
        self.assertEqual(accepted["state"],"HANDED_OFF_PENDING_REVIEW")
        self.assertFalse(accepted["verified"]);self.assertEqual(accepted["registered"],4)
        manifest=json.loads(Path(out["result"]).read_text(encoding="utf8"))
        self.assertEqual([x["files"][0]["sha256"] for x in manifest["pages"]],before)
        self.assertEqual([hashlib.sha256(Path(p["files"][0]).read_bytes()).hexdigest() for p in f["pages"]],before)
        report=self.base/"report-text-scan"; self.cli("workflow","export",self.p,report)
        self.assertIn("全部未核",(report/"workpaper.md").read_text(encoding="utf8"))
    def test_prior_file_rejected_and_explicitly_kept(self):
        self.handover(); f=self.make_form(pages=1,total=1)
        old=Path(f["pages"][0]["files"][0])
        earlier=time.time()-3600;os.utime(old,(earlier,earlier))
        r=self.build(f,name="intake-reject",rc=2);self.assertIn("older",r["reason"])
        self.assertFalse((self.folder/"intake-reject"/"result.json").exists())
        self.assertTrue(old.exists())
        f["allow_prior"]=True
        r=self.build(f,name="intake-review",rc=3)
        self.assertEqual(r["reason"],"prior_material_only")
        self.assertEqual(json.loads(Path(r["result"]).read_text(encoding="utf8"))["state"],"unknown")
        review=json.loads(Path(r["review"]).read_text(encoding="utf8"))
        self.assertTrue(review["selected_pages"][0]["files"][0]["prior_or_timestamp_mismatch"])
        self.assertTrue((Path(r["result"]).parent/"page0001-file01.pdf").exists())
        self.cli("bridge","accept",self.p,self.run,r["result"],"--confirm",rc=3)
        self.assert_no_registration()
    def test_prior_material_explicit_without_return_or_known_capture(self):
        p=self.incoming/"synthetic-old.pdf"; fixture_pdf(p,scan=True)
        old=time.time()-86400;os.utime(p,(old,old))
        form={"state":"prior_review","confirm":True,"source_url":"","captured_at":"",
              "reason":"Synthetic old report supporting manual review only","files":[str(p)]}
        r=self.build(form,rc=3)
        review=json.loads(Path(r["review"]).read_text(encoding="utf8"))
        self.assertIsNone(review["operator_reported_capture"])
        self.assertFalse(review["files"][0]["current_session_evidence"])
        self.assertEqual(review["files"][0]["inspection"]["state"],"no_embedded_text")
        self.assertEqual(self.cli("bridge","status",self.p,self.run)["handoff"],"WAITING")
        bundle=Path(r["result"]).parent
        checked=self.cli("check",self.p,self.run,bundle,intake=True,rc=3)
        self.assertEqual(checked["stored_attachments"],1)
        (bundle/"prior-file01.pdf").write_bytes(b"changed")
        self.cli("check",self.p,self.run,bundle,intake=True,rc=2)
    def test_zero_requires_observed_confirmation_and_stays_review(self):
        self.handover();f=self.make_form(pages=1,total=0,state="zero")
        f["zero_confirm"]=False
        r=self.build(f,name="intake-unconfirmed",rc=2);self.assertIn("Zero",r["reason"])
        f["zero_confirm"]=True
        r=self.build(f,name="intake-confirmed",rc=3)
        self.assertEqual(r["proof"]["reason"],"zero")
        self.cli("bridge","accept",self.p,self.run,r["result"],"--confirm",rc=3)
        self.assert_no_registration()
    def test_stop_states_distinct(self):
        for s in ("login","captcha","authorization","denied","rate_limit","unknown","pending_generation","error"):
            r=self.build({"state":s,"confirm":True},name="intake-"+s,rc=3)
            self.assertEqual(r["reason"],s)
            manifest=json.loads(Path(r["result"]).read_text(encoding="utf8"))
            self.assertEqual(set(manifest),{"binding","state"})
            self.assertEqual(manifest["state"],s)
        self.assertEqual(self.cli("bridge","status",self.p,self.run)["handoff"],"WAITING")
    def test_partial_order_and_wrong_page_scope(self):
        self.handover();f=self.make_form(pages=1,total=2)
        r=self.build(f,name="intake-partial",rc=3);self.assertEqual(r["proof"]["reason"],"partial")
        f["pages"][0]["number"]=2
        r=self.build(f,name="intake-gap",rc=2);self.assertIn("ordered prefix",r["reason"])
    def test_wrong_returned_row_identity_and_query_scope(self):
        self.handover();f=self.make_form(pages=1,total=1)
        g=copy.deepcopy(f);g["pages"][0]["records"][0]["name"]="Different synthetic company"
        self.build(g,name="intake-wrong-name",rc=2)
        g=copy.deepcopy(f);g["pages"][0]["records"][0]["entity_identifier"]="DEMO-WRONG"
        self.build(g,name="intake-wrong-code",rc=2)
        g=copy.deepcopy(f);g["query"]["end_date"]="2000-01-01"
        self.build(g,name="intake-wrong-period",rc=2)
        g=copy.deepcopy(f);g["pages"][0]["url"]="https://wrong.example/"
        self.build(g,name="intake-wrong-origin",rc=2)
        self.assert_no_registration()
    def test_duplicate_and_truncated_files_with_original_preserved(self):
        self.handover(); f=self.make_form()
        src=Path(f["pages"][0]["files"][0]);dst=Path(f["pages"][1]["files"][0])
        dst.write_bytes(src.read_bytes())
        r=self.build(f,name="intake-duplicate",rc=2);self.assertIn("Duplicate original bytes",r["reason"])
        self.assertFalse((self.folder/"intake-duplicate"/"result.json").exists())
        one=self.make_form(pages=1,total=1)
        original=Path(one["pages"][0]["files"][0]);original.write_bytes(b"%PDF-1.7\nsynthetic truncated")
        r=self.build(one,name="intake-truncated",rc=2)
        self.assertIn("Incomplete",r["reason"])
        self.assertEqual(original.read_bytes(),b"%PDF-1.7\nsynthetic truncated")
    def test_path_escape_and_no_overwrite(self):
        self.handover();f=self.make_form(pages=1,total=1)
        self.build(f,name="../intake-outside",rc=2)
        first=self.build(f,name="intake-first")
        digest=hashlib.sha256(Path(first["result"]).read_bytes()).hexdigest()
        self.build(f,name="intake-first",rc=2)
        self.assertEqual(hashlib.sha256(Path(first["result"]).read_bytes()).hexdigest(),digest)
        g=copy.deepcopy(f);g["pages"][0]["files"]=[str(self.incoming/".."/self.incoming.name/"synthetic1.pdf")]
        self.build(g,name="intake-traversal",rc=2)

if __name__=="__main__":
    unittest.main(verbosity=2)


