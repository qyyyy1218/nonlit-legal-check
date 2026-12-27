"""Synthetic CLI exercises. All disposable files stay under this directory."""
from pathlib import Path
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

HERE = Path(__file__).resolve().parent


class ProofTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=HERE)
        self.addCleanup(temp.cleanup)
        self.root = shutil.copytree(HERE / "proof-fixtures", Path(temp.name) / "bundle")
        self.path = self.root / "result.json"
        self.data = json.loads(self.path.read_bytes())

    def run_cli(self, code, reason=None, raw=None):
        self.path.write_bytes(raw if raw is not None else json.dumps(self.data).encode())
        run = subprocess.run([sys.executable, "-I", "-B", "-Werror", str(HERE.parent / "lztcore" / "proof.py"),
                              "check", "expected.json", "result.json"], cwd=self.root,
                             capture_output=True, timeout=15)
        self.assertEqual(run.stderr, b"")
        self.assertEqual(run.returncode, code, run.stdout)
        obj = json.loads(run.stdout)
        self.assertEqual(obj["status"], {0:"matched", 2:"invalid", 3:"review"}[code])
        self.assertEqual(obj.get("reason"), reason)
        return obj

    def test_complete(self):
        self.assertEqual(self.run_cli(0)["records"], 2)

    def test_binding(self):
        for key in self.data["binding"]:
            with self.subTest(key=key):
                saved = self.data["binding"][key]
                self.data["binding"][key] += "X"
                self.run_cli(2, "binding")
                self.data["binding"][key] = saved

    def test_pause(self):
        for state in "login captcha authorization rate_limit denied error unknown".split():
            with self.subTest(state=state):
                self.data = dict(binding=self.data["binding"], state=state)
                self.run_cli(3, state)
        self.data["token"] = "synthetic"
        self.run_cli(2, "schema")

    def test_prefix_and_zero(self):
        self.data["pages"].pop()
        self.assertEqual(self.run_cli(3, "partial")["records"], 1)
        self.data.update(state="zero", total=0, page_count=1)
        page = self.data["pages"][0]
        self.run_cli(2, "row_count")
        page["records"] = []
        # Replace the positive attachment with an explicit synthetic zero screen.
        import hashlib
        raw = b"Synthetic: zero rows"
        (self.root / "zero.txt").write_bytes(raw)
        page["files"] = [dict(name="zero.txt", bytes=len(raw), sha256=hashlib.sha256(raw).hexdigest())]
        self.run_cli(3, "zero")
        page["files"] = []
        self.run_cli(2, "files")

    def test_origin(self):
        for suffix in (".evil.org/", "@evil.org/", ":8443/", "/a/../", "/%2e", "/?x", "/#x", "//x", "/\n"):
            with self.subTest(suffix=suffix):
                self.data["pages"][0]["url"] = "https://demo.example.org" + suffix
                self.run_cli(2, "url")

    def test_invalid_fields(self):
        page = self.data["pages"][1]
        row = page["records"][0]
        item = page["files"][0]
        for obj, key, value, reason in [
            (row,"name","虚构甲","subject"), (row,"category","处罚","category"),
            (row,"date","2026-01-01","date_range"), (row,"id","P01","row_id"),
            (page,"captured_at","2026-12-27T12:30:00+08:00","time_order"),
            (page,"captured_at","2026-12-27T12:30:01","time"),
            (page,"number",1,"sequence"), (page,"records",[],"row_count"),
            (self.data,"page_count",1,"count"), (self.data,"total",True,"total"),
            (item,"name","../p2.txt","filename"), (item,"name","p2:foo.txt","filename"),
            (item,"name","con.txt","filename"), (item,"bytes",0,"metadata"),
            (item,"bytes",1,"file_size"), (page,"files",self.data["pages"][0]["files"],"duplicate_file"),
        ]:
            with self.subTest(key=key, reason=reason):
                old, obj[key] = obj[key], value
                self.run_cli(2, reason)
                obj[key] = old

    def test_file(self):
        target = self.root / "p2.txt"
        target.write_bytes(b"!" * target.stat().st_size)
        self.run_cli(2, "digest")
        target.write_bytes(b"")
        self.run_cli(2, "file_size")
        target.unlink()
        self.run_cli(2, "file_or_format")

    def test_link(self):
        try:
            os.link(self.root / "p1.txt", self.root / "other.txt")
        except PermissionError:
            self.skipTest("hardlink creation denied")
        self.run_cli(2, "ordinary_file")

    def test_parser(self):
        self.run_cli(2, "duplicate_key", b'{"x":1,"x":2}')
        self.run_cli(2, "file_or_format", b'{')


if __name__ == "__main__":
    unittest.main(verbosity=2)
