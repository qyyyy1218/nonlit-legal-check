import tempfile,unittest,json
from pathlib import Path
from unittest.mock import patch
import openpyxl
from lztcore import matrix_auto as a
from test_matrix_auto import sample,fake_capture

class ArchiveNaming(unittest.TestCase):
    def test_export_readable_names_and_preserve_original(self):
        with tempfile.TemporaryDirectory() as tmp:
            root,doc=sample(Path(tmp));t,subject,channel=a.pending_for(doc)[0]
            with patch.object(a,"capture_cninfo",side_effect=fake_capture):
                r,folder=a.run_once(root,t,subject,channel,"2026-12-28",None)
            out,count=a.export_workpaper(root,doc)
            self.assertEqual(count,2)
            manifest=json.loads((out/"export-complete.json").read_text(encoding="utf8"))
            workbook=openpyxl.load_workbook(out/"网络核查底稿.xlsx",read_only=True)
            entries=list(workbook["证据索引"].values)[1:];workbook.close()
            for i,(row,artifact) in enumerate(zip(entries,r["artifacts"]),1):
                dest=out/row[6];original=folder/artifact["file"]
                self.assertIn(subject["name"],dest.parent.name)
                self.assertIn(channel["name"],dest.name)
                self.assertIn(f"-{i:02d}-",dest.name)
                self.assertIn(artifact["kind"],dest.name)
                self.assertEqual(dest.read_bytes(),original.read_bytes())
                self.assertEqual(manifest["files"][row[6]],artifact["sha256"])
            self.assertIn("20261228",Path(entries[0][6]).name)
            self.assertTrue((folder/"query-fixture.pdf").exists())
            self.assertEqual(a.receipts(root)[t["id"]][0],r)

    def test_date_paths_and_unicode(self):
        self.assertEqual(a.archive_date({"captured_at":"2026-12-27T23:55:00Z"},{"finished_at":"2026-12-27T01:00:00Z"}),"20261228")
        whole=a.archive_component("../../A: /?*\\",40)
        self.assertNotRegex(whole,r'[<>:"/\\|?*]')
        self.assertFalse(whole.startswith("."));self.assertNotEqual(a.archive_component("CON",30),"CON")
        self.assertLessEqual(len(a.archive_component("😀"*20,8).encode("utf-16-le"))//2,8)
        task={"id":"R00002-C6"};subject={"id":"R00002","name":"甲"*99};site={"name":"乙"*99}
        target=a.archive_target(Path("C:/")/("p"*220),task,subject,site,{"finished_at":"2026-12-28T00:00:00Z"},{"kind":"查询页"},1)
        self.assertEqual(target.name,"R00002-C6-01-查询页-20261228.pdf")
        self.assertEqual(target.parent.name,"证据原件")

if __name__=="__main__":unittest.main()
