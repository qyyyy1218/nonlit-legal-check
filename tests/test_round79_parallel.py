"""Per-preview bounded independent manual parser window: synthetic tests only."""
from pathlib import Path
from datetime import datetime,timezone
from unittest.mock import patch
from collections import Counter
import hashlib, json, os, tempfile, threading, unittest
from test_original_candidate import pdf
from lztcore import workflow,manual_public as mp,project_mapping as pm
H=lambda p:hashlib.sha256(Path(p).read_bytes()).hexdigest()
class ParallelWindowTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='r79-parallel-');self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name);self.p=self.root/'project'
        s=self.root/'subjects.csv';m=self.root/'matters.csv';workflow.csv_out(s,[workflow.SUBJECTS,['I01','issuer','Demo Co','','']]);workflow.csv_out(m,[workflow.MATTERS,['M01','I01','IPO','board','2024-01-01','2025-12-31','Synthetic only']]);workflow.initialize(self.p,s,m);workflow.update(self.p,'M01','approve','synthetic approval')
        self.keys=[]
        for i in range(3):
            ex=dict(official_host='bureau.example',official_url=f'https://bureau.example/public/synth{i}.pdf',entity_identifier='DEMO-I01',identity_source='reviewed_project_record',category='Synthetic record',document_no=f'SYNTH-{i}',decision_date='2025-10-01',source_verification_note='Synthetic independent expected');b=mp.prepare(self.p,'M01',ex,confirm=True,synthetic=True)['binding_id']
            fp=self.root/f'doc{i}.pdf';pdf(fp,['Subject Name: Demo Co','Entity Identifier: DEMO-I01',f'Document No: SYNTH-{i}','Category: Synthetic record','Decision Date: 2025-10-01']);obs={k:ex[k] for k in ('official_url','entity_identifier','category','document_no','decision_date')};obs.update(name='Demo Co',date_basis='decision',publication_date='',captured_at=datetime.now(timezone.utc).isoformat(),declared_document_pages=1,prior_review=False,prior_reason='',files=[dict(path=str(fp),kind='ORIGINAL_PDF',page_from=1,page_to=1)])
            c=mp.capture(self.p,b,obs,confirm=True)['capture_id'];mp.register(self.p,b,c,confirm=True);self.keys.append((b,c))
    def mapping(self,d):return {r['row_id']:(1,1) for r in d['rows']}
    def test_parallel_exact_result_and_fresh_hash_each_capture(self):
        db=H(self.p/'workflow.db');real=mp.checked;lock=threading.Lock();active=0;peak=0;calls=Counter()
        def count(*a,**k):
            nonlocal active,peak
            full=k.get('reinspect',True)
            with lock:
                calls[(a[1:3],full)]+=1
                if full:active+=1;peak=max(peak,active)
            try:return real(*a,**k)
            finally:
                if full:
                    with lock:active-=1
        with patch.object(pm,'manual_keys',return_value=()):serial=pm.preview(self.p)
        with patch.object(mp,'checked',side_effect=count):parallel=pm.preview(self.p)
        self.assertEqual(serial,parallel);self.assertEqual(sum(len(r['evidence']) for r in parallel['rows']),3);self.assertGreaterEqual(peak,2);self.assertLessEqual(peak,pm.MANUAL_CHECK_WORKERS)
        self.assertTrue(all(calls[(key,True)]==1 and calls[(key,False)]==1 for key in self.keys),calls);self.assertEqual(H(self.p/'workflow.db'),db)
    def test_same_size_same_mtime_mutation_after_worker_full_inspection(self):
        db=H(self.p/'workflow.db');saved=pm.preview(self.p);real=mp.checked;target=self.keys[0];changed=False;lock=threading.Lock()
        def tamper(*a,**k):
            nonlocal changed
            result=real(*a,**k)
            if a[1:3]==target and k.get('reinspect',True):
                with lock:
                    if not changed:
                        f=result[4][1];st=f.stat();raw=f.read_bytes();new=bytearray(raw);new[-20]^=1;f.write_bytes(new);os.utime(f,ns=(st.st_atime_ns,st.st_mtime_ns));assert f.stat().st_size==st.st_size and f.stat().st_mtime_ns==st.st_mtime_ns;changed=True
            return result
        with patch.object(mp,'checked',side_effect=tamper):changed_preview=pm.preview(self.p)
        self.assertTrue(changed);self.assertEqual(sum(len(r['evidence']) for r in changed_preview['rows']),2)
        with self.assertRaises(ValueError):pm.export(self.p,saved,self.mapping(saved),self.root/'out',confirm=True)
        self.assertFalse((self.root/'out').exists());self.assertEqual(H(self.p/'workflow.db'),db)
    def test_mutated_expected_manifest_after_worker_reinspection_not_admitted(self):
        real=mp.checked;target=self.keys[0];db=H(self.p/'workflow.db');changed=False;lock=threading.Lock()
        def tamper(*a,**k):
            nonlocal changed
            result=real(*a,**k)
            if a[1:3]==target and k.get('reinspect',True):
                with lock:
                    if not changed:
                        manifest=result[4][0];expected=manifest.parent.parent/'expected.json';ex=json.loads(expected.read_bytes());d=json.loads(manifest.read_bytes());newurl='https://bureau.example/changed/synth.pdf';ex['official_url']=newurl;expected.write_text(json.dumps(ex,ensure_ascii=False),encoding='utf8');d['expected_sha256']=H(expected);d['observed']['official_url']=newurl;manifest.write_text(json.dumps(d,ensure_ascii=False),encoding='utf8');changed=True
            return result
        with patch.object(mp,'checked',side_effect=tamper):view=pm.preview(self.p)
        self.assertTrue(changed);self.assertEqual(sum(len(r['evidence']) for r in view['rows']),2);self.assertEqual(H(self.p/'workflow.db'),db)
    def test_approval_changed_after_parallel_worker_stops_whole_preview(self):
        real=mp.checked;target=self.keys[0];changed=False;lock=threading.Lock()
        def revoke(*a,**k):
            nonlocal changed
            result=real(*a,**k)
            if a[1:3]==target and k.get('reinspect',True):
                with lock:
                    if not changed:workflow.update(self.p,'M01','pause','synthetic revoke');changed=True
            return result
        with patch.object(mp,'checked',side_effect=revoke):
            with self.assertRaisesRegex(ValueError,'PROJECT_CHANGED'):pm.preview(self.p)
        self.assertTrue(changed)
if __name__=='__main__':unittest.main(verbosity=2)
