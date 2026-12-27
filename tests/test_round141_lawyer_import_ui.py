"""Guided import acceptance using actual Tk buttons and synthetic three-tab workbooks."""
import unittest
import tkinter as tk
from unittest.mock import patch
from pathlib import Path
from lztcore import case_import as core, workflow
from lztcore.case_import_ui import choice_value, choice_label, ROLE_LABELS, PARENT_LABELS, PERCENT_LABELS
import test_round99_case_wizard as base_tests
from test_round99_case_wizard import ordinary,H
capture=None

class ImportGuideTests(unittest.TestCase):
    setUp=base_tests.WizardTests.setUp
    click=base_tests.WizardTests.click
    def screenshot(self,w,stage):
        if capture:
            w.window.deiconify();self.root.update();capture(w.window,stage)
    def launch_guide(self,ambiguous=False):
        if ambiguous:ordinary(self.source,ambiguous=True)
        self.click(self.app.buttons["case_import"]);w=self.app.case_window
        self.root.update()
        self.assertFalse(w.sheet_panel.winfo_ismapped())
        self.assertFalse(w.confirm_var.get())
        self.screenshot(w,"empty")
        for k,v in {"project_type":"IPO","board":"主板","start_date":"2024-01-01","end_date":"2025-12-31"}.items():w.project_vars[k].set(v)
        with patch("lztcore.case_import_ui.filedialog.askopenfilename",return_value=str(self.source)):
            self.click(w.source_btn)
        self.assertTrue(w.sheet_panel.winfo_ismapped())
        self.assertTrue(w.scope_box.winfo_ismapped());self.assertFalse(w.source_box.winfo_ismapped())
        self.click(w.scope_edit_btn);self.assertTrue(w.source_box.winfo_ismapped())
        # Re-reading would reset and prompt; collapse here merely tests current display.
        w._collapse_scope();self.root.update()
        self.assertTrue(w.scope_box.winfo_ismapped())

        self.assertTrue(all(not s["include"] for s in w.plan["sheets"]))
        self.assertFalse(w.advanced_panel.winfo_ismapped())
        self.assertFalse(w.raw_preview.winfo_ismapped())
        with patch("lztcore.case_import_ui.filedialog.askdirectory",return_value=str(self.base)):
            self.click(w.output_btn)
        self.stage=Path(w.output_var.get());self.assertFalse(self.stage.exists())
        return w
    def fill_sheets(self,w,ambiguous=False):
        for ix,role,mode,scope in [(1,"issuer","none","合成信用核查"),(2,"","column_name","合成任职核查"),(3,"subsidiary","column_name","合成许可核查")]:
            w.tree.selection_set(str(ix));self.root.update()
            self.assertEqual(w.current,ix)
            self.assertEqual(choice_value(w.fixed_role_var.get()),role)
            w.include_btn.invoke();self.root.update()
            self.assertEqual(w.tree.set(str(ix),"include"),"是")
            if ix==3 and ambiguous:
                self.assertEqual(choice_value(w.parent_var.get()),"")
                self.assertFalse(w.col_vars["parent_name"].get())
            else:self.assertEqual(choice_value(w.parent_var.get()),mode)
            w.matters_text.delete("1.0","end");w.matters_text.insert("1.0",scope);self.root.update()
            if not ambiguous:
                self.screenshot(w,f"sheet{ix}")
            if ix==2:
                self.assertIn("事项起始日第4列",w.advanced_summary.get())
                self.assertIn("事项截止日第5列",w.advanced_summary.get())
                self.click(w.advanced_btn)
                self.assertTrue(w.advanced_panel.winfo_ismapped())
                if not ambiguous:
                    w.form_canvas.yview_moveto(1);self.root.update()
                    self.screenshot(w,"advanced")
                    w.form_canvas.yview_moveto(0);self.root.update()
                self.click(w.advanced_btn)
                self.assertFalse(w.advanced_panel.winfo_ismapped())
    def test_guided_real_controls_normal_with_double_confirm(self):
        before=H(self.source);w=self.launch_guide();self.fill_sheets(w)
        with patch("lztcore.case_import_ui.messagebox.showerror") as err:
            self.click(w.convert_btn);self.assertTrue(err.called);self.assertFalse(self.stage.exists())
        self.click(w.confirm_btn)
        with patch("lztcore.case_import_ui.messagebox.askyesno",return_value=False) as confirm:
            self.click(w.convert_btn);self.assertTrue(confirm.called);self.assertFalse(self.stage.exists())
        self.assertFalse(w.confirm_var.get())
        self.click(w.confirm_btn)
        with patch("lztcore.case_import_ui.messagebox.askyesno",return_value=True) as confirm,patch("lztcore.case_import_ui.messagebox.showinfo"):
            self.click(w.convert_btn);self.assertTrue(confirm.called)
        self.assertTrue(self.stage.exists());self.assertEqual(w.last_result["subjects"],3)
        self.screenshot(w,"ready-create")
        with patch("lztcore.desktop.messagebox.askyesno",return_value=False),patch("lztcore.desktop.filedialog.askdirectory") as choose:
            self.click(w.continue_btn);self.assertFalse(choose.called)
        self.assertIsNone(self.app.p)
        with patch("lztcore.desktop.messagebox.askyesno",return_value=True),patch("lztcore.desktop.filedialog.askdirectory",return_value=str(self.base)),patch("lztcore.desktop.simpledialog.askstring",return_value="guided-demo"):
            self.click(w.continue_btn)
        self.assertEqual(self.app.p,self.base/"guided-demo")
        tasks=workflow.snapshot(self.app.p)
        self.assertEqual(len(tasks),3);self.assertTrue(all(t["status"]=="pending" and not t["evidence"] for t in tasks.values()))
        sub=next(t["subject"] for t in tasks.values() if t["subject"]["role"]=="subsidiary")
        self.assertEqual(sub["holding_pct"],"60");self.assertEqual(H(self.source),before)
    def test_ambiguous_columns_visible_refusal_and_explicit_recovery(self):
        w=self.launch_guide(True);self.fill_sheets(w,True)
        self.assertIn("重复候选",w.sheet_summary.get())
        self.assertIn("所属企业名称:2,4",w.sheet_summary.get())
        self.screenshot(w,"ambiguous")
        self.click(w.confirm_btn)
        with patch("lztcore.case_import_ui.messagebox.askyesno",return_value=True),patch("lztcore.case_import_ui.messagebox.showerror") as err:
            self.click(w.convert_btn);self.assertTrue(err.called);self.assertFalse(self.stage.exists())
        # Explicitly choose one of competing columns, not inferred ownership.
        w.col_vars["parent_name"].set("2");w.parent_var.set(choice_label("column_name",PARENT_LABELS));self.root.update()
        self.assertFalse(w.confirm_var.get());self.click(w.confirm_btn)
        with patch("lztcore.case_import_ui.messagebox.askyesno",return_value=True),patch("lztcore.case_import_ui.messagebox.showinfo"):
            self.click(w.convert_btn)
        self.assertEqual(w.last_result["subjects"],3)
    def test_labels_roundtrip_legacy_and_chinese(self):
        for labels in (ROLE_LABELS,PARENT_LABELS,PERCENT_LABELS):
            for code,label in labels.items():
                self.assertEqual(choice_value(choice_label(code,labels)),code)
                self.assertEqual(choice_value(code+"｜"+label),code)
                self.assertEqual(choice_value(code),code)
