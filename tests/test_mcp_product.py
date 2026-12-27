import asyncio
from pathlib import Path
import os
import sys
import tempfile
from unittest import TestCase, skipUnless
from unittest.mock import patch
from lztcore import mcp_adapter, workflow

try:
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    SDK=True
except ImportError:
    SDK=False

BASE=Path(__file__).resolve().parent.parent

class ProductMCPTests(TestCase):
    def test_sdk_diagnostic_matches_launch_gate(self):
        from unittest.mock import patch
        from lztcore import doctor
        for version in ("1.28", "1.27.2", "1.28.0", "1.28.0rc1", "2.0.0"):
            with patch.object(doctor.import_util, "find_spec", return_value=object()), patch.object(doctor.metadata, "version", return_value=version):
                result = doctor.package_status("mcp", "mcp", (1,27,2), (2,))
                self.assertEqual(result["state"] == "PRESENT_VERSION_OK_UNTESTED", mcp_adapter.sdk_compatible(version))

    def test_pinned_site_catalog_and_sdk_floor(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)
            data=(BASE/"lztcore"/"site_catalog.json").read_bytes()
            (p/"site_catalog.json").write_bytes(data.replace(b"creditchina.gov.cn", b"fakechina.example")+b" ")
            with patch("lztcore.mcp_adapter.files",return_value=p):
                with self.assertRaisesRegex(mcp_adapter.Refused,"CATALOG_HASH"):
                    mcp_adapter.site_catalog()
        self.assertTrue(mcp_adapter.sdk_compatible("1.27.2"))
        self.assertTrue(mcp_adapter.sdk_compatible("1.30.0"))
        for version in ("1.27.1","1.0.0","2.0.0","1.27.2rc1","1.27.2.dev1"):
            self.assertFalse(mcp_adapter.sdk_compatible(version))

    @skipUnless(SDK,"optional MCP SDK unavailable")
    def test_actual_wrapper_replaced_project_database_rejected(self):
        async def scenario(root):
            a=root/"case_a";b=root/"case_b"
            workflow.demo(a); workflow.demo(b)
            workflow.update(b,"M01","pause","synthetic second project")
            params=StdioServerParameters(command=sys.executable,
               args=["-B","-X","utf8","-m","lztcore","mcp","serve","--root",str(root),"--project","case_a","--allow-matter","M01"],
               cwd=str(BASE),env={"PYTHONUTF8":"1"})
            async with stdio_client(params) as (rd,wr):
                async with ClientSession(rd,wr) as client:
                    await client.initialize()
                    first=await client.call_tool("project_matter_status",{"matter_id":"M01"})
                    self.assertFalse(first.isError)
                    self.assertEqual(first.structuredContent["review_state"],"approved")
                    other=await client.call_tool("project_matter_status",{"matter_id":"M02"})
                    self.assertTrue(other.isError)
                    os.replace(a/"workflow.db",root/"a-backup.db")
                    os.replace(b/"workflow.db",a/"workflow.db")
                    replaced=await client.call_tool("project_matter_status",{"matter_id":"M01"})
                    self.assertTrue(replaced.isError)
                    self.assertIn("PROJECT_REPLACED",str(replaced))
                    self.assertNotIn("paused",str(replaced))
                    self.assertNotIn(str(root),str(replaced))
                    other=await client.call_tool("project_matter_status",{"matter_id":"M02"})
                    self.assertTrue(other.isError)
                    both=await client.call_tool("project_matter_status",{"matter_id":"M01","project":"case_b"})
                    self.assertTrue(both.isError)
        with tempfile.TemporaryDirectory(prefix="lzt-mcp-replacement-") as tmp:
            asyncio.run(scenario(Path(tmp)))
