"""R116 actual hidden Tk, original profile opt-in and boundaries; fixtures all fictional."""
from pathlib import Path
from datetime import datetime, timezone
from unittest.mock import patch
import importlib.util, unittest, hashlib, tkinter as tk
from lztcore import manual_public as mp, workflow
from lztcore.manual_desktop import ManualWindow
from test_round109_single_document_routes import LocalFixture, ROUTES, expected, lines, pdf, NAME, CODE, OTHER

FIELDS=("name","document_no","category","decision_date")
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()

@unittest.skipUnless(all(importlib.util.find_spec(n) for n in ("reportlab","pypdf")),"optional parsers unavailable")
class ProfileOptIn(LocalFixture):
    def setUp(self):
        super().setUp()
        self.tk=tk.Tk();self.tk.withdraw();self.addCleanup(self.tk.destroy)

    def ui(self,route,kind="ORIGINAL_PDF",e=None,ls=None):
        p=self.case();e=e or expected(route);a=self.grant(p,route,e)
        k=mp.prepare(p,"M01",e,approval_id=a,confirm=True)["binding_id"]
        f=self.root/(p.name+".pdf");pdf(f,ls or lines(route))
        w=ManualWindow(self.tk,p,"M01");w.window.withdraw();w.binding.set(k)
        w.kind.set(kind);w.page_to.set("1")
        with patch("lztcore.manual_desktop.filedialog.askopenfilenames",return_value=(str(f),)):
            w.buttons["add"].invoke()
        w.file_tree.selection_set("0")
        w.observed["official_url"].set(e["official_url"])
        return p,e,k,f,w

    def preview(self,w,allowed=True):
        original=tk.Toplevel
        def hidden(parent):x=original(parent);x.withdraw();return x
        with patch("lztcore.manual_desktop.tk.Toplevel",side_effect=hidden):
            w.buttons["approved_profile"].invoke()
        self.assertEqual(w.draft_dialog is not None,allowed,w.status.get())

    def close(self,w):
        if w.draft_dialog:w.draft_dialog.destroy();w.draft_dialog=None

    def applied(self,w):
        return {k:w.observed[k].get() for k in FIELDS}
    
    def test_both_profile_buttons_actual_selected_pdf_and_blank_only(self):
        for route in ROUTES:
            p,e,k,f,w=self.ui(route)
            before=sha(p/"workflow.db");fb=sha(f)
            w.observed["category"].set(e["category"])
            target={key:e[key] for key in FIELDS if key!="name"};target["name"]=NAME
            self.preview(w)
            self.assertEqual(str(w.draft_apply_button.cget("state")),"normal")
            self.assertFalse(w.observed["entity_identifier"].get())
            self.assertEqual(w.observed["document_no"].get(),"")
            w.draft_apply_button.invoke()
            self.assertEqual(w.observed["name"].get(),"")
            w.draft_confirm.set(True);w.draft_apply_button.invoke()
            self.assertEqual(self.applied(w),target)
            self.assertEqual(set(w._draft_applied["inserted"]),set(FIELDS)-{"category"})
            self.assertEqual(w.observed["entity_identifier"].get(),"")
            self.assertFalse(w.capture_consent.get())
            self.assertEqual(sha(p/"workflow.db"),before);self.assertEqual(sha(f),fb)
            # Independent human identifier and capture confirmation, only pending candidate.
            w.observed["entity_identifier"].set(CODE)
            w.observed["captured_at"].set(datetime.now(timezone.utc).isoformat())
            w.observed["declared_document_pages"].set("1")
            w.prior.set(True);w.observed["prior_reason"].set("Fictional historical PDF fixture.");w.missing_identifier.set(True);w.capture_consent.set(True)
            w.buttons["capture"].invoke()
            self.assertTrue(w.capture_id.get(), w.status.get())
            r=mp.check(p,k,w.capture_id.get())
            self.assertTrue(r["can_register_candidate"]);self.assertFalse(r["verified"])
            self.assertEqual(sha(p/"workflow.db"),before)
            self.assertEqual(sha(f),fb)
            w.window.destroy()

    def test_zero_autofill_bad_or_missing_route_source_kind_and_scope(self):
        route="zhanjiang_eia_approval_pdf"
        p,e,k,f,w=self.ui(route,kind="PRINTED_PDF")
        self.preview(w,False)
        w.files[0]["kind"]="ORIGINAL_PDF";w.refresh_file_tree()
        w.file_tree.selection_set("0")
        for url in ("",e["official_url"]+"?x=1",e["official_url"].replace(".pdf",".PDF"),"https://evil.example/x.pdf"):
            w.observed["official_url"].set(url);self.preview(w,False)
        w.observed["official_url"].set(e["official_url"])
        w.files.append(dict(w.files[0]));w.refresh_file_tree();w.file_tree.selection_set("0")
        self.preview(w,False);w.files.pop();w.refresh_file_tree()
        self.assertTrue(all(not v for v in self.applied(w).values()))
        w.file_tree.selection_set("0")
        _,_,info,_,t=mp.load(p,k)
        for bad in (dict(info,schema="public-single-binding-2"),dict(info,category="行政处罚"),dict(info,single_document_route="sse_disciplinary_pdf")):
            with self.assertRaises(Exception):w.approved_profile(bad,t,w.files[0])
        with self.assertRaises(Exception):w.approved_profile(info,dict(t,matter_id="M00"),w.files[0])
        w.window.destroy()

    def test_conflicts_no_overwrite_wrong_doc_and_stale_file(self):
        route="sse_disciplinary_pdf"
        p,e,k,f,w=self.ui(route,ls=lines(route,wrong_doc=True))
        self.preview(w)
        self.assertEqual(str(w.draft_apply_button.cget("state")),"disabled")
        self.close(w);pdf(f,lines(route))
        self.preview(w);w.observed["category"].set("行政处罚")
        w.draft_confirm.set(True);w.draft_apply_button.invoke()
        self.assertEqual(w.observed["category"].get(),"行政处罚")
        self.assertEqual(w.observed["name"].get(),"")
        w.observed["category"].set("")
        self.preview(w)
        f.write_bytes(f.read_bytes()+b" ")
        w.draft_confirm.set(True);w.draft_apply_button.invoke()
        self.assertTrue(all(not v for v in self.applied(w).values()))
        pdf(f,lines(route));self.preview(w)
        w.draft_confirm.set(True);w.draft_apply_button.invoke()
        self.assertTrue(w._draft_applied)
        w.observed["official_url"].set(e["official_url"]+"?x=1")
        self.assertIsNone(w._draft_applied);self.assertTrue(all(not v for v in self.applied(w).values()))
        w.window.destroy()

    def test_current_revision_correction_refused_before_and_after_apply(self):
        for when in ("before","after"):
            route="zhanjiang_eia_approval_pdf";p,e,k,f,w=self.ui(route)
            self.preview(w)
            if when=="after":
                w.draft_confirm.set(True);w.draft_apply_button.invoke()
                self.assertTrue(w._draft_applied)
            correction=mp.preview_correction(p,"M01",OTHER,"reviewed_project_record","fictional new independent identity")
            mp.correct_corporate(p,"M01",OTHER,"reviewed_project_record","fictional new independent identity",correction["fingerprint"],confirm=True)
            if when=="before":
                w.draft_confirm.set(True);w.draft_apply_button.invoke()
            else:
                w.capture_consent.set(True);w.buttons["capture"].invoke()
            self.assertFalse(w.capture_id.get())
            self.assertTrue(all(not v for v in self.applied(w).values()))
            self.assertFalse(w.capture_consent.get())
            self.assertIsNone(w._draft_applied)
            w.window.destroy()

if __name__=="__main__":unittest.main()
