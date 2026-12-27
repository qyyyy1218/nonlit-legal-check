"""Synthetic, local-only integration of scoped-zero with ordinary review gates."""
import copy,hashlib,json,os,subprocess,sys,tempfile,time,unittest
from pathlib import Path
from unittest.mock import patch
from lztcore import workflow,proof,scoped_zero as sz,project_mapping as pm,wide,layout,technical_review as tr,office_export
import test_public_zero as fixture
from PIL import Image,ImageDraw
from reportlab.pdfgen import canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont

BASE=Path(__file__).resolve().parent.parent
def h(path):return hashlib.sha256(path.read_bytes()).hexdigest()
class ScopedZeroIsolation(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='scoped-zero-synthetic-');self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.p=self.root/'project'
        f=fixture.Tests();f.setUp();self.name=f.name;self.status=copy.deepcopy(f.s)
        # Deliberately impossible real entity classification: all-zero body/checksum, fixture only.
        self.code="0"*18;proof.check_identifier(self.code,'xyfw.fgw.sh.gov.cn')
        self.status['sample_uscc']=self.code
        subjects=self.root/'subjects.csv';matters=self.root/'matters.csv'
        workflow.csv_out(subjects,[workflow.SUBJECTS,['I01','issuer',self.name,'','']])
        workflow.csv_out(matters,[workflow.MATTERS,['M01','I01','IPO','board','2024-01-01','2025-12-31',sz.CATEGORY],
                         ['M02','I01','IPO','board','2024-01-01','2025-12-31','Synthetic separate task']])
        workflow.initialize(self.p,subjects,matters);workflow.update(self.p,'M01','approve','synthetic review')
        self.cli('queue','add',self.p,'M01','demo')
        self.pdf=self.root/'fixture.pdf';pdfmetrics.registerFont(UnicodeCIDFont('STSong-Light'))
        c=canvas.Canvas(str(self.pdf),pagesize=(1100,800));c.setFont('STSong-Light',12)
        c.drawString(30,750,'SYNTHETIC LOCAL TEST - NOT AN OFFICIAL RECORD')
        for n,line in enumerate(f.text.splitlines()):c.drawString(30,720-30*n,line)
        c.showPage();c.setFont('STSong-Light',12);c.drawString(30,700,'SYNTHETIC TEST FOOTER');c.save()
        self.png=self.root/'fixture.png';im=Image.new('RGB',(600,150),'orange');ImageDraw.Draw(im).text((20,30),'SYNTHETIC LOCAL TEST - NOT AN OFFICIAL RECORD',fill='black');im.save(self.png)
        self.status['evidence']=[dict(path=x.name,sha256=h(x),bytes=x.stat().st_size) for x in (self.pdf,self.png)]
        status_path=self.root/'status.json';status_path.write_text(json.dumps(self.status,ensure_ascii=False),encoding='utf8')
        self.before={n:h(self.p/n) for n in ('workflow.db','queueplan.db')}
        response=self.cli('public-zero',self.p,'M01',status_path,self.pdf,self.png,self.code,self.status['sample_identity_source'],'--confirm')
        self.assertFalse(response['verified']);self.assertIsNone(response['legal_conclusion'])
        self.run=response['run'];self.folder=self.p/sz.DIR/('obs-'+self.run)
        self.assert_unchanged()
    def cli(self,*args,rc=0):
        r=subprocess.run([sys.executable,'-B','-X','utf8','-m','lztcore',*map(str,args)],cwd=BASE,capture_output=True,encoding='utf8',timeout=60)
        self.assertEqual(r.returncode,rc,(r.stdout,r.stderr));return json.loads(r.stdout)
    def assert_unchanged(self):
        self.assertEqual({n:h(self.p/n) for n in self.before},self.before)
        t=workflow.snapshot(self.p)['M01'];self.assertEqual(t['status'],'approved');self.assertEqual(t['evidence'],[])
    def preview_map(self):
        d=pm.preview(self.p);obs=[r for r in d['rows'] if r['scope']=='scoped_public_zero_observation_unregistered']
        self.assertEqual(len(obs),1);self.assertEqual(len(obs[0]['evidence']),2)
        normal=[r for r in d['rows'] if r is not obs[0]]
        self.assertTrue(all(not r['evidence'] for r in normal))
        maps={r['row_id']:(3,3) if r is obs[0] else (1,1) for r in d['rows']}
        return d,maps,obs[0]
    def test_unregistered_scope_never_promotes_queue_ordinary_review_or_office(self):
        d,maps,obs=self.preview_map()
        review=tr.review_ledger(self.p,'M01',[self.folder/'source'/'result-print.pdf'])
        self.assertGreater(review['technical_counts']['FAIL'],0);self.assertEqual(review['documents'],[])
        self.assertFalse(review['verified']);self.assertIsNone(review['legal_conclusion'])
        off=office_export.export(self.p,self.root/'office',['excel'])
        self.assertFalse(off['verified']);self.assertEqual(off['summary']['registrations'],0);self.assertEqual(off['summary']['mechanical_reviewed_groups'],0)
        self.assertEqual(off['summary']['manual_documents'],0)
        bad=maps.copy();bad[obs['row_id']]=(1,1)
        out=self.root/'wrong-group'
        with self.assertRaisesRegex(ValueError,'SCOPED_ZERO_CREDIT_GROUP_REQUIRED'):
            pm.export(self.p,d,bad,out,confirm=True)
        self.assertFalse(out.exists())
        out=self.root/'correct';pm.export(self.p,d,maps,out,confirm=True)
        ledger=json.loads((out/'ledger.json').read_bytes());idx=json.loads((out/'source_index.json').read_bytes())
        row=next(r for r in ledger['records'] if r['id']==obs['row_id'])
        self.assertEqual(row['status'],'partial');self.assertFalse(row['verified']);self.assertFalse(row['result'])
        self.assertEqual({e['source_metadata']['binding_kind'] for e in idx['entries']},{'SCOPED_PUBLIC_ZERO'})
        self.assertTrue(all(e['source_metadata']['historical_clearance'] is False and e['source_metadata']['date_filter'] is None for e in idx['entries']))
        self.assertEqual(layout.check_tree(out,[e['path'] for e in idx['entries']],h(out/'manifest.json'))['files'],2)
        self.assert_unchanged()
    def test_final_fast_scope_receipt_change_fails_closed(self):
        d,maps,_=self.preview_map();receipt=self.folder/'selection.json';old=h(receipt);real=wide.export
        def mutate(*a,**kw):
            result=real(*a,**kw)
            data=json.loads(receipt.read_bytes());data['attested']['screen_visual_verified']=False
            data['attested_sha256']=hashlib.sha256(json.dumps(data['attested'],ensure_ascii=False,sort_keys=True).encode()).hexdigest()
            receipt.write_text(json.dumps(data,ensure_ascii=False),encoding='utf8')
            self.assertNotEqual(old,h(receipt))
            # Fast scope check may read this local receipt, but saved exact selection hash differs.
            sz.checked(self.p,self.run,reinspect=False)
            return result
        out=self.root/'no-tampered'
        with patch.object(wide,'export',side_effect=mutate):
            with self.assertRaisesRegex(ValueError,'PROJECT_OR_EVIDENCE_CHANGED'):
                pm.export(self.p,d,maps,out,confirm=True)
        self.assertFalse(out.exists());self.assert_unchanged()
if __name__=='__main__':unittest.main(verbosity=2)
