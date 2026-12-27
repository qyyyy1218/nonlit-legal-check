"""Synthetic manual public document acceptance; actual separate CLI processes, no website access."""
from datetime import datetime,timezone,timedelta
from hashlib import sha256
from pathlib import Path
import base64
import copy
import json
import os
import struct
import subprocess
import sys
import tempfile
import time
import unittest
import zlib

from lztcore import proof,workflow,queueplan
try:
    from lztcore import manual_public as mp
except ImportError:
    import manual_public as mp

BASE=Path(__file__).resolve().parent
CORE=Path(os.environ.get("LZT_TEST_CORE",str(BASE.parent))).resolve()
ADAPTER=BASE/"manual_public.py" if (BASE/"manual_public.py").is_file() else CORE/"lztcore"/"manual_public.py"


def env():
    keep={k:v for k,v in os.environ.items() if k.upper() in {"PATH","SYSTEMROOT","WINDIR","USERPROFILE","TEMP","TMP","HOMEDRIVE","HOMEPATH","COMSPEC","PATHEXT","APPDATA","LOCALAPPDATA"}}
    return {**keep,"PYTHONPATH":str(CORE),"PYTHONDONTWRITEBYTECODE":"1","PYTHONUTF8":"1"}


def put(p,d): p.write_text(json.dumps(d,ensure_ascii=False),encoding="utf8")
def digest(p): return sha256(p.read_bytes()).hexdigest()
def now(): return datetime.now(timezone.utc).isoformat()


def text_pdf(path,text="Fictional Public Entity DEMO-I01 SYNTH-DEC-001",scan=False):
    if scan:
        content=b"q 100 0 0 100 20 20 cm /Im0 Do Q\n"
        image=zlib.compress(b"\x80\x80\x80")
        extra=b"<< /Type /XObject /Subtype /Image /Width 1 /Height 1 /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /FlateDecode /Length "+str(len(image)).encode()+b" >>\nstream\n"+image+b"\nendstream"
        resources=b"<< /XObject << /Im0 5 0 R >> >>"
    else:
        content=("BT /F1 12 Tf 20 250 Td ("+text.replace("(","\\(").replace(")","\\)")+") Tj ET\n").encode("ascii")
        extra=b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"
        resources=b"<< /Font << /F1 5 0 R >> >>"
    objects=[b"<< /Type /Catalog /Pages 2 0 R >>",b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
             b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 500 300] /Resources "+resources+b" /Contents 4 0 R >>",
             b"<< /Length "+str(len(content)).encode()+b" >>\nstream\n"+content+b"endstream",extra]
    raw=b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n"; offsets=[0]
    for i,obj in enumerate(objects,1):
        offsets.append(len(raw)); raw+=f"{i} 0 obj\n".encode()+obj+b"\nendobj\n"
    xref=len(raw)
    raw+=f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode()
    raw+=b"".join(f"{off:010} 00000 n \n".encode() for off in offsets[1:])
    raw+=f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    path.write_bytes(raw)


def png(path,value=100):
    def chunk(kind,data):
        return struct.pack(">I",len(data))+kind+data+struct.pack(">I",zlib.crc32(kind+data)&0xffffffff)
    raw=b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">II5B",1,1,8,2,0,0,0))+chunk(b"IDAT",zlib.compress(bytes([0,value,90,110])))+chunk(b"IEND",b"")
    path.write_bytes(raw)


class PublicTests(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory(prefix="fictional-public-",dir=BASE)
        self.root=Path(self.t.name)
        source=self.root/"subjects.csv"; matters=self.root/"matters.csv"
        workflow.csv_out(source,[workflow.SUBJECTS,["I01","issuer","Fictional Public Entity","",""]])
        workflow.csv_out(matters,[workflow.MATTERS,["M01","I01","IPO","主板","2024-01-01","2025-12-31","虚构处罚核对"]])
        self.project=self.root/"demo"
        workflow.initialize(self.project,source,matters)
        workflow.update(self.project,"M01","approve","synthetic review only")
        self.base=dict(official_host="bureau.example",official_url="https://bureau.example/public/synth.pdf",entity_identifier="DEMO-I01",
                       identity_source="reviewed_project_record",category="行政处罚",document_no="SYNTH-DEC-001",decision_date="2025-10-01",
                       source_verification_note="Fictional example only. Operator declares source classification for test.")
        self.original_hash=digest(self.project/"workflow.db")
    def tearDown(self): self.t.cleanup()
    def cli(self,*args,expect=0):
        r=subprocess.run([sys.executable,"-B","-X","utf8",str(ADAPTER),*args],cwd=BASE,env=env(),capture_output=True,encoding="utf8",timeout=45)
        self.assertEqual(r.returncode,expect,(r.returncode,r.stdout,r.stderr,args))
        return json.loads(r.stdout) if expect==0 else r.stderr.strip()
    def prep(self,config=None,expect=0,confirm=True,synthetic=True):
        cfg=copy.deepcopy(self.base if config is None else config)
        put(self.project/"expected-form.json",cfg)
        res=self.cli("prepare",str(self.project),"M01","expected-form.json",*(["--synthetic"] if synthetic else []),*(["--confirm"] if confirm else []),expect=expect)
        return res["binding_id"] if expect==0 else res
    def form(self,files,**kw):
        o={k:self.base[k] for k in ("official_url","entity_identifier","category","document_no","decision_date")}
        o.update(name="Fictional Public Entity",date_basis="decision",publication_date="2025-10-02",captured_at=now(),
                 declared_document_pages=1,prior_review=False,prior_reason="",files=files)
        o.update(kw); return o
    def capture(self,key,obs,expect=0,confirm=True):
        put(self.project/"observed-form.json",obs)
        return self.cli("capture",str(self.project),key,"observed-form.json",*(["--confirm"] if confirm else []),expect=expect)
    def records(self): return workflow.snapshot(self.project)["M01"]["evidence"]
    def candidate(self,key,result):
        run=result["capture_id"]
        actual=self.project/"_manual_public_candidates"/("bind-"+key)/("capture-"+run)/("review-"+run+".json")
        return actual,json.loads(actual.read_text(encoding="utf8"))
    def attachment(self,p,kind="ORIGINAL_PDF",a=1,b=1): return dict(path=str(p),kind=kind,page_from=a,page_to=b)

    def test_text_original_actual_cli_register_and_no_query(self):
        key=self.prep(); src=self.root/"document.pdf"; text_pdf(src); before=digest(src)
        out=self.capture(key,self.form([self.attachment(src)])); self.assertFalse(out["verified"])
        self.assertFalse(out["official_origin_bytes_verified"]); self.assertFalse(out["full_site_coverage"])
        self.assertTrue(out["can_register_candidate"]); self.assertEqual(self.records(),[])
        self.assertEqual(digest(self.project/"workflow.db"),self.original_hash)
        path,data=self.candidate(key,out)
        self.assertEqual(data["files"][0]["kind"],"ORIGINAL_PDF")
        self.assertEqual(data["files"][0]["sha256"],before)
        self.assertEqual(digest(path.parent/data["files"][0]["filename"]),before)
        self.assertEqual(digest(src),before)
        check=self.cli("check",str(self.project),key,out["capture_id"])
        self.assertTrue(check["can_register_candidate"])
        res=self.cli("register",str(self.project),key,out["capture_id"],"--confirm")
        self.assertEqual(res["state"],"REGISTERED_SINGLE_DOCUMENT_PENDING_REVIEW")
        self.assertFalse(res["verified"]); self.assertEqual(res["new_registrations"],2)
        self.assertEqual(len(self.records()),2); self.assertFalse((self.project/"queueplan.db").exists())
        self.assertEqual(self.cli("register",str(self.project),key,out["capture_id"],"--confirm")["new_registrations"],0)
        export=self.root/"export"; workflow.export(self.project,export)
        self.assertIn("全部未核",(export/"workpaper.md").read_text(encoding="utf8"))
        self.assertIn("原件来源及字节真实性未证明",(export/"workpaper.md").read_text(encoding="utf8"))

    def test_hosted_screenshots_only_side_evidence(self):
        key=self.prep(); files=[]
        for i in range(1,5):
            img=self.root/f"render-{i}.png"; png(img,i*20); files.append(self.attachment(img,"HOSTED_RENDER_SCREENSHOT",i,i))
        out=self.capture(key,self.form(files,declared_document_pages=4))
        path,data=self.candidate(key,out)
        self.assertEqual(data["declared_page_coverage_by_kind"],{"HOSTED_RENDER_SCREENSHOT":[1,2,3,4]})
        self.assertIn("NO_OPERATOR_DECLARED_ORIGINAL_PDF",out["flags"])
        self.assertIn("SCREENSHOT_OR_IMAGE_NEEDS_VISUAL_REVIEW",out["flags"])
        self.assertTrue(all(f["official_origin_bytes_verified"] is False for f in data["files"]))
        self.assertTrue(all(f["kind"]=="HOSTED_RENDER_SCREENSHOT" for f in data["files"]))
        self.assertEqual(self.cli("register",str(self.project),key,out["capture_id"],"--confirm")["new_registrations"],5)
        self.assertIn("HOSTED_RENDER_SCREENSHOT",self.records()[0]["note"])
        self.assertFalse(out["full_site_coverage"])

    def test_scan_without_text_never_zero_or_verified(self):
        key=self.prep(); src=self.root/"scanned.pdf"; text_pdf(src,scan=True)
        out=self.capture(key,self.form([self.attachment(src)])); _,data=self.candidate(key,out)
        inspection=data["files"][0]["inspection"]
        if inspection["state"]=="no_embedded_text": self.assertIn("SCAN_OR_IMAGE_PDF_NEEDS_VISUAL_REVIEW",out["flags"])
        else: self.assertIn("PDF_PARSER_OR_TEXT_INSPECTION_REVIEW",out["flags"])
        self.assertEqual(out["state"],"PENDING_HUMAN_REVIEW")
        self.assertFalse(out["verified"]); self.assertFalse(out["official_origin_bytes_verified"])
        self.assertEqual(self.cli("register",str(self.project),key,out["capture_id"],"--confirm")["state"],"REGISTERED_SINGLE_DOCUMENT_PENDING_REVIEW")

    def test_wrong_domain_or_secret_and_unapproved_host(self):
        for link in ("https://bureau.example.evil.example/doc.pdf","https://bureau.example/doc.pdf?token=x",
                     "https://user@bureau.example/doc.pdf","https://bureau.example/../doc.pdf",
                     "https://bureau.example/%2e%2e/doc.pdf","http://bureau.example/doc.pdf","https://bureau.example/session/x.pdf"):
            cfg=dict(self.base,official_url=link)
            self.assertEqual(self.prep(cfg,expect=3),"SOURCE_URL")
        self.assertEqual(self.prep(expect=3,synthetic=False),"UNREVIEWED_HOST_CLASS")
        cfg=dict(self.base,official_host="bureau.example.evil.example")
        self.assertEqual(self.prep(cfg,expect=3),"SOURCE_URL")
        self.assertFalse((self.project/"_manual_public_candidates").exists())
        self.assertEqual(self.prep(expect=3,confirm=False),"OPERATOR_CONFIRMATION_REQUIRED")

    def test_observed_mismatch_and_date_basis(self):
        key=self.prep(); src=self.root/"right.pdf"; text_pdf(src)
        form=self.form([self.attachment(src)])
        for k,v in (("name","Wrong entity"),("entity_identifier","DEMO-X"),("document_no","WRONG-DOC"),("category","Other"),
                    ("decision_date","2025-10-02"),("official_url","https://bureau.example/public/other.pdf")):
            self.assertEqual(self.capture(key,dict(form,**{k:v}),expect=3),"OBSERVED_SUBJECT_OR_DOCUMENT_MISMATCH")
        self.assertEqual(self.capture(key,dict(form,date_basis="publication"),expect=3),"DECISION_DATE_BASIS_REQUIRED")
        self.assertEqual(self.capture(key,dict(form,publication_date="2025-09-30"),expect=3),"PUBLICATION_DATE_BEFORE_DECISION")
        self.assertEqual(self.capture(key,form,expect=3,confirm=False),"OPERATOR_CONFIRMATION_REQUIRED")
        self.assertEqual(self.records(),[])

    def test_wrong_text_and_physical_page_mismatch_never_register(self):
        key=self.prep(); src=self.root/"wrong.pdf"; text_pdf(src,"Another entity DEMO-X OTHER-DOC")
        out=self.capture(key,self.form([self.attachment(src)])); _,data=self.candidate(key,out)
        if data["files"][0]["inspection"]["state"]=="text_present":
            self.assertFalse(out["can_register_candidate"])
            self.assertIn("ORIGINAL_TEXT_IDENTITY_OR_DOCUMENT_HINT_MISSING",out["flags"])
            self.assertEqual(self.cli("register",str(self.project),key,out["capture_id"],"--confirm",expect=3),"CONTENT_OR_PAGE_MISMATCH_REVIEW_REQUIRED")
        correct=self.root/"right.pdf"; text_pdf(correct)
        res=self.capture(key,self.form([self.attachment(correct,a=1,b=2)],declared_document_pages=2))
        _,data=self.candidate(key,res)
        if data["files"][0]["inspection"].get("page_count") is not None:
            self.assertFalse(res["can_register_candidate"])
            self.assertIn("DECLARED_AND_PHYSICAL_PAGES_DIFFER",res["flags"])
        self.assertEqual(self.records(),[])

    def test_prior_source_requires_explicit_review_and_never_fresh(self):
        key=self.prep(); src=self.root/"prior.pdf"; text_pdf(src)
        old=time.time()-86400; os.utime(src,(old,old))
        obs=self.form([self.attachment(src)])
        self.assertEqual(self.capture(key,obs,expect=3),"OLD_SOURCE_REQUIRES_PRIOR_REVIEW")
        out=self.capture(key,dict(obs,prior_review=True,prior_reason="Fictional older copy, keep for manual review"))
        _,d=self.candidate(key,out)
        self.assertTrue(d["files"][0]["prior_or_timestamp_mismatch"])
        self.assertIn("PRIOR_OR_TIMESTAMP_UNCERTAIN",out["flags"])
        self.assertEqual(self.cli("check",str(self.project),key,out["capture_id"])["state"],"PENDING_HUMAN_REVIEW")
        self.assertEqual(self.cli("register",str(self.project),key,out["capture_id"],"--confirm")["new_registrations"],2)
        self.assertIn("PRIOR/TIMESTAMP REVIEW",self.records()[0]["note"])

    def test_duplicate_document_file_and_altered_capture(self):
        key=self.prep(); self.assertEqual(self.prep(dict(self.base,official_url="https://bureau.example/public/synth2.pdf"),expect=3),"DOCUMENT_ALREADY_BOUND")
        src=self.root/"source.png"; png(src)
        form=self.form([self.attachment(src,"HOSTED_RENDER_SCREENSHOT")])
        self.assertEqual(self.capture(key,dict(form,files=form["files"]*2),expect=3),"DUPLICATE_SELECTED_PATH")
        out=self.capture(key,form); path,data=self.candidate(key,out)
        self.assertEqual(self.capture(key,form,expect=3),"DUPLICATE_SOURCE_BYTES")
        new=path.parent/data["files"][0]["filename"]
        png(new,177)
        self.assertEqual(self.cli("check",str(self.project),key,out["capture_id"],expect=3),"ARCHIVE_HASH_MISMATCH")
        self.assertEqual(self.records(),[])

    def test_empty_incomplete_path_and_changed_source(self):
        key=self.prep(); empty=self.root/"empty.pdf"; empty.write_bytes(b"")
        self.assertEqual(self.capture(key,self.form([self.attachment(empty)]),expect=3),"FILE_TYPE_OR_SIZE")
        bad=self.root/"bad.pdf"; bad.write_bytes(b"%PDF-1.4\nnot completed")
        self.capture(key,self.form([self.attachment(bad)]),expect=2)
        src=self.root/"valid.pdf"; text_pdf(src)
        f=self.form([self.attachment(src)])
        f["files"][0]["path"]=str(self.root/"x"/".."/"valid.pdf")
        self.capture(key,f,expect=2)
        try:
            hard=self.root/"hard.pdf"; os.link(src,hard)
        except OSError: hard=None
        if hard is not None:
            self.capture(key,self.form([self.attachment(hard)]),expect=2)
            hard.unlink()
        before=proof.signature(src.stat()); src.write_bytes(src.read_bytes()+b"changed")
        with self.assertRaisesRegex(mp.Refused,"SOURCE_STILL_CHANGING"):
            mp.copy_selected(src,self.root/"never.pdf",before,datetime.now(timezone.utc),datetime.now(timezone.utc),False,{})
        self.assertFalse((self.root/"never.pdf").exists())
        self.assertEqual(self.records(),[])

    def test_stale_review_and_no_register_confirmation(self):
        key=self.prep(); src=self.root/"right.pdf"; text_pdf(src)
        out=self.capture(key,self.form([self.attachment(src)])); run=out["capture_id"]
        self.assertEqual(self.cli("register",str(self.project),key,run,expect=3),"OPERATOR_CONFIRMATION_REQUIRED")
        workflow.update(self.project,"M01","pause","synthetic stale")
        self.assertEqual(self.cli("register",str(self.project),key,run,"--confirm",expect=3),"PLAN_APPROVAL_REQUIRED")
        self.assertEqual(self.records(),[])

    def test_jpeg_visual_candidate(self):
        try: from PIL import Image
        except ImportError: self.skipTest("optional Pillow only to create synthetic JPEG fixture")
        key=self.prep(); src=self.root/"synthetic.jpg"
        Image.new("RGB",(3,2),(123,50,100)).save(src,"JPEG")
        out=self.capture(key,self.form([self.attachment(src,"LOCAL_SCREENSHOT")]))
        _,data=self.candidate(key,out)
        self.assertEqual(data["files"][0]["inspection"],{"state":"jpeg_container_checked","width":3,"height":2})
        self.assertFalse(out["official_origin_bytes_verified"])
        bad=self.root/"bad.jpg"; bad.write_bytes(src.read_bytes()[:-6])
        self.capture(key,self.form([self.attachment(bad,"LOCAL_SCREENSHOT")]),expect=3)

if __name__=="__main__": unittest.main(verbosity=2)
