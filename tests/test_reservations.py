"""CLI interruption and concurrency negative cases; no actual authentication."""
from pathlib import Path
from contextlib import closing
import tempfile
import subprocess
import sys
import json
import sqlite3
import unittest
from uuid import uuid4

from lztcore import reservations

BASE=Path(__file__).resolve().parent.parent

class ReservationTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(dir=BASE/"tests");self.addCleanup(self.tmp.cleanup)
        self.p=Path(self.tmp.name)/"project"
        self.cli("workflow","demo",self.p)
        self.cli("queue","add",self.p,"M01","demo")
        claim=self.cli("queue","claim",self.p,"demo","M01")["claim_id"]
        self.cli("queue","checkpoint",self.p,"demo",claim,"opened")
        self.pause=self.cli("queue","pause",self.p,"demo",claim,"captcha")["pause_id"]
        self.parent=self.p/"_handoffs"

    def command(self,*args):
        return [sys.executable,"-B","-X","utf8","-m","lztcore",*map(str,args)]

    def cli(self,*args,rc=0):
        p=subprocess.run(self.command(*args),cwd=BASE,capture_output=True,encoding="utf8",timeout=30)
        self.assertEqual(p.returncode,rc,(args,p.stdout,p.stderr))
        return json.loads(p.stdout) if p.stdout else {}

    def prepare(self,*args,rc=0):
        return self.cli("bridge","prepare",self.p,"demo","M01","行政处罚","--consent","--demo",*args,rc=rc)

    def recover(self,*args,rc=0):
        return self.cli("bridge","recover",self.p,"demo","M01",*args,rc=rc)

    def test_invalid_ttl_creates_nothing(self):
        for value in ("29","1801","-1","abc"):
            self.prepare("--ttl",value,rc=2)
            self.assertFalse(self.parent.exists(),"Preflight must not reserve")
        s=self.prepare("--ttl","30")
        self.assertTrue(Path(s["local_page"]).is_file())

    def test_committed_reservation_process_exit_then_recover(self):
        self.parent.mkdir()
        run=uuid4().hex
        # Actual process exits after committed reservation and before B output, simulates abrupt interruption.
        proc=subprocess.run([sys.executable,"-B","-X","utf8","-c",
            "import os,sys;from pathlib import Path;from lztcore.reservations import reserve;"
            "reserve(Path(sys.argv[1]),Path(sys.argv[2]),sys.argv[3],sys.argv[4]);os._exit(7)",
            str(self.parent),str(self.p),self.pause,run],cwd=BASE,capture_output=True,timeout=20)
        self.assertEqual(proc.returncode,7)
        old=self.parent/run;old.mkdir();(old/"partial.txt").write_text("partial",encoding="utf8")
        self.prepare(rc=3)
        self.recover(rc=3)
        state=self.recover("--confirm")
        self.assertEqual(state["state"],"RETIRED_INCOMPLETE")
        self.assertTrue((old/"partial.txt").is_file())
        fresh=self.prepare()
        self.assertNotEqual(fresh["run"],run)

    def test_completed_files_but_uncommitted_ready(self):
        old=self.prepare()
        # Simulate process died after files written but before READY transaction committed.
        with closing(sqlite3.connect(self.parent/"reservations.db")) as db, db:
            db.execute("UPDATE reservations SET state='RESERVED' WHERE run=?",(old["run"],))
        self.cli("bridge","status",self.p,old["run"],rc=2)
        self.prepare(rc=3)
        r=self.recover("--confirm")
        self.assertEqual(r["run"],old["run"])
        self.assertEqual(r["state"],"RECOVERED_WAITING")
        self.assertEqual(self.cli("bridge","status",self.p,old["run"])["handoff"],"WAITING")
        self.prepare(rc=3)

    def test_actual_concurrent_prepare_only_one_owner(self):
        cmd=self.command("bridge","prepare",self.p,"demo","M01","行政处罚","--consent","--demo")
        ps=[subprocess.Popen(cmd,cwd=BASE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,encoding="utf8") for _ in range(2)]
        result=[p.communicate(timeout=30) for p in ps]
        self.assertEqual(sorted(p.returncode for p in ps),[0,3],result)
        with closing(sqlite3.connect(self.parent/"reservations.db")) as db, db:
            rows=db.execute("SELECT run,state FROM reservations WHERE active=1").fetchall()
        self.assertEqual(len(rows),1)
        self.assertEqual(rows[0][1],"READY")
        self.assertTrue((self.parent/rows[0][0]/"bridge.json").is_file())

    def test_legacy_complete_recovery_no_file_delete(self):
        old=self.prepare()
        # Create a separate legacy-lock representation in the trusted test project,
        # then verify fallback and explicit lazy recovery after moving DB to backup.
        db=self.parent/"reservations.db"
        db.rename(self.parent/"reservations-backup.db")
        lock=self.parent/("pause-"+self.pause+".json")
        lock.write_text(json.dumps({"run":old["run"]}),encoding="utf8")
        self.assertEqual(self.cli("bridge","status",self.p,old["run"])["handoff"],"WAITING")
        self.prepare(rc=3)
        self.assertEqual(self.recover("--confirm")["state"],"RECOVERED_WAITING")
        self.assertTrue(lock.is_file())
        self.assertTrue((self.parent/"reservations-backup.db").is_file())

    def test_modified_handoff_page_stops_status_and_recovery_retires(self):
        old=self.prepare();page=Path(old["local_page"])
        page.write_text(page.read_text(encoding="utf8")+"<!-- changed synthetic page -->",encoding="utf8")
        self.cli("bridge","status",self.p,old["run"],rc=2)
        self.assertEqual(self.recover("--confirm")["state"],"RETIRED_INCOMPLETE")
        self.assertTrue(page.is_file())
        self.assertNotEqual(self.prepare()["run"],old["run"])

    def test_corrupt_metadata_retires_but_never_deletes(self):
        old=self.prepare()
        directory=self.parent/old["run"]
        (directory/"expected.json").write_text('{"changed":"yes"}',encoding="utf8")
        self.assertEqual(self.recover("--confirm")["state"],"RETIRED_INCOMPLETE")
        self.assertTrue((directory/"open.html").is_file())
        self.assertTrue((directory/"expected.json").is_file())
        self.assertNotEqual(self.prepare()["run"],old["run"])


if __name__=="__main__":
    unittest.main()

