"""Synthetic actual SDK stdio client and standalone commercial CLI tests."""
import asyncio
import copy
from hashlib import sha256
from pathlib import Path
import json
import os
import subprocess
import sys
import tempfile
import unittest

try:
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    SDK_AVAILABLE=True
except ImportError:
    SDK_AVAILABLE=False
from lztcore import workflow
from lztcore import queueplan
from types import SimpleNamespace as NS

BASE=Path(__file__).resolve().parent
CORE=Path(os.environ.get("LZT_TEST_CORE",str(BASE.parent))).resolve()
ADAPTER=BASE/"mcp_adapter.py" if (BASE/"mcp_adapter.py").is_file() else CORE/"lztcore"/"mcp_adapter.py"


def env():
    # Explicit PYTHONPATH to frozen trusted a4 core; no provider or authentication env.
    keep={k:v for k,v in os.environ.items() if k.upper() in {"PATH","SYSTEMROOT","WINDIR","USERPROFILE","TEMP","TMP","HOMEDRIVE","HOMEPATH","COMSPEC","PATHEXT","APPDATA","LOCALAPPDATA"}}
    return {**keep,"PYTHONPATH":str(CORE),"PYTHONDONTWRITEBYTECODE":"1","PYTHONUTF8":"1"}


def put(path,obj):
    path.write_text(json.dumps(obj,ensure_ascii=False),encoding="utf8")


def digest(p): return sha256(p.read_bytes()).hexdigest()


class AdapterTests(unittest.TestCase):
    def setUp(self):
        self.td=tempfile.TemporaryDirectory(prefix="synthetic-test-",dir=BASE)
        self.root=Path(self.td.name)
        self.project=self.root/"case_demo"
        workflow.demo(self.project)
        self.cfg=dict(provider_id="fictional_vendor",provider_host="vendor.example",category="合成行政处罚",
                      entity_identifier="DEMO-I01",identity_source="reviewed_project_record")
        put(self.project/"provider-config.json",self.cfg)
        self.before=digest(self.project/"workflow.db")
    def tearDown(self): self.td.cleanup()

    def cli(self,*args,expect=0):
        result=subprocess.run([sys.executable,"-B","-X","utf8",str(ADAPTER),*args],cwd=BASE,env=env(),
                              capture_output=True,encoding="utf8",timeout=20)
        self.assertEqual(result.returncode,expect,(result.stdout,result.stderr))
        return json.loads(result.stdout) if expect==0 else result.stderr.strip()

    def cmd(self,action,*args,expect=0,confirm=True):
        return self.cli(action,"--root",str(self.root),"--project","case_demo",*args,
                        *(["--confirm"] if confirm else []),expect=expect)

    def prepare(self,matter="M01",expect=0):
        result=self.cmd("prepare-commercial","--matter",matter,"--request","provider-config.json",expect=expect)
        if expect!=0:return result
        run=result["binding_id"]
        b=json.loads((self.project/"_commercial_candidates"/(run+"-binding.json")).read_text(encoding="utf8"))
        req={k:b[k] for k in ("matter_id","subject_id","name","entity_identifier","category","start_date","end_date")}
        records=[dict(record_id="demo-001",name=b["name"],entity_identifier=b["entity_identifier"],category=b["category"],
                      document_no="虚构文号一",record_date="2024-09-01",date_kind="decision",source_url="https://vendor.example/public/doc-1")]
        data=dict(schema="commercial-response-1",binding_id=run,provider_id=b["provider_id"],state="results",request=req,records=records)
        return run,data

    def import_response(self,run,resp,expect=0):
        put(self.project/"provider-response.json",resp)
        return self.cmd("ingest-commercial","--binding",run,"--response","provider-response.json",expect=expect)

    def test_preview_binding_and_exact_byte_pin_cli(self):
        run,data=self.prepare();path=self.project/"provider-response.json"
        put(path,data);before_response=digest(path)
        binding=self.project/"_commercial_candidates"/(run+"-binding.json")
        before_binding=digest(binding);candidate=self.project/"_commercial_candidates"/(run+"-candidate.json")
        out=self.cmd("preview-commercial","--binding",run,"--response",path.name,"--matter","M01",confirm=False)
        self.assertEqual(out["state"],"PREVIEW_ONLY_NOT_IMPORTED")
        self.assertEqual(out["provider_id"],self.cfg["provider_id"])
        self.assertEqual(out["route"],"https://vendor.example")
        self.assertEqual(out["records"][0]["document_no"],"虚构文号一")
        self.assertFalse(out["verified"]);self.assertFalse(out["official_evidence_registered"])
        self.assertFalse(candidate.exists())
        self.assertEqual(before_response,digest(path));self.assertEqual(before_binding,digest(binding))
        self.assertEqual(self.before,digest(self.project/"workflow.db"))
        self.assertEqual(self.cmd("preview-commercial","--binding",run,"--response",path.name,"--matter","M02",confirm=False,expect=3),"SELECTED_MATTER_MISMATCH")
        path.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf8") # byte-only change
        args=("--binding",run,"--response",path.name,"--matter","M01","--preview-digest",out["preview_digest"])
        self.assertEqual(self.cmd("ingest-commercial",*args,expect=3),"PREVIEW_CHANGED_REVIEW_AGAIN")
        self.assertFalse(candidate.exists())
        fresh=self.cmd("preview-commercial","--binding",run,"--response",path.name,"--matter","M01",confirm=False)
        self.assertNotEqual(fresh["preview_digest"],out["preview_digest"])
        args=("--binding",run,"--response",path.name,"--matter","M01","--preview-digest",fresh["preview_digest"])
        self.assertEqual(self.cmd("ingest-commercial",*args,expect=3,confirm=False),"OPERATOR_CONFIRMATION_REQUIRED")
        # Change the independent binding bytes, even if semantically identical.
        saved=binding.read_bytes();binding.write_bytes(saved+b" ")
        self.assertEqual(self.cmd("ingest-commercial",*args,expect=3),"PREVIEW_CHANGED_REVIEW_AGAIN")
        self.assertFalse(candidate.exists());binding.write_bytes(saved)
        out=self.cmd("ingest-commercial",*args)
        self.assertFalse(out["verified"]);self.assertTrue(candidate.exists())
        self.assertEqual(self.before,digest(self.project/"workflow.db"))
        self.assertEqual(self.cmd("preview-commercial","--binding",run,"--response",path.name,confirm=False,expect=3),"CANDIDATE_ALREADY_EXISTS")

    def test_preview_rejects_unexpected_secret_like_and_stale_without_echo(self):
        run,data=self.prepare();path=self.project/"provider-response.json"
        args=("--binding",run,"--response",path.name,"--matter","M01")
        for field,value,expected in (
            ("api_key","SYNTHETIC_NEVER_REFLECT","SCHEMA"),
            ("document_no","token=SYNTHETIC_NEVER_REFLECT","COMMERCIAL_SENSITIVE_VALUE"),
            ("source_url","https://vendor.example/public/13800000000","SOURCE_URL"),
            ("source_url","https://vendor.example/public/sk-SYNTHETIC_NEVER_REFLECT","COMMERCIAL_SENSITIVE_VALUE"),
            ("name","不同虚构主体","ROW_SUBJECT_OR_CATEGORY_MISMATCH"),
        ):
            bad=copy.deepcopy(data);bad["records"][0][field]=value;put(path,bad)
            result=self.cmd("preview-commercial",*args,confirm=False,expect=3)
            self.assertEqual(result,expected);self.assertNotIn("SYNTHETIC_NEVER_REFLECT",result)
        put(path,data)
        self.assertEqual(self.before,digest(self.project/"workflow.db"))
        workflow.update(self.project,"M01","pause","synthetic stale")
        self.assertEqual(self.cmd("preview-commercial",*args,confirm=False,expect=3),"STALE_REVIEW")
        workflow.update(self.project,"M01","approve","synthetic reapproval")
        self.assertEqual(self.cmd("preview-commercial",*args,confirm=False,expect=3),"STALE_REVIEW")
        # An independently approved natural-person task cannot create a commercial binding.
        workflow.update(self.project,"M02","approve","synthetic director review")
        self.assertEqual(self.prepare("M02",expect=3),"CORPORATE_ONLY")
        self.assertFalse((self.project/"_commercial_candidates"/(run+"-candidate.json")).exists())

    def test_actual_commercial_cli_import_and_no_ledger_mutation(self):
        run,data=self.prepare()
        out=self.import_response(run,data)
        self.assertFalse(out["verified"])
        self.assertFalse(out["official_evidence_registered"])
        actual=json.loads((self.project/"_commercial_candidates"/(run+"-candidate.json")).read_text(encoding="utf8"))
        self.assertEqual(actual["source_kind"],"COMMERCIAL_UNVERIFIED")
        self.assertEqual(actual["query_state"],"results")
        self.assertEqual(actual["records"][0]["date_kind"],"decision")
        self.assertEqual(digest(self.project/"workflow.db"),self.before)
        # Same binding must not overwrite a previously imported candidate.
        candidate=self.project/"_commercial_candidates"/(run+"-candidate.json")
        before=digest(candidate)
        self.import_response(run,data,expect=2)
        self.assertEqual(digest(candidate),before)

    def test_empty_partial_failed_not_certified(self):
        for state in ("empty","partial","rate_limited","auth_required","failed","not_run"):
            run,data=self.prepare()
            data["state"]=state; data["records"]=[]
            out=self.import_response(run,data)
            self.assertEqual(out["query_state"],state)
            self.assertEqual(out["state"],"PENDING_HUMAN_REVIEW")
            self.assertFalse(out["verified"])
        self.assertEqual(digest(self.project/"workflow.db"),self.before)

    def test_wrong_identity_source_period_and_duplicate(self):
        run,data=self.prepare()
        for field,value in (("entity_identifier","DEMO-X"),("name","其他虚构发行人"),("record_date","2026-01-01"),
                            ("date_kind","executed"),("source_url","https://other.example/doc"),
                            ("source_url","https://vendor.example/doc?token=synthetic"),
                            ("source_url","https://vendor.example/secret/value"),("source_url","https://vendor.example/../doc"),
                            ("source_url","https://vendor.example.evil.example/doc")):
            bad=copy.deepcopy(data); bad["records"][0][field]=value
            self.assertIn(self.import_response(run,bad,expect=3),
                          ("ROW_SUBJECT_OR_CATEGORY_MISMATCH","OUTSIDE_REVIEW_PERIOD","DATE_KIND","SOURCE_URL"))
        bad=copy.deepcopy(data); bad["records"].append(dict(bad["records"][0],record_id="demo-002"))
        self.assertEqual(self.import_response(run,bad,expect=3),"DUPLICATE_DOCUMENT")
        bad=copy.deepcopy(data); bad["request"]["subject_id"]="C01"
        self.assertEqual(self.import_response(run,bad,expect=3),"REQUEST_MISMATCH")
        bad=copy.deepcopy(data); bad["provider_id"]="different"
        self.assertEqual(self.import_response(run,bad,expect=3),"RESPONSE_BINDING")
        bad=copy.deepcopy(data); bad["records"][0]["unexpected"]="synthetic"
        self.assertEqual(self.import_response(run,bad,expect=3),"SCHEMA")
        self.assertFalse((self.project/"_commercial_candidates"/(run+"-candidate.json")).exists())
        self.assertEqual(digest(self.project/"workflow.db"),self.before)

    def test_require_review_and_confirmation_and_reject_paths(self):
        self.assertEqual(self.prepare("M02",expect=3),"PLAN_APPROVAL_REQUIRED")
        self.assertEqual(self.cmd("prepare-commercial","--matter","M01","--request","provider-config.json",confirm=False,expect=3),"OPERATOR_CONFIRMATION_REQUIRED")
        self.assertEqual(self.cmd("prepare-commercial","--matter","M01","--request","../outside.json",expect=3),"JSON_BASENAME")
        self.assertEqual(self.cli("prepare-commercial","--root",str(self.root),"--project","../case_demo","--matter","M01","--request","provider-config.json","--confirm",expect=3),"PROJECT_ID")
        run,data=self.prepare(); workflow.update(self.project,"M01","pause","synthetic stale")
        self.assertEqual(self.import_response(run,data,expect=3),"STALE_REVIEW")

    def test_real_style_identifier_checksum_not_bypassed(self):
        self.cfg["provider_host"]="fictional-provider.invalid"
        self.cfg["entity_identifier"]="DEMO-I01"
        put(self.project/"provider-config.json",self.cfg)
        self.prepare(expect=2)

    def test_hardlink_input_rejected(self):
        target=self.project/"provider-config.json"
        hard=self.project/"hard.json"
        try: os.link(target,hard)
        except OSError: self.skipTest("hardlinks unavailable")
        self.assertEqual(self.cmd("prepare-commercial","--matter","M01","--request","hard.json",expect=3),"ORDINARY_FILE")

    async def actual_session(self, args, private):
        server=StdioServerParameters(command=sys.executable,args=["-B","-X","utf8",str(ADAPTER),"serve",*args],
                                     env={"PYTHONPATH":str(CORE),"PYTHONDONTWRITEBYTECODE":"1","PYTHONUTF8":"1"},cwd=str(BASE))
        async with stdio_client(server) as (reader,writer):
            async with ClientSession(reader,writer) as session:
                init=await session.initialize()
                self.assertEqual(init.protocolVersion,"2025-11-25")
                tools=await session.list_tools()
                names={x.name for x in tools.tools}
                want={"official_sites","suggest_review_scope"}|({"project_matter_status"} if private else set())
                self.assertEqual(names,want)
                for tool in tools.tools:
                    self.assertTrue(tool.annotations.readOnlyHint)
                    self.assertFalse(tool.annotations.openWorldHint)
                sites=await session.call_tool("official_sites",{})
                self.assertFalse(sites.isError)
                self.assertGreaterEqual(len(sites.structuredContent["sites"]),10)
                self.assertFalse(sites.structuredContent["verified"])
                self.assertTrue(all(s["auto_run"] is False for s in sites.structuredContent["sites"]))
                review=await session.call_tool("suggest_review_scope",{"project_type":"IPO","role":"发行人"})
                self.assertFalse(review.isError)
                self.assertFalse(review.structuredContent["verified"])
                bad=await session.call_tool("suggest_review_scope",{"project_type":"../secret","role":"发行人"})
                self.assertTrue(bad.isError)
                if private:
                    result=await session.call_tool("project_matter_status",{"matter_id":"M01"})
                    self.assertFalse(result.isError)
                    out=result.structuredContent
                    self.assertEqual(out["review_state"],"approved")
                    self.assertEqual(out["evidence_registrations"],1)
                    self.assertFalse(out["verified"])
                    self.assertEqual(out["jobs"][0]["site"],"demo")
                    self.assertEqual(out["jobs"][0]["state"],"BLOCKED")
                    self.assertEqual(out["jobs"][0]["stop_reason"],"captcha")
                    serial=json.dumps(out,ensure_ascii=False)
                    for marker in ("虚构甲发行人","虚构演练材料","sample.txt","sha256","claim_id","pause_id",str(self.root)):
                        self.assertNotIn(marker,serial)
                    for denied in ("M02","../outside","M01/../../outside"):
                        result=await session.call_tool("project_matter_status",{"matter_id":denied})
                        self.assertTrue(result.isError)
                        self.assertNotIn(denied,str(result))

    @unittest.skipUnless(SDK_AVAILABLE,"optional MCP SDK unavailable")
    def test_actual_sdk_stdio_default_and_selected_status(self):
        asyncio.run(self.actual_session([],False))
        # Queue a real synthetic task, claim and pause; subsequent stdio is strictly read-only.
        q=lambda action,**kwargs:queueplan.run(NS(root=self.project,action=action,site="demo",**kwargs))
        q("add",matter="M01"); claim=q("claim",matter="M01")["claim_id"]
        q("checkpoint",claim_id=claim,step="opened"); q("pause",claim_id=claim,reason="captcha")
        before={n:digest(self.project/n) for n in ("workflow.db","queueplan.db")}
        asyncio.run(self.actual_session(["--root",str(self.root),"--project","case_demo","--allow-matter","M01"],True))
        self.assertEqual(before,{n:digest(self.project/n) for n in before})
        self.assertFalse((self.project/"_commercial_candidates").exists())

    @unittest.skipUnless(SDK_AVAILABLE,"optional MCP SDK unavailable")
    def test_public_mode_does_not_open_project(self):
        # Start with an explicit project but no allowlist: refuse prior to MCP transport initialization.
        r=subprocess.run([sys.executable,"-B",str(ADAPTER),"serve","--root",str(self.root),"--project","case_demo"],
                         cwd=BASE,env=env(),capture_output=True,encoding="utf8",timeout=8,input="")
        self.assertEqual(r.returncode,3)
        self.assertEqual(r.stderr.strip(),"PROJECT_OPT_IN_REQUIRED")
        self.assertEqual(r.stdout,"")

if __name__=="__main__":
    unittest.main(verbosity=2)


