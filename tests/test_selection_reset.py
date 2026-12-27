"""Focused native hidden-Tk selection reset; real local demo/queue, no web access."""
import hashlib
from pathlib import Path
import tempfile
import tkinter as tk
import unittest
from unittest.mock import patch
from lztcore.desktop import Workbench
BASE=Path(__file__).resolve().parent.parent

class SelectionTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(dir=BASE/'tests');self.addCleanup(self.tmp.cleanup)
        try:self.root=tk.Tk()
        except tk.TclError:self.skipTest('Tk unavailable')
        self.root.withdraw();self.addCleanup(self.root.destroy)
        self.app=Workbench(self.root);self.root.update_idletasks()
        with patch('lztcore.desktop.filedialog.askdirectory',return_value=self.tmp.name),patch('lztcore.desktop.simpledialog.askstring',return_value='synthetic-selection'):
            self.app.buttons['new_demo'].invoke();self.root.update()
        self.p=self.app.p;self.run=self.app.run.get();self.assertTrue(self.run)
        self.assertEqual(self.app.auth_card_state['state'],'WAITING_OPERATOR')
    def select(self,site,matter):
        i=next(i for i,(s,j) in self.app.rows.items() if (s,j['matter_id'])==(site,matter))
        self.app.tree.selection_set(i);self.root.update();self.app.on_select();self.root.update()
    def taint(self):
        a=self.app;a.category.set('synthetic only');a.uscc.set('DEMO-UNRELATED');a.token.set('a'*32)
        a.origin.set('https://office.example');a.consent.set(True);a.confirm_return.set(True);a.confirm_evidence.set(True)
        a.manifest.set('synthetic-path');a.bundle.set('synthetic-choice');a.mcp_binding.set('b'*32)
    def hashes(self):
        return {str(f.relative_to(self.p)):hashlib.sha256(f.read_bytes()).hexdigest() for f in self.p.rglob('*') if f.is_file()}
    def assert_empty_run(self):
        a=self.app
        for v in (a.run,a.manifest,a.bundle,a.token,a.category,a.uscc,a.origin,a.mcp_binding):self.assertEqual(v.get(),'')
        for v in (a.consent,a.confirm_return,a.confirm_evidence):self.assertFalse(v.get())
        for k in ('open_local','cancel','resume','intake','choose_manifest','accept','audit','demo_evidence'):
            self.assertEqual(str(a.buttons[k].cget('state')),'disabled',k)
        self.assertEqual(tuple(a.run_combo['values']),());self.assertEqual(tuple(a.bundles['values']),());self.assertIn('未选择交接',a.run_view.get())
    def test_roundtrip_unassigned_no_stale_actions(self):
        before=self.hashes();self.taint();self.select('','M02');a=self.app
        self.assertEqual(a.matter.get(),'M02');self.assertEqual(a.site.get(),'');self.assertEqual(a.site_display.get(),'')
        self.assertIn('请选择',a.route_label.get());self.assertEqual(a.auth_card_state['state'],'NO_SELECTION');self.assert_empty_run()
        self.assertEqual(str(a.buttons['approve'].cget('state')),'normal');self.assertEqual(str(a.buttons['add'].cget('state')),'disabled')
        with patch('lztcore.desktop.webbrowser.open') as nav,patch.object(a,'invoke',wraps=a.invoke) as invoke:
            for k in ('open_local','cancel','resume','intake','accept','demo_evidence'):a.buttons[k].invoke()
            nav.assert_not_called();invoke.assert_not_called()
        # Even deliberate manipulation via StringVar cannot reach a different task's run.
        a.run.set(self.run)
        with self.assertRaises(ValueError):a.get_run()
        a.run.set('')
        self.select('','M03');self.assert_empty_run();self.assertIn('M03',a.selection.get());self.assertNotIn('M02',a.selection.get())
        self.select('demo','M01');self.assertEqual(a.site.get(),'demo');self.assertEqual(a.run.get(),self.run)
        self.assertEqual(a.auth_card_state['state'],'WAITING_OPERATOR');self.assertFalse(a.confirm_return.get());self.assertFalse(a.confirm_evidence.get())
        self.assertEqual(str(a.buttons['open_local'].cget('state')),'normal');self.assertIn('M01',a.run_view.get());self.assertEqual(self.hashes(),before)
    def test_no_selection_and_same_matter_site_choice(self):
        a=self.app;before=self.hashes();self.taint();a.tree.selection_remove(*a.tree.selection());self.root.update();a.on_select()
        self.assertEqual(a.matter.get(),'');self.assertEqual(a.site.get(),'');self.assertEqual(a.selection.get(),'未选择事项');self.assert_empty_run()
        self.assertEqual(str(a.buttons['approve'].cget('state')),'disabled')
        self.select('','M05');label=next(l for l,k in a.site_labels.items() if k=='credit_china');a.site_combo.set(label);a.on_site_combo()
        self.assertEqual(a.matter.get(),'M05');self.assertEqual(a.site.get(),'credit_china');self.assert_empty_run();self.assertEqual(str(a.buttons['add'].cget('state')),'normal')
        self.select('demo','M01');self.assertEqual(a.run.get(),self.run);self.assertEqual(self.hashes(),before)
    def test_two_assigned_matters_no_run_cross_mapping(self):
        a=self.app
        self.assertEqual(a.cli('workflow','approve',self.p,'M05','synthetic scope').code,0)
        self.assertEqual(a.cli('queue','add',self.p,'M05','demo').code,0)
        a.refresh();self.root.update();before=self.hashes();self.taint()
        self.select('demo','M05');self.assertEqual(a.site.get(),'demo');self.assertEqual(a.matter.get(),'M05');self.assert_empty_run()
        self.select('demo','M01');self.assertEqual(a.run.get(),self.run);self.assertEqual(tuple(a.run_combo['values']),(self.run,));self.assertFalse(a.consent.get());self.assertEqual(self.hashes(),before)
if __name__=='__main__':unittest.main()
