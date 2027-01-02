import argparse,csv,tempfile,unittest,sys,zipfile
from pathlib import Path
sys.path.insert(0,str((Path(__file__).resolve().parents[1] / "skills/nonlit-webcheck-agent")/"scripts"))
import ledger,workpaper

class WorkpaperTest(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        f=self.root/"plan.csv"
        with f.open("w",encoding="utf-8",newline="") as stream:
            w=csv.writer(stream);w.writerow(ledger.FIELDS)
            w.writerow(["E1","Synthetic <script>","https://example.org/","test","2026-01-01","2026-12-31","PENDING"])
        ledger.initialize(self.root,f)
    def args(self,status,**extra):
        base=dict(id="E1",status=status,note="test",source="",at="",pdf=None,png=None,original=None,blocker_png=None,public_http_source=False)
        base.update(extra);return argparse.Namespace(**base)
    def test_workpaper_pending_escape_and_no_overwrite(self):
        p=workpaper.report(self.root,"report.html");s=p.read_text(encoding="utf-8")
        self.assertIn("待查",s);self.assertIn("Synthetic &lt;script&gt;",s)
        self.assertNotIn("<script>",s);self.assertIn("不证明",s)
        with self.assertRaises(FileExistsError):workpaper.report(self.root,"report.html")
    def test_official_docx_and_tamper(self):
        doc=self.root/"evidence.docx"
        with zipfile.ZipFile(doc,"w") as z:
            z.writestr("[Content_Types].xml","synthetic");z.writestr("word/document.xml","synthetic")
        ledger.update(self.root,self.args("RUNNING"))
        ledger.update(self.root,self.args("PARTIAL",source="https://example.org/public",at="2026-12-30T23:00:00+08:00",original="evidence.docx"))
        p=workpaper.report(self.root,"report.html");s=p.read_text(encoding="utf-8")
        self.assertIn("evidence.docx",s);self.assertIn("部分取证",s);self.assertIn("SHA-256",s)
        with doc.open("ab") as f:f.write(b"tampered")
        with self.assertRaises(ValueError):workpaper.report(self.root,"blocked.html")
        self.assertFalse((self.root/"blocked.html").exists())
    def test_reject_mislabeled_office_file(self):
        doc=self.root/"fake.docx"
        with zipfile.ZipFile(doc,"w") as z:z.writestr("unknown.txt","fake")
        with self.assertRaises(ValueError):ledger.artifact(self.root,"fake.docx","original")

if __name__=="__main__":unittest.main()
