"""Actual local synthetic PDFs and hidden Tk manual-public field draft workflow."""
from datetime import datetime,timezone
import importlib.util
import json,hashlib,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from lztcore import observed_draft as d,manual_public as mp,workflow

GOOD=["行政处罚决定书","当事人：虚构甲有限公司","统一社会信用代码：DEMO-I01","文号：合成〔2025〕1号","决定日期：2025年10月1日"]
EXPECTED={"name":"虚构甲有限公司","entity_identifier":"DEMO-I01","category":"行政处罚","document_no":"合成〔2025〕1号","decision_date":"2025-10-01"}
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()

def make_pdf(path,lines,scan=False):
    from reportlab.pdfgen import canvas
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    c=canvas.Canvas(str(path))
    if scan:
        from PIL import Image
        image=path.with_suffix(".png")
        Image.new("RGB",(200,100),"white").save(image)
        c.drawImage(str(image),45,200,width=500,height=350)
    else:
        pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"));c.setFont("STSong-Light",16)
        for i,line in enumerate(lines):c.drawString(50,770-i*35,line)
    c.save()

@unittest.skipUnless(all(importlib.util.find_spec(n) for n in ("pypdf","reportlab","PIL")),"synthetic fixture deps unavailable")
class DraftTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix="literal-observed-");self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
        self.path=self.root/"actual.pdf"

    def test_actual_pdf_literal_draft_no_expected_or_raw_unrelated(self):
        make_pdf(self.path,GOOD+["公示日期：2025年11月1日","联系电话：13800000000","口令：SYNTHETIC_NOT_IN_DRAFT"])
        out=d.extract(self.path,allow_demo=True)
        self.assertEqual(out["physical_pages"],1)
        self.assertEqual({k:v["value"] for k,v in out["fields"].items()},EXPECTED)
        self.assertFalse(out["verified"]);self.assertIsNone(out["legal_conclusion"])
        self.assertEqual(out["pin"]["sha256"],sha(self.path))
        dump=json.dumps(out,ensure_ascii=False)
        for irrelevant in ("2025年11月1日","13800000000","SYNTHETIC_NOT_IN_DRAFT"):self.assertNotIn(irrelevant,dump)
        self.assertNotIn("value",d.extract(self.path,allow_demo=False)["fields"]["entity_identifier"])
        make_pdf(self.path,["文号：sk-SYNTHETIC_NOT_IN_DRAFT","当事人：虚构甲有限公司"])
        out=d.extract(self.path,allow_demo=True)
        self.assertNotIn("value",out["fields"]["document_no"])
        self.assertNotIn("SYNTHETIC_NOT_IN_DRAFT",json.dumps(out,ensure_ascii=False))

    def test_wrong_source_and_conflicting_anchors_abstain(self):
        actual=["行政处罚决定书","当事人：虚构乙有限公司","统一社会信用代码：DEMO-I01","文号：合成〔2025〕2号","决定日期：2025年10月1日",
                "此前事项涉及虚构甲有限公司及合成〔2025〕1号"]
        make_pdf(self.path,actual);out=d.extract(self.path,allow_demo=True)
        self.assertEqual(out["fields"]["name"]["value"],"虚构乙有限公司")
        self.assertEqual(out["fields"]["document_no"]["value"],"合成〔2025〕2号")
        self.assertEqual(set(d.mismatches(out,EXPECTED)),{"name","document_no"})
        make_pdf(self.path,GOOD+["当事人：虚构乙有限公司","文号：合成〔2025〕8号"])
        conflict=d.extract(self.path,allow_demo=True)
        self.assertEqual(conflict["fields"]["name"]["reason"],"CONFLICTING_ANCHORS")
        self.assertEqual(conflict["fields"]["document_no"]["reason"],"CONFLICTING_ANCHORS")
        self.assertTrue(all("value" not in v for v in conflict["fields"].values()))

    def test_unknown_partial_format_and_stale_bytes(self):
        make_pdf(self.path,["当事人：","虚构甲有限公司","文号：","合成〔2025〕1号","公示日期：2025年10月1日"])
        out=d.extract(self.path,allow_demo=True)
        self.assertTrue(all("value" not in v for v in out["fields"].values()))
        pin=out["pin"]
        with self.path.open("ab") as f:f.write(b" ")
        with self.assertRaises(d.DraftRefused):d.verify_pin(pin)
        make_pdf(self.path,[],scan=True)
        out=d.extract(self.path,allow_demo=True)
        self.assertTrue(all(v["reason"]=="TEXT_UNAVAILABLE_PARTIAL_OR_LIMIT" for v in out["fields"].values()))

    def prepare(self):
        project=self.root/"project";s=self.root/"subjects.csv";m=self.root/"matters.csv"
        workflow.csv_out(s,[workflow.SUBJECTS,["I01","issuer",EXPECTED["name"],"",""]])
        workflow.csv_out(m,[workflow.MATTERS,["M01","I01","IPO","主板","2024-01-01","2025-12-31","行政处罚"]])
        workflow.initialize(project,s,m);workflow.update(project,"M01","approve","Synthetic independent approval")
        expected={k:v for k,v in EXPECTED.items() if k!="name"}
        expected.update(official_host="bureau.example",official_url="https://bureau.example/public/synth.pdf",
                        identity_source="reviewed_project_record",source_verification_note="Synthetic independent source.")
        binding=mp.prepare(project,"M01",expected,confirm=True,synthetic=True)["binding_id"]
        return project,binding,expected

    def test_hidden_tk_actual_draft_confirmation_capture_and_stale(self):
        import tkinter as tk
        from lztcore.manual_desktop import ManualWindow
        project,binding,expected=self.prepare()
        before=sha(project/"workflow.db")
        root=tk.Tk();root.withdraw();self.addCleanup(root.destroy)
        win=ManualWindow(root,project,"M01");win.window.withdraw();win.binding.set(binding)
        win.kind.set("ORIGINAL_PDF");win.page_to.set("1")
        # Actual widget selection/add of a synthetic local PDF.
        make_pdf(self.path,GOOD)
        with patch("lztcore.manual_desktop.filedialog.askopenfilenames",return_value=(str(self.path),)):
            win.buttons["add"].invoke()
        win.file_tree.selection_set("0")
        def preview():
            original=tk.Toplevel
            def hidden(parent):
                x=original(parent);x.withdraw();return x
            with patch("lztcore.manual_desktop.tk.Toplevel",side_effect=hidden):
                win.buttons["draft"].invoke()
            self.assertIsNotNone(win.draft_dialog,win.status.get())
        # Wrong-source literal draft is shown but cannot be applied even if the operator checks.
        make_pdf(self.path,[l.replace("虚构甲有限公司","虚构乙有限公司").replace("合成〔2025〕1号","合成〔2025〕9号") for l in GOOD])
        preview()
        self.assertEqual(str(win.draft_apply_button.cget("state")),"disabled")
        self.assertTrue(all(not win.observed[k].get() for k in EXPECTED))
        win.draft_dialog.destroy();win.draft_dialog=None
        # The exact PDF changes after preview: invalidation must occur before fill.
        make_pdf(self.path,GOOD);preview()
        self.assertEqual(str(win.draft_apply_button.cget("state")),"normal")
        with self.path.open("ab") as f:f.write(b" ")
        win.draft_confirm.set(True);win.draft_apply_button.invoke()
        self.assertTrue(all(not win.observed[k].get() for k in EXPECTED))
        self.assertIn("草稿作废",win.status.get())
        # Actual good source; no expected fields auto copied.
        make_pdf(self.path,GOOD);preview()
        self.assertTrue(all(not win.observed[k].get() for k in EXPECTED))
        win.draft_apply_button.invoke()
        self.assertTrue(all(not win.observed[k].get() for k in EXPECTED))
        win.draft_confirm.set(True);win.draft_apply_button.invoke()
        self.assertEqual({k:win.observed[k].get() for k in EXPECTED},EXPECTED)
        self.assertFalse(win.capture_consent.get())
        # Source changes after applying, so capture cannot proceed; unchanged inserted fields clear.
        for k,v in dict(official_url=expected["official_url"],captured_at=datetime.now(timezone.utc).isoformat(),declared_document_pages="1").items():
            win.observed[k].set(v)
        with self.path.open("ab") as f:f.write(b" ")
        win.capture_consent.set(True);win.buttons["capture"].invoke()
        self.assertFalse(win.capture_id.get())
        self.assertTrue(all(not win.observed[k].get() for k in EXPECTED))
        self.assertIn("草稿作废",win.status.get())
        # Re-extract from actual fresh synthetic PDF and independently confirm.
        make_pdf(self.path,GOOD)
        win.observed["captured_at"].set(datetime.now(timezone.utc).isoformat())
        preview();win.draft_confirm.set(True);win.draft_apply_button.invoke()
        self.assertFalse(win.capture_consent.get())
        win.capture_consent.set(True);win.buttons["capture"].invoke()
        self.assertTrue(win.capture_id.get(),win.status.get())
        result=mp.check(project,binding,win.capture_id.get())
        self.assertFalse(result["verified"]);self.assertEqual(result["state"],"PENDING_HUMAN_REVIEW");self.assertTrue(result["can_register_candidate"])
        home=mp.folder(project)/("bind-"+binding)/("capture-"+win.capture_id.get())
        data=json.loads((home/("review-"+win.capture_id.get()+".json")).read_text("utf8"))
        self.assertEqual({k:data["observed"][k] for k in EXPECTED},EXPECTED)
        self.assertFalse(data["official_evidence_registered"]);self.assertFalse(data["verified"])
        self.assertEqual(data["files"][0]["sha256"],sha(self.path))
        self.assertEqual(sha(project/"workflow.db"),before)
        self.assertFalse((project/"queueplan.db").exists())

    def test_actual_copied_bytes_pin_after_preflight(self):
        # Fault injection: let the existing copy routine successfully ingest DIFFERENT
        # locally generated PDF bytes after the first hash check (instead of relying
        # only on its ordinary mtime/file identity defense). No manifest may result.
        from lztcore import proof
        project,binding,expected=self.prepare();before=sha(project/"workflow.db")
        make_pdf(self.path,GOOD)
        pin=d.extract(self.path,allow_demo=True)["pin"];pin["expected_sha256"]=mp.load(project,binding)[3]
        obs=dict(EXPECTED,official_url=expected["official_url"],date_basis="decision",publication_date="",
                 captured_at=datetime.fromtimestamp(self.path.stat().st_mtime,timezone.utc).isoformat(),declared_document_pages=1,
                 prior_review=False,prior_reason="",files=[dict(path=str(self.path),kind="ORIGINAL_PDF",page_from=1,page_to=1)])
        original=mp.copy_selected
        def replaced(src,dst,before,*args):
            make_pdf(src,GOOD+["合成后的新版本，字段相同"])
            return original(src,dst,proof.signature(src.stat()),*args)
        with patch.object(mp,"copy_selected",side_effect=replaced):
            with self.assertRaisesRegex(mp.Refused,"DRAFT_SOURCE_CHANGED"):
                mp.capture(project,binding,obs,confirm=True,draft_source=pin)
        home=mp.folder(project)/("bind-"+binding)
        self.assertTrue(list(home.glob("capture-*/doc-*.pdf")))
        self.assertFalse(list(home.glob("capture-*/review-*.json")))
        self.assertEqual(sha(project/"workflow.db"),before)


    def test_old_source_gate_still_refuses_pinned_pdf(self):
        # A source deliberately older than the actual observation and binding must
        # remain rejected absent independent prior-material review, even with SHA pin.
        import os,time
        project,binding,expected=self.prepare();before=sha(project/"workflow.db")
        make_pdf(self.path,GOOD)
        old=time.time()-5
        os.utime(self.path,(old,old))
        pin=d.extract(self.path,allow_demo=True)["pin"];pin["expected_sha256"]=mp.load(project,binding)[3]
        obs=dict(EXPECTED,official_url=expected["official_url"],date_basis="decision",publication_date="",
                 captured_at=datetime.now(timezone.utc).isoformat(),declared_document_pages=1,
                 prior_review=False,prior_reason="",files=[dict(path=str(self.path),kind="ORIGINAL_PDF",page_from=1,page_to=1)])
        with self.assertRaisesRegex(mp.Refused,"OLD_SOURCE_REQUIRES_PRIOR_REVIEW"):
            mp.capture(project,binding,obs,confirm=True,draft_source=pin)
        home=mp.folder(project)/("bind-"+binding)
        self.assertFalse(list(home.glob("capture-*")))
        self.assertEqual(sha(project/"workflow.db"),before)

    def test_capture_pin_refusal_legacy_unchanged(self):
        project,binding,expected=self.prepare()
        make_pdf(self.path,GOOD)
        pin=d.extract(self.path,allow_demo=True)["pin"]
        pin["expected_sha256"]=mp.load(project,binding)[3]
        obs=dict(EXPECTED,official_url=expected["official_url"],date_basis="decision",publication_date="",
                 captured_at=datetime.now(timezone.utc).isoformat(),declared_document_pages=1,
                 prior_review=False,prior_reason="",files=[dict(path=str(self.path),kind="ORIGINAL_PDF",page_from=1,page_to=1)])
        with self.path.open("ab") as f:f.write(b" ")
        with self.assertRaisesRegex(mp.Refused,"DRAFT_SOURCE_CHANGED"):mp.capture(project,binding,obs,confirm=True,draft_source=pin)
        home=mp.folder(project)/("bind-"+binding)
        self.assertFalse(list(home.glob("capture-*")))
        # Old explicit manual path remains unchanged and pending only.
        make_pdf(self.path,GOOD);obs["captured_at"]=datetime.now(timezone.utc).isoformat()
        c=mp.capture(project,binding,obs,confirm=True)
        self.assertFalse(c["verified"]);self.assertFalse(c["official_evidence_registered"])

if __name__=="__main__":unittest.main()
