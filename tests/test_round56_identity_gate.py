"""Round55 actual reproduced identity bypasses; no source/client records."""
from pathlib import Path
from datetime import datetime,timezone
import hashlib,json,tempfile,unittest,zipfile
from lztcore import workflow,manual_public as mp,technical_review as tech,project_mapping as pm,office_export,mcp_adapter
from test_original_candidate import pdf
from openpyxl import load_workbook

H=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
class IdentityGateTests(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory(prefix='r56-identity-');self.addCleanup(self.t.cleanup);self.root=Path(self.t.name);self.p=self.root/'project'
        s=self.root/'subjects.csv';m=self.root/'matters.csv';workflow.csv_out(s,[workflow.SUBJECTS,['I01','issuer','Demo Co','','']]);workflow.csv_out(m,[workflow.MATTERS,['M01','I01','IPO','board','2024-01-01','2025-12-31','Synthetic only']]);workflow.initialize(self.p,s,m);workflow.update(self.p,'M01','approve','synthetic')
        self.ex=dict(official_host='bureau.example',official_url='https://bureau.example/public/synth.pdf',entity_identifier='DEMO-I01',identity_source='reviewed_project_record',category='Synthetic record',document_no='SYNTH-1',decision_date='2025-10-01',source_verification_note='Synthetic independent expected');self.bind=mp.prepare(self.p,'M01',self.ex,confirm=True,synthetic=True)['binding_id']
    def capture(self,files,allow=True):
        selected=[]
        for i,(kind,lines) in enumerate(files):
            path=self.root/f'{len(list(self.root.glob("*.pdf")))}-{i}.pdf';pdf(path,lines);selected.append(dict(path=str(path),kind=kind,page_from=1,page_to=1))
        obs={k:self.ex[k] for k in ('official_url','entity_identifier','category','document_no','decision_date')};obs.update(name='Demo Co',date_basis='decision',publication_date='',captured_at=datetime.now(timezone.utc).isoformat(),declared_document_pages=1,prior_review=False,prior_reason='',files=selected)
        return mp.capture(self.p,self.bind,obs,confirm=True,allow_missing_identifier=allow)
    def support_repro(self):
        cap=self.capture([('ORIGINAL_PDF',['SYNTH-1','Demo Co']),('OTHER_PUBLIC_SUPPORT',['Subject Name: Demo Co','Entity Identifier: DEMO-I01','Document No: SYNTH-1','Category: Synthetic record','Decision Date: 2025-10-01'])]);self.assertTrue(cap['can_register_candidate']);self.assertIn(mp.MISSING_IDENTIFIER_FLAG,cap['flags']);mp.register(self.p,self.bind,cap['capture_id'],confirm=True);return cap
    def test_support_only_id_never_upgrades_original_and_office(self):
        cap=self.support_repro();before=H(self.p/'workflow.db');rep=tech.review_manual(self.p,self.bind,cap['capture_id'],ocr=False,timeout=15)
        checks={x['field']:x for x in rep['documents'][0]['checks']};self.assertTrue(rep['original_identity_pending']);self.assertEqual(checks['entity_identifier']['status'],'UNKNOWN');self.assertEqual(checks['entity_identifier']['reason'],'SUPPORTING_ID_NOT_ORIGINAL_ID');self.assertEqual(checks['entity_identifier']['citations'][0]['file_id'],'F02');self.assertEqual(checks['subject_identity_technical']['status'],'UNKNOWN');self.assertFalse(rep['verified']);self.assertFalse(rep['all_mechanical_checks_reconciled']);self.assertTrue(any(t['field']=='entity_identifier' for t in rep['human_todos']));self.assertTrue(any(t['field']=='original_identity_pending' for t in rep['human_todos']))
        d=pm.preview(self.p);self.assertEqual([e['source_metadata'].get('identity_evidence_state') for row in d['rows'] for e in row['evidence'] if e['source_metadata']['declared_representation']=='ORIGINAL_PDF'],['EMBEDDED_USCC_NOT_FOUND_CANDIDATE_ONLY'])
        out=self.root/'report';office_export.export(self.p,out,('word','excel'));self.assertEqual(H(self.p/'workflow.db'),before)
        snap=json.loads((out/'technical-live-report.json').read_bytes());self.assertTrue(any(t['field']=='entity_identifier' and '旁证' in t['reason'] for t in snap['grouped_human_todos']));self.assertTrue(any(t['field']=='original_identity_pending' for t in snap['grouped_human_todos']))
        wb=load_workbook(out/office_export.EXCEL_NAME);actions=' '.join(str(c.value) for row in wb['下一步待办'] for c in row if c.value);checks_text=' '.join(str(c.value) for row in wb['技术字段核验'] for c in row if c.value);wb.close();self.assertIn('原PDF身份待核',actions);self.assertIn('旁证匹配统一代码',checks_text)
        with zipfile.ZipFile(out/office_export.WORD_NAME) as z:word=z.read('word/document.xml').decode('utf8');self.assertIn('原PDF统一代码身份待核',word);self.assertIn('旁证匹配统一代码',word)
    def test_direct_selected_support_cannot_claim_original_identity(self):
        cap=self.support_repro();_,_,t,data,paths,_=mp.checked(self.p,self.bind,cap['capture_id']);form=self.p/'expected-technical.json'
        form.write_text(json.dumps(dict(matter_id='M01',review_revision=t['revision'],identity_source='reviewed_project_record',entity_identifier='DEMO-I01',category='Synthetic record',document_no='SYNTH-1',decision_date='2025-10-01',kind='ORIGINAL_PDF',declared_document_pages=1,synthetic=True)),encoding='utf8')
        support=next(p for p,f in zip(paths[1:],data['files']) if f['kind']=='OTHER_PUBLIC_SUPPORT');rep=tech.review_ledger(self.p,'M01',[support],form,ocr=False,timeout=15);self.assertTrue(rep['original_identity_pending']);self.assertEqual(rep['files'][0]['kind_declared'],'OTHER_PUBLIC_SUPPORT');checks={c['field']:c for c in rep['documents'][0]['checks']};self.assertNotEqual(checks['entity_identifier']['status'],'MATCH');self.assertNotEqual(checks['subject_identity_technical']['status'],'MATCH')
    def test_punctuated_wrong_code_and_english_labels_refuse(self):
        for lines in (['SYNTH-1','Demo Co','USCC: 91440300-123456789X'],['SYNTH-1','Demo Co','Unified Social Credit Code: 91440300.123456789X'],['SYNTH-1','Demo Co','91440300 123456789X'],['SYNTH-1','Demo Co','USCC:'],['SYNTH-1','Demo Co','91440300','123456789X']):
            with self.subTest(lines=lines):
                cap=self.capture([('ORIGINAL_PDF',lines)]);self.assertFalse(cap['can_register_candidate']);self.assertNotIn(mp.MISSING_IDENTIFIER_FLAG,cap['flags'])
                with self.assertRaises(mp.Refused):mp.register(self.p,self.bind,cap['capture_id'],confirm=True)
    def test_conflicting_english_name_and_doc_labels_refuse(self):
        for lines in (['SYNTH-1:','Demo Co:','Subject Name: Bad Co','Document No: Wrong'],['SYNTH-1','Demo Co','Subject Name Bad Co'],['SYNTH-1','Demo Co','Document No.','WRONG']):
            with self.subTest(lines=lines):
                cap=self.capture([('ORIGINAL_PDF',lines)]);self.assertFalse(cap['can_register_candidate']);self.assertNotIn(mp.MISSING_IDENTIFIER_FLAG,cap['flags'])
    def test_distinct_long_project_number_is_not_18_digit_uscc(self):
        cap=self.capture([('ORIGINAL_PDF',['SYNTH-1','Demo Co','PROJECT: 1111-222222-33-44-555555'])]);self.assertTrue(cap['can_register_candidate']);self.assertIn(mp.MISSING_IDENTIFIER_FLAG,cap['flags'])
    def test_strict_actual_original_technical_match_preserved(self):
        cap=self.capture([('ORIGINAL_PDF',['Subject Name: Demo Co','Entity Identifier: DEMO-I01','Document No: SYNTH-1','Category: Synthetic record','Decision Date: 2025-10-01'])],False);self.assertTrue(cap['can_register_candidate']);self.assertNotIn(mp.MISSING_IDENTIFIER_FLAG,cap['flags']);mp.register(self.p,self.bind,cap['capture_id'],confirm=True);rep=tech.review_manual(self.p,self.bind,cap['capture_id'],ocr=False,timeout=15);checks={c['field']:c for c in rep['documents'][0]['checks']};self.assertEqual(checks['entity_identifier']['status'],'MATCH');self.assertEqual(checks['subject_identity_technical']['status'],'MATCH');self.assertFalse(rep['original_identity_pending']);self.assertFalse(rep['verified'])

if __name__=='__main__':unittest.main(verbosity=2)
