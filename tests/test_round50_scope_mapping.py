import csv,hashlib,json,subprocess,sys,tempfile,unittest
from datetime import datetime,timezone
from pathlib import Path
from unittest.mock import patch
from lztcore import workflow,case_stage,scope,project_roles as pr,project_mapping as pm,manual_public as mp,layout,wide
from lztcore.case_import_ui import open_window
from lztcore.project_mapping_ui import MappingWindow,open_window as open_mapping_window
import time
import tkinter as tk
from openpyxl import Workbook,load_workbook
from PIL import Image
BASE=Path(__file__).resolve().parent.parent
def h(p):return hashlib.sha256(p.read_bytes()).hexdigest()
class R50(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
  self.p=Path(self.temp.name);self.src=self.p/"fixture.xlsx";self.stage=self.p/"stage";self.project=self.p/"project"
  wb=Workbook();ws=wb.active;ws.title="上市公司";ws.append(["名称"]);ws.append(["合成上市企业"])
  for name,val in [("标的企业","合成标的企业"),("交易对方（企业）","合成交易对方")]:
   a=wb.create_sheet(name);a.append(["名称"]);a.append([val])
  a=wb.create_sheet("子公司");a.append(["名称","所属企业","持股比例"]);a.append(["合成标的子公司","合成标的企业","50%"])
  wb.save(self.src);wb.close()
  self.root=tk.Tk();self.root.withdraw();self.addCleanup(self.root.destroy)
  self.msg=[];self.confirmations=[]
  self.app=open_window(self.root,notify=lambda *a:self.msg.append(a),confirm=lambda *a:(self.confirmations.append(a),True)[1])
  self.app.window.withdraw();self.root.update()
  self.app.source_var.set(str(self.src));self.app.output_var.set(str(self.stage));self.app.inspect_btn.invoke();self.root.update()
 def cli(self,*args,success=True):
  out=subprocess.run([sys.executable,"-B","-X","utf8","-m","lztcore",*map(str,args)],cwd=BASE,capture_output=True,encoding="utf8",timeout=60)
  self.assertEqual(out.returncode,0 if success else 2,(args,out.stdout,out.stderr))
  return json.loads(out.stdout) if out.stdout else None
 def gui_select(self,i):
  a=self.app;a.tree.selection_set(str(i));self.root.update();self.assertEqual(a.current,i)
 def config(self,negative=False):
  a=self.app
  for k,v in dict(project_type=pr.RESTRUCTURING,board="合成板块",start_date="2024-01-01",end_date="2025-12-31").items():a.project_vars[k].set(v)
  for i,role in enumerate(["listed_company","target_company","counterparty_company","subsidiary"],1):
   self.gui_select(i);a.include_var.set(True);a.fixed_role_var.set(role);a.parent_var.set("column_name" if i==4 else ("issuer_explicit" if negative and i==2 else "none"))
   a.matters_text.delete("1.0","end");a.matters_text.insert("1.0","合成待核事项");self.root.update()
  a.confirm_var.set(True)
 def test_gui_restructuring_to_stage_to_cli_and_mapping(self):
  before=h(self.src);self.config();a=self.app
  a.convert_btn.invoke();self.root.update()
  self.assertTrue(self.stage.is_dir(),self.msg)
  self.assertEqual(h(self.src),before)
  stage=self.cli("case-stage","check",self.stage);self.assertEqual(stage["subjects"],4);self.assertFalse(stage["verified"])
  self.cli("case-stage","import",self.stage,self.project,"--fingerprint",stage["fingerprint"],"--confirm")
  tasks=workflow.snapshot(self.project);self.assertEqual(len(tasks),4)
  self.assertEqual({v["subject"]["role"] for v in tasks.values()},set(("listed_company","target_company","counterparty_company","subsidiary")))
  self.assertTrue(all(v["status"]=="pending" and v["plan"]["authorized"] is False and v["plan"]["legal_conclusion"] is None for v in tasks.values()))
  self.assertTrue(all(v["subject"]["parent_id"]=="" for v in tasks.values() if v["subject"]["role"] in pr.root_roles(pr.RESTRUCTURING)))
  sub_key=next(k for k,v in tasks.items() if v["subject"]["role"]=="subsidiary")
  target=next(v["subject"]["subject_id"] for v in tasks.values() if v["subject"]["role"]=="target_company")
  self.assertEqual(tasks[sub_key]["subject"]["parent_id"],target)
  self.assertTrue(next(v["plan"]["suggestions"] for v in tasks.values() if v["subject"]["role"]=="listed_company"))
  # Existing approved public single-document capture remains usable for an explicit subsidiary.
  workflow.update(self.project,sub_key,"approve","synthetic independently reviewed")
  expected=dict(official_host="bureau.example",official_url="https://bureau.example/public/synth.pdf",entity_identifier="DEMO-S01",identity_source="reviewed_project_record",category="Synthetic penalty",document_no="SYNTH-1",decision_date="2025-10-01",source_verification_note="SYNTHETIC example only")
  bind=mp.prepare(self.project,sub_key,expected,confirm=True,synthetic=True)["binding_id"]
  png=self.p/"fixture.png";Image.new("RGB",(20,20),"orange").save(png)
  obs={k:expected[k] for k in ('official_url','entity_identifier','category','document_no','decision_date')}
  obs.update(name="合成标的子公司",date_basis="decision",publication_date="",captured_at=datetime.now(timezone.utc).isoformat(),declared_document_pages=1,prior_review=False,prior_reason="",files=[dict(path=str(png),kind="HOSTED_RENDER_SCREENSHOT",page_from=1,page_to=1)])
  run=mp.capture(self.project,bind,obs,confirm=True)["capture_id"];mp.register(self.project,bind,run,confirm=True)
  db_sha=h(self.project/"workflow.db")
  prev=self.p/"preview.json";self.cli("project-map","preview",self.project,prev);d=pm.read_preview(prev)
  self.assertTrue(all(r["project_type"]==pr.RESTRUCTURING for r in d["rows"]));self.assertEqual(sum(map(lambda r:len(r["evidence"]),d["rows"])),1)
  maps=sum((["--map",f"{r['row_id']}:1:1" if r["role"]=="listed_company" else f"{r['row_id']}:3:4"] for r in d["rows"]),[])
  dest=self.p/"result";self.cli("project-map","export",self.project,prev,dest,*maps,"--confirm")
  self.verify_output(dest)
  fail=self.p/"historical-not-allowed";out=self.cli("project-map","export",self.project,prev,fail,*maps,"--historical",self.src,"--confirm",success=False)
  self.assertEqual(out["error"],"HISTORICAL_LAYOUT_SCOPE_UNSUPPORTED_USE_GENERIC");self.assertFalse(fail.exists())
  # Actual Tk assignment button plus export dialog path (explicit choice of generated template).
  m=MappingWindow(self.root,self.project,notify=lambda *a:self.msg.append(a),confirm=lambda *a:(self.confirmations.append(a),True)[1])
  m.tree.selection_set(list(m.rows));m.dest.set(next(k for k,v in m.choices.items() if v==(3,4)));m.assign_button.invoke();self.root.update()
  g=self.p/"gui-output"
  with patch("tkinter.filedialog.askdirectory",return_value=str(self.p)),patch("tkinter.simpledialog.askstring",return_value=g.name),patch("tkinter.filedialog.askopenfilename",side_effect=AssertionError("wrong historical picker")):
   m.export_button.invoke();self.root.update()
  self.assertTrue(g.is_dir(),self.msg);self.verify_output(g)
  # Combined Round48 background window must switch choices after the reorg preview arrives.
  worker=open_mapping_window(self.root,self.project,notify=lambda *a:self.msg.append(a),confirm=lambda *a:True)
  worker.parent.withdraw()
  def pump():
   end=time.monotonic()+20
   while worker._active is not None and time.monotonic()<end:
    self.root.update();time.sleep(.01)
   self.assertIsNone(worker._active)
  pump();self.assertIsNotNone(worker.data);self.assertIn(wide.REORG_NAMES[0],next(iter(worker.choices)))
  worker.tree.selection_set(list(worker.rows));worker.dest.set(next(k for k,v in worker.choices.items() if v==(3,4)));worker.assign_button.invoke()
  gg=self.p/"background-gui-output"
  with patch("tkinter.filedialog.askdirectory",return_value=str(self.p)),patch("tkinter.simpledialog.askstring",return_value=gg.name),patch("tkinter.filedialog.askopenfilename",side_effect=AssertionError("wrong historical picker")):
   worker.export_button.invoke();pump()
  self.assertTrue(gg.is_dir(),self.msg);self.assertIsNotNone(worker.last_result);self.verify_output(gg)
  self.assertEqual(h(self.project/"workflow.db"),db_sha)
 def verify_output(self,dest):
  wb=load_workbook(dest/"wide.xlsx");self.assertEqual(wb.sheetnames,wide.REORG_NAMES)
  links=[c.hyperlink.target for w in wb for row in w for c in row if c.hyperlink];wb.close()
  self.assertEqual(len(links),1);self.assertEqual(h(dest/links[0]),h(self.p/"fixture.png"))
  audit=json.loads((dest/"project-mapping.json").read_text(encoding="utf8"));self.assertEqual(audit["project_type"],pr.RESTRUCTURING);self.assertIsNone(audit["legal_conclusion"]);self.assertFalse(audit["verified"])
  self.assertEqual(layout.check_tree(dest,links,h(dest/"manifest.json"))["files"],1)
  ledger=json.loads((dest/"ledger.json").read_text(encoding="utf8"));self.assertTrue(all(not r["verified"] and r["status"] in ("pending","blocked","partial") for r in ledger["records"]))
 def test_no_fictitious_affiliation_and_no_unconfirmed_type(self):
  self.config(negative=True);self.app.convert_btn.invoke();self.root.update()
  self.assertFalse(self.stage.exists());self.assertEqual(self.msg[-1][0],"error")
  a=self.p/"subjects.csv";m=self.p/"matters.csv"
  workflow.csv_out(a,[workflow.SUBJECTS,["L","listed_company","合成上市","",""],["T","target_company","合成标的","",""],["D","director","合成个人","T",""]])
  workflow.csv_out(m,[workflow.MATTERS,*[[f"M{i}",k,pr.RESTRUCTURING,"board","2024-01-01","2025-01-01","待核"]for i,k in enumerate(["L","T","D"],1)]])
  with self.assertRaises(ValueError):workflow.build(a,m)
  self.assertFalse(scope.suggest("股权激励","董事")["suggestions"])
  self.assertFalse(scope.suggest("重大资产重组","发行人")["suggestions"])
if __name__=="__main__":unittest.main(verbosity=2)

