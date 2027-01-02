"""Offline evidence regression. No browsing or real client data."""
from pathlib import Path
import hashlib, importlib.util, subprocess, sys, tempfile, unittest

HAS_PDF = importlib.util.find_spec("pypdf") is not None and importlib.util.find_spec("reportlab") is not None
SCRIPT = (Path(__file__).resolve().parents[1] / "skills/nonlit-webcheck-agent") / "scripts/evidence_footer.py"

@unittest.skipUnless(HAS_PDF, "Optional pypdf and reportlab not installed")
class EvidenceFooterTests(unittest.TestCase):
    def setUp(self):
        from reportlab.pdfgen import canvas
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.d = Path(self.tmp.name)
        self.raw = self.d / "raw.pdf"
        self.out = self.d / "copy.pdf"
        c = canvas.Canvas(str(self.raw), pagesize=(595,842))
        for i in range(2):
            c.drawString(72,720,"PUBLIC SAMPLE PAGE "+str(i+1))
            c.showPage()
        c.save()
        self.digest = hashlib.sha256(self.raw.read_bytes()).hexdigest()
        self.url = "https://example.org/public?q=synthetic"
        self.timestamp = "2026-12-30T23:16:25+08:00"

    def run_cli(self, source=None, captured_at=None, output=None):
        return subprocess.run([sys.executable,str(SCRIPT),str(self.raw),
            str(output or self.out),"--source",source or self.url,"--captured-at",captured_at or self.timestamp],
            capture_output=True, text=True, encoding="utf-8", timeout=30)

    def test_every_page_has_provenance_and_raw_preserved(self):
        from pypdf import PdfReader
        r=self.run_cli(); self.assertEqual(r.returncode,0,r.stderr)
        pages=PdfReader(self.out).pages
        self.assertEqual(len(pages),2)
        for i,p in enumerate(pages,1):
            t=p.extract_text()
            self.assertIn(f"PUBLIC SAMPLE PAGE {i}",t)
            self.assertIn("DERIVED EVIDENCE COPY",t)
            self.assertIn(self.url,t)
            self.assertIn(self.timestamp,t)
            self.assertIn(self.digest[:24],t)
            self.assertIn(f"Page {i}/2",t)
            self.assertEqual(float(p.mediabox.width),595.0)
            self.assertEqual(float(p.mediabox.height),842.0)
        self.assertEqual(hashlib.sha256(self.raw.read_bytes()).hexdigest(),self.digest)
        copy_before=self.out.read_bytes()
        self.assertNotEqual(self.run_cli().returncode,0)
        self.assertEqual(self.out.read_bytes(),copy_before)

    def test_reject_raw_overwrite(self):
        self.assertNotEqual(self.run_cli(output=self.raw).returncode,0)
        self.assertEqual(hashlib.sha256(self.raw.read_bytes()).hexdigest(),self.digest)

    def test_reject_missing_timezone(self):
        self.assertNotEqual(self.run_cli(captured_at="2026-12-30T23:16:25").returncode,0)
        self.assertFalse(self.out.exists())

    def test_reject_credentials(self):
        for u in ("https://name:secret@example.org/a","https://example.org/a?access_token=redacted","file:///tmp/test.pdf"):
            with self.subTest(url=u):
                self.assertNotEqual(self.run_cli(source=u).returncode,0)
                self.assertFalse(self.out.exists())

    def test_wrap_long_public_url(self):
        from pypdf import PdfReader
        u="https://example.org/"+"a"*240+"?x=public"
        r=self.run_cli(source=u); self.assertEqual(r.returncode,0,r.stderr)
        for page in PdfReader(self.out).pages:
            self.assertIn(u,"".join(page.extract_text().split()))

if __name__=="__main__": unittest.main()
