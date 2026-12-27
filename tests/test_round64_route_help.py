import contextlib,io,json,unittest
from unittest.mock import patch
from lztcore import route_help as rh,bridge
from lztcore.__main__ import main as cli

class RouteHelpTests(unittest.TestCase):
    def test_registry(self):
        rows=rh.registry()
        self.assertEqual(len(rows),21)
        self.assertEqual(len([r for r in rows if r["pinned_gate"]]),10)
        self.assertEqual(len([r for r in rows if not r["pinned_gate"]]),11)
        self.assertTrue(all(not r["auto_run"] and not r["authorized"] and not r["task_state_changes"] and not r["help_can_open_browser"] and r["legal_conclusion"] is None and not r["full_historical_coverage"] for r in rows))
        self.assertEqual({r["id"] for r in rows if r["manual_reference_url"]},{"sh_credit_penalty","zj_license"})
        for r in rows:
            if r["relation"]=="PROPOSED_DISPLAY_ONLY":
                self.assertIsNone(r["manual_reference_url"])
        text=json.dumps(rows,ensure_ascii=False)
        for banned in ("C:\\\\Users","acceptance/","上海申通地铁集团有限公司","上海虎静清运保洁服务有限公司","宝钢湛江钢铁有限公司","正标联信","L0128","CNAS C294-M"):
            self.assertNotIn(banned,text)
    def test_qingpu_notice_read_only(self):
        key="qingpu_wage_notice"
        r=rh.detail(key)
        self.assertNotIn(key,bridge.sites())
        self.assertEqual(r["relation"],"PROPOSED_DISPLAY_ONLY")
        self.assertIsNone(r["pinned_gate"])
        self.assertIsNone(r["manual_reference_url"])
        self.assertEqual(r["observed_on"],"2026-12-27")
        self.assertEqual(r["citations"],["https://www.shqp.gov.cn/qpxy/blackmd/20260911/1394814.html"])
        self.assertIn("公示发布时间为2026-09-10",r["observation"])
        self.assertIn("列入日为2026-09-04",r["observation"])
        self.assertIn("网页打印",r["observation"])
        self.assertIn("移出日期",r["handoff"])
        self.assertIn("不证明目前仍在列",r["limit"])
        self.assertTrue(all(not r[k] for k in ("auto_run","authorized","task_state_changes","help_can_open_browser","full_historical_coverage")))
        self.assertIsNone(r["legal_conclusion"])
        r["citations"].clear()
        self.assertEqual(len(rh.detail(key)["citations"]),1)
        with patch.object(bridge,"sites",return_value={**bridge.sites(),key:{"id":key}}):
            with self.assertRaises(ValueError):rh.registry()
        out=io.StringIO()
        with contextlib.redirect_stdout(out):self.assertEqual(cli(["route-help","show",key]),0)
        self.assertEqual(json.loads(out.getvalue())["relation"],"PROPOSED_DISPLAY_ONLY")
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):cli(["route-help","open",key])
    def test_states_and_id(self):
        self.assertEqual(rh.detail("credit_china")["pinned_gate"],"HOLD_403")
        self.assertIn("412",rh.detail("customs_credit")["status"])
        self.assertIn("41",rh.detail("sh_credit_penalty")["observation"])
        self.assertIsNone(rh.detail("cnas_accreditation_notice")["manual_reference_url"])
        for key in ("bogus","demo","https://example.com"):
            with self.assertRaises(ValueError):rh.detail(key)
    def test_catalog_mismatch_blocks(self):
        catalog=bridge.sites()
        for field,val in [("gate","HOLD_403"),("auto_run",True),("url","https://fake.example/")]:
            modified={**catalog,"sh_credit_penalty":{**catalog["sh_credit_penalty"],field:val}}
            with patch.object(bridge,"sites",return_value=modified):
                with self.assertRaises(ValueError):rh.registry()
        with patch.object(bridge,"sites",return_value={**catalog,"cnas_lab":{"id":"cnas_lab"}}):
            with self.assertRaises(ValueError):rh.registry()
    def test_cli(self):
        out=io.StringIO()
        with contextlib.redirect_stdout(out):code=cli(["route-help","show","cnas_lab"])
        self.assertEqual(code,0);self.assertFalse(json.loads(out.getvalue())["authorized"])
        with contextlib.redirect_stderr(io.StringIO()):self.assertEqual(cli(["route-help","show","wrong"]),2)
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):cli(["route-help","open","sh_credit_penalty"])
    def test_hidden_tk_entry(self):
        import tkinter as tk
        from lztcore.desktop import Workbench
        root=tk.Tk();root.withdraw()
        try:
            with patch("webbrowser.open",side_effect=AssertionError("undesired navigation")),patch.object(Workbench,"current_job",side_effect=AssertionError("project accessed")):
                wb=Workbench(root)
                root.update_idletasks()
                self.assertEqual(len(wb.tabs.tabs()),5)
                tab=wb.nametowidget(wb.tabs.tabs()[-1])
                self.assertIn("核查渠道说明",wb.tabs.tab(tab,"text"))
                self.assertEqual(len(tab.route_help_tree.get_children()),21)
                tab.route_help_tree.selection_set("customs_credit")
                tab.route_help_tree.event_generate("<<TreeviewSelect>>")
                root.update()
                self.assertIn("HTTP412",tab.route_help_text.get("1.0","end"))
                tab.route_help_tree.selection_set("qingpu_wage_notice")
                tab.route_help_tree.event_generate("<<TreeviewSelect>>")
                root.update()
                evidence=tab.route_help_text.get("1.0","end")
                self.assertIn("未纳入目录，仅待审建议",evidence)
                self.assertIn("不能据此认定",evidence)
                self.assertIn("不证明目前仍在列",evidence)
                self.assertIn("公开依据（纯文本；不是查询入口）",evidence)
                self.assertNotIn("目录内已观察入口",evidence)
                self.assertEqual(str(tab.route_help_text.cget("state")),"disabled")
                self.assertIsNone(wb.p)
        finally:root.destroy()
if __name__=="__main__":unittest.main()
