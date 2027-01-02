import csv, json, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path
from datetime import datetime
HERE=(Path(__file__).resolve().parents[1] / "skills/nonlit-webcheck-agent")
LEDGER=HERE/"scripts/ledger.py"
PY=sys.executable

class LedgerTest(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(prefix="nonlit-agent-test-")
        self.root=Path(self.temp.name)
        self.csv=self.root/"confirmed.csv"
        with self.csv.open("w",encoding="utf-8",newline="") as f:
            w=csv.writer(f);w.writerow(["id","target","site","query","start","end","status"])
            for id in ("T01","T02","T03","T04"):
                w.writerow([id,"�ϳɲ�����ҵ","https://example.com/", "�ϳɲ���", "2026-01-01","2026-12-30","EXCLUDED" if id=="T04" else "PENDING"])
        self.call("init","--csv",str(self.csv))
    def tearDown(self):
        self.temp.cleanup()
    def call(self,*args,ok=True):
        p=subprocess.run([PY,"-I","-B","-X","utf8",str(LEDGER),args[0],"--project",str(self.root),*args[1:]],capture_output=True,text=True,encoding="utf-8")
        self.assertEqual(p.returncode,0 if ok else 2, p.stderr)
        return p
    def set(self,id,status,*args,ok=True):
        return self.call("set","--id",id,"--status",status,"--note","�ϳɲ���״̬����ʵ��֤��",*args,ok=ok)
    def read(self):
        return json.loads(self.call("list").stdout)
    def task(self,id):return next(t for t in self.read()["tasks"] if t["id"]==id)
    def test_login_and_continue(self):
        self.set("T01","RUNNING")
        self.set("T01","BLOCKED_LOGIN")
        self.set("T02","RUNNING")
        self.set("T02","BLOCKED_CAPTCHA")
        self.set("T03","RUNNING")
        self.set("T01","RUNNING")
        self.assertEqual(self.task("T01")["status"],"RUNNING")
        self.assertEqual(self.task("T02")["status"],"BLOCKED_CAPTCHA")
        self.assertEqual(self.task("T03")["status"],"RUNNING")
    def test_missing_artifact_and_terminal(self):
        self.set("T01","RUNNING")
        self.set("T01","CAPTURED",ok=False)
        self.assertEqual(self.task("T01")["status"],"RUNNING")
        (self.root/"test.pdf").write_bytes(b"%PDF-1.4\nsynthetic unit fixture")
        (self.root/"test.png").write_bytes(b"\x89PNG\r\n\x1a\nsynthetic unit fixture")
        flags=["--source","https://example.com/","--at","2026-12-30T12:00:00+08:00","--pdf","test.pdf","--png","test.png"]
        self.set("T01","CAPTURED",*flags)
        t=self.task("T01");self.assertEqual(len(t["artifacts"]),2);self.assertEqual(len(t["artifacts"][0]["sha256"]),64)
        self.set("T01","RUNNING",ok=False)
        self.set("T04","RUNNING",ok=False)
    def test_path_and_source_and_clock(self):
        self.set("T01","RUNNING")
        (self.root/"test.pdf").write_bytes(b"%PDF-1.4\nsynthetic")
        (self.root/"test.png").write_bytes(b"\x89PNG\r\n\x1a\nsynthetic")
        self.set("T01","CAPTURED","--source","https://example.com/","--at","2026-12-30T12:00:00+08:00","--pdf","../outside.pdf","--png","test.png",ok=False)
        self.set("T01","CAPTURED","--source","https://example.com/?token=secret","--at","2026-12-30T12:00:00+08:00","--pdf","test.pdf","--png","test.png",ok=False)
        self.set("T01","CAPTURED","--source","https://example.com/","--at","2026-12-30T12:00:00","--pdf","test.pdf","--png","test.png",ok=False)
        self.assertEqual(self.task("T01")["status"],"RUNNING")
    def test_init_no_overwrite(self):
        self.call("init","--csv",str(self.csv),ok=False)
        self.assertEqual(len(self.read()["tasks"]),4)
    def test_partial_is_not_captured(self):
        self.set("T01","RUNNING")
        self.set("T01","PARTIAL",ok=False)
        self.set("T01","PARTIAL","--source","https://example.com/","--at","2026-12-30T12:00:00+08:00")
        self.assertEqual(self.task("T01")["status"],"PARTIAL")
        self.assertEqual(self.task("T01")["artifacts"],[])
    def test_access_block(self):
        self.set("T01","RUNNING")
        self.set("T01","BLOCKED_ACCESS")
        self.assertEqual(self.task("T01")["status"],"BLOCKED_ACCESS")
    def test_verify_and_export(self):
        self.set("T01","RUNNING")
        (self.root/"test.pdf").write_bytes(b"%PDF-1.4\nsynthetic")
        (self.root/"test.png").write_bytes(b"\x89PNG\r\n\x1a\nsynthetic")
        self.set("T01","CAPTURED","--source","https://example.com/","--at","2026-12-30T12:00:00+08:00","--pdf","test.pdf","--png","test.png")
        report=json.loads(self.call("verify").stdout)
        self.assertEqual(report["status"],"HUMAN_REVIEW_REQUIRED")
        self.assertEqual(report["checked_files"],2)
        self.call("export","--output","summary.csv")
        self.assertIn("待律师复核",(self.root/"summary.csv").read_text(encoding="utf-8-sig"))
        self.call("export","--output","summary.csv",ok=False)
        (self.root/"test.pdf").write_bytes(b"%PDF-1.4\nchanged")
        self.call("verify",ok=False)
        self.call("export","--output","bad.csv",ok=False)
        self.assertFalse((self.root/"bad.csv").exists())
    def test_formula_escaping(self):
        self.set("T01","RUNNING")
        p=subprocess.run([PY,str(LEDGER),"set","--project",str(self.root),"--id","T01","--status","PARTIAL","--note","=1+1","--source","https://example.com/","--at","2026-12-30T12:00:00+08:00"],capture_output=True)
        self.assertEqual(p.returncode,0)
        self.call("export","--output","summary.csv")
        with (self.root/"summary.csv").open(encoding="utf-8-sig",newline="") as f:
            self.assertIn("'=1+1", next(row for row in csv.reader(f) if row[0]=="T01"))

    def test_blocker_evidence_and_resume(self):
        self.set("T01","RUNNING")
        (self.root/"gate.png").write_bytes(b"\x89PNG\r\n\x1a\nsynthetic blocker")
        self.set("T01","BLOCKED_CAPTCHA","--source","https://example.com/","--at","2026-12-30T12:00:00+08:00","--blocker-png","gate.png")
        t=self.task("T01");self.assertEqual(t["artifacts"][0]["kind"],"blocker_png")
        self.set("T01","RUNNING")
        self.assertEqual(self.task("T01")["artifacts"],[])
        self.assertEqual(json.loads(self.call("verify").stdout)["checked_files"],1)
        (self.root/"gate.png").write_bytes(b"\x89PNG\r\n\x1a\nchanged")
        self.call("verify",ok=False)
    def test_blocked_input_and_forbidden_candidate(self):
        self.set("T02","RUNNING")
        (self.root/"gate.png").write_bytes(b"\x89PNG\r\n\x1a\nsynthetic")
        self.set("T02","BLOCKED_INPUT","--source","https://example.com/","--at","2026-12-30T12:00:00+08:00","--png","gate.png",ok=False)
        self.set("T02","BLOCKED_INPUT")
        self.assertEqual(self.task("T02")["status"],"BLOCKED_INPUT")

    def test_public_http_is_explicit_and_preserved(self):
        self.set("T03","RUNNING")
        (self.root/"public.png").write_bytes(b"\x89PNG\r\n\x1a\nsynthetic")
        flags=["--source","http://example.com/public","--at","2026-12-30T12:00:00+08:00","--png","public.png"]
        self.set("T03","PARTIAL",*flags,ok=False)
        self.set("T03","PARTIAL",*flags,"--public-http-source")
        t=self.task("T03")
        self.assertEqual(t["source"],"http://example.com/public")
        self.assertEqual(t["transport"],"HTTP_PUBLIC_OBSERVED")
        self.call("export","--output","summary.csv")
        self.assertIn("HTTP_PUBLIC_OBSERVED",(self.root/"summary.csv").read_text(encoding="utf-8-sig"))

if __name__=="__main__":unittest.main(verbosity=2)
