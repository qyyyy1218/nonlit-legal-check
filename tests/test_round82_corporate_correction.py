"""R82 recovery and synthetic namespace adversarial regression; all data fictional."""
import json,subprocess,sys,tempfile,unittest
from pathlib import Path
from datetime import datetime,timezone
from unittest.mock import patch
from contextlib import closing
from lztcore import manual_public as mp,workflow,proof,project_mapping as pm,technical_review
from test_manual_public import png,digest

BASE=Path(__file__).resolve().parent.parent
def code(prefix):
    return prefix+proof.USCC_ALPHABET[(31-sum(proof.USCC_ALPHABET.index(c)*w for c,w in zip(prefix,proof.USCC_WEIGHTS))%31)%31]

class CorrectionTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix="r82-fictional-");self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
        self.old=code("91440300123456789");self.new=code("91440300123456788");self.third=code("91440300123456787")
        self.expected=dict(official_host="www.csrc.gov.cn",official_url="https://www.csrc.gov.cn/public/fictional.pdf",entity_identifier=self.old,
            identity_source="reviewed_project_record",category="行政处罚",document_no="SYNTH-1",decision_date="2025-10-01",source_verification_note="Fictional independent approval only; no network.")
    def case(self,approve=True,demo=False):
        p=self.root/("p"+str(len(list(self.root.iterdir()))));s=p.with_suffix(".subjects.csv");m=p.with_suffix(".matters.csv")
        workflow.csv_out(s,[workflow.SUBJECTS,["L01","listed_company","Fictional Principal","",""],["T01","target_company","Fictional Target","",""]])
        workflow.csv_out(m,[workflow.MATTERS,["M00","L01","重大资产重组","沪市主板","2024-01-01","2025-12-31","事项一"],
                            ["M01","T01","重大资产重组","沪市主板","2024-01-01","2025-12-31","事项一"],
                            ["M02","T01","重大资产重组","沪市主板","2024-01-01","2025-12-31","事项二"]])
        workflow.initialize(p,s,m)
        if demo:mp.mark_demo(p,"Explicitly isolated synthetic fixture",confirm=True)
        if approve:
            for mid in ("M00","M01","M02"):workflow.update(p,mid,"approve","Fictional approved")
        return p
    def cli(self,*args,rc=0):
        r=subprocess.run([sys.executable,"-B","-X","utf8","-m","lztcore","manual-public",*map(str,args)],cwd=BASE,capture_output=True,encoding="utf8",timeout=45)
        self.assertEqual(r.returncode,rc,(args,r.stdout,r.stderr));return json.loads(r.stdout) if rc==0 else r.stderr
    def grant(self,p,mid="M01",expected=None):
        return mp.approve_corporate(p,mid,self.expected if expected is None else expected,"csrc_penalty","Fictional independent approval",confirm=True)["approval_id"]
    def document(self,p,mid,grant,expected,byte=80):
        key=mp.prepare(p,mid,expected,approval_id=grant,confirm=True)["binding_id"]
        f=self.root/(mid+"-"+str(byte)+".png");png(f,byte)
        obs={k:expected[k] for k in ("official_url","entity_identifier","category","document_no","decision_date")}
        obs.update(name="Fictional Target",date_basis="decision",publication_date="",captured_at=datetime.now(timezone.utc).isoformat(),
            declared_document_pages=1,prior_review=False,prior_reason="",files=[dict(path=str(f),kind="LOCAL_SCREENSHOT",page_from=1,page_to=1)])
        run=mp.capture(p,key,obs,confirm=True)["capture_id"];mp.register(p,key,run,confirm=True)
        return key,run,f
    def test_exact_defect_and_full_cli_correction_multiple_tasks(self):
        p=self.case();a=self.grant(p);b=self.grant(p,"M02",dict(self.expected,document_no="SYNTH-2"))
        k,r,f=self.document(p,"M01",a,self.expected)
        k2,r2,f2=self.document(p,"M02",b,dict(self.expected,document_no="SYNTH-2"),82)
        self.assertEqual(sum(len(v["evidence"]) for v in pm.preview(p)["rows"]),2)
        # The R81 exact defect: ordinary pause/reapproval alone still cannot change code.
        workflow.update(p,"M01","pause","No longer reviewed");workflow.update(p,"M01","approve","Reviewed again")
        corrected=dict(self.expected,entity_identifier=self.new)
        with self.assertRaisesRegex(mp.Refused,"SUBJECT_IDENTIFIER_CONFLICT"):self.grant(p,expected=corrected)
        args=(p,"M01",self.new,"--identity-source","reviewed_project_record","--note","Fictional independently corrected identity")
        before=digest(p/"workflow.db")
        preview=self.cli("preview-correction",*args)
        self.assertEqual(preview["revoked_approval_ids"],sorted([a,b]));self.assertEqual({x["matter_id"] for x in preview["affected_tasks"]},{"M01","M02"})
        self.assertEqual(digest(p/"workflow.db"),before)
        self.assertIn("OPERATOR_CONFIRMATION_REQUIRED",self.cli("correct-corporate",*args,"--fingerprint",preview["fingerprint"],rc=3))
        self.assertEqual(digest(p/"workflow.db"),before)
        result=self.cli("correct-corporate",*args,"--fingerprint",preview["fingerprint"],"--confirm")
        self.assertFalse(result["verified"])
        raw=workflow.snapshot(p)
        self.assertEqual(raw["M00"]["status"],"approved")
        for mid,aid in (("M01",a),("M02",b)):
            self.assertEqual(raw[mid]["status"],"paused");self.assertIn(aid,raw[mid]["manual_corporate_approvals"]);self.assertEqual(len(raw[mid]["evidence"]),2)
        self.assertEqual(sum(len(v["evidence"]) for v in pm.preview(p)["rows"]),0)
        with self.assertRaises(mp.Refused):self.grant(p,expected=corrected)
        for mid in ("M01","M02"):workflow.update(p,mid,"approve","Manually reapproved corrected identity plan")
        with self.assertRaises(mp.Refused):mp.register(p,k,r,confirm=True)
        with self.assertRaises(mp.Refused):mp.register(p,k2,r2,confirm=True)
        self.assertEqual(sum(len(v["evidence"]) for v in pm.preview(p)["rows"]),0)
        tr=technical_review.review_manual(p,k,r);self.assertFalse(tr["verified"]);self.assertTrue(any(c["status"]=="FAIL" for c in tr["binding_checks"]))
        with self.assertRaisesRegex(mp.Refused,"CORRECTED_IDENTIFIER_REQUIRED"):self.grant(p,expected=self.expected)
        fresh=self.grant(p,expected=corrected)
        self.assertNotEqual(a,fresh)
        nk,nr,nf=self.document(p,"M01",fresh,corrected,87)
        self.assertEqual(sum(len(v["evidence"]) for v in pm.preview(p)["rows"]),1)
        self.assertEqual(len(workflow.snapshot(p)["M01"]["evidence"]),4)
        self.assertFalse(mp.check(p,nk,nr)["verified"])
        # Office evidence index must not treat revoked old registration as matching current identity.
        from lztcore import office_export
        out=self.root/"office";office_export.export(p,out,("excel",))
        from openpyxl import load_workbook
        wb=load_workbook(next(out.glob("*.xlsx")),read_only=True)
        try:
            rows=list(wb["材料索引"].values)
            old_entries=[row for row in rows if digest(f) in row or digest(f2) in row]
            self.assertEqual(len(old_entries),2)
            self.assertTrue(all("MATCH" not in row for row in old_entries))
        finally:wb.close()
    def test_no_silent_correction_or_replay_and_tamper(self):
        p=self.case();a=self.grant(p)
        preview=mp.preview_correction(p,"M01",self.new,"reviewed_project_record","first")
        workflow.update(p,"M02","pause","Revision changed after preview")
        with self.assertRaisesRegex(mp.Refused,"CORRECTION_PREVIEW_CHANGED"):
            mp.correct_corporate(p,"M01",self.new,"reviewed_project_record","first",preview["fingerprint"],confirm=True)
        v=mp.preview_correction(p,"M01",self.new,"reviewed_project_record","first")
        c=mp.correct_corporate(p,"M01",self.new,"reviewed_project_record","first",v["fingerprint"],confirm=True)
        workflow.update(p,"M01","approve","Reapproved")
        self.grant(p,expected=dict(self.expected,entity_identifier=self.new))
        v2=mp.preview_correction(p,"M01",self.third,"reviewed_project_record","second")
        c2=mp.correct_corporate(p,"M01",self.third,"reviewed_project_record","second",v2["fingerprint"],confirm=True)
        workflow.update(p,"M01","approve","Reapproved 2")
        self.grant(p,expected=dict(self.expected,entity_identifier=self.third))
        with closing(workflow.connect(p)) as db,db:
            obj=json.loads(db.execute("SELECT body FROM manual_corporate_control WHERE id=?",(c["correction_id"],)).fetchone()[0])
            obj["correction_note"]="tampered"
            db.execute("UPDATE manual_corporate_control SET body=? WHERE id=?",(workflow.dump(obj),c["correction_id"]))
        with self.assertRaisesRegex(mp.Refused,"CORPORATE_CORRECTION_MISMATCH"):
            self.grant(p,expected=dict(self.expected,entity_identifier=self.third,document_no="OTHER"))
    def test_demo_namespace_repro(self):
        p=self.case();s=dict(self.expected,entity_identifier="DEMO-T01",official_host="office.example",official_url="https://office.example/fictional.pdf")
        with self.assertRaisesRegex(mp.Refused,"SYNTHETIC_REQUIRES_ISOLATED_DEMO_PROJECT"):
            mp.approve_corporate(p,"M01",s,"demo","Fictional",confirm=True,synthetic=True)
        self.assertTrue(self.grant(p))
        with self.assertRaises(mp.Refused):mp.mark_demo(p,"Cannot convert",confirm=True)
        p2=self.case(demo=True)
        aid=mp.approve_corporate(p2,"M01",s,"demo","Fictional",confirm=True,synthetic=True)["approval_id"]
        self.assertTrue(mp.prepare(p2,"M01",s,approval_id=aid,confirm=True,synthetic=True))
        with self.assertRaisesRegex(mp.Refused,"DEMO_PROJECT_REAL_FORBIDDEN"):self.grant(p2)
    def test_omitted_event_and_stale_grant_set(self):
        p=self.case();self.grant(p)
        v=mp.preview_correction(p,"M01",self.new,"reviewed_project_record","first")
        self.grant(p,"M02",dict(self.expected,document_no="OTHER"))
        with self.assertRaisesRegex(mp.Refused,"CORRECTION_PREVIEW_CHANGED"):
            mp.correct_corporate(p,"M01",self.new,"reviewed_project_record","first",v["fingerprint"],confirm=True)
        for mid in ("M01","M02"):workflow.update(p,mid,"pause","Already paused")
        v=mp.preview_correction(p,"M01",self.new,"reviewed_project_record","first")
        c=mp.correct_corporate(p,"M01",self.new,"reviewed_project_record","first",v["fingerprint"],confirm=True)
        workflow.update(p,"M01","approve","Reapproved corrected plan")
        with closing(workflow.connect(p)) as db,db:db.execute("DELETE FROM manual_corporate_control WHERE id=?",(c["correction_id"],))
        with self.assertRaisesRegex(mp.Refused,"CORPORATE_CORRECTION_REVERSE_PIN"):
            self.grant(p,expected=self.expected)
        p2=self.case(demo=True)
        with closing(workflow.connect(p2)) as db,db:db.execute("DELETE FROM manual_corporate_control WHERE id='demo'")
        with self.assertRaisesRegex(mp.Refused,"DEMO_MARKER_MISMATCH"):self.grant(p2)
    def test_gui_actual_correction_preview(self):
        p=self.case();self.grant(p)
        import tkinter as tk
        from lztcore.manual_desktop import ManualWindow
        root=tk.Tk();root.withdraw()
        try:
            w=ManualWindow(root,p,"M01");w.expected["entity_identifier"].set(self.new);w.approval_note.set("Fictional corrected")
            w.buttons["correct_corporate"].invoke();root.update_idletasks()
            dialog=w.correction_dialog
            btn=next(x for x in dialog.winfo_children() if isinstance(x,tk.ttk.Button) and "明确确认" in x.cget("text"))
            with patch("lztcore.manual_desktop.messagebox.askyesno",return_value=True):btn.invoke()
            self.assertEqual(workflow.snapshot(p)["M01"]["status"],"paused")
            self.assertEqual(workflow.snapshot(p)["M02"]["status"],"paused")
            w.window.destroy()
        finally:root.destroy()

if __name__=="__main__":unittest.main()
