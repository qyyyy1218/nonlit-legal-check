"""Hidden real Tk control exercises; project execution is actual CLI, not mocked.
Navigation and human choices are test doubles; no browser or real site is opened.
"""
from pathlib import Path
import tempfile
import hashlib
import json
import struct
import zlib
from tkinter import ttk
import tkinter as tk
import unittest
from unittest.mock import patch
import subprocess
import shutil
import re

from lztcore.desktop import Workbench
from lztcore import proof,reservations

BASE=Path(__file__).resolve().parent.parent

class DesktopTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(dir=BASE/"tests");self.addCleanup(self.tmp.cleanup)
        self.work=Path(self.tmp.name)
        try:
            self.tk=tk.Tk()
        except tk.TclError:
            self.skipTest("Tk display unavailable")
        self.tk.withdraw()
        self.addCleanup(self.tk.destroy)
        self.app=Workbench(self.tk);self.tk.update_idletasks()
        self.assertGreaterEqual(self.app.winfo_reqwidth(),500)
        self.assertGreaterEqual(len(self.app.buttons),20)

    def test_export_menu_preserves_distinct_actions_and_disabled_state(self):
        # The visible export menu replaces the old packed toolbar. Populate
        # exactly the native menu's postcommand without flashing a menu during
        # hidden regression runs; invoke its real entries, not a shadow mapping.
        menu=self.tk.nametowidget(str(self.app.export_menu.cget("menu")))
        def populate():
            self.tk.call(str(menu.cget("postcommand")))
            return {str(menu.entrycget(i,"label")):i for i in range(menu.index("end")+1)
                    if menu.type(i)=="command"}
        self.assertNotIn("export_ocr",self.app.buttons)
        keys=("export_office","export_historical_json")
        labels=[str(self.app.buttons[key].cget("text")) for key in keys]
        self.assertNotEqual(*labels)
        entries=populate()
        self.assertFalse(any("OCR" in label for label in entries))
        self.assertTrue(all(label in entries for label in labels))
        self.assertNotEqual(*(entries[label] for label in labels))
        for key,label in zip(keys,labels):
            target=self.app.buttons[key]
            target.state(["!disabled"])
            entries=populate()
            with patch.object(self.app,"action") as action:
                target.invoke()
                expected=action.call_args
                action.reset_mock()
                menu.invoke(entries[label])
                self.assertEqual(action.call_args,expected)
            target.state(["disabled"])
            entries=populate()
            self.assertEqual(str(menu.entrycget(entries[label],"state")),"disabled")
            with patch.object(self.app,"action") as action:
                menu.invoke(entries[label])
                action.assert_not_called()

    def click(self,key):
        self.app.buttons[key].invoke()
        self.tk.update_idletasks()
        # Dispatch UI events (hidden Windows window; no user-facing desktop interaction).
        self.tk.update()

    def fresh(self,name="demo"):
        with patch("lztcore.desktop.filedialog.askdirectory",return_value=str(self.work)), \
             patch("lztcore.desktop.simpledialog.askstring",return_value=name):
            self.click("new_demo")
        self.assertEqual(self.app.p,self.work/name)
        self.assertTrue(self.app.run.get())

    def selected(self,site,matter):
        iid=next(i for i,(s,j) in self.app.rows.items() if s==site and j["matter_id"]==matter)
        self.app.tree.selection_set(iid);self.tk.update()
        self.app.on_select()
        self.assertEqual(self.app.matter.get(),matter)
        if site:self.assertEqual(self.app.site.get(),site)

    def choose_site(self,site):
        label=next(label for label,key in self.app.site_labels.items() if key==site)
        self.app.site_combo.set(label);self.app.site_combo.event_generate("<<ComboboxSelected>>");self.tk.update()
        self.assertEqual(self.app.site.get(),site)

    def test_optional_mcp_buttons_local_only(self):
        self.fresh("mcp_demo")
        self.selected("demo","M01")
        p=self.app.p
        before={n:hashlib.sha256((p/n).read_bytes()).hexdigest() for n in ("workflow.db","queueplan.db")}
        self.click("mcp_public")
        view=json.loads(self.app.mcp_text.get("1.0","end"))
        self.assertNotIn("--root",view["host_example"]["args"])
        self.assertTrue(all(not x["auto_run"] for x in view["public_catalog"]["sites"]))
        with patch("lztcore.desktop.messagebox.askyesno",return_value=False):
            self.click("mcp_whitelist")
        self.assertNotIn("--root",json.loads(self.app.mcp_text.get("1.0","end"))["host_example"]["args"])
        with patch("lztcore.desktop.messagebox.askyesno",return_value=True):
            self.click("mcp_whitelist")
        args=json.loads(self.app.mcp_text.get("1.0","end"))["host_example"]["args"]
        self.assertEqual(args[-2:],["--allow-matter","M01"])
        cfg=dict(provider_id="fictional_vendor",provider_host="vendor.example",category="合成行政处罚",
                 entity_identifier="DEMO-I01",identity_source="reviewed_project_record")
        request=p/"provider-config.json";request.write_text(json.dumps(cfg,ensure_ascii=False),encoding="utf8")
        external=self.work/"external.json";external.write_text("{}",encoding="utf8")
        with patch("lztcore.desktop.filedialog.askopenfilename",return_value=str(external)):
            self.click("mcp_prepare")
        self.assertIn("当前项目根目录",self.app.status.get())
        self.assertFalse((p/"_commercial_candidates").exists())
        with patch("lztcore.desktop.filedialog.askopenfilename",return_value=str(request)), \
             patch("lztcore.desktop.messagebox.askyesno",return_value=True):
            self.click("mcp_prepare")
        binding=self.app.mcp_binding.get()
        self.assertRegex(binding,r"^[0-9a-f]{32}$")
        d=p/"_commercial_candidates"
        b=json.loads((d/(binding+"-binding.json")).read_text(encoding="utf8"))
        req={k:b[k] for k in ("matter_id","subject_id","name","entity_identifier","category","start_date","end_date")}
        response=p/"provider-response.json"
        payload=dict(schema="commercial-response-1",binding_id=binding,provider_id=b["provider_id"],state="results",request=req,
             records=[dict(record_id="demo001",name=b["name"],entity_identifier=b["entity_identifier"],category=b["category"],
                      document_no="虚构文号一",record_date="2024-09-01",date_kind="decision",source_url="https://vendor.example/doc")])
        response.write_text(json.dumps(payload,ensure_ascii=False),encoding="utf8")
        candidate=d/(binding+"-candidate.json")
        def preview():
            with patch("lztcore.desktop.filedialog.askopenfilename",return_value=str(response)), \
                 patch("lztcore.desktop.messagebox.askyesno",return_value=True) as prompt:
                self.click("mcp_ingest")
                prompt.assert_not_called()
        preview()
        detail=json.loads(self.app.mcp_text.get("1.0","end"))
        self.assertEqual(detail["state"],"PREVIEW_ONLY_NOT_IMPORTED")
        self.assertEqual(detail["provider_id"],cfg["provider_id"])
        self.assertEqual(detail["provider_host"],cfg["provider_host"])
        self.assertEqual(detail["route"],"https://vendor.example")
        self.assertEqual(detail["name"],b["name"])
        self.assertEqual(detail["matter_id"],"M01")
        self.assertEqual(detail["review_revision"],b["review_revision"])
        self.assertEqual(detail["records"][0]["document_no"],"虚构文号一")
        self.assertFalse(detail["verified"])
        self.assertFalse(candidate.exists())
        with patch("lztcore.desktop.messagebox.askyesno",return_value=False):
            self.click("mcp_commit")
        self.assertFalse(candidate.exists())
        # A changed selection invalidates the read-only preview; returning does not re-enable it.
        self.app.matter.set("M02");self.tk.update()
        self.assertEqual(str(self.app.buttons["mcp_commit"].cget("state")),"disabled")
        self.app.matter.set("M01");self.tk.update()
        self.assertFalse(candidate.exists())
        preview()
        # Actual edited local response after user saw preview must never be silently imported.
        payload["records"][0]["document_no"]="虚构文号二"
        response.write_text(json.dumps(payload,ensure_ascii=False),encoding="utf8")
        with patch("lztcore.desktop.messagebox.askyesno",return_value=True):
            self.click("mcp_commit")
        self.assertIn("PREVIEW_CHANGED_REVIEW_AGAIN",self.app.mcp_status.get())
        self.assertFalse(candidate.exists())
        self.assertEqual(str(self.app.buttons["mcp_commit"].cget("state")),"disabled")
        # Unexpected plaintext credential-like field never rendered in preview/status.
        payload["records"][0]["api_key"]="SYNTHETIC_DO_NOT_DISPLAY"
        response.write_text(json.dumps(payload,ensure_ascii=False),encoding="utf8")
        preview()
        self.assertNotIn("SYNTHETIC_DO_NOT_DISPLAY",self.app.mcp_text.get("1.0","end")+self.app.mcp_status.get())
        self.assertEqual(str(self.app.buttons["mcp_commit"].cget("state")),"disabled")
        del payload["records"][0]["api_key"];response.write_text(json.dumps(payload,ensure_ascii=False),encoding="utf8")
        preview()
        self.assertEqual(json.loads(self.app.mcp_text.get("1.0","end"))["records"][0]["document_no"],"虚构文号二")
        with patch("lztcore.desktop.messagebox.askyesno",return_value=True):
            self.click("mcp_commit")
        self.assertIn("未登记官方证据",self.app.mcp_status.get())
        actual=json.loads(candidate.read_text(encoding="utf8"))
        self.assertEqual(actual["records"][0]["document_no"],"虚构文号二")
        self.assertFalse(actual["official_evidence_registered"])
        self.assertFalse(actual["verified"])
        self.assertEqual(actual["record_count"],1)
        self.assertEqual(before,{n:hashlib.sha256((p/n).read_bytes()).hexdigest() for n in before})

    def test_actual_buttons_demo_to_pending_workpaper(self):
        self.fresh();run=self.app.run.get()
        path=self.app.run_paths[run]/"open.html"
        with patch("lztcore.desktop.webbrowser.open",return_value=True) as nav:
            self.click("open_local")
            nav.assert_called_once_with(path.as_uri())
        if shutil.which("node"):
            code=subprocess.check_output(["node",str(BASE/"tests"/"click.cjs"),str(path)],encoding="utf8").strip()
        else:
            code=re.search('out.textContent = "([a-f0-9]{32})"',path.read_text(encoding="utf8"))[1]
        self.app.origin.set("https://wrong.example")
        self.app.token.set(code);self.app.confirm_return.set(True);self.click("resume")
        self.assertIn("退出3",self.app.status.get())
        self.assertEqual(self.app.token.get(),"")
        self.app.origin.set("https://office.example");self.app.token.set(code)
        self.app.confirm_return.set(True);self.click("resume")
        self.assertNotIn(code,self.app.status.get())
        self.assertEqual(self.app.token.get(),"")
        self.assertIn("本人已交还",self.app.status.get())
        self.click("demo_evidence")
        self.assertTrue(Path(self.app.manifest.get()).is_file())
        self.click("accept")
        self.assertIn("需本人确认",self.app.status.get())
        self.app.confirm_evidence.set(True);self.click("accept")
        self.assertIn("待人工复核",self.app.status.get())
        ledger=self.app.cli("workflow","list",self.app.p).data
        self.assertEqual(len(ledger["M01"]["evidence"]),4) # a3 placeholder + three synthetic registrations
        queue=self.app.cli("queue","list",self.app.p).data
        self.assertEqual(queue["sites"]["demo"]["jobs"][0]["step"],"handed_off")
        with patch("lztcore.desktop.filedialog.askdirectory",return_value=str(self.work)), \
             patch("lztcore.desktop.simpledialog.askstring",return_value="final"):
            self.click("export")
        self.assertIn("全部未核",(self.work/"final"/"workpaper.md").read_text(encoding="utf8"))

    def test_actual_intake_window_buttons_to_archived_originals(self):
        self.fresh("intake-demo")
        run=self.app.run.get()
        expected=json.loads((self.app.run_paths[run]/"expected.json").read_text(encoding="utf8"))
        html=(self.app.run_paths[run]/"open.html").read_text(encoding="utf8")
        code=re.search('out.textContent = "([a-f0-9]{32})"',html)[1]
        self.app.origin.set("https://office.example");self.app.token.set(code)
        self.app.confirm_return.set(True);self.click("resume")
        self.selected("demo","M01");self.click("claim")
        with patch("lztcore.desktop.messagebox.askyesno",return_value=True):
            self.click("submitted")
        # Actual Toplevel controls, but do not briefly expose the test UI to the user's desktop.
        real=tk.Toplevel
        class Hidden(real):
            def __init__(self,*a,**kw):
                super().__init__(*a,**kw);self.withdraw()
        with patch("tkinter.Toplevel",Hidden):
            self.click("intake")
        win=self.app.intake_window
        self.assertTrue(win.winfo_exists())
        def widgets(w):
            for child in w.winfo_children():
                yield child
                yield from widgets(child)
        controls=list(widgets(win))
        def by_text(t,cls):
            return next(w for w in controls if isinstance(w,cls) and w.cget("text")==t)
        def row_peer(label,cls):
            w=by_text(label,ttk.Label);row=int(w.grid_info()["row"])
            return next(v for v in w.master.winfo_children() if isinstance(v,cls) and int(v.grid_info().get("row",-1))==row)
        def fill(label,value):
            e=row_peer(label,ttk.Entry);e.delete(0,"end");e.insert(0,value)
        row_peer("实际页面状态",ttk.Combobox).set("有结果")
        for label,key in (("实际查询主体全称","name"),("实际查询类别","category"),("实际起日 YYYY-MM-DD","start_date"),
                          ("实际止日 YYYY-MM-DD","end_date"),("页面企业代码","entity_identifier")):
            fill(label,expected[key])
        by_text("我已核对实际筛选范围，与批准任务一致",ttk.Checkbutton).invoke()
        for label,value in (("页面显示总条数","2"),("每页条数","1"),("总页数","2"),
                            ("本次结果页合法 HTTPS 官方路径（不含查询参数/令牌/凭证）","https://office.example/results")):
            fill(label,value)
        records=next(w for w in controls if isinstance(w,tk.Text))
        def png(path,i):
            def chunk(kind,data):
                return struct.pack(">I",len(data))+kind+data+struct.pack(">I",zlib.crc32(kind+data))
            raw=b"\x89PNG\r\n\x1a\n"+chunk(b"IHDR",struct.pack(">IIBBBBB",1,1,8,2,0,0,0))+chunk(b"IDAT",zlib.compress(bytes([0,i,50,90])))+chunk(b"IEND",b"")
            path.write_bytes(raw)
        originals=[]
        with patch("tkinter.messagebox.showerror") as error,patch("tkinter.messagebox.showinfo") as info:
            for i in (1,2):
                source=self.work/f"synthetic-p{i}.png";png(source,i)
                originals.append((source,hashlib.sha256(source.read_bytes()).hexdigest()))
                by_text("现在（仅当前正看到此页时点击）",ttk.Button).invoke()
                records.insert("1.0","\t".join([f"虚构文号〔2025〕{i}号",expected["name"],expected["category"],f"2025-01-0{i}",expected["entity_identifier"]]))
                with patch("tkinter.filedialog.askopenfilenames",return_value=(str(source),)):
                    by_text("选择/重选本页原件",ttk.Button).invoke()
                by_text("添加本页",ttk.Button).invoke()
            by_text("我已确认本地选取的文件及原始来源、实际结果、权限；仍需人工核查真实性",ttk.Checkbutton).invoke()
            by_text("生成本地证据清单",ttk.Button).invoke()
            self.assertFalse(error.called,error.call_args_list)
            self.assertTrue(info.called)
        # User closes the intake child; actual on_close refreshes local bundle picker.
        win.tk.call(win.protocol("WM_DELETE_WINDOW"))
        self.tk.update()
        choices=list(self.app.bundles.cget("values"))
        self.assertEqual(len(choices),1)
        self.app.bundles.set(choices[0]);self.app.bundles.event_generate("<<ComboboxSelected>>");self.tk.update()
        manifest=Path(self.app.manifest.get())
        sidecar=manifest.parent/"intake-review.json"
        old=sidecar.read_bytes()
        side=json.loads(old);side["operator_confirmed"]=False
        sidecar.write_text(json.dumps(side),encoding="utf8")
        self.app.confirm_evidence.set(True);self.click("accept")
        self.assertIn("退出2",self.app.status.get())
        self.assertEqual(len(self.app.cli("workflow","list",self.app.p).data["M01"]["evidence"]),1)
        sidecar.write_bytes(old) # synthetic test restores its own fixture
        self.app.confirm_evidence.set(True);self.click("accept")
        self.assertIn("待人工复核",self.app.status.get())
        ledger=self.app.cli("workflow","list",self.app.p).data["M01"]["evidence"]
        self.assertEqual(len(ledger),5)  # a3 placeholder + two originals + manifest + operator review sidecar
        self.assertIn("intake-review.json",{r["filename"] for r in ledger})
        archive=self.app.run_paths[run]/"evidence"
        self.assertEqual(hashlib.sha256((archive/"intake-review.json").read_bytes()).hexdigest(),hashlib.sha256(old).hexdigest())
        for i,(original,sha) in enumerate(originals,1):
            self.assertEqual(hashlib.sha256(original.read_bytes()).hexdigest(),sha)
            self.assertEqual(hashlib.sha256((archive/f"page{i:04d}-file01.png").read_bytes()).hexdigest(),sha)
        self.assertEqual(self.app.cli("queue","list",self.app.p).data["sites"]["demo"]["jobs"][0]["step"],"handed_off")
        self.click("audit");self.assertIn("摘要与账本一致",self.app.status.get())
        archived=archive/"page0001-file01.png";original_content=archived.read_bytes()
        archived.write_bytes(b"synthetic tampered")
        self.click("audit");self.assertIn("退出2",self.app.status.get())
        archived.write_bytes(original_content)
        self.click("audit");self.assertIn("待人工复核",self.app.status.get())
        with patch("lztcore.desktop.filedialog.askdirectory",return_value=str(self.work)), \
             patch("lztcore.desktop.simpledialog.askstring",return_value="intake-final"):
            self.click("export")
        report=(self.work/"intake-final"/"workpaper.md").read_text(encoding="utf8")
        self.assertIn("全部未核",report);self.assertIn("清单及录入旁证非官方原件",report)
        self.assertIn("handed_off",(self.work/"intake-final"/"site-status.csv").read_text(encoding="utf-8-sig"))
        self.assertIn("matched_pending_review",(self.work/"intake-final"/"intake-review-index.csv").read_text(encoding="utf-8-sig"))

    def test_buttons_restricted_site_and_normal_explicit_navigation(self):
        p=self.work/"project"
        self.assertEqual(self.app.cli("workflow","demo",p).code,0)
        with patch("lztcore.desktop.filedialog.askdirectory",return_value=str(p)):
            self.click("open_project")
        self.selected("","M01");self.choose_site("credit_china");self.click("add")
        self.selected("credit_china","M01");self.click("claim")
        with patch("lztcore.desktop.webbrowser.open",return_value=True) as nav:
            self.click("open_site");nav.assert_not_called()
        self.assertIn("停止",self.app.status.get())
        self.choose_site("national_credit_service");self.click("add")
        self.selected("national_credit_service","M01");self.click("claim")
        expected_url=self.app.catalog["national_credit_service"]["url"]
        with patch("lztcore.desktop.messagebox.askyesno",return_value=True), \
             patch("lztcore.desktop.webbrowser.open",return_value=True) as nav:
            self.click("open_site");nav.assert_called_once_with(expected_url)
            self.click("opened")
        self.app.pause_reason.set("本人验证码 | captcha");self.click("pause")
        self.app.category.set("行政许可");self.app.consent.set(True);self.click("prepare")
        self.assertIn("退出3",self.app.status.get())
        # Syntactically valid checksum only, no actual registered-company identity asserted.
        fake="00000000000000000"
        code=fake+proof.USCC_ALPHABET[(31-sum(proof.USCC_ALPHABET.index(c)*w for c,w in zip(fake,proof.USCC_WEIGHTS))%31)%31]
        self.app.uscc.set(code);self.app.consent.set(True);self.click("prepare")
        self.assertTrue(self.app.run.get())
        self.assertIn("本机交接页生成",self.app.status.get())
        page=self.app.run_paths[self.app.run.get()]/"open.html"
        self.assertIn(expected_url,page.read_text(encoding="utf8"))
        # Never actual website auth or query.
        status=self.app.cli("bridge","status",p,self.app.run.get()).data
        self.assertEqual(status["handoff"],"WAITING")

    def test_import_text_workbooks_through_button(self):
        from zipfile import ZipFile
        from xml.sax.saxutils import escape
        from lztcore.excel import NS,REL
        def xlsx(path,rows):
            with ZipFile(path,"w") as z:
                z.writestr("xl/workbook.xml",f'<workbook xmlns="{NS[1:-1]}" xmlns:r="{REL[1:-1]}"><sheets><sheet r:id="r1"/></sheets></workbook>')
                z.writestr("xl/_rels/workbook.xml.rels",'<Relationships><Relationship Id="r1" Target="worksheets/sheet1.xml"/></Relationships>')
                body=[]
                for i,row in enumerate(rows,1):
                    cells="".join(f'<c r="{chr(65+j)}{i}" t="inlineStr"><is><t>{escape(v)}</t></is></c>' for j,v in enumerate(row) if v)
                    body.append(f'<row r="{i}">{cells}</row>')
                z.writestr("xl/worksheets/sheet1.xml",f'<worksheet xmlns="{NS[1:-1]}"><sheetData>{"".join(body)}</sheetData></worksheet>')
        sfile=self.work/"subjects.xlsx";mfile=self.work/"matters.xlsx"
        xlsx(sfile,[["subject_id","role","name","parent_id","holding_pct"],["I01","issuer","虚构测试发行人","",""]])
        xlsx(mfile,[["matter_id","subject_id","project_type","board","start_date","end_date","matter"],
                    ["M01","I01","IPO","主板","2024-01-01","2025-12-31","处罚"]])
        hashes=[hashlib.sha256(p.read_bytes()).hexdigest() for p in (sfile,mfile)]
        with patch("lztcore.desktop.filedialog.askopenfilename",side_effect=[str(sfile),str(mfile)]), patch("lztcore.desktop.filedialog.askdirectory",return_value=str(self.work)), patch("lztcore.desktop.simpledialog.askstring",return_value="imported"):
            self.click("import")
        self.assertEqual(self.app.p,self.work/"imported")
        ledger=self.app.cli("workflow","list",self.app.p).data
        self.assertEqual(ledger["M01"]["subject"]["name"],"虚构测试发行人")
        self.assertEqual(ledger["M01"]["status"],"pending")
        self.assertEqual([hashlib.sha256(p.read_bytes()).hexdigest() for p in (sfile,mfile)],hashes)

    def test_recover_ui_preserves_partial_local_files(self):
        p=self.work/"project"
        self.assertEqual(self.app.cli("workflow","demo",p).code,0)
        self.app.cli("queue","add",p,"M01","demo")
        claim=self.app.cli("queue","claim",p,"demo","M01").data["claim_id"]
        self.app.cli("queue","checkpoint",p,"demo",claim,"opened")
        pause=self.app.cli("queue","pause",p,"demo",claim,"captcha").data["pause_id"]
        parent=p/"_handoffs";parent.mkdir();run="f"*32
        reservations.reserve(parent,p,pause,run)
        partial=parent/run;partial.mkdir();(partial/"partial.txt").write_text("retained")
        self.app.open_project(p);self.selected("demo","M01")
        with patch("lztcore.desktop.messagebox.askyesno",return_value=True):
            self.click("recover")
        self.assertIn("RETIRED_INCOMPLETE",self.app.status.get())
        self.assertTrue((partial/"partial.txt").is_file())
        self.app.category.set("行政处罚");self.app.consent.set(True);self.click("prepare")
        self.assertNotEqual(self.app.run.get(),run)
        self.assertTrue(self.app.run.get())


if __name__=="__main__":
    unittest.main()

