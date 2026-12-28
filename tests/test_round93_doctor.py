"""R93 diagnostics: offline, no optional import, no native GUI or models started."""
from pathlib import Path
import contextlib
import io
import json
import os
import tomllib
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from lztcore import doctor

BASE=Path(__file__).resolve().parent.parent

class DoctorTests(unittest.TestCase):
    def cmd(self,*args,rc=0,no_site=False):
        cmd=[sys.executable,"-B","-X","utf8"]+(["-S"] if no_site else [])+["-m","lztcore","doctor",*args]
        env=os.environ.copy()
        if no_site:env.pop("PYTHONPATH",None);env["PYTHONNOUSERSITE"]="1"
        res=subprocess.run(cmd,cwd=BASE,env=env,capture_output=True,encoding="utf8",timeout=20)
        self.assertEqual(res.returncode,rc,(res.stdout,res.stderr))
        return json.loads(res.stdout)
    def test_actual_no_site_optional_absent(self):
        out=self.cmd("--json","--cli-only",no_site=True)
        self.assertEqual(out["exit_code"],0)
        self.assertEqual(out["base_mode"],"cli")
        self.assertEqual(out["features"]["cli"]["state"],"BASE_SUPPORTED_STATIC")
        self.assertTrue(all(v["state"]=="MODULE_NOT_FOUND" for v in out["packages"].values()))
        out=self.cmd("--json","--cli-only","--require","word-report","--require","mcp",no_site=True,rc=3)
        self.assertEqual(out["unavailable_requirements"],["word-report","mcp"])
        out=self.cmd("--json","--cli-only","--require","wide-template","--require","ocr",no_site=True,rc=3)
        self.assertEqual(out["unavailable_requirements"],["wide-template","ocr"])
        self.assertIn("defusedxml",out["features"]["wide-template"]["missing"])
        self.assertEqual(out["features"]["ocr"]["state"],"NOT_INCLUDED_IN_EDITION")
        self.assertNotIn("defusedxml",out["features"]["wide-excel"]["missing"])
    def test_current_environment_report_no_optional_import(self):
        before={n for n in sys.modules if n.split(".")[0] in {v[0] for v in doctor.DEPENDENCIES.values()}}
        out=doctor.report(cli_only=True)
        after={n for n in sys.modules if n.split(".")[0] in {v[0] for v in doctor.DEPENDENCIES.values()}}
        self.assertEqual(before,after)
        self.assertEqual(out["exit_code"],0)
        self.assertNotIn(str(Path.home()),json.dumps(out,ensure_ascii=False))
        self.assertIn("未导入第三方",out["notice"])
    def test_bad_tk_and_old_python(self):
        unknown=dict(state="TK_UNAVAILABLE",tk_version=None,tcl_version=None)
        with patch.object(doctor,"tk_status",return_value=unknown):
            self.assertEqual(doctor.report()["exit_code"],2)
            self.assertEqual(doctor.report(cli_only=True)["exit_code"],0)
            self.assertEqual(doctor.report(cli_only=True,required=["gui"])["exit_code"],3)
        with patch.object(doctor,"tk_status",side_effect=AssertionError("Must not check old Python")),patch.object(doctor,"package_status",side_effect=AssertionError("Must not probe old Python")):
            self.assertEqual(doctor.report((3,10,8),cli_only=True)["exit_code"],2)
    def test_package_versions_and_broken_metadata(self):
        with patch.object(doctor.import_util,"find_spec",return_value=object()):
            for name,version,state in [
                ("openpyxl","3.1","PRESENT_VERSION_OK_UNTESTED"),("openpyxl","4.0","VERSION_OUT_OF_RANGE"),
                ("openpyxl","3.0.10","VERSION_OUT_OF_RANGE"),("mcp","1.27.2","PRESENT_VERSION_OK_UNTESTED"),
                ("mcp","1.27.1","VERSION_OUT_OF_RANGE"),("mcp","1.27.2rc1","VERSION_UNCERTAIN"),
                ("defusedxml","0.7.1.post1+local","PRESENT_VERSION_OK_UNTESTED"),("pypdf","5.0","PRESENT_VERSION_OK_UNTESTED"),
                ("Pillow","10.1","PRESENT_VERSION_OK_UNTESTED")]:
                with patch.object(doctor.metadata,"version",return_value=version):self.assertEqual(doctor.package_status(*doctor.DEPENDENCIES[name])["state"],state)
            with patch.object(doctor.metadata,"version",side_effect=UnicodeDecodeError("utf8",b"\xff",0,1,"bad")):
                self.assertEqual(doctor.package_status(*doctor.DEPENDENCIES["mcp"])["state"],"VERSION_UNAVAILABLE")
        with patch.object(doctor.import_util,"find_spec",return_value=None),patch.object(doctor.metadata,"version",return_value="1.27.2"):
            self.assertEqual(doctor.package_status(*doctor.DEPENDENCIES["mcp"])["state"],"MODULE_NOT_FOUND")
    def test_edition_never_probes_ocr_or_model_files(self):
        with patch("pathlib.Path.home",side_effect=AssertionError("must not read model location")):
            states=doctor.report(cli_only=True)
        self.assertEqual(states["ocr_model_presence"],{})
        self.assertTrue({"EasyOCR","numpy","torch"}.isdisjoint(states["packages"]))
        for name in ("ocr","print-audit","coverage-review"):
            self.assertEqual(states["features"][name]["state"],"NOT_INCLUDED_IN_EDITION")
    def test_constraints_match_pyproject(self):
        data=tomllib.loads((BASE/"pyproject.toml").read_text(encoding="utf8"))
        self.assertEqual(data["project"]["requires-python"],">=3.11")
        self.assertEqual(data["project"]["dependencies"],[])
        self.assertIn("Private :: Do Not Upload",data["project"]["classifiers"])
        self.assertEqual(data["project"]["optional-dependencies"]["template"],["openpyxl>=3.1,<4","defusedxml>=0.7.1,<1"])
        self.assertFalse(any(x.lower().startswith("numpy") for g in data["project"]["optional-dependencies"].values() for x in g))
        declared={x.lower() for group in data["project"]["optional-dependencies"].values() for x in group}
        expected=set()
        for module,dist,lower,upper in doctor.DEPENDENCIES.values():
            if lower or upper:
                expression=",".join(x for x in (">="+".".join(map(str,lower)) if lower else "","<"+".".join(map(str,upper)) if upper else "") if x)
                expected.add((dist+expression).lower())
        self.assertEqual(expected | {"pypdf>=5,<8"},declared)
    @unittest.skipUnless(os.name=="nt","Windows launcher")
    def test_actual_launcher_doctor_only(self):
        res=subprocess.run(["cmd.exe","/d","/c","start-local.cmd --doctor"],cwd=BASE,capture_output=True,encoding="utf8",timeout=20)
        self.assertEqual(res.returncode,0,(res.stdout,res.stderr))
        self.assertIn("离线环境诊断",res.stdout)
        self.assertIn("退出码：0",res.stdout)
        self.assertIn("wide-template",res.stdout)
        self.assertIn("defusedxml",res.stdout)
        self.assertIn("PUBLIC_CORE_FEATURE_NOT_INCLUDED",res.stdout)
        self.assertNotIn(chr(65533),res.stdout)
    def test_optional_feature_specific_require_and_human(self):
        ready=lambda *_:dict(state="PRESENT_VERSION_OK_UNTESTED",version="1.2",constraint=None,present=True)
        tk=dict(state="PRESENT_UNTESTED_DISPLAY",tk_version="8.6",tcl_version="8.6.13")
        with patch.object(doctor,"package_status",side_effect=ready),patch.object(doctor,"tk_status",return_value=tk),patch.object(doctor.import_util,"find_spec",return_value=object()):
            r=doctor.report(required=["mcp","word-report"])
            self.assertEqual(r["exit_code"],0)
            self.assertEqual(r["features"]["mcp"]["state"],"PRESENT_UNTESTED")
            self.assertEqual(doctor.report(required=["ocr"])["exit_code"],3)
            self.assertIn("本诊断不会执行",doctor.human(r))
        with patch.object(doctor,"package_status",side_effect=ready),patch.object(doctor,"tk_status",return_value=tk),patch.object(doctor.import_util,"find_spec",return_value=None):
            self.assertEqual(doctor.report(required=["ocr"])["exit_code"],3)


    def test_specific_missing_packages_do_not_disable_unrelated_features(self):
        ready=lambda *_:dict(state="PRESENT_VERSION_OK_UNTESTED",version="1.2",constraint=None,present=True)
        missing=dict(state="MODULE_NOT_FOUND",version=None,constraint=None,present=False)
        tk=dict(state="PRESENT_UNTESTED_DISPLAY",tk_version="8.6",tcl_version="8.6.13")
        for module,feature,unrelated in (("defusedxml","wide-template","wide-excel"),("pypdf","pdf-text","wide-excel")):
            with self.subTest(module=module),patch.object(doctor,"package_status",side_effect=lambda name,*a:missing if name==module else ready()), \
                 patch.object(doctor,"tk_status",return_value=tk),patch.object(doctor.import_util,"find_spec",return_value=object()):
                r=doctor.report(required=[feature])
                self.assertEqual(r["exit_code"],3)
                self.assertEqual(r["features"][feature]["missing"],[module])
                self.assertEqual(doctor.report(required=[unrelated])["exit_code"],0)
                self.assertEqual(doctor.report()["exit_code"],0)
    def blocked_module_cli(self,module,*args):
        # Isolated subprocess with installed environment unchanged. Exercise
        # actual package entry through import blocker, never install/uninstall.
        script="""import sys,importlib.abc,runpy
name=sys.argv[1]
class Block(importlib.abc.MetaPathFinder):
    def find_spec(self,fullname,path=None,target=None):
        if fullname==name or fullname.startswith(name+'.'):
            raise ModuleNotFoundError('synthetic blocked module')
sys.meta_path.insert(0,Block())
sys.argv=['lztcore',*sys.argv[2:]]
runpy.run_module('lztcore',run_name='__main__')
"""
        return subprocess.run([sys.executable,"-B","-X","utf8","-c",script,module,*map(str,args)],
                          cwd=BASE,capture_output=True,encoding="utf8",timeout=35)
    def test_actual_individually_blocked_doctor_entries(self):
        for module,feature in (("defusedxml","wide-template"),("pypdf","pdf-text")):
            with self.subTest(module=module):
                r=self.blocked_module_cli(module,"doctor","--cli-only","--json","--require",feature)
                self.assertEqual(r.returncode,3,(r.stdout,r.stderr))
                d=json.loads(r.stdout)
                self.assertEqual(d["packages"][module]["state"],"MODULE_NOT_FOUND")
                self.assertIn(module,d["features"][feature]["missing"])
                self.assertNotIn(str(Path.home()),r.stdout)
    def test_actual_generic_and_template_export_dependency(self):
        if not all(__import__("importlib").util.find_spec(n) for n in ("openpyxl","defusedxml")):
            self.skipTest("template extra unavailable for positive local test")
        ledger={"project":"SYNTHETIC","records":[{"id":"T01","sheet":1,"group":1,
            "subject_id":"S01","subject":"Fictional Company","role":"发行人","site":"信用",
            "status":"pending","remarks":"synthetic only","evidence":[]}]}
        with tempfile.TemporaryDirectory(prefix="doctor-template-fictional-") as td:
            base=Path(td);src=base/"ledger.json";src.write_text(json.dumps(ledger,ensure_ascii=False),"utf8")
            generic=base/"generic";new=base/"template-export";blocked=base/"blocked"
            r=self.blocked_module_cli("defusedxml","wide","export",src,generic,"--confirm")
            self.assertEqual(r.returncode,0,(r.stdout,r.stderr))
            template=generic/"wide.xlsx"
            import hashlib
            sha=hashlib.sha256(template.read_bytes()).hexdigest()
            r=self.blocked_module_cli("defusedxml","wide","export",src,blocked,"--template",template,"--confirm")
            self.assertEqual(r.returncode,2,(r.stdout,r.stderr))
            self.assertIn("ModuleNotFoundError",r.stderr)
            self.assertFalse(blocked.exists())
            r=subprocess.run([sys.executable,"-B","-X","utf8","-m","lztcore","wide","export",str(src),str(new),"--template",str(template),"--confirm"],
                cwd=BASE,capture_output=True,encoding="utf8",timeout=35)
            self.assertEqual(r.returncode,0,(r.stdout,r.stderr))
            self.assertTrue(json.loads(r.stdout)["template"])
            self.assertEqual(hashlib.sha256(template.read_bytes()).hexdigest(),sha)
            self.assertTrue((new/"wide.xlsx").is_file())

if __name__=="__main__":unittest.main()
