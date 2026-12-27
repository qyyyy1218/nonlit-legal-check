"""Explicit original PDF missing embedded identifier: real text parsing, no promotion."""
from datetime import datetime,timezone
from pathlib import Path
import tempfile,unittest
from lztcore import workflow,manual_public as mp,project_mapping as pm,intake
from pypdf import PdfWriter
from pypdf.generic import DictionaryObject,NameObject,DecodedStreamObject

def pdf(path,lines):
    writer=PdfWriter();page=writer.add_blank_page(width=450,height=300)
    font=DictionaryObject({NameObject('/Type'):NameObject('/Font'),NameObject('/Subtype'):NameObject('/Type1'),NameObject('/BaseFont'):NameObject('/Helvetica')})
    page[NameObject('/Resources')]=DictionaryObject({NameObject('/Font'):DictionaryObject({NameObject('/F1'):writer._add_object(font)})})
    stream=DecodedStreamObject();commands=['BT /F1 12 Tf 20 250 Td']
    for i,line in enumerate(lines):
        if i:commands.append('0 -20 Td')
        commands.append('('+line.replace('(','\\(').replace(')','\\)')+') Tj')
    commands.append('ET');stream.set_data(('\n'.join(commands)).encode('ascii'));page[NameObject('/Contents')]=writer._add_object(stream)
    writer.write(path);writer.close()

class OriginalCandidateTests(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory(prefix='orig-candidate-');self.addCleanup(self.t.cleanup);self.root=Path(self.t.name);self.project=self.root/'project'
        s=self.root/'subjects.csv';m=self.root/'matters.csv';workflow.csv_out(s,[workflow.SUBJECTS,['I01','issuer','Demo Co','','']]);workflow.csv_out(m,[workflow.MATTERS,['M01','I01','IPO','board','2024-01-01','2025-12-31','Synthetic only']]);workflow.initialize(self.project,s,m);workflow.update(self.project,'M01','approve','synthetic approval')
        self.expected=dict(official_host='bureau.example',official_url='https://bureau.example/public/synth.pdf',entity_identifier='DEMO-I01',identity_source='reviewed_project_record',category='Synthetic record',document_no='SYNTH-1',decision_date='2025-10-01',source_verification_note='Synthetic example.');self.bind=mp.prepare(self.project,'M01',self.expected,confirm=True,synthetic=True)['binding_id']
    def capture(self,lines,allow=False):
        path=self.root/'doc.pdf';pdf(path,lines)
        obs={k:self.expected[k] for k in ('official_url','entity_identifier','category','document_no','decision_date')};obs.update(name='Demo Co',date_basis='decision',publication_date='',captured_at=datetime.now(timezone.utc).isoformat(),declared_document_pages=1,prior_review=False,prior_reason='',files=[dict(path=str(path),kind='ORIGINAL_PDF',page_from=1,page_to=1)])
        return mp.capture(self.project,self.bind,obs,confirm=True,allow_missing_identifier=allow)
    def test_default_missing_code_still_refuses(self):
        c=self.capture(['SYNTH-1','Demo Co:'],False);self.assertFalse(c['can_register_candidate']);self.assertIn('ORIGINAL_TEXT_IDENTITY_OR_DOCUMENT_HINT_MISSING',c['flags'])
        with self.assertRaises(mp.Refused):mp.register(self.project,self.bind,c['capture_id'],confirm=True)
    def test_explicit_missing_code_candidate_registered_with_identity_unverified(self):
        c=self.capture(['SYNTH-1','Demo Co:'],True);self.assertTrue(c['can_register_candidate']);self.assertIn(mp.MISSING_IDENTIFIER_FLAG,c['flags']);result=mp.register(self.project,self.bind,c['capture_id'],confirm=True)
        self.assertEqual(result['new_registrations'],2);self.assertFalse(result['source_identity_verified_by_program']);self.assertFalse(result['verified']);d=pm.preview(self.project);files=[x for r in d['rows'] for x in r['evidence']];self.assertEqual(len(files),1);self.assertEqual(files[0]['source_metadata']['identity_evidence_state'],'EMBEDDED_USCC_NOT_FOUND_CANDIDATE_ONLY')
        out=self.root/'report';pm.export(self.project,d,{r['row_id']:(3,2) for r in d['rows']},out,confirm=True);import json
        record=json.loads((out/'source_index.json').read_bytes())['entries'][0];self.assertEqual(record['source_metadata']['declared_representation'],'ORIGINAL_PDF');self.assertFalse(record['source_metadata']['source_identity_verified_by_program'])
    def test_wrong_name_with_incidental_expected_mention_refused(self):
        c=self.capture(['SYNTH-1','Other Co:','Reference Demo Co'],True);self.assertFalse(c['can_register_candidate']);self.assertNotIn(mp.MISSING_IDENTIFIER_FLAG,c['flags'])
        with self.assertRaises(mp.Refused):mp.register(self.project,self.bind,c['capture_id'],confirm=True)
    def test_wrong_doc_with_incidental_expected_mention_refused(self):
        c=self.capture(['SYNTH-2','Demo Co:','Related SYNTH-1'],True);self.assertFalse(c['can_register_candidate']);self.assertNotIn(mp.MISSING_IDENTIFIER_FLAG,c['flags'])
    def test_other_identifier_like_text_refused(self):
        c=self.capture(['SYNTH-1','Demo Co:','91440300123456789X'],True);self.assertFalse(c['can_register_candidate']);self.assertNotIn(mp.MISSING_IDENTIFIER_FLAG,c['flags'])
    def test_hidden_tk_explicit_checkbox_candidate_path(self):
        import tkinter as tk
        from unittest.mock import patch
        from lztcore.manual_desktop import ManualWindow
        root=tk.Tk();root.withdraw();self.addCleanup(root.destroy);w=ManualWindow(root,self.project,'M01');w.window.withdraw()
        self.assertFalse(w.missing_identifier.get());w.binding.set(self.bind)
        path=self.root/'preview.pdf';pdf(path,['SYNTH-1','Demo Co:'])
        values={k:self.expected[k] for k in ('official_url','entity_identifier','category','document_no','decision_date')}
        values.update(name='Demo Co',publication_date='',captured_at=datetime.now(timezone.utc).isoformat(),declared_document_pages='1',prior_reason='')
        for k,v in values.items():w.observed[k].set(v)
        w.files=[dict(path=str(path),kind='ORIGINAL_PDF',page_from=1,page_to=1)];w.refresh_file_tree()
        w.missing_identifier.set(True);w.capture_consent.set(True);w.buttons['capture'].invoke();self.assertTrue(w.capture_id.get());self.assertFalse(w.missing_identifier.get());self.assertIn('身份待核',w.status.get())
        with patch('lztcore.manual_desktop.messagebox.askyesno',return_value=True):w.buttons['register'].invoke()
        self.assertEqual(len(workflow.snapshot(self.project)['M01']['evidence']),2);self.assertIn('身份待核',w.status.get())

    def test_default_complete_original_still_matches(self):
        c=self.capture(['SYNTH-1','Demo Co:','DEMO-I01'],False);self.assertTrue(c['can_register_candidate']);self.assertNotIn(mp.MISSING_IDENTIFIER_FLAG,c['flags']);self.assertFalse(c['verified'])

if __name__=='__main__':unittest.main(verbosity=2)
