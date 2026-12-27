"""Synthetic Chinese PDF actual inspection and manual candidate positive/negative. """
from pathlib import Path
import importlib.util
import tempfile
import unittest
from datetime import datetime,timezone
from lztcore import intake,manual_public,workflow

@unittest.skipUnless(all(importlib.util.find_spec(n) for n in ("reportlab","pypdf")),"optional PDF fixtures unavailable")
class PDF_UTF8_Tests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix="lzt-chinese-pdf-")
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
    def pdf(self,path,name):
        from reportlab.pdfgen import canvas
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.cidfonts import UnicodeCIDFont
        pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
        c=canvas.Canvas(str(path));c.setFont("STSong-Light",12)
        c.drawString(72,700,name+" DEMO-I01 虚构决字2025一号")
        c.save()
    def test_chinese_hints_match_and_wrong_subject_rejected(self):
        f=self.root/"中文合成.pdf";self.pdf(f,"虚构甲公司")
        h={"name":"虚构甲公司","entity_identifier":"DEMO-I01","document_no":"虚构决字2025一号"}
        result=intake.inspect_pdf(f,h)
        self.assertEqual(result["state"],"text_present")
        self.assertEqual(result["embedded_text_presence_hints"],{k:True for k in h})
        altered=intake.inspect_pdf(f,{**h,"name":"虚构乙公司"})
        self.assertFalse(altered["embedded_text_presence_hints"]["name"])
        self.assertTrue(altered["embedded_text_presence_hints"]["document_no"])
    def test_manual_public_actual_chinese_pdf_candidate(self):
        case=self.root/"case_demo"
        subject=self.root/"s.csv";matter=self.root/"m.csv"
        workflow.csv_out(subject,[workflow.SUBJECTS,["I01","issuer","虚构甲公司","",""]])
        workflow.csv_out(matter,[workflow.MATTERS,["M01","I01","IPO","主板","2024-01-01","2025-12-31","合成行政处罚"]])
        workflow.initialize(case,subject,matter);workflow.update(case,"M01","approve","合成测试")
        expected=dict(official_host="bureau.example",official_url="https://bureau.example/public/chinese.pdf",entity_identifier="DEMO-I01",
                      identity_source="reviewed_project_record",category="行政处罚",document_no="虚构决字2025一号",decision_date="2025-10-01",
                      source_verification_note="仅合成中文PDF提取验证，非官方材料。")
        binding=manual_public.prepare(case,"M01",expected,confirm=True,synthetic=True)["binding_id"]
        for filename,subject_name,will_register in [("正确中文.pdf","虚构甲公司",True),("错误主体.pdf","虚构乙公司",False)]:
            f=self.root/filename;self.pdf(f,subject_name)
            obs={k:expected[k] for k in ("official_url","entity_identifier","category","document_no","decision_date")}
            obs.update(name="虚构甲公司",date_basis="decision",publication_date="",captured_at=datetime.now(timezone.utc).isoformat(),
                       declared_document_pages=1,prior_review=False,prior_reason="",files=[dict(path=str(f),kind="ORIGINAL_PDF",page_from=1,page_to=1)])
            result=manual_public.capture(case,binding,obs,confirm=True)
            self.assertEqual(result["can_register_candidate"],will_register)
            self.assertFalse(result["official_origin_bytes_verified"])
            self.assertFalse(result["verified"])
            if will_register:
                reg=manual_public.register(case,binding,result["capture_id"],confirm=True)
                self.assertEqual(reg["new_registrations"],2);self.assertFalse(reg["verified"])
            else:
                with self.assertRaises(manual_public.Refused):
                    manual_public.register(case,binding,result["capture_id"],confirm=True)
        self.assertEqual(len(workflow.snapshot(case)["M01"]["evidence"]),2)
