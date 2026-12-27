"""Hidden Tk receipt-window regressions; fictional project and PDF only, no browser/network."""
from pathlib import Path
import importlib.util, os, sys, tempfile, tkinter as tk, unittest, hashlib
from unittest.mock import patch
from lztcore import desktop, manual_public as mp, workflow
import test_receipt_handoff as fixture

@unittest.skipUnless(all(importlib.util.find_spec(n) for n in ("reportlab", "pypdf")),
                     "optional PDF dependencies unavailable")
class Stale(unittest.TestCase):
    def setUp(self):
        env=patch.dict(os.environ, {"PYTHONPATH":str(Path(__file__).resolve().parent.parent), "PYTHONDONTWRITEBYTECODE":"1"})
        env.start(); self.addCleanup(env.stop)
        nav=patch.object(desktop.webbrowser,"open",side_effect=AssertionError("No browser navigation"))
        nav.start(); self.addCleanup(nav.stop)
        self.case=fixture.ReceiptTests('test_strict_receipt')
        self.addCleanup(self.case.doCleanups)
        self.case.setUp()
        try: self.root=tk.Tk()
        except tk.TclError: self.skipTest("Tk display unavailable")
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        self.app=desktop.Workbench(self.root)
        self.root.update()
        with patch.object(desktop.filedialog,'askdirectory',return_value=str(self.case.project)):
            self.app.buttons['open_project'].invoke()
        self.select()
        self.app.tabs.select(2)
        self.root.update()
        self.app.buttons['receipt'].invoke()
        self.root.update()
        self.w=self.app.receipt_window
        with patch.object(desktop.filedialog,'askopenfilename',side_effect=[str(self.case.receipt),str(self.case.pdf)]):
            self.click('json')
            self.click('pdf')
        self.click('preview')
        self.assertTrue(self.w.fingerprint)
        self.w.identifier.set(fixture.CODE)
        self.click('missing')
        self.click('prior')
        self.w.reason.set('Fictional previous source')
        self.click('consent')
        self.assertTrue(self.w.consent.get())
        self.assertTrue(self.w.buttons['save'].instate(['!disabled']))
    def select(self):
        self.app.tree.selection_set(next(iter(self.app.rows)))
        self.root.update()
        self.app.on_select()
    def unselect(self):
        self.app.tree.selection_remove(*self.app.tree.selection())
        self.root.update()
        self.app.on_select()
    def click(self,n):
        self.w.buttons[n].invoke()
        self.root.update()
    def no_capture(self):
        return not list(self.case.project.glob('_manual_public_candidates/bind-*/capture-*'))
    def test_away_and_back(self):
        self.unselect()
        self.select()
        self.click('save')
        print('away/back consent=',self.w.consent.get(),'capture created=',not self.no_capture())
        self.assertTrue(self.no_capture(),'Stale consent created a candidate after selection left and returned')
        self.assertFalse(self.w.consent.get())
        self.assertIsNone(self.w.fingerprint)
        self.click('preview')
        self.assertTrue(self.w.fingerprint)
        self.assertTrue(self.w.buttons['save'].instate(['disabled']))
        self.w.identifier.set(fixture.CODE)
        self.click('missing')
        self.click('prior')
        self.w.reason.set('Fictional fresh confirmation')
        self.click('consent')
        self.click('save')
        self.assertFalse(self.no_capture())
        self.assertEqual(self.w.result['state'],'PENDING_HUMAN_REVIEW')
    def test_approval_revision_changed_hidden(self):
        workflow.update(self.case.project,'M01','pause','Fictional new pause')
        workflow.update(self.case.project,'M01','approve','Fictional new approval')
        self.click('save')
        self.assertTrue(self.no_capture())
        self.assertFalse(self.w.consent.get())
    def test_approval_revision_changed_refresh(self):
        workflow.update(self.case.project,'M01','pause','Fictional new pause')
        workflow.update(self.case.project,'M01','approve','Fictional new approval')
        self.app.refresh()
        self.select()
        self.assertFalse(self.w.consent.get())
        self.assertIsNone(self.w.fingerprint)
        self.click('save')
        self.assertTrue(self.no_capture())
    def test_duplicate_windows(self):
        self.app.buttons['receipt'].invoke()
        self.root.update()
        self.assertFalse(self.w.window.winfo_exists())
        fresh=self.app.receipt_window
        self.assertFalse(fresh.consent.get())
        self.assertIsNone(fresh.fingerprint)
        self.assertTrue(fresh.buttons['save'].instate(['disabled']))
        self.assertTrue(self.no_capture())
    def test_receipt_changed_after_save_preview(self):
        from lztcore import receipt_handoff as handoff
        preview=handoff.preview
        def replace_receipt_after_preview(*args,**kw):
            result=preview(*args,**kw)
            self.case.change(observed_at='2025-10-11T11:00:00Z')
            return result
        with patch.object(handoff,'preview',side_effect=replace_receipt_after_preview):
            self.click('save')
        print('after save-preview mutation: capture created=',not self.no_capture())
        self.assertTrue(self.no_capture(),'A changed local receipt after save-preview must not create a candidate')
        self.assertFalse(self.w.consent.get())
    def test_changed_receipt_after_consent(self):
        self.case.change(observed_at='2025-10-11T11:00:00Z')
        self.click('save')
        self.assertTrue(self.no_capture())
        self.assertFalse(self.w.consent.get())
    def test_changed_pdf_after_consent(self):
        self.case.pdf.write_bytes(self.case.pdf.read_bytes()+b'\n')
        self.click('save')
        self.assertTrue(self.no_capture())
        self.assertFalse(self.w.consent.get())

if __name__=='__main__':unittest.main(verbosity=2)
