import tempfile,unittest,json,hashlib
from pathlib import Path
from datetime import date,timedelta
from unittest.mock import patch
import openpyxl
from pypdf import PdfReader
from lztcore import quick_import as core,matrix_auto as a,credential_handoff as h,matrix_handoff_link as link

class SupplementExport(unittest.TestCase):
    def test_real_bound_manual_candidate_copy_and_tamper(self):
        try:import pymupdf
        except ImportError:self.skipTest("Optional manual PDF validator unavailable")
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp);root=base/"p";root.mkdir();name="Synthetic Fixture Ltd.";entry="https://services.credit.jiangsu.gov.cn/"
            d={"schema":core.SCHEMA,"source_name":"synthetic.csv","source_sha256":"a"*64,"sheet":0,"sheet_name":"CSV","header_row":1,
             "subjects":[{"id":"R00001","name":name,"role":"发行人","period":"2025-01-01~2025-12-31","identity":"","row":2}],
             "channels":[{"id":"C1","name":"信用江苏","column":4,"url":""}],
             "tasks":[{"id":"R00001-C1","subject":"R00001","channel":"C1","status":core.STATUS_PENDING,"row":2,"column":4}],"warnings":[],"notice":"synthetic"}
            (root/core.FILE).write_text(json.dumps(d,ensure_ascii=False),encoding="utf8");(root/core.PIN).write_text(hashlib.sha256((root/core.FILE).read_bytes()).hexdigest()+"\n",encoding="ascii")
            pin=(root/core.PIN).read_bytes();b=h.bound_matrix(root,"R00001-C1","jiangsu_public",date.today().isoformat(),confirmed=True)
            pdf=base/"synthetic.pdf";doc=pymupdf.open();pg=doc.new_page();pg.insert_text((30,40),name);pg.insert_text((30,60),entry);doc.save(pdf);doc.close()
            candidate=link.candidate_root(root);candidate.mkdir();folder=candidate/"R00001-C1-123456abcdef"
            h.attach_pdf(root,b,pdf,folder,source_url=entry,kind="USER_PRINTED_QUERY_PAGE",user_reported_print_or_download_date=(date.today()-timedelta(days=1)).isoformat(),actual_period="NOT_SUPPORTED",operator_reported_result="UNKNOWN",confirmed=True)
            out,count=a.export_workpaper(root,d);self.assertEqual(count,0)
            manifest=json.loads((out/"export-complete.json").read_text(encoding="utf8"));self.assertEqual(manifest["supplemental_files"],1);self.assertEqual(manifest["evidence_files"],0)
            self.assertFalse((out/"核查证据卷宗.pdf").exists());self.assertEqual(len(PdfReader(out/"辅助证据卷宗-待复核.pdf").pages),1)
            wb=openpyxl.load_workbook(out/"网络核查底稿.xlsx",read_only=True)
            row=list(wb["辅助证据-待复核"].values)[1];self.assertIn("待复核",row[-1]);self.assertEqual((out/row[8]).read_bytes(),pdf.read_bytes())
            primary=list(wb["核查清单"].values)[1];self.assertEqual(primary[4],core.STATUS_PENDING);wb.close()
            self.assertEqual((root/core.PIN).read_bytes(),pin);self.assertEqual(core.load(root),d)
            (folder/"user-provided.pdf").write_bytes(b"tampered")
            out2,count2=a.export_workpaper(root,d);self.assertEqual(count2,0)
            self.assertEqual(json.loads((out2/"export-complete.json").read_text(encoding="utf8"))["supplemental_files"],0)
            self.assertFalse((out2/"辅助证据卷宗-待复核.pdf").exists())

if __name__=="__main__":unittest.main()
