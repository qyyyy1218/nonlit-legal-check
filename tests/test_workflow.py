"""Synthetic, offline tests of the workflow CLI contract."""
import csv
import hashlib
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from lztcore.workflow import main


class WorkflowTests(unittest.TestCase):
    def call(self, code, *args):
        with redirect_stdout(io.StringIO()) as out, redirect_stderr(io.StringIO()) as err:
            result = main(list(map(str, args)))
        self.assertEqual(result, code, err.getvalue())
        return out.getvalue() if code == 0 else err.getvalue()

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.demo = self.base / "演练 #1"
        self.new = self.base / "new"
        self.call(0, "demo", self.demo)
        self.s = self.demo / "subjects.csv"
        self.m = self.demo / "matters.csv"
        self.file = self.demo / "sample.txt"

    def test_recheck(self):
        before = self.call(0, "list", self.demo)
        args = ("recheck", self.demo, "M01", self.file)
        self.assertFalse(json.loads(self.call(0, *args))["verified"])
        self.call(2, "recheck", self.demo, "M02", self.file)
        raw = self.file.read_bytes()
        self.file.write_bytes(raw[:-1] + b"X")
        self.call(2, *args)
        self.file.unlink()
        self.call(2, *args)
        self.assertEqual(before, self.call(0, "list", self.demo))

    def test_demo(self):
        tasks = json.loads(self.call(0, "list", self.demo))
        self.assertEqual(len(tasks), 6)
        self.assertTrue(tasks["M01"]["plan"]["suggestions"])
        self.assertFalse(tasks["M01"]["plan"]["authorized"])
        self.assertEqual(tasks["M02"]["status"], "paused")
        self.assertEqual(tasks["M03"]["status"], "pending")
        for key in ("M02", "M03"):
            self.assertIn("同名", str(tasks[key]["flags"]))
        self.assertIn("未知", str(tasks["M05"]["flags"]))
        self.assertEqual(tasks["M06"]["subject"]["holding_pct"], "25")
        report = self.demo / "report"
        with (report / "evidence.csv").open(encoding="utf-8-sig", newline="") as stream:
            records = list(csv.DictReader(stream))
        self.assertEqual(len(records), 6)
        self.assertEqual(records[0]["sha256"], hashlib.sha256(self.file.read_bytes()).hexdigest())
        self.assertEqual(records[1]["材料"], "缺失")
        self.assertTrue(all(r["核查"] == "未核" for r in records))
        self.assertIn("不等于查无", (report / "workpaper.md").read_text(encoding="utf-8"))
        self.call(2, "demo", self.demo)
        self.call(2, "export", self.demo, report)

    def test_review_gate_and_history(self):
        for path in (self.s, self.m):
            self.assertTrue(path.read_bytes().startswith(b"\xef\xbb\xbf"))
        self.call(0, "import", self.new, self.s, self.m)
        self.call(2, "import", self.new, self.s, self.m)
        self.call(2, "approve", self.new, "missing", "说明")
        self.call(2, "approve", self.new, "M01", " ")
        evidence = ("evidence", self.new, "M01", self.file, "=1+1")
        self.call(3, *evidence)
        self.call(0, "approve", self.new, "M01", "核对")
        self.call(0, "pause", self.new, "M01", "待查")
        self.call(3, *evidence)
        self.call(0, "approve", self.new, "M01", "恢复")
        empty = self.base / "empty"
        empty.touch()
        self.call(2, "evidence", self.new, "M01", empty, "空")
        self.call(0, *evidence)
        self.call(2, *evidence)
        task = json.loads(self.call(0, "list", self.new))["M01"]
        self.assertEqual(len(task["history"]), 4)
        self.assertEqual(len(task["evidence"]), 1)
        out = self.base / "out"
        self.call(0, "export", self.new, out)
        self.assertIn("'=1+1", (out / "evidence.csv").read_text(encoding="utf-8-sig"))

    def test_rejections_before_creation(self):
        s = self.s.read_text(encoding="utf-8-sig")
        m = self.m.read_text(encoding="utf-8-sig")
        for original, changed in [
            (s.replace("D01,", "I01,"), m),
            (s.replace("C01,25", "C01,101"), m),
            (s.replace("C01,25", "C02,25"), m),
            (s, m.replace("M02,", "M01,")),
            (s, m.replace("M02,D01", "M02,S01")),
            (s, m.replace("M02,D01", "M02,XX")),
            (s, m.replace("2024-01-01", "2026-01-01")),
            (s, m.replace("2024-01-01", "2024-02-31")),
            (s, m.replace("安全生产", "")),
            (s, "\n".join(m.splitlines()[:-1])),
        ]:
            self.s.write_text(original, encoding="utf-8")
            self.m.write_text(changed, encoding="utf-8")
            self.call(2, "import", self.new, self.s, self.m)
            self.assertFalse(self.new.exists())

    def test_no_bom_and_literal_zero(self):
        self.s.write_text(self.s.read_text(encoding="utf-8-sig").replace("C01,25", "C01,0"),
                          encoding="utf-8")
        self.m.write_text(self.m.read_text(encoding="utf-8-sig").replace("IPO", "再融资"),
                          encoding="utf-8")
        self.call(0, "import", self.new, self.s, self.m)
        task = json.loads(self.call(0, "list", self.new))["M06"]
        self.assertEqual(task["subject"]["holding_pct"], "0")
        self.assertNotIn("持股比例未知", task["flags"])
