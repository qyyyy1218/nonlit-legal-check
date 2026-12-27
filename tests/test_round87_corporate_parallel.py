"""Integrated R79 bounded workers + R82 structured grant/correction; fictional offline fixtures only."""
from collections import Counter
import json, threading, unittest
from unittest.mock import patch
from lztcore import manual_public as mp,project_mapping as pm,workflow,technical_review,office_export
import test_round82_corporate_correction as correction
from test_manual_public import digest

class CorporateParallel(unittest.TestCase):
    def setUp(self):
        self.fixture=correction.CorrectionTests();self.fixture.setUp();self.addCleanup(self.fixture.doCleanups)
        f=self.fixture;self.p=f.case();self.docs=[]
        # Entirely fabricated checksum-format IDs, names, URLs and bytes; no real query/auth.
        for i,mid in enumerate(('M01','M02','M01'),1):
            ex=dict(f.expected,document_no=f'SYNTH-{i}',official_url=f'https://www.csrc.gov.cn/public/fictional-{i}.pdf')
            approval=f.grant(self.p,mid,ex)
            key,run,attachment=f.document(self.p,mid,approval,ex,80+i)
            self.docs.append((mid,ex,approval,key,run,attachment))
    def mapping(self,d):
        return {r['row_id']:(3,4) if r['scope']=='single_document_not_full_site' else (1,1) for r in d['rows']}
    def count(self,d):return sum(len(r['evidence']) for r in d['rows'])
    def test_parallel_structured_grants_exact_and_rechecked(self):
        f=self.fixture;before=digest(self.p/'workflow.db');real=mp.checked
        lock=threading.Lock();barrier=threading.Barrier(3);calls=Counter();active=peak=0
        def checked(*args,**kwargs):
            nonlocal active,peak
            full=kwargs.get('reinspect',True)
            with lock:
                calls[(args[1:3],full)]+=1
                if full:active+=1;peak=max(peak,active)
            try:
                if full:barrier.wait(timeout=15)
                return real(*args,**kwargs)
            finally:
                if full:
                    with lock:active-=1
        with patch.object(pm,'manual_keys',return_value=()):serial=pm.preview(self.p)
        with patch.object(mp,'checked',side_effect=checked):parallel=pm.preview(self.p)
        self.assertEqual(serial,parallel);self.assertEqual(self.count(parallel),3)
        self.assertGreaterEqual(peak,2);self.assertLessEqual(peak,pm.MANUAL_CHECK_WORKERS)
        self.assertTrue(all(calls[((k,r),True)]==calls[((k,r),False)]==1 for _,_,_,k,r,_ in self.docs),calls)
        out=f.root/'fresh-parallel-report';pm.export(self.p,parallel,self.mapping(parallel),out,confirm=True)
        idx=json.loads((out/'source_index.json').read_bytes())
        self.assertEqual({e['sha256'] for e in idx['entries']},{digest(d[-1]) for d in self.docs})
        self.assertTrue(all(not r['verified'] for r in json.loads((out/'ledger.json').read_bytes())['records']))
        self.assertEqual(digest(self.p/'workflow.db'),before);self.assertFalse((self.p/'queueplan.db').exists())
    def test_correction_during_worker_revokes_old_evidence_and_office_match(self):
        f=self.fixture;saved=pm.preview(self.p);self.assertEqual(self.count(saved),3)
        real=mp.checked;first=(self.docs[0][3],self.docs[0][4]);changed=False;lock=threading.Lock()
        def revoke(*args,**kwargs):
            nonlocal changed
            result=real(*args,**kwargs)
            if args[1:3]==first and kwargs.get('reinspect',True):
                with lock:
                    if not changed:
                        note='Independent fictional corrected identifier'
                        v=mp.preview_correction(self.p,'M01',f.new,'reviewed_project_record',note)
                        self.assertEqual(set(v['revoked_approval_ids']),{d[2] for d in self.docs})
                        mp.correct_corporate(self.p,'M01',f.new,'reviewed_project_record',note,v['fingerprint'],confirm=True)
                        changed=True
            return result
        with patch.object(mp,'checked',side_effect=revoke):
            with self.assertRaisesRegex(ValueError,'PROJECT_CHANGED'):pm.preview(self.p)
        self.assertTrue(changed);self.assertEqual(self.count(pm.preview(self.p)),0)
        self.assertTrue(all(workflow.snapshot(self.p)[mid]['status']=='paused' for mid in ('M01','M02')))
        for _,_,_,k,r,attachment in self.docs:
            self.assertTrue(attachment.exists())
            with self.assertRaises(mp.Refused):mp.register(self.p,k,r,confirm=True)
            tr=technical_review.review_manual(self.p,k,r);self.assertFalse(tr['verified'])
            self.assertTrue(any(c['status']=='FAIL' for c in tr['binding_checks']))
        old=f.root/'stale-export'
        with self.assertRaises(ValueError):pm.export(self.p,saved,self.mapping(saved),old,confirm=True)
        self.assertFalse(old.exists())
        for mid in ('M01','M02'):workflow.update(self.p,mid,'approve','Explicit fictional reapproval')
        fresh=dict(self.docs[0][1],entity_identifier=f.new)
        a=f.grant(self.p,'M01',fresh);k,r,new_attachment=f.document(self.p,'M01',a,fresh,95)
        current=pm.preview(self.p);self.assertEqual(self.count(current),1)
        out=f.root/'current-export';pm.export(self.p,current,self.mapping(current),out,confirm=True)
        idx=json.loads((out/'source_index.json').read_bytes())
        self.assertEqual([e['sha256'] for e in idx['entries']],[digest(new_attachment)])
        audit=f.root/'office';office_export.export(self.p,audit,('excel',),ocr=False)
        from openpyxl import load_workbook
        wb=load_workbook(next(audit.glob('*.xlsx')),read_only=True)
        try:
            rows=list(wb['材料索引'].values)
            revoked=[row for row in rows if any(digest(d[-1]) in row for d in self.docs)]
            self.assertEqual(len(revoked),3)
            self.assertTrue(all('MATCH' not in row for row in revoked))
        finally:wb.close()
        self.assertFalse((self.p/'queueplan.db').exists())

if __name__=='__main__':unittest.main(verbosity=2)
