"""Combined R48/R51 verification; source declaration may not become a match."""
import copy,hashlib,json,os,unittest
from pathlib import Path
from unittest.mock import patch
from lztcore import manual_public as mp,project_mapping as pm,wide,layout,history_export
import test_original_candidate as fixture

STATE='EMBEDDED_USCC_NOT_FOUND_CANDIDATE_ONLY'
def h(path):return hashlib.sha256(path.read_bytes()).hexdigest()
class OriginalCandidateIntegration(unittest.TestCase):
    def setUp(self):
        self.f=fixture.OriginalCandidateTests();self.f.setUp();self.addCleanup(self.f.doCleanups)
        self.p=self.f.project;self.root=self.f.root
        self.cap=self.f.capture(['SYNTH-1','Demo Co:'],True)
        self.assertIn(mp.MISSING_IDENTIFIER_FLAG,self.cap['flags'])
        self.assertTrue(self.cap['can_register_candidate'])
        mp.register(self.p,self.f.bind,self.cap['capture_id'],confirm=True)
        self.preview=pm.preview(self.p)
        self.maps={r['row_id']:(3,2) for r in self.preview['rows']}
    def check(self,out):
        l=json.loads((out/'ledger.json').read_bytes());idx=json.loads((out/'source_index.json').read_bytes());a=json.loads((out/'project-mapping.json').read_bytes())
        self.assertTrue(all(not r['verified'] and r['status'] in ('pending','partial','blocked') for r in l['records']))
        self.assertEqual(len(idx['entries']),1);e=idx['entries'][0]
        sm=e['source_metadata'];self.assertEqual(sm['identity_evidence_state'],STATE)
        self.assertEqual(sm['declared_representation'],'ORIGINAL_PDF')
        self.assertFalse(sm['source_identity_verified_by_program']);self.assertFalse(sm['official_origin_bytes_verified']);self.assertFalse(sm['full_site_coverage'])
        rows=[r for r in l['records'] if r['evidence']];self.assertEqual(rows[0]['evidence'][0]['source_metadata'],sm)
        self.assertEqual(a['confirmed_mapping'][rows[0]['id']]['evidence_sources'][0],sm)
        self.assertEqual(layout.check_tree(out,[e['path']],h(out/'manifest.json'))['files'],1)
        self.assertEqual(h(out/e['path']),e['sha256'])
        return e
    def test_candidate_state_retained_across_full_and_fast_checks(self):
        calls=[];real=mp.checked
        def wrapped(*a,**kw):
            calls.append(kw.get('reinspect',True));return real(*a,**kw)
        out=self.root/'generic'
        with patch.object(mp,'checked',side_effect=wrapped):
            pm.export(self.p,self.preview,self.maps,out,confirm=True)
        self.assertEqual(calls,[True,False,False]);e=self.check(out)
        bad=copy.deepcopy(e);bad['source_metadata']['identity_evidence_state']='MATCH'
        with self.assertRaises(ValueError):wide.source_metadata(bad)
    def test_rehashed_candidate_manifest_cannot_upgrade_identity_after_full_reinspection(self):
        manifest=self.p/'_manual_public_candidates'/('bind-'+self.f.bind)/('capture-'+self.cap['capture_id'])/('review-'+self.cap['capture_id']+'.json')
        original=h(manifest);db=h(self.p/'workflow.db');real=wide.export
        def mutate(*a,**kw):
            result=real(*a,**kw);data=json.loads(manifest.read_bytes())
            # Forge a complete identity observation without touching registered bytes or receipt.
            data.pop('allow_missing_embedded_uscc_candidate')
            data['files'][0]['inspection']['embedded_text_presence_hints']['entity_identifier']=True
            data['flags'].remove(mp.MISSING_IDENTIFIER_FLAG)
            manifest.write_text(json.dumps(data,ensure_ascii=False),encoding='utf8')
            self.assertNotEqual(h(manifest),original)
            checked=mp.checked(self.p,self.f.bind,self.cap['capture_id'],reinspect=False)
            self.assertNotIn(mp.MISSING_IDENTIFIER_FLAG,checked[3]['flags'])
            return result
        out=self.root/'no-upgrade'
        with patch.object(wide,'export',side_effect=mutate):
            with self.assertRaisesRegex(ValueError,'PROJECT_OR_EVIDENCE_CHANGED'):
                pm.export(self.p,self.preview,self.maps,out,confirm=True)
        self.assertFalse(out.exists());self.assertEqual(h(self.p/'workflow.db'),db)
    @unittest.skipUnless(os.environ.get('LZT_R47_HISTORICAL_TEST_TEMPLATE'),'approved blank template required')
    def test_pinned_historical_original_candidate_label_no_match(self):
        from openpyxl import load_workbook
        template=Path(os.environ['LZT_R47_HISTORICAL_TEST_TEMPLATE']);self.assertEqual(h(template),history_export.PIN)
        out=self.root/'historical';pm.export(self.p,self.preview,self.maps,out,historical=template,confirm=True)
        e=self.check(out);wb=load_workbook(out/'wide.xlsx')
        links=[c for ws in wb for row in ws.iter_rows() for c in row if c.hyperlink]
        self.assertEqual(len(links),1);self.assertIn('ORIGINAL_PDF',links[0].value);self.assertIn('身份待核',links[0].value)
        self.assertNotIn('MATCH',links[0].value);self.assertEqual(links[0].hyperlink.target,e['path'])
        self.assertEqual(sum(len(ws.merged_cells.ranges) for ws in wb),44);wb.close()
if __name__=='__main__':unittest.main(verbosity=2)
