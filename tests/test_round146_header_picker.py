"""Real Tk header selection helper: only synthetic files and opt-in header display."""
import unittest
from unittest.mock import patch
from pathlib import Path
import openpyxl
import test_round99_case_wizard as base_tests
from test_round99_case_wizard import ordinary,H
from lztcore.case_import_ui import choice_label,PARENT_LABELS
from lztcore import workflow
capture=None

class HeaderPickerTests(unittest.TestCase):
    setUp=base_tests.WizardTests.setUp
    click=base_tests.WizardTests.click
    def snapshot(self,w,name):
        if capture:
            w.window.deiconify();self.root.update();capture(w.window,name)
    def launch(self):
        self.click(self.app.buttons["case_import"]);w=self.app.case_window
        for k,v in {"project_type":"IPO","board":"主板","start_date":"2024-01-01","end_date":"2025-12-31"}.items():w.project_vars[k].set(v)
        with patch("lztcore.case_import_ui.filedialog.askopenfilename",return_value=str(self.source)):
            self.click(w.source_btn)
        w.output_var.set(str(self.stage))
        self.assertFalse(w.show_raw_var.get())
        self.assertFalse(any(p.winfo_ismapped() for p in w.header_pickers.values()))
        self.assertTrue(all(not p.cget("values") for p in w.header_pickers.values()))
        self.snapshot(w,"columns-private")
        return w
    def pick(self,w,key,label):
        p=w.header_pickers[key]
        self.assertIn(label,p.cget("values"))
        p.current(list(p.cget("values")).index(label));p.event_generate("<<ComboboxSelected>>");self.root.update()
    def select(self,w,ix):
        w.tree.selection_set(str(ix));self.root.update();self.assertEqual(w.current,ix)
    def scope(self,w,text):
        self.click(w.include_btn)
        w.matters_text.delete("1.0","end");w.matters_text.insert("1.0",text);self.root.update()
    def test_named_columns_actual_three_sheet_import_and_cancel(self):
        before=H(self.source);w=self.launch()
        self.assertFalse(w.include_var.get());self.assertEqual(w.col_vars["name"].get(),"1")
        self.click(w.raw_btn);self.assertTrue(w.header_pickers["name"].winfo_ismapped())
        self.assertEqual(w.header_pickers["name"].get(),"A · 名称")
        self.assertFalse(w.include_var.get());self.assertFalse(w.confirm_var.get())
        self.pick(w,"name","A · 名称");self.scope(w,"合成信用核查")
        self.snapshot(w,"issuer-picker")
        self.select(w,2);self.assertNotIn("A · 名称",w.header_pickers["name"].cget("values"));self.assertEqual(w.header_pickers["name"].get(),"A · 姓名")
        self.pick(w,"role","B · 职务");self.pick(w,"parent_name","C · 所属公司");self.scope(w,"合成任职核查")
        self.assertEqual(w.col_vars["start_date"].get(),"4");self.assertEqual(w.col_vars["end_date"].get(),"5")
        self.snapshot(w,"director-picker")
        self.select(w,3);self.assertNotIn("B · 职务",w.header_pickers["name"].cget("values"))
        self.pick(w,"name","A · 公司名称");self.pick(w,"parent_name","B · 上级企业");self.pick(w,"holding_pct","C · 持股比例")
        self.scope(w,"合成许可核查");self.snapshot(w,"subsidiary-picker")
        self.assertEqual(w.col_vars["holding_pct"].get(),"3")
        self.click(w.advanced_btn);self.click(w.manual_columns_btn)
        self.assertTrue(w.column_entries["holding_pct"].winfo_ismapped());self.assertFalse(w.header_pickers["holding_pct"].winfo_ismapped())
        self.assertEqual(w.column_entries["holding_pct"].get(),"3")
        self.click(w.manual_columns_btn);self.click(w.advanced_btn)
        self.click(w.confirm_btn);self.pick(w,"holding_pct","未提供此列");self.assertFalse(w.confirm_var.get())
        self.pick(w,"holding_pct","C · 持股比例");self.click(w.confirm_btn)
        with patch("lztcore.case_import_ui.messagebox.askyesno",return_value=False):
            self.click(w.convert_btn)
        self.assertFalse(self.stage.exists());self.assertFalse(w.confirm_var.get())
        self.click(w.confirm_btn)
        with patch("lztcore.case_import_ui.messagebox.askyesno",return_value=True),patch("lztcore.case_import_ui.messagebox.showinfo"):
            self.click(w.convert_btn)
        self.assertEqual(w.last_result["subjects"],3)
        with patch("lztcore.desktop.messagebox.askyesno",return_value=True),patch("lztcore.desktop.filedialog.askdirectory",return_value=str(self.base)),patch("lztcore.desktop.simpledialog.askstring",return_value="headers-project"):
            self.click(w.continue_btn)
        tasks=workflow.snapshot(self.base/"headers-project");self.assertEqual(len(tasks),3)
        self.assertTrue(all(t["status"]=="pending" and not t["evidence"] for t in tasks.values()))
        self.assertEqual(next(t["subject"]["holding_pct"] for t in tasks.values() if t["subject"]["role"]=="subsidiary"),"60")
        self.assertEqual(H(self.source),before)
    def test_duplicate_hidden_refusal_explicit_column_choice_and_stale_labels(self):
        ordinary(self.source,ambiguous=True)
        wb=openpyxl.load_workbook(self.source);a=wb["子公司"];a["E1"]="上级企业";a["E2"]="Fictional Issuer";a.column_dimensions["E"].hidden=True;a["F2"]="SYNTHETIC_R146_DATA_NOT_HEADER";wb.save(self.source)
        w=self.launch();self.click(w.raw_btn);self.scope(w,"合成信用核查")
        self.select(w,2);self.scope(w,"合成任职核查")
        self.select(w,3)
        self.assertEqual(w.col_vars["parent_name"].get(),"")
        self.assertEqual(w.header_pickers["parent_name"].get(),"未提供此列")
        options=w.header_pickers["parent_name"].cget("values")
        self.assertIn("B · 上级企业",options);self.assertIn("E · 上级企业（隐藏列）",options);self.assertIn("D · 所属公司",options)
        self.assertIn("F · 空白表头",options);self.assertNotIn("SYNTHETIC_R146_DATA_NOT_HEADER"," ".join(options))
        self.assertNotIn("SYNTHETIC_R146_DATA_NOT_HEADER",w.raw_preview.get("1.0","end"))
        self.scope(w,"合成许可核查");self.snapshot(w,"ambiguous-picker")
        self.pick(w,"parent_name","E · 上级企业（隐藏列）")
        self.assertEqual(w.col_vars["parent_name"].get(),"5")
        w.parent_var.set(choice_label("column_name",PARENT_LABELS));self.root.update()
        self.click(w.confirm_btn)
        with patch("lztcore.case_import_ui.messagebox.askyesno",return_value=True),patch("lztcore.case_import_ui.messagebox.showerror") as err:
            self.click(w.convert_btn);self.assertTrue(err.called);self.assertIn("隐藏",w.status_var.get())
        self.assertFalse(self.stage.exists())
        self.pick(w,"parent_name","B · 上级企业");self.assertEqual(w.col_vars["parent_name"].get(),"2")
        # Changing header row clears old labels until explicitly refreshed.
        w.header_var.set("2");self.root.update()
        self.assertFalse(any(p.cget("values") for p in w.header_pickers.values()))
        self.assertTrue(w.column_entries["parent_name"].winfo_ismapped())
        # Never refresh wrong/data row; return to actual header and ask explicitly.
        w.header_var.set("1");self.root.update();self.assertFalse(w.header_options)
        self.click(w.refresh_headers_btn);self.assertEqual(w.header_pickers["parent_name"].get(),"B · 上级企业")
        self.click(w.raw_btn)
        self.assertFalse(w.header_options);self.assertFalse(w.header_by_column)
        self.assertFalse(any(p.cget("values") or p.get() for p in w.header_pickers.values()))
        self.assertEqual(w.col_vars["parent_name"].get(),"2")
        self.click(w.raw_btn)
        # Source path edited: old labels invalid; no further lookup until re-read.
        old=w.source_var.get();w.source_var.set(str(self.base/"other.xlsx"));self.root.update()
        self.assertFalse(w.header_options)
        self.click(w.refresh_headers_btn);self.assertFalse(w.header_options)
        w.source_var.set(old);self.root.update();self.click(w.refresh_headers_btn)
        self.assertEqual(w.header_pickers["parent_name"].get(),"B · 上级企业")
        self.click(w.confirm_btn)
        with patch("lztcore.case_import_ui.messagebox.askyesno",return_value=True),patch("lztcore.case_import_ui.messagebox.showinfo"):
            self.click(w.convert_btn)
        self.assertEqual(w.last_result["subjects"],3)
