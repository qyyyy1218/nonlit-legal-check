"""Synthetic cases only. All temporary files stay beneath B."""
import io
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from lztcore import handoff

BASE = Path(__file__).resolve().parent
SITE = "https://office.example"
BIND = ["--site", SITE, "--subject", "I01", "--task", "M01"]
START = BIND + ["--reason", "login", "--consent", "--demo"]
BACK = BIND + ["--origin", SITE, "--confirm"]


def invoke(args, code=""):
    with patch("sys.stdin", io.StringIO(code)), patch("sys.stdout", new_callable=io.StringIO) as out:
        rc = handoff.main(args)
        return rc, json.loads(out.getvalue())


class TestLocal(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=BASE)
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.d = str(self.root / "case")
        self.page = Path(self.d) / "open.html"

    def begin(self):
        rc, s = invoke(["start", self.d] + START)
        self.assertEqual(rc, 0)
        self.assertTrue(s["demo"])
        self.created = s["created"]
        self.code = re.search('out.textContent = "([a-f0-9]{32})"', self.page.read_text(
            encoding="utf-8"))[1]
        self.assertNotIn(self.code, (Path(self.d) / "state.json").read_text())

    def back(self, args=BACK):
        return invoke(["resume", self.d] + args, self.code)

    def test_consent_and_confirm(self):
        self.assertEqual(invoke(["start", self.d] + START[:-2] + ["--demo"])[0], 3)
        self.assertFalse(Path(self.d).exists())
        self.begin()
        self.assertEqual(self.back(BACK[:-1])[0], 3)
        self.assertEqual(invoke(["status", self.d])[1]["state"], "WAITING")

    def test_wrong_bindings(self):
        self.begin()
        for index, val in [(1, "https://other.example"), (3,"I02"), (5,"M02"),
                           (7,SITE+".org"), (7,SITE+"@other.example"),
                           (7,SITE+"/login"), (7,"http://office.example"), (7,SITE+":444")]:
            args = BACK.copy()
            args[index] = val
            self.assertEqual(self.back(args)[0], 3)
        self.assertEqual(self.back()[0], 0)
        self.assertEqual(self.back()[0], 3)
        self.assertEqual(invoke(["status", self.d])[1]["state"], "RETURNED")

    def test_invalid_site_and_id(self):
        for val in ["javascript:alert(1)", SITE+"?x", SITE+"#x", SITE+"/", "invalid",
                    "https://example.org", "https://a..example", SITE+"\n"]:
            args = START.copy()
            args[1] = val
            self.assertEqual(invoke(["start", self.d]+args)[0], 2)
        args = START.copy()
        args[3] = "<script>"
        self.assertEqual(invoke(["start", self.d]+args)[0], 2)

    def test_timeout_including_input_wait(self):
        self.begin()
        with patch("lztcore.handoff.time.time", side_effect=[self.created, self.created+900]):
            self.assertEqual(self.back()[1]["state"], "EXPIRED")
        with patch("lztcore.handoff.time.time", return_value=self.created+900):
            self.assertEqual(self.back()[0], 3)
        self.assertFalse((Path(self.d)/"decision.json").exists())

    def test_cancel_and_reuse(self):
        self.begin()
        self.assertEqual(invoke(["start", self.d]+START)[0], 2)
        self.assertEqual(invoke(["cancel", self.d])[0], 0)
        self.assertEqual(self.back()[0], 3)
        self.assertEqual(invoke(["status", self.d])[1]["state"], "CANCELLED")

    def test_other_session_and_corrupt_file(self):
        self.begin()
        self.d = str(self.root/"second")
        invoke(["start",self.d]+START)
        self.assertEqual(self.back()[0],3)
        (Path(self.d)/"state.json").write_text("{")
        self.assertEqual(self.back()[0],2)

    def test_changed_subject_after_return(self):
        self.begin()
        self.assertEqual(self.back()[0],0)
        file = Path(self.d)/"state.json"
        file.write_text(file.read_text().replace("I01","I02"))
        self.assertEqual(invoke(["status",self.d])[0],2)

    def test_pause_types(self):
        for reason in ("corporate","captcha"):
            args = START.copy()
            args[7] = reason
            target = str(self.root/reason)
            self.assertEqual(invoke(["start",target]+args)[1]["reason"],reason)
            self.assertEqual(invoke(["status",target])[0],3)

    def test_non_demo_link_only(self):
        args = START[:-1]
        args[1] = "https://example.org"
        self.assertFalse(invoke(["start",self.d]+args)[1]["demo"])
        html = self.page.read_text(encoding="utf-8")
        self.assertIn('href="https://example.org/"',html)
        self.assertIn('rel="noopener noreferrer"',html)
        self.assertNotIn("window.open",html)

    def test_no_echo_and_bad_args(self):
        self.begin()
        for args in [["resume",self.d]+BACK, ["unknown","synthetic-only"]]:
            rc, res = invoke(args,"synthetic-only")
            self.assertIn(rc,(2,3))
            self.assertNotIn("synthetic-only",json.dumps(res))

    def test_concurrent_cli(self):
        self.begin()
        cmd = [sys.executable, "-B", str(BASE.parent/"lztcore"/"handoff.py"), "resume", self.d]+BACK
        procs = [subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.PIPE,text=True) for _ in range(2)]
        for proc in procs:
            proc.stdin.write(self.code+"\n")
            proc.stdin.flush()
        for proc in procs:
            out, err = proc.communicate(timeout=15)
            self.assertFalse(err)
            self.assertNotIn(self.code,out)
        self.assertEqual(sorted(p.returncode for p in procs),[0,3])

    @unittest.skipUnless(shutil.which("node"),"optional Node DOM harness")
    def test_click_to_cli(self):
        self.begin()
        value = subprocess.check_output(["node",str(BASE/"click.cjs"),str(self.page)],
                                        text=True,timeout=15)
        self.assertEqual(invoke(["resume",self.d]+BACK,value)[0],0)


if __name__ == "__main__":
    unittest.main()

