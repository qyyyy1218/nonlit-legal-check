"""R75 local-only structured approval for new explicit corporate roles."""
import copy,json,sqlite3,subprocess,sys,tempfile,unittest
from pathlib import Path
from datetime import datetime,timezone
from unittest.mock import patch
from contextlib import closing
from lztcore import workflow,manual_public as mp,project_mapping as pm,proof,technical_review
from test_manual_public import png,digest,text_pdf

BASE=Path(__file__).resolve().parent.parent

class CorporateTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix="r75-fictional-");self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.expect=dict(official_host="office.example",official_url="https://office.example/public/synth.pdf",entity_identifier="DEMO-T01",identity_source="reviewed_project_record",category="行政处罚",document_no="SYNTH-1",decision_date="2025-10-01",source_verification_note="Synthetic independent identity and document reviewed")
    def case(self,project="重大资产重组",role="target_company",approve=True,homonym=False,demo=True):
        p=self.root/("p"+str(len(list(self.root.iterdir()))));s=p.with_suffix(".subjects.csv");m=p.with_suffix(".matters.csv")
        primary="bond_issuer" if project=="可转债发行" else "listed_company"
        parent="" if role in ("target_company","counterparty_company",primary) else "L01"
        rows=[["T01",role,"Fictional Target","",""]] if role==primary else [["L01",primary,"Fictional Principal" if not homonym else "Fictional Target","",""],["T01",role,"Fictional Target",parent,""]]
        workflow.csv_out(s,[workflow.SUBJECTS,*rows]);workflow.csv_out(m,[workflow.MATTERS,*[[("M01" if r[0]=="T01" else "M00"),r[0],project,"沪市主板","2024-01-01","2025-12-31","行政处罚待核"] for r in rows]])
        workflow.initialize(p,s,m)
        if demo:mp.mark_demo(p,"Explicit fictional test project",confirm=True)
        if approve:workflow.update(p,"M01","approve","Synthetic plan approved")
        return p
    def cli(self,*args,rc=0):
        r=subprocess.run([sys.executable,"-B","-X","utf8","-m","lztcore","manual-public",*map(str,args)],cwd=BASE,capture_output=True,encoding="utf8",timeout=45)
        self.assertEqual(r.returncode,rc,(args,r.stdout,r.stderr));return json.loads(r.stdout) if rc==0 else r.stderr
    def form(self,p,name,obj):
        (p/name).write_text(json.dumps(obj,ensure_ascii=False),encoding="utf8")
        return name
    def approve(self,p,expected=None):
        return mp.approve_corporate(p,"M01",self.expect if expected is None else expected,"demo","Synthetic explicit separate identity/route approval",confirm=True,synthetic=True)["approval_id"]
    def test_actual_cli_and_generic_history(self):
        p=self.case();e=self.form(p,"expected.json",self.expect)
        self.assertIn("CORPORATE_ONLY",self.cli("prepare",p,"M01",e,"--confirm","--synthetic",rc=3))
        a=self.cli("approve-corporate",p,"M01",e,"--site","demo","--note","Independent synthetic approval","--synthetic","--confirm")
        self.assertFalse(a["verified"]);self.assertFalse(a["approval"]["identity_verified"])
        self.assertEqual(a["approval"]["role"],"target_company");self.assertEqual(a["approval"]["subject_id"],"T01")
        key=self.cli("prepare",p,"M01",e,"--approval-id",a["approval_id"],"--synthetic","--confirm")["binding_id"]
        source=self.root/"fictional.png";png(source)
        o={k:self.expect[k] for k in ("official_url","entity_identifier","category","document_no","decision_date")}
        o.update(name="Fictional Target",date_basis="decision",publication_date="",captured_at=datetime.now(timezone.utc).isoformat(),declared_document_pages=1,prior_review=False,prior_reason="",files=[dict(path=str(source),kind="LOCAL_SCREENSHOT",page_from=1,page_to=1)])
        run=self.cli("capture",p,key,self.form(p,"obs.json",o),"--confirm")["capture_id"]
        v=self.cli("register",p,key,run,"--confirm");self.assertFalse(v["verified"]);self.assertEqual(v["new_registrations"],2)
        result=technical_review.review_manual(p,key,run,ocr=False,timeout=20)
        self.assertFalse(result["verified"]);self.assertEqual(result["matter_id"],"M01")
        before=digest(p/"workflow.db");d=pm.preview(p)
        self.assertEqual(sum(len(r["evidence"]) for r in d["rows"]),1)
        mapping={r["row_id"]:(3,4) if r["scope"]=="single_document_not_full_site" else (1,1) for r in d["rows"]}
        out=self.root/"generic";pm.export(p,d,mapping,out,confirm=True)
        self.assertEqual(digest(p/"workflow.db"),before)
        ledger=json.loads((out/"ledger.json").read_text(encoding="utf8"))
        self.assertTrue(all(not r["verified"] for r in ledger["records"]))
        self.assertEqual(digest(source),json.loads((out/"source_index.json").read_text(encoding="utf8"))["entries"][0]["sha256"])
        self.assertFalse((p/"queueplan.db").exists())
        from lztcore import office_export
        office=self.root/"office";office_export.export(p,office,("excel",),ocr=False)
        from openpyxl import load_workbook
        wb=load_workbook(next(office.glob("*.xlsx")),read_only=True)
        try:self.assertIn("单篇公开候选",wb.sheetnames)
        finally:wb.close()
        self.assertEqual(digest(p/"workflow.db"),before)
        workflow.update(p,"M01","pause","No longer approved")
        self.assertEqual(sum(len(r["evidence"]) for r in pm.preview(p)["rows"]),0)
    def test_approval_fail_closed(self):
        p=self.case(approve=False)
        with self.assertRaises(mp.Refused):self.approve(p)
        workflow.update(p,"M01","approve","Synthetic")
        with self.assertRaises(mp.Refused):mp.approve_corporate(p,"M01",self.expect,"demo","note",synthetic=True)
        for field,value in (("entity_identifier","DEMO-L01"),("category","unknown"),("official_host","other.example"),("decision_date","2026-01-01")):
            v=dict(self.expect);v[field]=value
            with self.assertRaises(Exception):self.approve(p,v)
        a=self.approve(p);before=digest(p/"workflow.db");self.assertEqual(self.approve(p),a);self.assertEqual(digest(p/"workflow.db"),before)
        for field,value in (("entity_identifier","DEMO-L01"),("category","行政许可"),("official_url","https://office.example/public/other.pdf"),("document_no","OTHER")):
            v=dict(self.expect);v[field]=value
            with self.assertRaises(mp.Refused):mp.prepare(p,"M01",v,approval_id=a,synthetic=True,confirm=True)
        other=self.case()
        with self.assertRaises(mp.Refused):mp.prepare(other,"M01",self.expect,approval_id=a,synthetic=True,confirm=True)
        k=mp.prepare(p,"M01",self.expect,approval_id=a,synthetic=True,confirm=True)["binding_id"]
        workflow.update(p,"M01","pause","Pause");workflow.update(p,"M01","approve","new revision")
        with self.assertRaises(mp.Refused):mp.load(p,k)
    def test_roles_homonym_and_invalid_real_code(self):
        for project,role in (("重大资产重组","counterparty_company"),("重大资产重组","listed_company"),("可转债发行","bond_issuer"),("股权激励","listed_company")):
            p=self.case(project,role)
            a=self.approve(p);self.assertTrue(mp.prepare(p,"M01",self.expect,approval_id=a,synthetic=True,confirm=True))
        for project,role in (("重大资产重组","director"),("重大资产重组","supervisor"),("可转债发行","executive"),("股权激励","incentive_candidate")):
            p=self.case(project,role)
            with self.assertRaises(mp.Refused):self.approve(p)
        p=self.case(homonym=True)
        with self.assertRaisesRegex(mp.Refused,"HOMONYM"):self.approve(p)
        p=self.case(demo=False);v=dict(self.expect,official_host="www.csrc.gov.cn",official_url="https://www.csrc.gov.cn/public/fictitious.pdf",entity_identifier="91440300123456789X")
        with self.assertRaises(Exception):mp.approve_corporate(p,"M01",v,"csrc_penalty","Synthetic checksum-negative",confirm=True)
        prefix="91440300123456789";code=prefix+proof.USCC_ALPHABET[(31-sum(proof.USCC_ALPHABET.index(c)*w for c,w in zip(prefix,proof.USCC_WEIGHTS))%31)%31]
        v["entity_identifier"]=code
        for site in ("zj_license","credit_china","unknown"):
            with self.assertRaises(mp.Refused):mp.approve_corporate(p,"M01",v,site,"Synthetic wrong route",confirm=True)
        a=mp.approve_corporate(p,"M01",v,"csrc_penalty","Synthetic valid-format checksum only",confirm=True)
        self.assertFalse(a["approval"]["identity_verified"])
    def test_approved_role_strict_original_still_applies(self):
        p=self.case();a=self.approve(p);k=mp.prepare(p,"M01",self.expect,approval_id=a,synthetic=True,confirm=True)["binding_id"]
        o={f:self.expect[f] for f in ("official_url","entity_identifier","category","document_no","decision_date")}
        f=self.root/"wrong.pdf";text_pdf(f,"Wrong Fictional Name DEMO-T01 SYNTH-1")
        o.update(name="Fictional Target",date_basis="decision",publication_date="",captured_at=datetime.now(timezone.utc).isoformat(),declared_document_pages=1,prior_review=False,prior_reason="",files=[dict(path=str(f),kind="ORIGINAL_PDF",page_from=1,page_to=1)])
        c=mp.capture(p,k,o,confirm=True)
        _,_,_,manifest,_,_=mp.checked(p,k,c["capture_id"],reinspect=False)
        state=manifest["files"][0]["inspection"]["state"]
        if state=="parser_missing":
            self.skipTest("Optional pypdf not available to actual isolated PDF probe")
        self.assertEqual(state,"text_present","Synthetic text fixture must be parsed; parser failures are not a pass")
        self.assertFalse(c["can_register_candidate"])
        with self.assertRaises(mp.Refused):mp.register(p,k,c["capture_id"],confirm=True)
        self.assertEqual(workflow.snapshot(p)["M01"]["evidence"],[])
    def test_missing_parser_remains_unverified_candidate_only(self):
        p=self.case();a=self.approve(p);k=mp.prepare(p,"M01",self.expect,approval_id=a,synthetic=True,confirm=True)["binding_id"]
        o={f:self.expect[f] for f in ("official_url","entity_identifier","category","document_no","decision_date")}
        f=self.root/"wrong-unparsed.pdf";text_pdf(f,"Wrong Fictional Name DEMO-T01 SYNTH-1")
        o.update(name="Fictional Target",date_basis="decision",publication_date="",captured_at=datetime.now(timezone.utc).isoformat(),declared_document_pages=1,prior_review=False,prior_reason="",files=[dict(path=str(f),kind="ORIGINAL_PDF",page_from=1,page_to=1)])
        with patch.object(mp.intake,"inspect_pdf",return_value={"state":"parser_missing"}):
            c=mp.capture(p,k,o,confirm=True)
            self.assertEqual(c["state"],"PENDING_HUMAN_REVIEW")
            self.assertTrue(c["can_register_candidate"])
            self.assertIn("PDF_PARSER_OR_TEXT_INSPECTION_REVIEW",c["flags"])
            self.assertFalse(c["official_evidence_registered"])
            self.assertEqual(workflow.snapshot(p)["M01"]["evidence"],[])
            r=mp.register(p,k,c["capture_id"],confirm=True)
            self.assertEqual(r["state"],"REGISTERED_SINGLE_DOCUMENT_PENDING_REVIEW")
            self.assertIn("PDF_PARSER_OR_TEXT_INSPECTION_REVIEW",r["flags"])
            for result in (c,r):
                self.assertFalse(result["verified"])
                self.assertFalse(result["official_origin_bytes_verified"])
                self.assertFalse(result["full_site_coverage"])
                self.assertFalse(result["source_identity_verified_by_program"])
                self.assertIsNone(result["legal_conclusion"])
                self.assertEqual(result["scope_kind"],"SINGLE_DOCUMENT_ONLY")
            self.assertTrue(workflow.snapshot(p)["M01"]["evidence"])
    def test_future_taxonomy_never_expands_approval(self):
        p=self.case("股权激励","listed_company")
        with closing(workflow.connect(p)) as db,db:
            data=json.loads(db.execute("select body from tasks where id='M01'").fetchone()[0]);data["matter"]["project_type"]="Future context"
            db.execute("update tasks set body=? where id='M01'",(workflow.dump(data),))
        with patch("lztcore.manual_public.project_roles.allowed",return_value=True),patch("lztcore.manual_public.project_roles.board_allowed",return_value=True):
            with self.assertRaisesRegex(mp.Refused,"CORPORATE_ONLY"):self.approve(p)
    def test_approval_tamper(self):
        p=self.case();a=self.approve(p);k=mp.prepare(p,"M01",self.expect,approval_id=a,synthetic=True,confirm=True)["binding_id"]
        with closing(workflow.connect(p)) as db,db:
            data=json.loads(db.execute("select body from tasks where id='M01'").fetchone()[0]);data["manual_corporate_approvals"][a]["approval_note"]="changed"
            db.execute("update tasks set body=? where id='M01'",(workflow.dump(data),))
        with self.assertRaisesRegex(mp.Refused,"CORPORATE_APPROVAL_MISMATCH"):mp.load(p,k)
    def test_actual_tk_approval_button(self):
        import tkinter as tk
        from lztcore.manual_desktop import ManualWindow
        p=self.case();root=tk.Tk();root.withdraw()
        try:
            w=ManualWindow(root,p,"M01")
            for k,v in self.expect.items():w.expected[k].set(v)
            w.synthetic.set(True);w.approval_site.set("demo");w.approval_note.set("Synthetic explicit approval");w.consent.set(True)
            with patch("lztcore.manual_desktop.messagebox.askyesno",return_value=True):w.buttons["approve_corporate"].invoke()
            self.assertEqual(len(w.approval_id.get()),64);self.assertFalse(w.consent.get())
            w.consent.set(True);w.buttons["prepare"].invoke()
            self.assertEqual(len(w.binding.get()),32)
            w.window.destroy()
        finally:root.destroy()

if __name__=="__main__":unittest.main()

