"""Cross-merge tests of explicit new local scopes and narrow scoped-zero route."""
import json,time,unittest
from pathlib import Path
from unittest.mock import patch
from lztcore import workflow,scoped_zero as sz,project_roles as pr,project_mapping as pm,wide,layout
from lztcore.project_mapping_ui import open_window
from openpyxl import load_workbook
import test_round58_zero_isolation as zero
import tkinter as tk

class ScopeZeroMerge(unittest.TestCase):
    def setUp(self):
        self.f=zero.ScopedZeroIsolation();self.f.setUp();self.addCleanup(self.f.doCleanups)
        self.root=self.f.root
    def make(self,name,project_type,subjects):
        project=self.root/name
        subject=self.root/(name+'-subjects.csv');matters=self.root/(name+'-matters.csv')
        workflow.csv_out(subject,[workflow.SUBJECTS,*subjects])
        workflow.csv_out(matters,[workflow.MATTERS,*[[f'M{i}',r[0],project_type,pr.SHSZ_BOARDS[0],'2024-01-01','2025-12-31',sz.CATEGORY] for i,r in enumerate(subjects,1)]])
        workflow.initialize(project,subject,matters)
        for i,r in enumerate(subjects,1):workflow.update(project,f'M{i}','approve','synthetic explicit approval')
        return project
    def bind(self,p,matter):
        return sz.bind(p,matter,self.root/'status.json',self.f.pdf,self.f.png,self.f.code,self.f.status['sample_identity_source'],confirm=True)
    def test_convertible_explicit_subsidiary_scoped_only_and_new_layout(self):
        p=self.make('convertible',pr.CONVERTIBLE,[['I','bond_issuer','虚构发债主主体','',''],['S','subsidiary',self.f.name,'I','50']])
        with self.assertRaisesRegex(ValueError,'CORPORATE_ONLY'):self.bind(p,'M1')
        self.assertFalse((p/sz.DIR).exists())
        self.f.cli('queue','add',p,'M2','demo')
        before={n:zero.h(p/n) for n in ('workflow.db','queueplan.db')}
        result=self.bind(p,'M2');self.assertFalse(result['verified'])
        self.assertEqual({n:zero.h(p/n) for n in before},before)
        self.assertTrue(all(not t['evidence'] for t in workflow.snapshot(p).values()))
        d=pm.preview(p);obs=next(r for r in d['rows'] if r['scope']=='scoped_public_zero_observation_unregistered')
        self.assertEqual(obs['project_type'],pr.CONVERTIBLE);self.assertEqual(obs['role'],'subsidiary')
        self.assertEqual(obs['matter_id'],'M2');self.assertEqual(len(obs['evidence']),2)
        maps={r['row_id']:(3,3) if r is obs else (1,1) for r in d['rows']}
        refused=self.root/'no-historical-for-new-context'
        with self.assertRaisesRegex(ValueError,'HISTORICAL_LAYOUT_SCOPE_UNSUPPORTED_USE_GENERIC'):
            pm.export(p,d,maps,refused,historical=self.root/'not-a-template.xlsx',confirm=True)
        self.assertFalse(refused.exists())
        root=tk.Tk();root.withdraw();self.addCleanup(root.destroy)
        app=open_window(root,p,notify=lambda *_:None,confirm=lambda *_:True);app.parent.withdraw()
        def wait():
            end=time.monotonic()+30
            while app._active is not None and time.monotonic()<end:
                root.update();time.sleep(.02)
            self.assertIsNone(app._active)
        wait();self.assertIsNotNone(app.data);self.assertIn(wide.BOND_NAMES[0],next(iter(app.choices)))
        r=next(r for r in app.rows.values() if r['scope']==obs['scope'])
        values=app.tree.item(r['row_id'],'values')
        self.assertEqual(values[4],'无期间筛选（非历史）');self.assertEqual(values[7],'限定观察·未登记')
        app.tree.selection_set(r['row_id']);app.dest.set(next(k for k,v in app.choices.items() if v==(4,4)));app.assign_button.invoke()
        self.assertNotIn(r['row_id'],app.mapping)
        for rid,group in maps.items():
            app.tree.selection_set(rid);app.dest.set(next(k for k,v in app.choices.items() if v==group));app.assign_button.invoke()
        out=self.root/'convertible-zero-output'
        with patch('tkinter.filedialog.askopenfilename',side_effect=AssertionError('no historical picker allowed')),patch('tkinter.filedialog.askdirectory',return_value=str(self.root)),patch('tkinter.simpledialog.askstring',return_value=out.name):
            app.export_button.invoke();wait()
        self.assertIsNotNone(app.last_result);self.assertFalse(app.last_result['verified'])
        wb=load_workbook(out/'wide.xlsx');self.assertEqual(wb.sheetnames,wide.BOND_NAMES);wb.close()
        ledger=json.loads((out/'ledger.json').read_bytes());idx=json.loads((out/'source_index.json').read_bytes());audit=json.loads((out/'project-mapping.json').read_bytes())
        self.assertEqual(audit['project_type'],pr.CONVERTIBLE);self.assertEqual(audit['layout_profile'],'convertible_issuance')
        row=next(r for r in ledger['records'] if r['evidence'])
        self.assertEqual(row['status'],'partial');self.assertFalse(row['verified']);self.assertFalse(row['result'])
        self.assertTrue(all(e['source_metadata']['binding_kind']=='SCOPED_PUBLIC_ZERO' and e['source_metadata']['historical_clearance'] is False for e in idx['entries']))
        self.assertEqual(layout.check_tree(out,[e['path'] for e in idx['entries']],zero.h(out/'manifest.json'))['files'],2)
        self.assertEqual({n:zero.h(p/n) for n in before},before)
    def test_incentive_new_root_and_candidate_do_not_acquire_zero_authority(self):
        p=self.make('incentive',pr.INCENTIVE,[['L','listed_company','虚构激励主主体','',''],['C','incentive_candidate','虚构候选人员','L','']])
        before=zero.h(p/'workflow.db')
        for matter in ('M1','M2'):
            with self.assertRaisesRegex(ValueError,'CORPORATE_ONLY'):self.bind(p,matter)
        self.assertFalse((p/sz.DIR).exists());self.assertEqual(zero.h(p/'workflow.db'),before)
        d=pm.preview(p);self.assertTrue(all(not r['evidence'] for r in d['rows']))
        out=self.root/'incentive-output';pm.export(p,d,{r['row_id']:(1,1) for r in d['rows']},out,confirm=True)
        wb=load_workbook(out/'wide.xlsx');self.assertEqual(wb.sheetnames,wide.INCENTIVE_NAMES);wb.close()
        self.assertEqual(zero.h(p/'workflow.db'),before)
if __name__=='__main__':unittest.main(verbosity=2)
