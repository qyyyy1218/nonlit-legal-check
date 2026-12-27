"""Synthetic-only explicit pending-plan review. No network, customer or real approvals."""
from contextlib import closing
import hashlib,json,os,shutil,sqlite3,subprocess,sys,tempfile,threading,time,unittest
from pathlib import Path
from unittest.mock import patch
from lztcore import batch_review as b,workflow,queueplan,manual_public as mp

NOTE="Fictional review of displayed role, scope, period and reference."
IDS=["M03","M04","M05"]
def dbhash(root):return hashlib.sha256((root/"workflow.db").read_bytes()).hexdigest()
class BatchTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix="r140-fictional-")
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)/"project"
        workflow.demo(self.root)
        self.before=workflow.snapshot(self.root)
    def preview(self,ids=IDS,note=NOTE):return b.preview(self.root,ids,note=note)
    def commit(self,d=None,ids=IDS,note=NOTE,confirm=True,root=None):
        if d is None:d=self.preview(ids,note)["digest"]
        return b.commit(root or self.root,ids,note=note,digest=d,confirm=confirm)
    def mutate(self,key,fn):
        with closing(workflow.connect(self.root)) as db,db:
            db.execute("BEGIN IMMEDIATE")
            old=db.execute("SELECT body FROM tasks WHERE id=?",(key,)).fetchone()[0]
            obj=json.loads(old);fn(obj)
            db.execute("UPDATE tasks SET body=? WHERE id=?",(workflow.dump(obj),key))
    def no_new_other_evidence(self):
        after=workflow.snapshot(self.root)
        self.assertEqual({k:v["evidence"] for k,v in after.items()},{k:v["evidence"] for k,v in self.before.items()})
        # Demo may already contain synthetic files, but this path never creates separate authorization or queues.
        self.assertFalse((self.root/"_handoffs").exists())
        self.assertFalse((self.root/"_manual_public_candidates").exists())
        self.assertFalse((self.root/"queue.db").exists())
        return after
    def test_preview_read_only_and_every_field(self):
        old=dbhash(self.root); paths=sorted(str(p.relative_to(self.root)) for p in self.root.rglob("*"))
        p=self.preview()
        self.assertEqual(dbhash(self.root),old)
        self.assertEqual(paths,sorted(str(p.relative_to(self.root)) for p in self.root.rglob("*")))
        self.assertEqual(p["selected_ids"],IDS)
        self.assertFalse(p["query_authorized"]);self.assertFalse(p["identity_verified"])
        for i in p["items"]:
            self.assertEqual(i["review_state"],"pending")
            self.assertTrue(i["subject_name"] and i["role_label"] and i["matter"] and i["start_date"] and i["end_date"])
            self.assertIn("flags",i)
            self.assertTrue(all("source" in r and "trigger" in r for r in i["reference_suggestions"]))
            self.assertEqual(i["actual_query_channel"],"MANUAL_SITE_SELECTION_REQUIRED")
            self.assertRegex(i["revision"],r"^[0-9a-f]{64}$")
            self.assertRegex(i["body_sha256"],r"^[0-9a-f]{64}$")
    def test_explicit_selection_missing_duplicate_pending_only(self):
        old=dbhash(self.root)
        for bad in ([],["M03","M03"],["M01"],["M02"],["ABSENT"],["bad/id"],"M03",["M03"]*101):
            with self.subTest(bad=bad),self.assertRaises(Exception):self.preview(bad)
        self.assertEqual(dbhash(self.root),old)
    def test_success_normal_one_event_only_no_query(self):
        q=self.preview();r=self.commit(q["digest"])
        self.assertEqual(r["successful_write_returns"],3)
        self.assertEqual(r["state"],"SELECTED_APPROVAL_WRITES_RETURNED")
        self.assertFalse(r["atomic_batch"]);self.assertFalse(r["query_authorized"]);self.assertFalse(r["verified"])
        after=self.no_new_other_evidence()
        for k in self.before:
            expected=self.before[k]
            if k in IDS:
                self.assertEqual(after[k]["status"],"approved")
                self.assertEqual(after[k]["history"][:-1],expected["history"])
                self.assertEqual(after[k]["history"][-1]["action"],"approve")
                self.assertEqual(after[k]["history"][-1]["note"],NOTE)
                self.assertEqual({x:v for x,v in after[k].items() if x not in ("history","status")},
                                 {x:v for x,v in expected.items() if x not in ("history","status")})
            else:self.assertEqual(after[k],expected)
        old=dbhash(self.root)
        with self.assertRaises(Exception):self.commit(q["digest"])
        self.assertEqual(dbhash(self.root),old)
    def test_no_confirm_wrong_digest_changed_selection_or_note(self):
        q=self.preview();old=dbhash(self.root)
        for call in (lambda:self.commit(q["digest"],confirm=False),lambda:self.commit("0"*64),
                     lambda:self.commit(q["digest"],ids=list(reversed(IDS))),
                     lambda:self.commit(q["digest"],ids=["M03","M04"]),
                     lambda:self.commit(q["digest"],note="Different reason")):
            with self.assertRaises(Exception):call()
        self.assertEqual(dbhash(self.root),old)
    def test_cross_project_and_revisited_pending_revision(self):
        q=self.preview(); old=dbhash(self.root)
        other=Path(self.tmp.name)/"copied";shutil.copytree(self.root,other)
        old_other=dbhash(other)
        with self.assertRaises(Exception):self.commit(q["digest"],root=other)
        self.assertEqual(dbhash(other),old_other);self.assertEqual(dbhash(self.root),old)
        workflow.update(self.root,"M04","pause","Fictional reviewer changed state")
        old=dbhash(self.root)
        with self.assertRaises(Exception):self.commit(q["digest"])
        self.assertEqual(dbhash(self.root),old)
    def test_role_and_current_scope_changed(self):
        self.mutate("M03",lambda o:o["subject"].update(role="individual"))
        old=dbhash(self.root)
        with self.assertRaisesRegex(Exception,"BATCH_ROLE_OR_BOARD"):self.preview(["M03"])
        self.assertEqual(dbhash(self.root),old)
        self.mutate("M03",lambda o:o["subject"].update(role=self.before["M03"]["subject"]["role"]))
        self.mutate("M04",lambda o:o["plan"].update(authorized=True))
        old=dbhash(self.root)
        with self.assertRaisesRegex(Exception,"BATCH_PLAN_CHANGED"):self.preview(["M04"])
        self.assertEqual(dbhash(self.root),old)
    def test_external_pause_mid_batch_stop_remaining(self):
        q=self.preview()
        normal=workflow.update
        def race(root,key,action,note,*a,**kw):
            if key=="M04":
                normal(root,key,"pause","Fictional other reviewer revocation")
            return normal(root,key,action,note,*a,**kw)
        with patch.object(workflow,"update",side_effect=race):
            r=self.commit(q["digest"])
        self.assertEqual([i["state"] for i in r["items"]],
          ["NORMAL_WORKFLOW_APPROVAL_WRITE_RETURNED","FAILED_OR_UNCONFIRMED_REVIEW_REQUIRED","NOT_ATTEMPTED_REVIEW_REQUIRED"])
        self.assertEqual(r["successful_write_returns"],1)
        now=self.no_new_other_evidence()
        self.assertEqual(now["M03"]["status"],"approved")
        self.assertEqual(now["M04"]["status"],"paused")
        self.assertEqual(now["M04"]["history"][-1]["note"],"Fictional other reviewer revocation")
        self.assertEqual(now["M05"],self.before["M05"])
    def test_body_change_after_fresh_preview_same_revision(self):
        p=self.preview();old_revision=p["items"][0]["revision"]
        normal=workflow.update
        done=False
        def race(root,key,action,note,*a,**kw):
            nonlocal done
            if not done:
                done=True
                # Additional valid local key ignored by legacy queue revision, full body pin still catches it.
                self.mutate(key,lambda o:o.update(fictional_extra="not a plan approval"))
                raw=workflow.snapshot(root)[key]
                self.assertEqual(queueplan.read_task(key,workflow.dump(raw))["revision"],old_revision)
            return normal(root,key,action,note,*a,**kw)
        with patch.object(workflow,"update",side_effect=race):
            r=self.commit(p["digest"])
        self.assertEqual(r["items"][0]["reason"],"BATCH_TASK_CHANGED")
        self.assertEqual(r["successful_write_returns"],0)
        now=self.no_new_other_evidence()
        self.assertEqual(now["M03"]["status"],"pending")
        self.assertEqual(now["M03"]["history"],self.before["M03"]["history"])
        self.assertEqual(now["M04"],self.before["M04"])
    def test_guard_inside_same_sqlite_lock(self):
        p=self.preview(["M03"])
        item=p["items"][0]
        guard=dict(project_identity=p["project_identity"],context_sha256=p["context_sha256"],revision=item["revision"],
                   body_sha256=item["body_sha256"],note_sha256=b.sha_text(NOTE))
        # Hold an actual independent writer transaction. Guarded update blocks
        # at BEGIN IMMEDIATE, then must read and compare the changed committed row.
        with closing(workflow.connect(self.root)) as locked:
            locked.execute("BEGIN IMMEDIATE")
            obj=json.loads(locked.execute("SELECT body FROM tasks WHERE id='M03'").fetchone()[0])
            obj["fictional_extra"]="external change"
            locked.execute("UPDATE tasks SET body=? WHERE id='M03'",(workflow.dump(obj),))
            task_entered=threading.Event();finished=threading.Event();out=[]
            def run():
                task_entered.set()
                try:workflow.update(self.root,"M03","approve",NOTE,expected_plan=guard)
                except Exception as e:out.append(str(e))
                finally:finished.set()
            t=threading.Thread(target=run)
            t.start();self.assertTrue(task_entered.wait(2))
            self.assertFalse(finished.wait(.25),"writer unexpectedly entered while locked")
            locked.commit();t.join(8)
            self.assertFalse(t.is_alive());self.assertEqual(out,["BATCH_TASK_CHANGED"])
        self.assertEqual(workflow.snapshot(self.root)["M03"]["status"],"pending")
    def test_normal_single_approval_unchanged(self):
        workflow.update(self.root,"M02","approve","Fictional single review after pause")
        self.assertEqual(workflow.snapshot(self.root)["M02"]["status"],"approved")
        workflow.update(self.root,"M02","pause","Fictional single pause")
        self.assertEqual(workflow.snapshot(self.root)["M02"]["status"],"paused")
    def test_true_cli_entry_preview_confirm(self):
        def call(args):
            r=subprocess.run([sys.executable,"-B","-X","utf8","-m","lztcore","batch-review",*args],
                             capture_output=True,encoding="utf8",timeout=30)
            return r.returncode,json.loads(r.stdout),r.stderr
        old=dbhash(self.root)
        args=[str(self.root),"--matter","M03","--matter","M05","--note",NOTE]
        status,p,err=call(["preview",*args])
        self.assertEqual(status,0);self.assertFalse(err);self.assertEqual(dbhash(self.root),old)
        status,out,err=call(["commit",*args,"--digest",p["digest"]])
        self.assertEqual(status,3);self.assertFalse(err);self.assertEqual(dbhash(self.root),old)
        status,out,err=call(["commit",*args,"--digest",p["digest"],"--confirm"])
        self.assertEqual(status,0);self.assertFalse(err);self.assertEqual(out["successful_write_returns"],2)
    def test_preview_failed_item_cli(self):
        old=dbhash(self.root)
        r=subprocess.run([sys.executable,"-B","-X","utf8","-m","lztcore","batch-review",
                         "preview",str(self.root),"--matter","M03","--matter","M02","--note",NOTE],
                         capture_output=True,encoding="utf8",timeout=30)
        self.assertEqual(r.returncode,3)
        out=json.loads(r.stdout)
        self.assertFalse(out["write_attempted"]);self.assertEqual(out["blocking_matter_id"],"M02")
        self.assertEqual(out["reason"],"BATCH_PENDING_ONLY");self.assertEqual(dbhash(self.root),old)
    def test_interruption_mid_batch_stop_and_report(self):
        q=self.preview()
        normal=workflow.update
        def interrupted(root,key,action,note,*a,**kw):
            if key=="M04":raise KeyboardInterrupt()
            return normal(root,key,action,note,*a,**kw)
        with patch.object(workflow,"update",side_effect=interrupted):
            r=self.commit(q["digest"])
        self.assertEqual(r["successful_write_returns"],1)
        self.assertEqual(r["items"][1]["reason"],"BATCH_INTERRUPTED_REVIEW_REQUIRED")
        self.assertEqual(r["items"][2]["state"],"NOT_ATTEMPTED_REVIEW_REQUIRED")
        now=self.no_new_other_evidence()
        self.assertEqual(now["M03"]["status"],"approved")
        self.assertEqual(now["M04"],self.before["M04"])
        self.assertEqual(now["M05"],self.before["M05"])
    def test_hidden_trigger_not_reviewed(self):
        with closing(workflow.connect(self.root)) as db,db:
            db.execute("CREATE TRIGGER fictional AFTER UPDATE ON tasks BEGIN SELECT 1; END")
        old=dbhash(self.root)
        with self.assertRaisesRegex(Exception,"BATCH_DB_TRIGGER"):self.preview()
        self.assertEqual(dbhash(self.root),old)

    def test_existing_parent_and_flags_tamper(self):
        self.mutate("M05",lambda o:o["subject"].update(parent_id="MISSING-PARENT"))
        self.mutate("M05",lambda o:o.update(flags=[]))
        old=dbhash(self.root)
        with self.assertRaisesRegex(Exception,"BATCH_CONTEXT_INVALID"):self.preview(["M05"])
        self.assertEqual(dbhash(self.root),old)
        self.mutate("M05",lambda o:o["subject"].update(parent_id=self.before["M05"]["subject"]["parent_id"]))
        old=dbhash(self.root)
        with self.assertRaisesRegex(Exception,"BATCH_CONTEXT_RISK_OR_PLAN_CHANGED"):self.preview(["M05"])
        self.assertEqual(dbhash(self.root),old)
    def test_unselected_valid_context_change_blocks_guard(self):
        q=self.preview(["M03"])
        normal=workflow.update
        def race(root,key,action,note,*a,**kw):
            # A second unchanged-role unselected subject is structurally valid;
            # context pin still detects the modified project data.
            self.mutate("M02",lambda o:o["matter"].update(end_date="2025-12-30"))
            return normal(root,key,action,note,*a,**kw)
        with patch.object(workflow,"update",side_effect=race):
            r=self.commit(q["digest"],ids=["M03"])
        self.assertEqual(r["items"][0]["reason"],"BATCH_CONTEXT_CHANGED")
        self.assertEqual(workflow.snapshot(self.root)["M03"],self.before["M03"])
    def test_mid_batch_parent_flag_tamper_stops(self):
        q=self.preview()
        normal=workflow.update
        def race(root,key,action,note,*a,**kw):
            if key=="M04":
                self.mutate("M05",lambda o:o.update(flags=[]))
            return normal(root,key,action,note,*a,**kw)
        with patch.object(workflow,"update",side_effect=race):
            r=self.commit(q["digest"])
        self.assertEqual(r["successful_write_returns"],1)
        self.assertEqual(r["items"][1]["reason"],"BATCH_CONTEXT_RISK_OR_PLAN_CHANGED")
        self.assertEqual(r["items"][2]["state"],"NOT_ATTEMPTED_REVIEW_REQUIRED")
        self.assertEqual(workflow.snapshot(self.root)["M04"],self.before["M04"])
    def test_actual_opened_database_path_swap(self):
        if os.name!='nt' or not hasattr(Path,'is_junction'):
            self.skipTest('Windows junction unavailable')
        base=Path(self.tmp.name).resolve()
        root=self.root.resolve();other=base/'other';saved=base/'saved'
        shutil.copytree(root,other)
        p=self.preview(["M03"])
        item=p["items"][0]
        guard=dict(project_identity=p["project_identity"],context_sha256=p["context_sha256"],
                   revision=item["revision"],body_sha256=item["body_sha256"],note_sha256=b.sha_text(NOTE))
        normal=workflow.connect
        def swapped(place):
            self.assertEqual(place,root)
            self.assertEqual(root.resolve().parent,base)
            self.assertFalse(saved.exists())
            root.rename(saved)
            db=None
            try:
                env=os.environ.copy()
                env.update({'R148_LINK':str(root),'R148_TARGET':str(other)})
                q=subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-Command',
                    'New-Item -ItemType Junction -Path $env:R148_LINK -Target $env:R148_TARGET -ErrorAction Stop | Out-Null'],
                    capture_output=True,env=env,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0),timeout=20)
                if q.returncode!=0 or not root.is_junction():self.skipTest("junction create denied")
                db=normal(root)
            finally:
                if root.exists():
                    self.assertTrue(root.is_junction())
                    self.assertEqual(root.resolve(),other.resolve())
                    root.rmdir()
                self.assertFalse(root.exists())
                self.assertEqual(saved.resolve().parent,base)
                saved.rename(root)
            return db
        before=(dbhash(root),dbhash(other))
        with patch.object(workflow,"connect",side_effect=swapped):
            with self.assertRaisesRegex(ValueError,"BATCH_DB_BINDING_CHANGED"):
                workflow.update(root,"M03","approve",NOTE,expected_plan=guard)
        self.assertEqual((dbhash(root),dbhash(other)),before)
        self.assertEqual(workflow.snapshot(root)["M03"]["status"],"pending")
        self.assertEqual(workflow.snapshot(other)["M03"]["status"],"pending")

if __name__=="__main__":unittest.main(verbosity=2)