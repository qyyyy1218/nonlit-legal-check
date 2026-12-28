"""R209 actual hidden matrix card + local PDF candidate linkage, synthetic only."""
import json,hashlib,tempfile,tkinter as tk,unittest
from pathlib import Path
from unittest.mock import patch
try:
    import pymupdf
except (ImportError,OSError):
    pymupdf=None
from lztcore import quick_import as core,matrix_handoff_link as link
from lztcore.quick_import_ui import MatrixView
NAME="Synthetic Fixture Ltd.";ENTRY="https://services.credit.jiangsu.gov.cn/"
def h(p):return hashlib.sha256(p.read_bytes()).hexdigest()
class R209Test(unittest.TestCase):
    def test_missing_parser_refuses_before_pdf_read_or_attachment(self):
        from lztcore import credential_handoff as handoff
        with patch("importlib.util.find_spec",return_value=None):
            self.assertFalse(handoff.pdf_parser_present())
            with self.assertRaisesRegex(handoff.Refused,"PDF_OPTIONAL_PARSER_UNAVAILABLE"):
                handoff.inspect_pdf(b"not-a-pdf",None,"")

    @unittest.skipIf(pymupdf is None,"Optional source-only PyMuPDF parser not installed")
    def test_selected_matrix_task_hidden_card_and_external_receipt_link(self):
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp);p=base/"project";p.mkdir()
            d={"schema":core.SCHEMA,"source_name":"synthetic.csv","source_sha256":"a"*64,"sheet":0,"sheet_name":"CSV","header_row":1,
             "subjects":[{"id":"R00001","name":NAME,"role":"发行人","period":"2025-01-01~2025-12-31","identity":"","row":2}],
             "channels":[{"id":"C1","name":"信用江苏","column":4,"url":""}],
             "tasks":[{"id":"R00001-C1","subject":"R00001","channel":"C1","status":core.STATUS_PENDING,"row":2,"column":4}],
             "warnings":[],"notice":"synthetic"}
            (p/core.FILE).write_text(json.dumps(d,ensure_ascii=False),encoding="utf8");(p/core.PIN).write_text(h(p/core.FILE)+"\n",encoding="ascii")
            before={x:h(p/x) for x in (core.FILE,core.PIN)}
            try:t=tk.Tk()
            except tk.TclError:self.skipTest("Tk unavailable")
            t.withdraw();self.addCleanup(t.destroy)
            m=MatrixView(t,core.load(p),root=p)
            m.tree.selection_set("R00001-C1");m.select()
            self.assertEqual(str(m.assist_btn.cget("state")),"normal")
            self.assertEqual(str(m.manual_btn.cget("state")),"disabled")
            real=tk.Toplevel
            class Hidden(real):
                def __init__(self,*a,**kw):super().__init__(*a,**kw);self.withdraw()
            with patch("tkinter.Toplevel",Hidden),patch("tkinter.simpledialog.askstring",return_value="2026-12-28"),patch("tkinter.messagebox.askyesno",return_value=True):
                m.assist_btn.invoke()
            c=m.handoff_card
            self.assertEqual(c.term.get(),NAME);self.assertEqual(c.entry.get(),ENTRY)
            self.assertEqual(str(c.verify_button.cget("state")),"disabled")
            copied=[];opened=[];c.clipboard_writer=copied.append;c.opener=opened.append
            with patch("tkinter.messagebox.askyesno",return_value=True):
                c.copy_button.invoke();c.open_button.invoke();c.done_button.invoke()
            self.assertEqual(copied,[NAME]);self.assertEqual(opened,[ENTRY])
            pdf=base/"synthetic.pdf";doc=pymupdf.open();pg=doc.new_page();pg.insert_text((30,40),NAME);pg.insert_text((30,60),ENTRY);doc.save(pdf);doc.close()
            c.when.set("2026-12-27");c.actual.set("NOT_SUPPORTED")
            with patch("tkinter.filedialog.askopenfilename",return_value=str(pdf)),patch("tkinter.messagebox.askyesno",return_value=True):
                c.attach_button.invoke()
            self.assertIsNotNone(c.last_receipt);self.assertFalse(c.last_receipt["verified"])
            m.handoff_window.tk.call(m.handoff_window.protocol("WM_DELETE_WINDOW"))
            self.assertIn("人工PDF候选 1",m.selected.get())
            self.assertEqual(str(m.manual_btn.cget("state")),"normal")
            items=link.valid_receipts(p,"R00001-C1");self.assertEqual(len(items),1)
            self.assertFalse(items[0][1]["verified"]);self.assertEqual(h(items[0][0]/"user-provided.pdf"),h(pdf))
            self.assertEqual(before,{x:h(p/x) for x in before});self.assertEqual(m.observed,{})
            self.assertNotIn("取证",m.tree.item("R00001-C1")["values"][-1])
            (items[0][0]/"user-provided.pdf").write_bytes(b"tampered")
            m.select();self.assertEqual(str(m.manual_btn.cget("state")),"disabled")
if __name__=="__main__":unittest.main(verbosity=2)
