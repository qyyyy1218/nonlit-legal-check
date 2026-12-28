import tempfile,unittest,json,time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from pypdf import PdfWriter,PdfReader
import openpyxl
from lztcore import case_import as c,quick_import as q,matrix_auto as a

def sample(root,period="最近一年"):
    f=root/"fictional.xlsx";w=openpyxl.Workbook();t=w.active
    t.append(["查询对象","身份/职务","核查期间","巨潮资讯网","信用中国"])
    t.append(["虚构甲股份有限公司","发行人",period,None,None]);w.save(f)
    b,sha=c.read_source(f);tabs,links=c.workbook(f,b);doc=q.read(tabs,sha,links,f.name)
    return q.save(root/"project",doc,f),doc

def fake_capture(context,term,start,end,folder,max_docs,stop):
    from pypdf.generic import DictionaryObject,NameObject,DecodedStreamObject
    stamp="2026-12-28 11:00:00+08:00"
    artifacts=[]
    for file,kind,url in (("query-fixture.pdf","查询页",a.ENTRY),("original-fixture.pdf","公告原件",a.pdf_url("finalpage/2026-12-28/123456.PDF"))):
        pdf=folder/file;writer=PdfWriter();page=writer.add_blank_page(width=595,height=842)
        font=DictionaryObject({NameObject("/Type"):NameObject("/Font"),NameObject("/Subtype"):NameObject("/Type1"),NameObject("/BaseFont"):NameObject("/Helvetica")})
        page[NameObject("/Resources")]=DictionaryObject({NameObject("/Font"):DictionaryObject({NameObject("/F1"):writer._add_object(font)})})
        stream=DecodedStreamObject();stream.set_data(f"BT /F1 8 Tf 20 800 Td ({stamp}) Tj 0 -12 Td ({url}) Tj ET".encode("ascii"))
        page[NameObject("/Contents")]=writer._add_object(stream)
        with pdf.open("wb") as f:writer.write(f)
        writer.close();art=a.pdf_info(pdf);art.update(kind=kind,url=url,title="合成测试")
        if kind=="查询页":art["captured_at"]=stamp
        artifacts.append(art)
    return {"status":a.STATUS_CAPTURED,"scope":"合成测试范围，非真实查询","total":1,"downloaded":1,"notes":[],"artifacts":artifacts}

class AutoTests(unittest.TestCase):
    def test_period_and_allowlist(self):
        self.assertEqual(a.period("最近三年","2026-12-28"),("2023-12-28","2026-12-28"))
        self.assertEqual(a.period("始：2025-01-01；止：2025-12-31","2026-12-28"),("2025-01-01","2025-12-31"))
        self.assertEqual(a.period("最近一年","2024-02-29"),("2023-02-28","2024-02-29"))
        self.assertEqual(a.period("2025.1.1至2026/12/28","2026-12-28"),("2025-01-01","2026-12-28"))
        self.assertIsNone(a.supported("信用中国"))
        for value in ("","最近十年","2026-02-03至2026-01-02"):
            with self.assertRaises((a.Stop,ValueError)):a.period(value,"2026-12-28")
        for bad in ("https://evil.test/a.pdf","finalpage/2026-12-28/1.pdf?secret=1","../1.PDF"):
            with self.assertRaises(a.Stop):a.pdf_url(bad)
    def test_form_response_binding(self):
        r=SimpleNamespace(url=a.FORM_RESPONSE,request=SimpleNamespace(method="POST",post_data="searchkey=TEST&seDate=2026-01-01~2026-12-28&pageNum=1"))
        self.assertTrue(a.response_matches(r,"TEST","2026-01-01","2026-12-28"))
        self.assertFalse(a.response_matches(r,"OTHER","2026-01-01","2026-12-28"))
        r.url="https://evil.test/new/hisAnnouncement/query";self.assertFalse(a.response_matches(r,"TEST","2026-01-01","2026-12-28"))
    def test_receipt_bind_export_and_tamper(self):
        with tempfile.TemporaryDirectory() as tmp:
            root,doc=sample(Path(tmp));tasks=a.pending_for(doc);self.assertEqual(len(tasks),1);t,subject,channel=tasks[0]
            with patch.object(a,"capture_cninfo",side_effect=fake_capture):
                r,folder=a.run_once(root,t,subject,channel,"2026-12-28",None)
            self.assertEqual(r["status"],a.STATUS_CAPTURED)
            self.assertEqual(len(a.receipts(root)),1)
            self.assertEqual(len(a.receipts(root,t["id"])),1)
            out,count=a.export_workpaper(root,doc);self.assertEqual(count,2)
            self.assertEqual(len(PdfReader(out/"核查证据卷宗.pdf").pages),2)
            wb=openpyxl.load_workbook(out/"网络核查底稿.xlsx",read_only=True)
            matrix_rows=list(wb["核查矩阵"].values);self.assertEqual(len(matrix_rows),2);self.assertIn("待复核",matrix_rows[1][3]);self.assertIn("待核",matrix_rows[1][4])
            rows=list(wb["核查清单"].values);self.assertEqual(len(rows),3)
            self.assertIn("待复核",rows[1][4]);self.assertIn("待核",rows[2][4])
            self.assertEqual(len(list(wb["证据索引"].values)),3);wb.close()
            # A forged receipt cannot be associated even if its PDF hash matches.
            rf=folder/"receipt.json";r["subject"]="其他对象";rf.write_text(json.dumps(r,ensure_ascii=False),encoding="utf-8")
            self.assertEqual(a.receipts(root),{})
            r["subject"]=subject["name"];valid=r["artifacts"];r["artifacts"]=[];rf.write_text(json.dumps(r,ensure_ascii=False),encoding="utf-8");self.assertEqual(a.receipts(root),{})
            r["artifacts"]=valid;rf.write_text(json.dumps(r,ensure_ascii=False),encoding="utf-8")
            (folder/"original-fixture.pdf").write_bytes(b"changed")
            self.assertEqual(a.receipts(root),{})
    def test_missing_period_does_not_open_any_site(self):
        with tempfile.TemporaryDirectory() as tmp:
            root,doc=sample(Path(tmp),period="");t,subject,channel=a.pending_for(doc)[0]
            with patch.object(a,"capture_cninfo",side_effect=AssertionError("must not query")):
                r,_=a.run_once(root,t,subject,channel,"2026-12-28",None)
            self.assertEqual(r["status"],a.STATUS_STOPPED)
            self.assertFalse(r["artifacts"])

class AutoGuiTests(unittest.TestCase):
    def test_automatic_button_worker_and_export_actual_ui(self):
        import tkinter as tk
        from lztcore import quick_import_ui as ui
        with tempfile.TemporaryDirectory() as tmp:
            root,doc=sample(Path(tmp));r=tk.Tk();self.addCleanup(r.destroy)
            v=ui.open_project(r,root);r.update()
            self.assertEqual(str(v.auto_btn.cget("state")),"normal")
            def mock_batch(root,doc,anchor,progress,stop):
                t,s,c=a.pending_for(doc)[0];progress(1,1,t["id"],"正在核查")
                with patch.object(a,"capture_cninfo",side_effect=fake_capture):
                    result,folder=a.run_once(root,t,s,c,anchor,None)
                progress(1,1,t["id"],result["status"]);return 1
            with patch.object(ui.simpledialog,"askstring",return_value="2026-12-28"),patch.object(ui.messagebox,"askyesno",return_value=True),patch.object(a,"run_batch",side_effect=mock_batch):
                v.auto_btn.invoke()
                end=time.monotonic()+15
                while v.worker is not None and time.monotonic()<end:r.update();time.sleep(.05)
            self.assertIsNone(v.worker);self.assertEqual(len(v.observed),1)
            self.assertEqual(str(v.auto_btn.cget("state")),"disabled")
            with patch.object(ui.messagebox,"showinfo") as info:
                v.export_btn.invoke();end=time.monotonic()+15
                while v.worker is not None and time.monotonic()<end:r.update();time.sleep(.05)
                self.assertTrue(info.called)
            self.assertTrue(any(root.glob("网核底稿-*/核查证据卷宗.pdf")))
