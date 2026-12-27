"""Run with python3.14 -I -B -X utf8 test_queueplan.py -v from C."""
import contextlib
import hashlib
import io
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent)]
from lztcore import queueplan as q
from lztcore import workflow


class QueueTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=HERE)
        self.addCleanup(temp.cleanup)
        self.p = Path(temp.name) / "虚构 项目 #1"
        self.workflow("demo")
        self.source = self.p / "workflow.db"
        self.side = self.p / "queueplan.db"

    def workflow(self, action, *args):
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(workflow.main([action, str(self.p), *map(str, args)]), 0)

    def call(self, action, *args, rc=0):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = q.main([action, str(self.p), *args])
        self.assertEqual(status, rc, err.getvalue())
        if rc and not (action == "batch" and rc == 3):
            self.assertFalse(out.getvalue())
            self.assertTrue(err.getvalue())
        else:
            data = json.loads(out.getvalue())
            self.assertFalse(data["verified"])
            return data

    def claim(self, site="alpha"):
        self.call("add", "M01", site)
        return self.call("claim", site)["claim_id"]

    def test_first_denial_and_input(self):
        self.assertEqual(len(self.call("list")["unassigned"]), 6)
        self.call("add", "M02", "alpha", rc=3)
        self.call("add", "M03", "alpha", rc=3)
        self.call("add", "M90", "alpha", rc=2)
        self.call("add", "M01", "https://example.invalid", rc=2)
        self.call("add", "M01", "../beta", rc=2)
        self.assertFalse(self.side.exists())
        self.assertEqual(len(self.call("list")["unassigned"]), 6)
        self.assertEqual(self.call("history")["events"], [])

    def test_batch_mixed_and_action_arguments(self):
        self.call("batch", "alpha", "M01", "M01", rc=2)
        self.call("batch", "alpha", "M01", "M99", rc=2)
        denied = self.call("batch", "alpha", "M02", "M03", rc=3)
        self.assertEqual(len(denied["blocked"]), 2)
        self.assertFalse(self.side.exists())
        self.workflow("approve", "M05", "演练核对")
        mixed = self.call("batch", "alpha", "M05", "M02", "M01", rc=3)
        self.assertEqual([j["matter_id"] for j in mixed["results"]], ["M05", "M01"])
        self.assertEqual(mixed["blocked"][0]["review"], "paused")
        self.assertTrue(all(j["unchanged"] for j in self.call("batch", "alpha", "M01", "M05")["results"]))
        self.assertEqual(len(self.call("history")["events"]), 2)
        def first():
            return self.call("list")["sites"]["alpha"]["jobs"][0]
        for expected in ("claim", "checkpoint"):
            argv = first()["argv"]
            self.assertEqual(argv[0], expected)
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(q.main(argv), 0)
        self.assertEqual(first()["step"], "opened")
        self.call("pause", "alpha", first()["claim_id"], "captcha")
        group = self.call("list")["sites"]["alpha"]
        self.assertNotIn("--confirmed", group["pause"]["argv"])
        self.assertNotIn("argv", group["jobs"][0])

    def test_unrelated_database_not_modified(self):
        with contextlib.closing(sqlite3.connect(self.side)) as db:
            db.execute("CREATE TABLE unrelated(x)")
        original = self.side.read_bytes()
        self.call("add", "M01", "alpha", rc=2)
        self.assertEqual(original, self.side.read_bytes())

    def test_pause_all_reasons_and_other_sites(self):
        original = self.source.read_bytes()
        token = self.claim()
        self.call("add", "M01", "beta")
        for reason in q.STOPS:
            stopped = self.call("pause", "alpha", token, reason)
            pause = stopped["pause_id"]
            self.call("claim", "alpha", rc=3)
            self.call("resume", "alpha", pause, rc=3)
            self.call("resume", "alpha", "wrong", "--confirmed", rc=3)
            self.call("resume", "beta", pause, "--confirmed", rc=3)
            self.assertEqual(self.call("list")["sites"]["alpha"]["pause"]["reason"], reason)
            beta = self.call("claim", "beta")["claim_id"]
            self.call("release", "beta", beta)
            self.call("resume", "alpha", pause, "--confirmed")
            self.call("resume", "alpha", pause, "--confirmed", rc=3)
            self.call("checkpoint", "alpha", token, "opened", rc=3)
            token = self.call("claim", "alpha")["claim_id"]
        self.assertEqual(original, self.source.read_bytes())

    def test_same_site_multiple_matters(self):
        self.workflow("approve", "M05", "演练核对")
        first = self.claim()
        self.call("add", "M05", "alpha")
        self.assertTrue(self.call("add", "M01", "alpha")["unchanged"])
        self.call("claim", "alpha", "M05", rc=3)
        self.call("pause", "alpha", first, "limited")
        self.call("claim", "alpha", "M05", rc=3)
        jobs = self.call("list")["sites"]["alpha"]["jobs"]
        self.assertEqual([j["state"] for j in jobs], ["blocked", "blocked"])
        self.assertIn("持股比例未知", jobs[1]["flags"])

    def test_review_aba_and_no_stale_mutation(self):
        first = self.claim()
        self.workflow("pause", "M01", "范围待核")
        self.call("checkpoint", "alpha", first, "opened", rc=3)
        self.call("claim", "alpha", rc=3)
        self.call("refresh", "alpha", "M01", "--confirmed", rc=3)
        self.workflow("approve", "M01", "复核通过")
        self.assertEqual(self.call("list")["sites"]["alpha"]["jobs"][0]["state"], "stale")
        self.call("add", "M01", "alpha", rc=3)
        self.call("release", "alpha", first, rc=3)
        self.call("refresh", "alpha", "M01", rc=3)
        self.call("refresh", "alpha", "M01", "--confirmed")
        second = self.call("claim", "alpha")["claim_id"]
        self.call("pause", "alpha", first, "login", rc=3)
        self.assertNotEqual(first, second)
        self.call("refresh", "alpha", "M01", "--confirmed", rc=3)

    def test_revoked_claim_does_not_lock_next_job(self):
        self.workflow("approve", "M02", "虚构同名演练")
        self.claim()
        self.call("add", "M02", "alpha")
        self.workflow("pause", "M01", "暂停")
        job = self.call("claim", "alpha")
        self.assertEqual(job["subject_id"], "D01")
        self.assertIn("同名，按 ID 辨识", job["flags"])

    def test_review_changed_while_site_blocked(self):
        stop = self.call("pause", "alpha", self.claim(), "authority")
        self.workflow("pause", "M01", "变化")
        self.workflow("approve", "M01", "重审")
        self.call("refresh", "alpha", "M01", "--confirmed")
        self.call("claim", "alpha", rc=3)
        self.call("resume", "alpha", stop["pause_id"], "--confirmed")
        self.call("claim", "alpha")

    def test_step_order_restart_and_evidence(self):
        c = self.claim()
        self.call("checkpoint", "alpha", c, "submitted", rc=3)
        self.call("checkpoint", "alpha", c, "opened")
        self.call("checkpoint", "alpha", c, "opened", rc=3)
        self.call("checkpoint", "alpha", c, "submitted")
        self.call("release", "alpha", c)
        again = self.call("claim", "alpha")
        self.assertEqual(again["step"], "submitted")
        self.assertIn("禁止自动重提", again["next"])
        c = again["claim_id"]
        self.call("checkpoint", "alpha", c, "captured")
        material = self.p / "fixture.txt"
        material.write_text("演练，不是结果", encoding="utf-8")
        self.workflow("evidence", "M01", material, "虚构演练")
        self.workflow("recheck", "M01", material)
        self.call("checkpoint", "alpha", c, "handed_off")
        self.call("claim", "alpha", rc=3)
        self.assertEqual(self.call("list")["sites"]["alpha"]["jobs"][0]["registrations"], 2)

    def test_transaction_rollback(self):
        self.call("add", "M01", "alpha")
        real_change = q.change
        def fail(*args):
            real_change(*args)
            raise sqlite3.OperationalError("synthetic failure")
        with patch.object(q, "change", fail):
            self.call("claim", "alpha", rc=2)
        self.assertEqual(len(self.call("history")["events"]), 1)
        self.call("claim", "alpha")

    def test_wrong_project_and_malformed_status(self):
        self.claim()
        other = self.p.with_name("other")
        other.mkdir()
        (other / "workflow.db").write_bytes(self.source.read_bytes())
        (other / "queueplan.db").write_bytes(self.side.read_bytes())
        original, self.p = self.p, other
        self.call("list", rc=2)
        self.p = original
        with contextlib.closing(sqlite3.connect(self.source)) as db, db:
            db.execute("UPDATE tasks SET body=replace(body,'pending','approved') WHERE id='M03'")
        self.call("list", rc=2)

    def test_cli_concurrent_claim_and_restart(self):
        def start(action, *args):
            return subprocess.Popen([sys.executable, "-I", "-B", "-X", "utf8",
                                     str(HERE.parent / "lztcore" / "queueplan.py"), action, str(self.p), *args],
                                    stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8")
        def finish(proc):
            out, err = proc.communicate(timeout=15)
            return proc.returncode, json.loads(out) if out else err
        before = hashlib.sha256(self.source.read_bytes()).hexdigest()
        self.assertEqual(finish(start("add", "M01", "alpha"))[0], 0)
        both = [start("claim", "alpha") for _ in range(2)]
        results = sorted(finish(proc) for proc in both)
        self.assertEqual([rc for rc, _ in results], [0, 3])
        token = results[0][1]["claim_id"]
        self.assertEqual(finish(start("checkpoint", "alpha", token, "opened"))[0], 0)
        view = finish(start("list"))[1]["sites"]["alpha"]["jobs"][0]
        self.assertEqual((view["step"], view["claim_id"]), ("opened", token))
        self.assertEqual(before, hashlib.sha256(self.source.read_bytes()).hexdigest())


if __name__ == "__main__":
    unittest.main()
