from pathlib import Path
import csv
from datetime import datetime,timezone
import hashlib
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import tkinter as tk
import unittest
from unittest.mock import patch
import zipfile
from lztcore import workflow, manual_public, office_export
from lztcore.desktop import Workbench
import test_manual_public as fixtures

BASE=Path(__file__).resolve().parent.parent
HAS_WORD=importlib.util.find_spec("docx") is not None
HAS_EXCEL=importlib.util.find_spec("openpyxl") is not None

def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()

@unittest.skipUnless(HAS_WORD and HAS_EXCEL,"optional Office dependencies unavailable")
class OfficeExports(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix="lzt-office-test-")
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.case=self.root/"case_demo"

    def cli(self,*args,expect=0,stdin=None,no_site=False):
        r=subprocess.run([sys.executable,*(["-S"] if no_site else []),"-B","-X","utf8","-m","lztcore",*map(str,args)],cwd=BASE,
                         capture_output=True,encoding="utf8",input=stdin,timeout=55)
        self.assertEqual(r.returncode,expect,(r.stdout,r.stderr))
        return json.loads(r.stdout) if not expect else r.stderr

    def fixture(self):
        run=self.cli("bridge","demo-start",self.case)["run"]
        page=(self.case/"_handoffs"/run/"open.html").read_text(encoding="utf8")
        token=re.search('out.textContent = "([a-f0-9]{32})"',page)[1]
        self.cli("bridge","resume",self.case,run,"--origin","https://office.example","--confirm",stdin=token+"\n")
        manifest=self.cli("bridge","demo-evidence",self.case,run)["result"]
        self.cli("bridge","accept",self.case,run,manifest,"--confirm")
        # Commercial candidates never enter the official evidence ledger.
        cfg=dict(provider_id="fictional_vendor",provider_host="vendor.example",category="合成行政处罚",
                 entity_identifier="DEMO-I01",identity_source="reviewed_project_record")
        (self.case/"request.json").write_text(json.dumps(cfg,ensure_ascii=False),encoding="utf8")
        binding=self.cli("mcp","prepare-commercial","--root",self.root,"--project",self.case.name,"--matter","M01","--request","request.json","--confirm")["binding_id"]
        b=json.loads((self.case/"_commercial_candidates"/(binding+"-binding.json")).read_text(encoding="utf8"))
        req={k:b[k] for k in ("matter_id","subject_id","name","entity_identifier","category","start_date","end_date")}
        response=dict(schema="commercial-response-1",binding_id=binding,provider_id=b["provider_id"],state="empty",request=req,records=[])
        (self.case/"response.json").write_text(json.dumps(response,ensure_ascii=False),encoding="utf8")
        self.cli("mcp","ingest-commercial","--root",self.root,"--project",self.case.name,"--binding",binding,"--response","response.json","--confirm")
        # Manual public screenshots are candidate support materials only, independent of whole-site queue.
        expected=dict(official_host="bureau.example",official_url="https://bureau.example/public/synth.pdf",entity_identifier="DEMO-I01",
             identity_source="reviewed_project_record",category="行政处罚",document_no="SYNTH-DEC-001",decision_date="2025-10-01",
             source_verification_note="Fictional example only. Operator declares source classification for test.")
        bind=manual_public.prepare(self.case,"M01",expected,confirm=True,synthetic=True)["binding_id"]
        photo=self.root/"support.png";fixtures.png(photo,110)
        observed={k:expected[k] for k in ("official_url","entity_identifier","category","document_no","decision_date")}
        observed.update(name=workflow.snapshot(self.case)["M01"]["subject"]["name"],date_basis="decision",publication_date="2025-10-02",
                         captured_at=datetime.now(timezone.utc).isoformat(),declared_document_pages=1,prior_review=False,prior_reason="",
                         files=[dict(path=str(photo),kind="HOSTED_RENDER_SCREENSHOT",page_from=1,page_to=1)])
        cap=manual_public.capture(self.case,bind,observed,confirm=True)["capture_id"]
        manual_public.register(self.case,bind,cap,confirm=True)
        return bind,cap

    def test_word_excel_registered_indexes_and_commercial_separation(self):
        bind,cap=self.fixture()
        before={n:digest(self.case/n) for n in ("workflow.db","queueplan.db")}
        out=self.root/"output"
        self.cli("office-export",self.case,out,expect=3);self.assertFalse(out.exists())
        result=self.cli("office-export",self.case,out,"--confirm")
        self.assertFalse(result["verified"])
        self.assertEqual(result["summary"]["technical_digest_matched"],5)
        self.assertEqual(result["summary"]["technical_digest_unknown"],1)
        self.assertEqual(result["summary"]["technical_digest_failed"],0)
        self.assertEqual(result["summary"]["registrations"],6) # initial demo + 3 bridge + 2 single public
        self.assertEqual(result["summary"]["commercial_candidates"],1)
        self.assertEqual(result["summary"]["manual_single_rows"],2)
        self.assertGreater(result["summary"]["content_technical_match"],0)
        self.assertGreater(result["summary"]["content_technical_unknown"],0)
        self.assertEqual(before,{n:digest(self.case/n) for n in before})
        from docx import Document
        from openpyxl import load_workbook
        d=Document(out/office_export.WORD_NAME);text="\n".join(p.text for p in d.paragraphs)+"\n"+"\n".join(c.text for t in d.tables for r in t.rows for c in r.cells)
        self.assertIn("全部未核",text);self.assertIn("合成演练",text);self.assertIn("托管渲染截图旁证",text)
        self.assertIn("单篇；非全站",text);self.assertIn("商业候选（独立于官方证据）",text)
        self.assertNotIn(str(self.root),text);self.assertNotIn("DEMO-I01",text)
        self.assertIn("https://bureau.example/public/synth.pdf",text)
        self.assertIn("SYNTH-DEC-001",text)
        wb=load_workbook(out/office_export.EXCEL_NAME)
        self.assertEqual(wb.sheetnames,["说明","主体事项","分站待办","材料索引","录入旁证","商业候选","单篇公开候选","下一步待办","技术字段核验","字段人工待办"])
        self.assertEqual(wb["主体事项"].max_row,7)
        for ws in wb:
            self.assertEqual(ws.freeze_panes,"A2");self.assertTrue(ws.auto_filter.ref)
            self.assertTrue(all(c.data_type!="f" and c.hyperlink is None for row in ws for c in row))
        self.assertIn("empty",str([c.value for row in wb["商业候选"] for c in row]))
        actual=[c.value for row in wb["材料索引"] for c in row]
        self.assertIn("合成演练｜托管渲染截图旁证（非PDF原件）",actual)
        self.assertTrue(any(isinstance(v,str) and v.startswith("_manual_public_candidates/") for v in actual))
        self.assertFalse(any(isinstance(v,str) and str(self.root) in v for row in wb["材料索引"] for c in row for v in (c.value,)))
        for file in (office_export.WORD_NAME,office_export.EXCEL_NAME):
            with zipfile.ZipFile(out/file) as z:self.assertFalse(any(n.startswith("word/media/") or n.startswith("xl/media/") for n in z.namelist()))
        manifest=json.loads((out/"office-export-manifest.json").read_text(encoding="utf8"))
        self.assertTrue(all(digest(out/f)==sha for f,sha in manifest["files_sha256"].items()))
        # Actual existing legacy rows agree with Office registered SHA values.
        with (out/"evidence.csv").open(encoding="utf-8-sig",newline="") as f:
            legacy={x["sha256"] for x in csv.DictReader(f) if x["sha256"]}
        office={x[7].value for x in list(wb["材料索引"].rows)[1:] if x[7].value}
        self.assertEqual(legacy,office)
        original=digest(out/office_export.WORD_NAME)
        self.cli("office-export",self.case,out,"--confirm",expect=2);self.assertEqual(original,digest(out/office_export.WORD_NAME))

    def test_gui_button_actual_files_and_no_optional_core(self):
        workflow.demo(self.case)
        try:r=tk.Tk()
        except tk.TclError:self.skipTest("Tk display unavailable")
        r.withdraw();self.addCleanup(r.destroy)
        app=Workbench(r);app.open_project(self.case)
        with patch("lztcore.desktop.messagebox.askyesno",return_value=True), \
             patch("lztcore.desktop.filedialog.askdirectory",return_value=str(self.root)), \
             patch("lztcore.desktop.simpledialog.askstring",return_value="office_gui"):
            app.buttons["export_office"].invoke();r.update()
        result=self.root/"office_gui"
        self.assertTrue((result/office_export.WORD_NAME).is_file(),app.status.get())
        self.assertTrue((result/office_export.EXCEL_NAME).is_file())
        self.assertIn("待人工复核",app.status.get())
        error=self.cli("office-export",self.case,self.root/"nosdk","--confirm",expect=2,no_site=True)
        self.assertIn("OPTIONAL_DEPENDENCY_UNAVAILABLE",error)
        self.assertFalse((self.root/"nosdk").exists())
        self.cli("bridge","export",self.case,self.root/"core",no_site=True)
        self.assertTrue((self.root/"core"/"workpaper.md").is_file())

    def test_formula_like_excel_values_are_literal(self):
        from openpyxl import load_workbook
        source=self.root/"s.csv";matter=self.root/"m.csv"
        # Literal formula-like text supplied as a legal task label by the operator; never write a formula.
        source.write_text("subject_id,role,name,parent_id,holding_pct\nI01,issuer,=SUM(1+2),,\n",encoding="utf-8-sig")
        matter.write_text("matter_id,subject_id,project_type,board,start_date,end_date,matter\nM01,I01,IPO,主板,2024-01-01,2025-12-31,@notformula\n",encoding="utf-8-sig")
        workflow.initialize(self.case,source,matter)
        out=self.root/"literal"
        self.cli("office-export",self.case,out,"--format","excel","--confirm")
        wb=load_workbook(out/office_export.EXCEL_NAME)
        self.assertEqual(wb["主体事项"]["C2"].data_type,"s")
        self.assertTrue(wb["主体事项"]["C2"].value.startswith("'="))
        self.assertTrue(wb["主体事项"]["K2"].value.startswith("'@"))
        self.assertTrue(all(c.data_type!="f" for sh in wb for row in sh for c in row))


    def test_manual_document_window_actual_confirmation_and_register(self):
        workflow.demo(self.case)
        try:r=tk.Tk()
        except tk.TclError:self.skipTest("Tk display unavailable")
        r.withdraw();self.addCleanup(r.destroy)
        app=Workbench(r);app.open_project(self.case)
        iid=next(i for i,(site,j) in app.rows.items() if j["matter_id"]=="M01")
        app.tree.selection_set(iid);r.update();app.on_select()
        app.buttons["manual_public"].invoke()
        w=app.manual_window;w.window.withdraw();r.update()
        data=dict(official_host="bureau.example",official_url="https://bureau.example/public/synth.pdf",entity_identifier="DEMO-I01",
                  identity_source="reviewed_project_record",category="行政处罚",document_no="UI-SYNTH-001",decision_date="2025-10-01",
                  source_verification_note="Fictional operator verified source for synthetic exercise only.")
        for k,v in data.items():w.expected[k].set(v)
        w.synthetic.set(True)
        w.buttons["prepare"].invoke();self.assertFalse(w.binding.get())
        w.consent.set(True);w.buttons["prepare"].invoke();r.update()
        self.assertRegex(w.binding.get(),r"^[0-9a-f]{32}$")
        self.assertTrue(all(not v.get() for v in w.observed.values()))
        png=self.root/"single.png";fixtures.png(png,99);original=digest(png)
        observed={k:data[k] for k in ("official_url","entity_identifier","category","document_no","decision_date")}
        observed.update(name=workflow.snapshot(self.case)["M01"]["subject"]["name"],publication_date="",captured_at=datetime.now(timezone.utc).isoformat(),declared_document_pages="1",prior_reason="")
        for k,v in observed.items():w.observed[k].set(v)
        with patch("lztcore.manual_desktop.filedialog.askopenfilenames",return_value=(str(png),)):
            w.buttons["add"].invoke()
        self.assertEqual(len(w.files),1);self.assertFalse(w.capture_consent.get())
        w.capture_consent.set(True);w.buttons["capture"].invoke();r.update()
        self.assertRegex(w.capture_id.get(),r"^[0-9a-f]{32}$")
        self.assertEqual(len(workflow.snapshot(self.case)["M01"]["evidence"]),1)
        with patch("lztcore.manual_desktop.messagebox.askyesno",return_value=False):
            w.buttons["register"].invoke();r.update()
        self.assertEqual(len(workflow.snapshot(self.case)["M01"]["evidence"]),1)
        with patch("lztcore.manual_desktop.messagebox.askyesno",return_value=True):
            w.buttons["register"].invoke();r.update()
        self.assertIn("新增 2",w.status.get())
        self.assertEqual(len(workflow.snapshot(self.case)["M01"]["evidence"]),3)
        self.assertEqual(digest(png),original)
        self.assertFalse((self.case/"queueplan.db").exists())


    def test_tampered_registered_file_is_explicit_local_fail(self):
        self.fixture()
        from lztcore import office_export
        from openpyxl import load_workbook
        archive=next((self.case/"_handoffs").glob("*/evidence/synthetic-page-1.txt"))
        archive.write_text("synthetic altered",encoding="utf8")
        out=self.root/"tampered-report"
        result=self.cli("office-export",self.case,out,"--format","excel","--confirm")
        self.assertEqual(result["summary"]["technical_digest_failed"],1)
        self.assertFalse(result["verified"])
        wb=load_workbook(out/office_export.EXCEL_NAME)
        rows=list(wb["材料索引"].values)
        headers=rows[0];records=[dict(zip(headers,r)) for r in rows[1:]]
        altered=next(r for r in records if r["登记文件名"]=="synthetic-page-1.txt")
        self.assertEqual(altered["技术摘要"],"FAIL")
        self.assertIn("不得引用",altered["一致性状态"])
        self.assertEqual(altered["结论"],"未核")


    def test_two_multpage_documents_grouped_once_and_all_hashes_kept(self):
        workflow.demo(self.case)
        workflow.update(self.case,"M06","approve","合成第二文书事项")
        for index,mid,pages in ((1,"M01",4),(2,"M06",3)):
            task=workflow.snapshot(self.case)[mid]
            cfg=dict(official_host="bureau.example",official_url=f"https://bureau.example/public/doc-{index}.pdf",
                entity_identifier="DEMO-"+task["subject"]["subject_id"],identity_source="reviewed_project_record",
                category="行政处罚",document_no=f"SYNTH-MULTI-{index}",decision_date="2025-10-01",
                source_verification_note="Synthetic example for grouped output only.")
            bind=manual_public.prepare(self.case,mid,cfg,confirm=True,synthetic=True)["binding_id"]
            files=[]
            for page in range(1,pages+1):
                src=self.root/f"doc-{index}-page-{page}.png";fixtures.png(src,100+index*10+page)
                files.append(dict(path=str(src),kind="HOSTED_RENDER_SCREENSHOT",page_from=page,page_to=page))
            obs={k:cfg[k] for k in ("official_url","entity_identifier","category","document_no","decision_date")}
            obs.update(name=task["subject"]["name"],date_basis="decision",publication_date="",captured_at=datetime.now(timezone.utc).isoformat(),
                       declared_document_pages=pages,prior_review=False,prior_reason="",files=files)
            cap=manual_public.capture(self.case,bind,obs,confirm=True)["capture_id"]
            self.assertEqual(manual_public.register(self.case,bind,cap,confirm=True)["new_registrations"],pages+1)
        out=self.root/"grouped"
        result=self.cli("office-export",self.case,out,"--confirm")
        self.assertEqual(result["summary"]["manual_documents"],2)
        self.assertEqual(result["summary"]["manual_captures"],2)
        self.assertEqual(result["summary"]["manual_single_rows"],9)
        self.assertEqual(result["summary"]["registrations"],10) # original demo placeholder + 9 single-doc records
        from docx import Document
        from openpyxl import load_workbook
        doc=Document(out/office_export.WORD_NAME)
        paragraphs="\n".join(p.text for p in doc.paragraphs)
        all_text=paragraphs+"\n"+"\n".join(c.text for t in doc.tables for row in t.rows for c in row.cells)
        heads=[p.text for p in doc.paragraphs if p.style.name=="Heading 2"]
        self.assertEqual(sum("SYNTH-MULTI-" in p for p in heads),2)
        self.assertEqual(paragraphs.count("逐页相对路径与SHA仅在材料索引/Excel保存"),2)
        self.assertEqual(paragraphs.count("https://bureau.example/public/doc-1.pdf"),1)
        self.assertEqual(paragraphs.count("https://bureau.example/public/doc-2.pdf"),1)
        wb=load_workbook(out/office_export.EXCEL_NAME)
        rows=list(wb["单篇公开候选"].values);headers=rows[0]
        records=[dict(zip(headers,x)) for x in rows[1:]]
        self.assertEqual(len(records),9)
        for rec in records:
            self.assertEqual(all_text.count(rec["SHA256"]),1,"each detailed registered digest appears exactly once in Word")
            self.assertEqual(all_text.count(rec["项目相对索引"]),1,"each detailed registered path appears exactly once in Word")
        todo=list(wb["下一步待办"].values)
        self.assertTrue(any("无需重复验同一hash" in str(x) for x in todo))
        self.assertTrue(any("原始PDF" in str(x) for x in wb["字段人工待办"].values))
        self.assertFalse(result["verified"])


    def test_live_chinese_pdf_content_match_fail_and_no_repeated_human_task(self):
        from openpyxl import load_workbook
        from reportlab.pdfgen import canvas
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.cidfonts import UnicodeCIDFont
        # Two approved Chinese synthetic issuer/subsidiary matters with independently bound documents.
        workflow.demo(self.case)
        workflow.update(self.case,"M06","approve","合成第二事项")
        for ix,mid,correct in ((1,"M01",True),(2,"M06",False)):
            task=workflow.snapshot(self.case)[mid]
            expected_name=task["subject"]["name"]
            code="DEMO-"+task["subject"]["subject_id"];doc=f"虚构罚〔2025〕{ix}号"
            cfg=dict(official_host="bureau.example",official_url=f"https://bureau.example/doc-{ix}.pdf",entity_identifier=code,
                     identity_source="reviewed_project_record",category="行政处罚",document_no=doc,decision_date="2025-10-01",
                     source_verification_note="Synthetic labeled Chinese PDF only")
            bind=manual_public.prepare(self.case,mid,cfg,confirm=True,synthetic=True)["binding_id"]
            source=self.root/f"文书{ix}.pdf"
            pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"));c=canvas.Canvas(str(source));c.setFont("STSong-Light",14)
            for j,line in enumerate(["行政处罚决定书","当事人："+(expected_name if correct else "虚构其他完全不同主体"),"统一社会信用代码："+code,"文号："+doc,"决定日期：2025年10月1日"]):
                c.drawString(50,740-j*35,line)
            c.save()
            obs={k:cfg[k] for k in ("official_url","entity_identifier","category","document_no","decision_date")}
            obs.update(name=expected_name,date_basis="decision",publication_date="",captured_at=datetime.now(timezone.utc).isoformat(),
                       declared_document_pages=1,prior_review=False,prior_reason="",files=[dict(path=str(source),kind="ORIGINAL_PDF",page_from=1,page_to=1)])
            candidate=manual_public.capture(self.case,bind,obs,confirm=True)
            if correct:
                self.assertTrue(candidate["can_register_candidate"])
                manual_public.register(self.case,bind,candidate["capture_id"],confirm=True)
            else:self.assertFalse(candidate["can_register_candidate"])
        before=digest(self.case/"workflow.db")
        out=self.root/"technical-output"
        result=self.cli("office-export",self.case,out,"--format","excel","--confirm")
        self.assertFalse(result["verified"]);self.assertGreater(result["summary"]["content_technical_match"],0)
        self.assertGreater(result["summary"]["content_technical_fail"],0)
        self.assertEqual(before,digest(self.case/"workflow.db"))
        wb=load_workbook(out/office_export.EXCEL_NAME)
        values=list(wb["技术字段核验"].values);h=values[0];checks=[dict(zip(h,x)) for x in values[1:]]
        a=next(x for x in checks if x["事项ID"]=="M01" and "subject_name" in x["检查字段"] and x["类别"]=="document")
        b=next(x for x in checks if x["事项ID"]=="M06" and "subject_name" in x["检查字段"] and x["类别"]=="document")
        self.assertEqual(a["机械状态"],"MATCH");self.assertEqual(b["机械状态"],"FAIL")
        self.assertIn("物理页",a["来源位置/置信"])
        todo=list(wb["字段人工待办"].values);h=todo[0];todos=[dict(zip(h,x)) for x in todo[1:]]
        self.assertFalse(any(x["事项ID"]=="M01" and "subject_name" in x["字段"] for x in todos))
        self.assertTrue(any(x["事项ID"]=="M06" and "subject_name" in x["字段"] and x["动作"]=="RESOLVE_CONFLICT" for x in todos))
        self.assertTrue(any("legal_significance" in x["字段"] for x in todos))
        self.assertNotIn("虚构其他完全不同主体",str(checks))

        live=json.loads((out/"technical-live-report.json").read_text(encoding="utf8"))
        self.assertFalse(live["verified"])
        self.assertEqual(len(live["reports"]),2)
        self.assertNotIn("虚构其他完全不同主体",str(live))
