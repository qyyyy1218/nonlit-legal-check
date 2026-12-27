"""Independent synthetic public-core boundary regression; no real site or credentials."""
import ast, importlib.util, json, os, subprocess, sys, tempfile, unittest
from pathlib import Path
from lztcore import technical_review as tech, technical_product, office_export, doctor
BASE=Path(__file__).resolve().parent.parent
class PublicCore(unittest.TestCase):
    def command(self,*args,stdin=None,env=None):
        return subprocess.run([sys.executable,"-B","-X","utf8",*map(str,args)],cwd=BASE,input=stdin,capture_output=True,encoding="utf8",timeout=30,env=env)
    def test_explicit_exclusions_and_direct_entry_points(self):
        with tempfile.TemporaryDirectory(prefix="public-core-fictional-") as d:
            p=Path(d);missing=p/"nonexistent";out=p/"no-output"
            commands=[("-m","lztcore","print-audit"),("-m","lztcore","coverage-review"),("-m","lztcore","office-export",missing,out,"--ocr","--confirm"),("-m","lztcore","technical-review","manual",missing,"b","r",out,"--ocr")]
            for cmd in commands:
                r=self.command(*cmd);self.assertEqual(r.returncode,2);self.assertIn("NOT_INCLUDED",r.stderr);self.assertFalse(out.exists())
            # Guard before filesystem access and prevent callers invoking worker helpers directly.
            for f,args,kw in [(tech.review_manual,(missing,"b","r"),{"ocr":True}),(tech.review_ledger,(missing,"M01",[]),{"ocr":True}),(tech.extract_batch,(missing,[],True,4,90),{}),(tech._extract_batch_once,(missing,[],True,4,90),{}),(technical_product.analyze_project,(missing,{},[],[]),{"ocr":True}),(office_export.export,(missing,out,("excel",)),{"ocr":True}),(office_export.build_model,(missing,None,{}),{"ocr":True})]:
                with self.assertRaisesRegex(Exception,"PUBLIC_CORE_OCR_NOT_INCLUDED"):f(*args,**kw)
            env={**os.environ,"LZT_TECH_REVIEW_WORKER_SESSION":"fictional-worker-session"}
            r=self.command(BASE/"lztcore/technical_review.py","_extract-worker",stdin=json.dumps({"worker_session":"fictional-worker-session","ocr":True,"files":[]}),env=env)
            self.assertNotEqual(r.returncode,0);self.assertIn("PUBLIC_CORE_OCR_NOT_INCLUDED",r.stderr);self.assertFalse(r.stdout)
    def test_without_optional_components_still_core_and_exclusions_clear(self):
        r=self.command("-S","-m","lztcore","doctor","--cli-only","--json","--require","ocr","--require","print-audit","--require","coverage-review")
        self.assertEqual(r.returncode,3,r.stderr);d=json.loads(r.stdout)
        self.assertEqual(d["features"]["cli"]["state"],"BASE_SUPPORTED_STATIC")
        self.assertEqual(d["ocr_model_presence"],{})
        for key in ("ocr","print-audit","coverage-review"):
            self.assertEqual(d["features"][key]["state"],"NOT_INCLUDED_IN_EDITION")
        self.assertEqual(d["unavailable_requirements"],["ocr","print-audit","coverage-review"])
    def test_removed_backend_dependencies_are_not_imported(self):
        removed={"pymupdf","fitz","easyocr","torch","numpy"}
        for source in (BASE/"lztcore").glob("*.py"):
            t=ast.parse(source.read_text(encoding="utf8"));names=set()
            for node in ast.walk(t):
                if isinstance(node,ast.Import):names.update(i.name.split(".")[0].lower() for i in node.names)
                if isinstance(node,ast.ImportFrom) and node.module:names.add(node.module.split(".")[0].lower())
            self.assertFalse(names&removed,source.name)
        self.assertFalse((BASE/"coverage_review.py").exists());self.assertFalse((BASE/"lztcore/printaudit.py").exists())
