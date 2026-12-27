"""Synthetic end-to-end tests for the technical-review overlay."""
from pathlib import Path
import hashlib
import importlib.util
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
import csv
from contextlib import closing
from datetime import datetime,timezone

BASE=Path(__file__).resolve().parent
if (BASE.parent/"lztcore"/"technical_review.py").is_file():
    from lztcore import technical_review as tech
    CORE=BASE.parent;CLI=CORE/"lztcore"/"technical_review.py"
else:
    import technical_review as tech
    CORE=BASE/"baseline-a8";CLI=BASE/"technical_review.py"
sys.path.insert(0,str(CORE))
from lztcore import queueplan

def run(*argv,cwd=None):
    cmd=["-m","lztcore","technical-review",*map(str,argv[1:])] if argv and Path(argv[0])==CLI and (CORE/"lztcore"/"technical_review.py").is_file() else list(map(str,argv))
    return subprocess.run([sys.executable,"-B","-X","utf8",*cmd],cwd=cwd,
                          capture_output=True,encoding="utf8",errors="replace")
def dump(path,obj):path.write_text(json.dumps(obj,ensure_ascii=False),encoding="utf8")
def load(path):return json.loads(path.read_text(encoding="utf8"))
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def checkmap(report,doc=0):return {x["field"]:x for x in report["documents"][doc]["checks"]}
GOOD=["行政处罚决定书","当事人：Fictional Public Entity","统一社会信用代码：DEMO-I01",
      "文号：SYNTH-DEC-001","决定日期：2025年10月1日"]

def create_pdf(path,lines,scan=False):
    from reportlab.pdfgen import canvas
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    c=canvas.Canvas(str(path))
    if scan:
        img=path.with_suffix(".png");create_png(img,lines)
        c.drawImage(str(img),45,200,width=500,height=350,preserveAspectRatio=True)
    else:
        pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"));c.setFont("STSong-Light",16)
        for i,line in enumerate(lines):c.drawString(50,770-i*35,line)
    c.save()
def create_png(path,lines):
    from PIL import Image,ImageFont,ImageDraw
    font_path=Path(os.environ.get("WINDIR","C:/Windows"))/"Fonts"/"msyh.ttc"
    if not font_path.is_file():raise unittest.SkipTest("本机中文测试字体不可用")
    im=Image.new("RGB",(1800,900),"white");d=ImageDraw.Draw(im);font=ImageFont.truetype(str(font_path),52)
    for i,line in enumerate(lines):d.text((90,55+i*125),line,fill="black",font=font)
    im.save(path,format="PNG")

@unittest.skipUnless(all(importlib.util.find_spec(n) for n in ("reportlab","PIL","pypdf")),"optional technical fixture dependencies unavailable")
class ReviewTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.p=Path(self.tmp.name)
        self.prepare_project("Fictional Public Entity")
        self.out=self.p/"review"
    def prepare_project(self,name,suffix=""):
        self.subject_name=name;self.proj=self.p/("project"+suffix)
        subjects=self.p/("subjects"+suffix+".csv");matters=self.p/("matters"+suffix+".csv")
        with subjects.open("w",encoding="utf-8-sig",newline="") as f:
            w=csv.writer(f);w.writerow(["subject_id","role","name","parent_id","holding_pct"]);w.writerow(["I01","issuer",name,"",""])
        with matters.open("w",encoding="utf-8-sig",newline="") as f:
            w=csv.writer(f);w.writerow(["matter_id","subject_id","project_type","board","start_date","end_date","matter"]);w.writerow(["M01","I01","IPO","主板","2024-01-01","2025-12-31","行政处罚"])
        r=run("-m","lztcore","workflow","import",self.proj,subjects,matters,cwd=CORE);self.assertEqual(r.returncode,0,r.stderr)
        r=run("-m","lztcore","workflow","approve",self.proj,"M01","Synthetic approval",cwd=CORE);self.assertEqual(r.returncode,0,r.stderr)
        self.expected=dict(official_host="bureau.example",official_url="https://bureau.example/public/synth.pdf",
                           entity_identifier="DEMO-I01",identity_source="reviewed_project_record",
                           category="行政处罚",document_no="SYNTH-DEC-001",decision_date="2025-10-01",
                           source_verification_note="Synthetic independent expected")
        dump(self.proj/"expected.json",self.expected)
        r=run("-m","lztcore.manual_public","prepare",self.proj,"M01","expected.json","--synthetic","--confirm",cwd=CORE)
        self.assertEqual(r.returncode,0,r.stderr);self.bind=json.loads(r.stdout)["binding_id"]
    def tearDown(self):self.tmp.cleanup()
    def capture(self,lines=GOOD,kind="ORIGINAL_PDF",scan=False,register=True):
        path=self.p/("synth.png" if kind.endswith("SCREENSHOT") else "synth.pdf")
        if path.suffix==".png":create_png(path,lines)
        else:create_pdf(path,lines,scan)
        obs=dict(official_url=self.expected["official_url"],name=self.subject_name,entity_identifier="DEMO-I01",
            category="行政处罚",document_no="SYNTH-DEC-001",decision_date="2025-10-01",date_basis="decision",
            publication_date="",captured_at=datetime.now(timezone.utc).isoformat(),declared_document_pages=1,
            prior_review=False,prior_reason="",files=[dict(path=str(path),kind=kind,page_from=1,page_to=1)])
        dump(self.proj/"observed.json",obs)
        r=run("-m","lztcore.manual_public","capture",self.proj,self.bind,"observed.json","--confirm",cwd=CORE)
        self.assertEqual(r.returncode,0,r.stderr);data=json.loads(r.stdout);self.cap=data["capture_id"]
        if register:
            r=run("-m","lztcore.manual_public","register",self.proj,self.bind,self.cap,"--confirm",cwd=CORE)
            self.assertEqual(r.returncode,0,r.stderr)
        return path
    def review(self,code=0,*flags):
        before=sha(self.proj/"workflow.db")
        r=run(CLI,"manual",self.proj,self.bind,self.cap,self.out,*flags)
        self.assertEqual(r.returncode,code,r.stdout+r.stderr)
        self.assertNotIn(self.subject_name,r.stdout+r.stderr)
        self.assertEqual(before,sha(self.proj/"workflow.db"))
        self.assertTrue((self.out/"technical-review.json").is_file())
        report=load(self.out/"technical-review.json")
        self.assertFalse(report["verified"]);self.assertFalse(report["official_origin_verified"])
        self.assertFalse(report["full_site_coverage"]);self.assertIsNone(report["legal_conclusion"])
        return report
    def test_pdf_manual_matches_reduces_human_todos(self):
        self.capture();report=self.review()
        checks=checkmap(report)
        for field in ("subject_name","entity_identifier","document_no","decision_date","category","decision_period","subject_identity_technical"):
            self.assertEqual(checks[field]["status"],"MATCH",checks[field])
        self.assertEqual(checks["subject_name"]["matched_basis"],"PDF_EMBEDDED_TEXT")
        self.assertEqual(len(report["human_todos"]),2)
        self.assertEqual(report["technical_counts"]["FAIL"],0)
        self.assertNotIn(self.subject_name,(self.out/"technical-review.json").read_text(encoding="utf8"))
        self.assertNotIn("SYNTH-DEC-001",(self.out/"technical-review.json").read_text(encoding="utf8"))
        self.assertTrue((self.out/"technical-checks.csv").stat().st_size>0)
    def test_chinese_embedded_actual_name_even_if_original_hint_is_stale(self):
        self.prepare_project("虚构甲发行人","-zh")
        lines=[l.replace("Fictional Public Entity","虚构甲发行人") for l in GOOD]
        self.capture(lines,register=False)
        checks=checkmap(self.review())
        self.assertEqual(checks["subject_name"]["status"],"MATCH")
        self.assertEqual(checks["subject_identity_technical"]["status"],"MATCH")
    def test_actual_wrong_name_despite_incidental_mention(self):
        self.capture(["行政处罚决定书","当事人：虚构乙公司","此前事项涉及Fictional Public Entity","统一社会信用代码：DEMO-I01",
                      "文号：SYNTH-DEC-001","决定日期：2025年10月1日"])
        checks=checkmap(self.review(3))
        self.assertEqual(checks["subject_name"]["status"],"FAIL")
        self.assertEqual(checks["subject_identity_technical"]["status"],"FAIL")
    def test_same_name_wrong_code(self):
        self.capture(["行政处罚决定书","当事人：Fictional Public Entity","统一社会信用代码：DEMO-I02",
                      "参考材料提到DEMO-I01","文号：SYNTH-DEC-001","决定日期：2025年10月1日"])
        checks=checkmap(self.review(3));self.assertEqual(checks["entity_identifier"]["status"],"FAIL")
    def test_actual_date_outside_period_and_differs(self):
        self.capture(GOOD[:-1]+["决定日期：2023年10月1日"])
        checks=checkmap(self.review(3));self.assertEqual(checks["decision_date"]["status"],"FAIL")
        self.assertEqual(checks["decision_period"]["status"],"FAIL")
    def test_publication_date_not_decision_date(self):
        self.capture(GOOD[:-1]+["发布日期：2025年10月1日"])
        checks=checkmap(self.review());self.assertEqual(checks["decision_date"]["status"],"UNKNOWN")
        self.assertEqual(checks["decision_period"]["status"],"UNKNOWN")
    def test_conflicting_labeled_values_preserved(self):
        self.capture(GOOD+["当事人：虚构另一主体"])
        checks=checkmap(self.review())
        self.assertEqual(checks["subject_name"]["status"],"UNKNOWN")
        self.assertEqual(checks["subject_name"]["reason"],"CONFLICTING_LABELED_FIELDS_REVIEW")
        self.assertEqual(len(checks["subject_name"]["citations"]),2)
    def test_hosted_image_no_ocr_not_original_or_no_result(self):
        self.capture(kind="HOSTED_RENDER_SCREENSHOT")
        report=self.review();self.assertEqual(checkmap(report)["declared_original_pdf"]["status"],"UNKNOWN")
        self.assertEqual(checkmap(report)["subject_name"]["status"],"UNKNOWN")
        content=next(x for x in report["files"][0]["checks"] if x["field"]=="content_extraction")
        self.assertEqual(content["reason"],"NO_READABLE_TEXT_NOT_ZERO_RESULT")
    def test_scan_no_text_without_ocr(self):
        self.capture(scan=True)
        report=self.review();self.assertEqual(checkmap(report)["decision_date"]["status"],"UNKNOWN")
        pc=next(x for x in report["files"][0]["checks"] if x["field"]=="physical_pages")
        self.assertEqual(pc["status"],"MATCH")
    def test_scan_ocr_explicitly_refused_in_this_edition(self):
        self.capture(scan=True)
        out=self.proj.parent/"never-written-ocr-report"
        r=run("-m","lztcore","technical-review","manual",self.proj,self.bind,self.cap,out,"--ocr",cwd=CORE)
        self.assertEqual(r.returncode,2,r.stderr)
        self.assertIn("PUBLIC_CORE_OCR_NOT_INCLUDED",r.stderr)
        self.assertFalse(out.exists())
    def test_tampered_candidate_fails_before_extraction(self):
        self.capture()
        archive=self.proj/"_manual_public_candidates"/("bind-"+self.bind)/("capture-"+self.cap)
        f=next(archive.glob("doc-*.pdf"));f.write_bytes(f.read_bytes()+b"% synthetic tamper")
        report=self.review(3);self.assertEqual(report["files"],[])
        self.assertEqual(report["binding_checks"][0]["status"],"FAIL")
    def test_revoked_approval_fails_before_extraction(self):
        self.capture()
        r=run("-m","lztcore","workflow","pause",self.proj,"M01","Synthetic withdrawal",cwd=CORE)
        self.assertEqual(r.returncode,0,r.stderr)
        report=self.review(3);self.assertEqual(report["files"],[])
        self.assertEqual(report["binding_checks"][0]["reason"],"PLAN_APPROVAL_REQUIRED")
    def test_registered_ledger_explicit_project_file(self):
        path=self.proj/"local-candidate.pdf";create_pdf(path,GOOD)
        r=run("-m","lztcore","workflow","evidence",self.proj,"M01",path,"Synthetic explicit material",cwd=CORE)
        self.assertEqual(r.returncode,0,r.stderr)
        with closing(sqlite3.connect(self.proj/"workflow.db")) as db:
            raw=db.execute("SELECT body FROM tasks WHERE id='M01'").fetchone()[0]
        rev=queueplan.read_task("M01",raw)["revision"]
        form=self.proj/"independent.json"
        dump(form,dict(matter_id="M01",review_revision=rev,identity_source="reviewed_project_record",
                       synthetic=True,entity_identifier="DEMO-I01",category="行政处罚",document_no="SYNTH-DEC-001",
                       decision_date="2025-10-01",kind="ORIGINAL_PDF",declared_document_pages=1))
        before=sha(self.proj/"workflow.db")
        r=run(CLI,"ledger",self.proj,"M01",self.out,"--file",path,"--expect",form)
        self.assertEqual(r.returncode,0,r.stdout+r.stderr)
        report=load(self.out/"technical-review.json")
        self.assertEqual(checkmap(report)["subject_identity_technical"]["status"],"MATCH")
        self.assertEqual(before,sha(self.proj/"workflow.db"))
        self.assertTrue(any(i["field"]=="ledger_registration" and i["status"]=="MATCH" for i in report["files"][0]["checks"]))
        # Same registered file name but bytes altered: cannot extract.
        path.write_bytes(path.read_bytes()+b"changed")
        out2=self.p/"second"
        r=run(CLI,"ledger",self.proj,"M01",out2,"--file",path,"--expect",form)
        self.assertEqual(r.returncode,3,r.stdout+r.stderr)
        report=load(out2/"technical-review.json");self.assertEqual(report["documents"],[])
    def test_ledger_outside_project_rejected(self):
        p=self.p/"outside.pdf";create_pdf(p,GOOD)
        r=run(CLI,"ledger",self.proj,"M01",self.out,"--file",p)
        self.assertEqual(r.returncode,3,r.stdout+r.stderr)
        self.assertEqual(load(self.out/"technical-review.json")["binding_checks"][0]["reason"],"SELECTED_FILE_OUTSIDE_PROJECT")
    def test_do_not_auto_match_low_confidence_ocr(self):
        L=dict(file_id="F01",physical_page=1,document_page=1,line=1,text="当事人：虚构甲发行人",basis="LOCAL_OCR",confidence=.3)
        r=tech.extract_candidates([L])["subject_name"]
        result=tech.compare("subject_name","虚构甲发行人",r,[L],False)
        self.assertEqual(result["status"],"UNKNOWN");self.assertEqual(result["reason"],"ONLY_LOW_CONFIDENCE_OCR_FIELD")
        self.assertEqual(result["citations"][0]["confidence"],.3)
    def test_high_pdf_text_ocr_conflict_does_not_discard_low_confidence(self):
        l1=dict(file_id="F01",physical_page=1,document_page=1,line=1,text="当事人：虚构甲发行人",basis="PDF_EMBEDDED_TEXT",confidence=None)
        l2=dict(l1,file_id="F02",text="当事人：虚构乙公司",basis="LOCAL_OCR",confidence=.3)
        r=tech.extract_candidates([l1,l2])["subject_name"]
        check=tech.compare("subject_name","虚构甲发行人",r,[l1,l2],False)
        self.assertEqual(check["status"],"UNKNOWN");self.assertEqual(check["reason"],"CONFLICTING_LABELED_FIELDS_REVIEW")


class PartialOCRTimeoutRegression(unittest.TestCase):
    def test_public_core_refuses_ocr_and_keeps_non_ocr_baseline(self):
        # Private product tested a two-stage OCR timeout recovery. Public core
        # deliberately has no OCR execution; prove refusal before any worker
        # or file write, and the independent baseline is still usable.
        from unittest.mock import patch
        import tempfile
        line=dict(physical_page=1,line=1,text="subject:synthetic",basis="PDF_EMBEDDED_TEXT",confidence=None)
        image=dict(physical_pages=1,lines=[],extraction_issues=[{"reason":"NO_TEXT"}])
        pdf=dict(physical_pages=2,lines=[line],extraction_issues=[])
        files=[{"file_id":"F01"},{"file_id":"F02"},{"file_id":"F03"}]
        baseline={"F01":image,"F02":pdf,"F03":image}
        with tempfile.TemporaryDirectory(prefix="public-core-no-ocr-") as td:
            project=Path(td)
            with patch.object(tech,"_extract_batch_once",side_effect=AssertionError("OCR must not reach a worker")) as fake:
                with self.assertRaisesRegex(tech.LocalReviewError,"^PUBLIC_CORE_OCR_NOT_INCLUDED$"):
                    tech.extract_batch(project,files,True,4,180)
                fake.assert_not_called()
            self.assertEqual(list(project.iterdir()),[])
            with patch.object(tech,"_extract_batch_once",return_value=(baseline,"OK")) as fake:
                merged,state=tech.extract_batch(project,files,False,4,20)
                fake.assert_called_once_with(project,files,False,4,20)
            self.assertEqual(list(project.iterdir()),[])
        self.assertEqual(merged["F01"]["physical_pages"],1)
        self.assertEqual(merged["F02"]["physical_pages"],2)
        self.assertEqual(merged["F03"]["physical_pages"],1)
        self.assertEqual(merged["F02"]["lines"],[line])
        self.assertEqual(merged["F01"]["lines"],[])
        self.assertEqual(merged["F03"]["lines"],[])
        self.assertEqual(state,"OK")
        f=dict(file_id="F03",path=Path("snapshot.png"),sha256="a"*64,kind="LOCAL_SCREENSHOT",page_from=1,page_to=1)
        checks={x["field"]:x["status"] for x in tech.file_report(f,merged["F03"],state,tech.item("ledger_registration",tech.MATCH,"TEST"))["checks"]}
        self.assertEqual(checks["physical_pages"],tech.MATCH)
        self.assertEqual(checks["file_kind"],tech.MATCH)
        self.assertEqual(checks["content_extraction"],tech.UNKNOWN)
    def test_ocr_structure_disagreement_is_not_promoted(self):
        before={"F01":dict(physical_pages=2,lines=[],extraction_issues=[])}
        after={"F01":dict(physical_pages=3,lines=[],extraction_issues=[])}
        merged=tech.merge_ocr_batch(before,"OK",after,"OK")["F01"]
        self.assertIsNone(merged["physical_pages"])
        self.assertEqual(merged["extraction_issues"][0]["reason"],"CONFLICTING_PHYSICAL_PAGE_OBSERVATIONS")

if __name__=="__main__":unittest.main(verbosity=2)
