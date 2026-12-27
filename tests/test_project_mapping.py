"""Local synthetic end-to-end project->four-sheet mapping tests."""
from pathlib import Path
from datetime import datetime, timezone
import copy,hashlib,json,os,sqlite3,shutil,subprocess,sys,tempfile,unittest
from unittest.mock import patch
from contextlib import closing
from lztcore import workflow,manual_public as mp,project_mapping as pm,wide,layout
from lztcore.project_mapping_ui import MappingWindow
from PIL import Image

BASE=Path(__file__).resolve().parent.parent

def H(p):return hashlib.sha256(p.read_bytes()).hexdigest()

class MappingTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='mapping-');self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)
        s=self.root/'subjects.csv';m=self.root/'matters.csv';self.p=self.root/'project'
        workflow.csv_out(s,[workflow.SUBJECTS,['I01','issuer','Fictional Company','',''],['S01','subsidiary','Fictional Subsidiary','I01','100']])
        workflow.csv_out(m,[workflow.MATTERS,['M01','I01','IPO','board','2024-01-01','2025-12-31','Synthetic penalty'],['M02','S01','IPO','board','2024-01-01','2025-12-31','Synthetic permit']])
        workflow.initialize(self.p,s,m);workflow.update(self.p,'M01','approve','synthetic approved');self.run_cli('queue','add',self.p,'M01','demo')
        self.expected=dict(official_host='bureau.example',official_url='https://bureau.example/public/synth.pdf',entity_identifier='DEMO-I01',identity_source='reviewed_project_record',category='Synthetic penalty',document_no='SYNTH-1',decision_date='2025-10-01',source_verification_note='SYNTHETIC example only')
    def run_cli(self,*args,rc=0):
        r=subprocess.run([sys.executable,'-B','-X','utf8','-m','lztcore',*map(str,args)],cwd=BASE,capture_output=True,encoding='utf8',timeout=45)
        self.assertEqual(r.returncode,rc,(args,r.stdout,r.stderr));return json.loads(r.stdout)
    def capture(self):
        b=mp.prepare(self.p,'M01',self.expected,confirm=True,synthetic=True)['binding_id']
        png=self.root/'capture.PNG';Image.new('RGB',(10,10),'orange').save(png)
        obs={k:self.expected[k] for k in ('official_url','entity_identifier','category','document_no','decision_date')}
        obs.update(name='Fictional Company',date_basis='decision',publication_date='',captured_at=datetime.now(timezone.utc).isoformat(),declared_document_pages=1,prior_review=False,prior_reason='',files=[dict(path=str(png),kind='HOSTED_RENDER_SCREENSHOT',page_from=1,page_to=1)])
        run=mp.capture(self.p,b,obs,confirm=True)['capture_id'];mp.register(self.p,b,run,confirm=True)
        return b,run
    def mapping(self,d):return {r['row_id']:(3,4) if r['scope']=='single_document_not_full_site' else (1,1) for r in d['rows']}
    def test_cli_current_approved_registration_and_unbound_excluded(self):
        self.capture();other=self.root/'unbound.pdf';other.write_bytes(b'not an original');workflow.update(self.p,'M01','evidence','unbound synthetic',other)
        before=H(self.p/'workflow.db');prev=self.root/'preview.json';self.run_cli('project-map','preview',self.p,prev)
        data=pm.read_preview(prev);rows=data['rows'];self.assertEqual(sum(len(x['evidence']) for x in rows),1)
        self.assertEqual(sum(len(x['excluded']) for x in rows),2) # manifest and unbound
        self.assertTrue(any(r['approval']=='pending' for r in rows))
        out=self.root/'report';maps=sum((['--map',f'{k}:{v[0]}:{v[1]}'] for k,v in self.mapping(data).items()),[])
        self.run_cli('project-map','export',self.p,prev,out,*maps,'--confirm')
        ledger=json.loads((out/'ledger.json').read_bytes());idx=json.loads((out/'source_index.json').read_bytes());audit=json.loads((out/'project-mapping.json').read_bytes())
        self.assertTrue(all(not r['verified'] and r['status'] in ('pending','partial','blocked') for r in ledger['records']))
        self.assertEqual(len(idx['entries']),1);self.assertEqual(idx['schema_version'],2);e=idx['entries'][0];self.assertEqual(e['origin'],'synthetic');
        sm=e['source_metadata'];self.assertEqual(sm['declared_representation'],'HOSTED_RENDER_SCREENSHOT');self.assertEqual(sm['representation_basis'],'OPERATOR_DECLARED_MANIFEST');self.assertEqual((sm['page_from'],sm['page_to'],sm['document_pages_declared']),(1,1,1));self.assertEqual(sm['metadata_state'],'SYNTHETIC_SOURCE');self.assertFalse(sm['official_origin_bytes_verified']);self.assertFalse(sm['full_site_coverage']);self.assertIsNone(e['source_url']);self.assertEqual(H(out/e['path']),e['sha256'])
        self.assertEqual(set(audit['confirmed_mapping']),{r['id'] for r in ledger['records']});self.assertEqual(H(self.p/'workflow.db'),before)
        links=[x['path'] for x in idx['entries']];self.assertEqual(layout.check_tree(out,links,H(out/'manifest.json'))['files'],1)
        # Mapping tampered even with recomputed manifest digest must be rejected.
        au=next(iter(audit['confirmed_mapping'].values()));au['sheet']=4 if au['sheet']!=4 else 1
        (out/'project-mapping.json').write_text(json.dumps(audit),encoding='utf8');manifest=json.loads((out/'manifest.json').read_bytes());manifest['sha256']['project-mapping.json']=H(out/'project-mapping.json');(out/'manifest.json').write_text(json.dumps(manifest),encoding='utf8')
        with self.assertRaises(Exception):layout.check_tree(out,links,H(out/'manifest.json'))
    def test_confirmation_and_changed_source_refuse(self):
        b,c=self.capture();d=pm.preview(self.p);mapping=self.mapping(d);out=self.root/'out'
        with self.assertRaises(ValueError):pm.export(self.p,d,mapping,out,confirm=False)
        short=dict(mapping);short.pop(next(iter(short)))
        with self.assertRaises(ValueError):pm.export(self.p,d,short,out,confirm=True)
        self.assertFalse(out.exists())
        # same approved row but new ledger revision is stale.
        workflow.update(self.p,'M01','pause','test restate');workflow.update(self.p,'M01','approve','new approval')
        with self.assertRaises(ValueError):pm.export(self.p,d,mapping,out,confirm=True)
        self.assertFalse(out.exists());after=pm.preview(self.p);self.assertEqual(sum(len(r['evidence']) for r in after['rows']),0)
        self.assertGreaterEqual(sum(len(r['excluded']) for r in after['rows']),2)
    def test_cross_project_queue_and_preview_refused(self):
        d=pm.preview(self.p);other=self.root/'OtherProject';workflow.initialize(other,self.root/'subjects.csv',self.root/'matters.csv');workflow.update(other,'M01','approve','synthetic approved')
        with self.assertRaises(ValueError):pm.export(other,d,self.mapping(d),self.root/'out',confirm=True)
        shutil.copyfile(self.p/'queueplan.db',other/'queueplan.db')
        with self.assertRaises(ValueError):pm.preview(other)
    def test_tampered_and_duplicate_registration_never_archives(self):
        b,c=self.capture();d=pm.preview(self.p);r=next(r for r in d['rows'] if r['evidence']);file=self.p/r['evidence'][0]['path'];file.write_bytes(b'tampered')
        with self.assertRaises(ValueError):pm.export(self.p,d,self.mapping(d),self.root/'out',confirm=True)
        changed=pm.preview(self.p);self.assertEqual(sum(len(r['evidence']) for r in changed['rows']),0)
        self.assertGreaterEqual(sum(len(r['excluded']) for r in changed['rows']),2)
        # Deliberate duplicate entry in local DB must not duplicate an output attachment.
        with closing(sqlite3.connect(self.p/'workflow.db')) as conn, conn:
            raw=conn.execute('SELECT body FROM tasks WHERE id=?',('M01',)).fetchone()[0];task=json.loads(raw);task['evidence'].append(copy.deepcopy(task['evidence'][0]));conn.execute('UPDATE tasks SET body=? WHERE id=?',(json.dumps(task),'M01'))
        dupe=pm.preview(self.p);self.assertTrue(any(e['reason']=='DUPLICATE_REGISTRATION' for r in dupe['rows'] for e in r['excluded']))

    def test_local_db_malformed_period_refuses_preview(self):
        with closing(sqlite3.connect(self.p/'workflow.db')) as conn,conn:
            raw=conn.execute('SELECT body FROM tasks WHERE id=?',('M01',)).fetchone()[0];t=json.loads(raw);t['matter']['start_date']='2025-99-01';conn.execute('UPDATE tasks SET body=? WHERE id=?',(json.dumps(t),'M01'))
        with self.assertRaises(ValueError):pm.preview(self.p)

    def test_multi_role_same_subject_separate_rows_no_conflict(self):
        with closing(sqlite3.connect(self.p/'workflow.db')) as conn,conn:
            raw=conn.execute('SELECT body FROM tasks WHERE id=?',('M01',)).fetchone()[0];t=json.loads(raw);t['subject']['role']='director';t['subject']['parent_id']='I01';t['matter']['matter_id']='M03';t['matter']['matter']='Synthetic director verification';t['status']='pending';t['history']=[];t['evidence']=[]
            conn.execute('INSERT INTO tasks VALUES (?,?)',('M03',json.dumps(t)))
        d=pm.preview(self.p);rows=[r for r in d['rows'] if r['subject_id']=='I01'];self.assertEqual({r['role'] for r in rows},{'issuer','director'});self.assertEqual(len({r['revision'] for r in rows}),2)
        out=self.root/'multi-role';pm.export(self.p,d,self.mapping(d),out,confirm=True);self.assertEqual(len(json.loads((out/'ledger.json').read_bytes())['records']),len(d['rows']))
    def test_conflicting_names_for_same_subject_id_refused(self):
        with closing(sqlite3.connect(self.p/'workflow.db')) as conn,conn:
            raw=conn.execute('SELECT body FROM tasks WHERE id=?',('M01',)).fetchone()[0];t=json.loads(raw);t['subject']['name']='Different Entity';t['matter']['matter_id']='M03';t['matter']['matter']='Other task';t['status']='pending';t['history']=[];t['evidence']=[];conn.execute('INSERT INTO tasks VALUES (?,?)',('M03',json.dumps(t)))
        with self.assertRaisesRegex(ValueError,'SUBJECT_NAME_CONFLICT'):pm.preview(self.p)

    def test_actual_bridge_registered_site_not_manual_misattribution(self):
        from test_bridge import BridgeTests
        from pypdf import PdfWriter
        fixture=BridgeTests();fixture.setUp();self.addCleanup(fixture.doCleanups)
        run=fixture.begin();path,obj=fixture.manifest(run,pdf=True)
        artifact=path.parent/obj['pages'][0]['files'][0]['name']
        writer=PdfWriter();writer.add_blank_page(width=500,height=700);writer.write(artifact);writer.close()
        obj['pages'][0]['files'][0].update(bytes=artifact.stat().st_size,sha256=H(artifact));path.write_text(json.dumps(obj,ensure_ascii=False),encoding='utf8')
        fixture.accept(run,path)
        d=pm.preview(fixture.p);row=next(r for r in d['rows'] if r['site_id']=='demo' and r['matter_id']=='M01')
        self.assertEqual(len(row['evidence']),1);self.assertEqual(row['queue_state'],'handed_off')
        self.assertEqual(len(row['excluded']),2) # manifest and unsupported txt
        out=self.root/'bridge-report';pm.export(fixture.p,d,self.mapping(d),out,confirm=True)
        idx=json.loads((out/'source_index.json').read_bytes());self.assertEqual(len(idx['entries']),1);self.assertEqual(idx['entries'][0]['sha256'],H(artifact))
        sm=idx['entries'][0]['source_metadata'];self.assertEqual(sm['declared_representation'],'UNSPECIFIED');self.assertEqual(sm['representation_basis'],'NOT_DECLARED_BY_HANDOFF');self.assertEqual(sm['handoff_page_number'],1)

    def test_rewritten_manual_manifest_cannot_reuse_old_registration(self):
        b,c=self.capture();before=H(self.p/'workflow.db')
        home=self.p/'_manual_public_candidates'/('bind-'+b);expected=home/'expected.json'
        manifest=home/('capture-'+c)/('review-'+c+'.json')
        exp=json.loads(expected.read_bytes());data=json.loads(manifest.read_bytes());old=H(manifest)
        exp['official_url']='https://bureau.example/public/changed.pdf'
        expected.write_text(json.dumps(exp,ensure_ascii=False),encoding='utf8')
        data['expected_sha256']=H(expected);data['observed']['official_url']=exp['official_url']
        manifest.write_text(json.dumps(data,ensure_ascii=False),encoding='utf8')
        self.assertNotEqual(old,H(manifest));self.assertEqual(before,H(self.p/'workflow.db'))
        # The standalone candidate checker has no ledger receipt; mapping must add that gate.
        self.assertEqual(mp.checked(self.p,b,c)[-1],H(manifest))
        d=pm.preview(self.p);self.assertEqual(sum(len(r['evidence']) for r in d['rows']),0)
        self.assertTrue(any(x['reason']=='MANUAL_MANIFEST_REGISTRATION_MISMATCH' for r in d['rows'] for x in r['excluded']))

    def test_url_metadata_allowlist_and_omission_reason(self):
        f=self.p/'fixture.png';Image.new('RGB',(5,5),'orange').save(f)
        reg=workflow.fingerprint(f);at='2025-01-02T03:04:05+00:00'
        meta=dict(binding_kind='HANDOFF',manifest_sha256='a'*64,declared_representation='UNSPECIFIED',representation_basis='NOT_DECLARED_BY_HANDOFF',handoff_page_number=1)
        public='https://public.example/record'
        accepted=pm.evidence_item(self.p,f,reg,'supplement',public+'?lang=chi',at,meta)
        self.assertEqual(accepted['source_url'],public+'?lang=chi');self.assertEqual(accepted['source_metadata']['declared_captured_at'],at)
        normal=pm.evidence_item(self.p,f,reg,'supplement',public+'/20261227/2026000012345678.html',at,meta);self.assertIn('source_url',normal)
        for suffix in ('?token=example','?user=example','?lang=chi&sid=example','#anchor','/session/example','/%74oken/example','/13800000000','/11010120000101000X','/Aa1234567890Aa1234567890Aa1234567890Aa1234567890Aa'):
            with self.subTest(suffix=suffix):
                omitted=pm.evidence_item(self.p,f,reg,'supplement',public+suffix,at,meta)
                self.assertNotIn('source_url',omitted);self.assertNotIn('captured_at',omitted)
                self.assertEqual(omitted['source_metadata']['metadata_state'],'SOURCE_URL_NOT_EXPORTABLE')
        bad=copy.deepcopy(accepted);bad['source_metadata']['official_origin_bytes_verified']=True
        with self.assertRaises(ValueError):wide.source_metadata(bad)
        bad=copy.deepcopy(accepted);bad['source_metadata']['declared_representation']='ORIGINAL_PDF'
        with self.assertRaises(ValueError):wide.source_metadata(bad)

    def test_export_reinspects_once_but_hash_checks_each_checkpoint(self):
        self.capture();d=pm.preview(self.p);phases=[];calls=[]
        real=mp.checked
        def checked(*a,**k):
            calls.append(k.get('reinspect',True))
            return real(*a,**k)
        with patch.object(mp,'checked',side_effect=checked):
            result=pm.export(self.p,d,self.mapping(d),self.root/'optimized',confirm=True,
                progress=lambda phase,done,total:phases.append(phase))
        self.assertTrue(result and result['verified'] is False)
        self.assertEqual(calls,[True,False,False]);self.assertIn('final_integrity',phases);self.assertIn('commit',phases)

    def test_final_fast_gate_rejects_rehashed_manifest_after_workbook(self):
        b,c=self.capture();d=pm.preview(self.p);home=self.p/'_manual_public_candidates'/('bind-'+b)
        expected=home/'expected.json';manifest=home/('capture-'+c)/('review-'+c+'.json')
        real=wide.export;before=H(self.p/'workflow.db')
        def tamper_after(*a,**k):
            result=real(*a,**k)
            ex=json.loads(expected.read_bytes());m=json.loads(manifest.read_bytes())
            ex['official_url']='https://bureau.example/public/rehashed.pdf'
            expected.write_text(json.dumps(ex),encoding='utf8')
            m['expected_sha256']=H(expected);m['observed']['official_url']=ex['official_url']
            manifest.write_text(json.dumps(m),encoding='utf8')
            return result
        out=self.root/'no-rehashed-export'
        with patch.object(wide,'export',side_effect=tamper_after):
            with self.assertRaisesRegex(ValueError,'PROJECT_OR_EVIDENCE_CHANGED'):
                pm.export(self.p,d,self.mapping(d),out,confirm=True)
        self.assertFalse(out.exists());self.assertEqual(H(self.p/'workflow.db'),before)

    def test_final_fast_gate_rejects_changed_bytes_even_same_stat(self):
        self.capture();d=pm.preview(self.p);item=next(e for r in d['rows'] for e in r['evidence'])
        path=self.p/item['path'];before=path.stat();blob=path.read_bytes();real=wide.export
        def changed(*a,**kw):
            result=real(*a,**kw)
            path.write_bytes(blob[:-1]+bytes([blob[-1]^1]))
            os.utime(path,ns=(before.st_atime_ns,before.st_mtime_ns))
            self.assertEqual(path.stat().st_size,before.st_size)
            return result
        out=self.root/'no-changed-export'
        with patch.object(wide,'export',side_effect=changed):
            with self.assertRaisesRegex(ValueError,'PROJECT_OR_EVIDENCE_CHANGED'):
                pm.export(self.p,d,self.mapping(d),out,confirm=True)
        self.assertFalse(out.exists())

    def test_final_fast_gate_rejects_revision_after_workbook(self):
        self.capture();d=pm.preview(self.p);real=wide.export
        def changed(*a,**kw):
            result=real(*a,**kw)
            workflow.update(self.p,'M01','pause','after workbook')
            workflow.update(self.p,'M01','approve','new approval')
            return result
        out=self.root/'no-stale-export'
        with patch.object(wide,'export',side_effect=changed):
            with self.assertRaisesRegex(ValueError,'PROJECT_OR_EVIDENCE_CHANGED'):
                pm.export(self.p,d,self.mapping(d),out,confirm=True)
        self.assertFalse(out.exists())

    def test_real_async_mapping_window_and_cancel(self):
        import time,threading,tkinter as tk
        from lztcore.project_mapping_ui import open_window
        self.capture()
        root=tk.Tk();root.withdraw();self.addCleanup(root.destroy)
        entered=threading.Event();release=threading.Event();self.addCleanup(release.set)
        real=pm.preview
        def slow(*a,**kw):
            entered.set()
            if not release.wait(5):raise RuntimeError('test timeout')
            return real(*a,**kw)
        def pump(predicate):
            end=time.monotonic()+12
            while not predicate() and time.monotonic()<end:
                root.update();time.sleep(.01)
            self.assertTrue(predicate())
        with patch.object(pm,'preview',side_effect=slow):
            app=open_window(root,self.p,notify=lambda *_:None,confirm=lambda *_:True)
            app.parent.withdraw()
            pump(entered.is_set)
            self.assertTrue(app.assign_button.instate(['disabled']))
            ticks=[];root.after(20,lambda:ticks.append(True));pump(lambda:bool(ticks))
            self.assertIsNone(app.data);release.set();pump(lambda:app._active is None)
        self.assertIsNotNone(app.data)
        app.tree.selection_set(list(app.rows));app.dest.set(next(iter(app.choices)));app.assign_button.invoke()
        self.assertEqual(len(app.mapping),len(app.rows))
        blocked=threading.Event();resume=threading.Event();self.addCleanup(resume.set)
        real_export=wide.export
        def pause(*a,**kw):
            blocked.set()
            if not resume.wait(6):raise RuntimeError('test timeout')
            return real_export(*a,**kw)
        out=self.root/'cancel-output'
        with patch.object(wide,'export',side_effect=pause):
            app.export_to(out);pump(blocked.is_set)
            self.assertTrue(app.export_button.instate(['disabled']))
            app.cancel_button.invoke();resume.set();pump(lambda:app._active is None)
        self.assertEqual(app.last_error,'MAPPING_CANCELLED');self.assertFalse(out.exists())
        self.assertFalse(any(self.root.glob('lzt-wide-mapped-*')))
        app.export_to(self.root/'async-success');pump(lambda:app._active is None)
        self.assertIsNotNone(app.last_result)
        self.assertTrue((self.root/'async-success'/'wide.xlsx').is_file())

    def test_close_async_window_requests_safe_cancel(self):
        import threading,tkinter as tk
        from lztcore.project_mapping_ui import open_window
        root=tk.Tk();root.withdraw();self.addCleanup(root.destroy)
        entered=threading.Event();resume=threading.Event();self.addCleanup(resume.set)
        original=pm.preview
        def slow(*a,**kw):
            entered.set()
            if not resume.wait(5):raise RuntimeError('test timeout')
            return original(*a,**kw)
        with patch.object(pm,'preview',side_effect=slow):
            app=open_window(root,self.p,notify=lambda *_:None,confirm=lambda *_:True)
            app.parent.withdraw();self.assertTrue(entered.wait(2))
            app.parent.destroy();self.assertTrue(app._cancel.is_set());resume.set()
            app._thread.join(5);self.assertFalse(app._thread.is_alive())
        self.assertTrue(app._destroyed)

    @unittest.skipUnless(os.environ.get('LZT_R47_HISTORICAL_TEST_TEMPLATE'),'pinned private blank template must be supplied explicitly')
    def test_pinned_historical_cli_and_gui_source_labels(self):
        from openpyxl import load_workbook
        from lztcore import history_export
        import tkinter as tk
        template=Path(os.environ['LZT_R47_HISTORICAL_TEST_TEMPLATE'])
        self.assertEqual(H(template),history_export.PIN)
        self.capture();prev=self.root/'historical-preview.json';self.run_cli('project-map','preview',self.p,prev)
        d=pm.read_preview(prev);mapping=self.mapping(d)
        out=self.root/'historical-cli';maps=sum((['--map',f'{k}:{v[0]}:{v[1]}'] for k,v in mapping.items()),[])
        self.run_cli('project-map','export',self.p,prev,out,*maps,'--historical',template,'--confirm')
        blank=load_workbook(template);merged=[set(str(x) for x in ws.merged_cells.ranges) for ws in blank.worksheets]
        self.assertEqual(sum(map(len,merged)),44)
        def check(place):
            wb=load_workbook(place/'wide.xlsx');self.assertEqual([set(str(x) for x in ws.merged_cells.ranges) for ws in wb.worksheets],merged)
            links=[c for ws in wb.worksheets for row in ws.iter_rows() for c in row if c.hyperlink]
            self.assertEqual(len(links),1);self.assertIn('HOSTED_RENDER_SCREENSHOT (declared 1-1/1)',links[0].value);self.assertIn('synthetic',links[0].value);self.assertNotIn('https:',links[0].value)
            self.assertTrue(links[0].hyperlink.target.startswith('evidence/'))
            idx=json.loads((place/'source_index.json').read_bytes());e=idx['entries'][0]
            self.assertEqual(e['path'],links[0].hyperlink.target);self.assertIsNone(e['source_url']);self.assertFalse(e['source_metadata']['official_origin_bytes_verified'])
            self.assertEqual(H(place/e['path']),e['sha256'])
            self.assertEqual(layout.check_tree(place,[e['path']],H(place/'manifest.json'))['files'],1)
            ledger=json.loads((place/'ledger.json').read_bytes());self.assertTrue(all(not r['verified'] and r['status'] in ('pending','partial','blocked') for r in ledger['records']))
        check(out)
        root=tk.Tk();root.withdraw();self.addCleanup(root.destroy)
        notices=[];app=MappingWindow(root,self.p,notify=lambda *a:notices.append(a),confirm=lambda *_:True)
        root.update_idletasks()
        app.tree.selection_set(list(app.rows));app.dest.set(next(iter(app.choices)));app.assign_button.invoke()
        place=self.root/'historical-button';result=app.export_to(place,template)
        self.assertTrue(result and result['verified'] is False);check(place)
        # malformed source metadata must be rejected before creating a historical workbook.
        rows=json.loads((out/'ledger.json').read_bytes())['records']
        legacy=copy.deepcopy(rows);legacy_e=next(e for r in legacy for e in r['evidence'])
        legacy_e.pop('source_metadata');legacy_dest=self.root/'legacy-history.xlsx'
        history_export.build(template,legacy,legacy_dest);legacy_book=load_workbook(legacy_dest)
        legacy_links=[c for ws in legacy_book.worksheets for row in ws.iter_rows() for c in row if c.hyperlink]
        self.assertEqual(len(legacy_links),1);self.assertNotIn('HOSTED_RENDER_SCREENSHOT',legacy_links[0].value)
        self.assertIn('synthetic',legacy_links[0].value);self.assertEqual(legacy_links[0].hyperlink.target,legacy_e['path'])
        self.assertEqual([set(str(x) for x in ws.merged_cells.ranges) for ws in legacy_book.worksheets],merged)
        bad=copy.deepcopy(rows)
        evidence=next(e for r in bad for e in r['evidence'])
        evidence['source_metadata']['declared_representation']='X'*40000
        dest=self.root/'invalid-history.xlsx'
        with self.assertRaises(ValueError):history_export.build(template,bad,dest)
        self.assertFalse(dest.exists())

    @unittest.skipUnless(os.name=='nt','Windows case path behavior')
    def test_case_variant_same_path(self):
        self.capture();self.assertEqual(pm.preview(self.p),pm.preview(self.p.with_name(self.p.name.upper())))
    def test_hidden_tk_real_mapping_buttons(self):
        import tkinter as tk
        self.capture();root=tk.Tk();root.withdraw();self.addCleanup(root.destroy)
        notices=[];app=MappingWindow(root,self.p,notify=lambda *a:notices.append(a),confirm=lambda *_:True)
        root.update_idletasks();self.assertFalse(app.mapping)
        self.assertIsNone(app.export_to(self.root/'premature'));self.assertFalse((self.root/'premature').exists())
        app.tree.selection_set(list(app.rows));app.dest.set(next(iter(app.choices)));app.assign_button.invoke();self.assertEqual(len(app.mapping),len(app.rows))
        result=app.export_to(self.root/'gui-report');self.assertTrue(result and result['verified'] is False)
        self.assertTrue((self.root/'gui-report'/'wide.xlsx').is_file())


    def test_round100_generic_actual_button_cancel_and_unsupported_history(self):
        import tkinter as tk
        from lztcore import project_mapping_ui as ui, project_roles as pr
        from openpyxl import load_workbook
        self.capture()
        root=tk.Tk();root.withdraw();self.addCleanup(root.destroy)
        notices=[];answers=[];allow=[True]
        def ask(title,msg):
            answers.append((title,msg));return allow[0]
        app=MappingWindow(root,self.p,notify=lambda *a:notices.append(a),confirm=ask)
        root.update_idletasks()
        app.tree.selection_set(list(app.rows));app.dest.set(next(iter(app.choices)));app.assign_button.invoke()
        self.assertEqual(app.output_format.get(),ui.GENERIC_FORMAT)
        self.assertEqual(tuple(app.format_combo['values']),(ui.GENERIC_FORMAT,ui.HISTORICAL_FORMAT))
        before=H(self.p/'workflow.db')
        with patch('lztcore.project_mapping_ui.filedialog.askopenfilename') as template, \
             patch('lztcore.project_mapping_ui.filedialog.askdirectory',return_value=str(self.root)), \
             patch('tkinter.simpledialog.askstring',return_value='generic-report'):
            app.export_button.invoke();template.assert_not_called()
        out=self.root/'generic-report';self.assertTrue((out/'wide.xlsx').is_file())
        wb=load_workbook(out/'wide.xlsx');self.assertEqual(len(wb.sheetnames),4);wb.close()
        idx=json.loads((out/'source_index.json').read_bytes());self.assertEqual(len(idx['entries']),1)
        self.assertEqual(H(out/idx['entries'][0]['path']),idx['entries'][0]['sha256'])
        self.assertEqual(H(self.p/'workflow.db'),before)
        self.assertIn(ui.GENERIC_FORMAT,answers[-1][1])
        # Cancel optional template selection; and cancel final generic consent.
        app.output_format.set(ui.HISTORICAL_FORMAT)
        with patch('lztcore.project_mapping_ui.filedialog.askopenfilename',return_value=''), \
             patch('lztcore.project_mapping_ui.filedialog.askdirectory') as directory:
            app.export_button.invoke();directory.assert_not_called()
        app.output_format.set(ui.GENERIC_FORMAT);allow[0]=False
        with patch('lztcore.project_mapping_ui.filedialog.askdirectory',return_value=str(self.root)), \
             patch('tkinter.simpledialog.askstring',return_value='cancelled'):
            app.export_button.invoke()
        self.assertFalse((self.root/'cancelled').exists())
        # Real nonlegacy scope: history is unavailable in combobox and forced values refuse.
        sub=self.root/'nonlegacy';s=self.root/'new-subjects.csv';m=self.root/'new-matters.csv'
        workflow.csv_out(s,[workflow.SUBJECTS,['B01','bond_issuer','Fictional Bond Company','','']])
        workflow.csv_out(m,[workflow.MATTERS,['M01','B01',pr.CONVERTIBLE,pr.SHSZ_BOARDS[0],'2024-01-01','2025-12-31','Synthetic permit']])
        workflow.initialize(sub,s,m)
        allow[0]=True
        other=MappingWindow(root,sub,notify=lambda *a:notices.append(a),confirm=ask)
        other.tree.selection_set(list(other.rows));other.dest.set(next(iter(other.choices)));other.assign_button.invoke()
        self.assertEqual(tuple(other.format_combo['values']),(ui.GENERIC_FORMAT,))
        other.output_format.set(ui.HISTORICAL_FORMAT)
        with patch('lztcore.project_mapping_ui.filedialog.askopenfilename') as template, \
             patch('lztcore.project_mapping_ui.filedialog.askdirectory') as directory:
            other.export_button.invoke();template.assert_not_called();directory.assert_not_called()
        self.assertEqual(notices[-1][0],'未导出')

    @unittest.skipUnless(os.environ.get('LZT_R47_HISTORICAL_TEST_TEMPLATE'),'approved pinned private blank supplied explicitly')
    def test_round100_historical_actual_button_pinned_and_links(self):
        import tkinter as tk
        from lztcore import history_export, project_mapping_ui as ui
        from openpyxl import load_workbook
        template=Path(os.environ['LZT_R47_HISTORICAL_TEST_TEMPLATE'])
        self.assertEqual(H(template),history_export.PIN)
        self.capture();root=tk.Tk();root.withdraw();self.addCleanup(root.destroy)
        notes=[];app=MappingWindow(root,self.p,notify=lambda *a:notes.append(a),confirm=lambda *_:True)
        app.tree.selection_set(list(app.rows));app.dest.set(next(iter(app.choices)));app.assign_button.invoke()
        app.output_format.set(ui.HISTORICAL_FORMAT)
        with patch('lztcore.project_mapping_ui.filedialog.askopenfilename',return_value=str(template)) as chosen, \
             patch('lztcore.project_mapping_ui.filedialog.askdirectory',return_value=str(self.root)), \
             patch('tkinter.simpledialog.askstring',return_value='historic-report'):
            app.export_button.invoke();chosen.assert_called_once()
        out=self.root/'historic-report'
        self.assertEqual(H(template),history_export.PIN)
        old=load_workbook(template);new=load_workbook(out/'wide.xlsx')
        self.assertEqual([set(map(str,w.merged_cells.ranges)) for w in old.worksheets],
                         [set(map(str,w.merged_cells.ranges)) for w in new.worksheets])
        self.assertEqual(sum(len(w.merged_cells.ranges) for w in new.worksheets),44)
        links=[c.hyperlink.target for w in new.worksheets for r in w.iter_rows() for c in r if c.hyperlink]
        idx=json.loads((out/'source_index.json').read_bytes())
        self.assertEqual(links,[idx['entries'][0]['path']])
        self.assertEqual(H(out/links[0]),idx['entries'][0]['sha256'])
        old.close();new.close()

if __name__=='__main__':unittest.main(verbosity=2)
