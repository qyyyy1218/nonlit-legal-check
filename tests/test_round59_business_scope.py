"""Round59 explicit new scopes, local fixture only; no provider/site access."""
import csv,hashlib,json,subprocess,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from lztcore import workflow,scope,project_roles as pr,project_mapping as pm,manual_public as mp,layout,wide
from lztcore.case_import_ui import open_window
from lztcore.project_mapping_ui import MappingWindow
import tkinter as tk
from openpyxl import Workbook,load_workbook
BASE=Path(__file__).resolve().parent.parent
def h(p):return hashlib.sha256(p.read_bytes()).hexdigest()
class Round59(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
  self.p=Path(self.temp.name);self.src=self.p/"case.xlsx";self.stage=self.p/"stage";self.project=self.p/"project"
  self.root=tk.Tk();self.root.withdraw();self.addCleanup(self.root.destroy)
  self.msg=[];self.confirmations=[]
 def cli(self,*args,success=True):
  out=subprocess.run([sys.executable,"-B","-X","utf8","-m","lztcore",*map(str,args)],cwd=BASE,capture_output=True,encoding="utf8",timeout=75)
  self.assertEqual(out.returncode,0 if success else 2,(args,out.stdout,out.stderr))
  return json.loads(out.stdout) if out.stdout else None
 def confirm(self,*a):self.confirmations.append(a);return True
 def create_gui_case(self,project,*,board="沪市主板",bad=None):
  roles=[("可转债发行人","bond_issuer","合成发债企业"),("董事","director","合成董事"),("高级管理人员","executive","合成高管"),("子公司","subsidiary","合成子公司")] if project==pr.CONVERTIBLE else [("上市公司","listed_company","合成激励企业"),("激励对象候选","incentive_candidate","合成候选")]
  wb=Workbook();wb.remove(wb.active)
  for ix,(sheet,role,value) in enumerate(roles):
   a=wb.create_sheet(sheet);a.append(["名称"] if ix==0 else ["名称","所属企业"]);a.append([value] if ix==0 else [value,roles[0][2]])
   if bad=="personal_id" and ix==1:a.cell(1,3,"统一社会信用代码");a.cell(2,3,"DEMO-SECRET")
  wb.save(self.src);wb.close()
  a=open_window(self.root,notify=lambda *v:self.msg.append(v),confirm=self.confirm);a.window.withdraw();self.root.update()
  a.source_var.set(str(self.src));a.output_var.set(str(self.stage));a.inspect_btn.invoke();self.root.update()
  self.assertIsNotNone(a.plan)
  for k,v in dict(project_type=project,board=board,start_date="2024-01-01",end_date="2025-12-31").items():a.project_vars[k].set(v)
  for ix,(sheet,role,val) in enumerate(roles,1):
   a.tree.selection_set(str(ix));self.root.update();self.assertEqual(a.current,ix)
   a.include_var.set(True);a.fixed_role_var.set("supervisor" if bad=="role" and ix==2 else role)
   a.parent_var.set("column_name" if ix>1 else "none")
   a.matters_text.delete("1.0","end");a.matters_text.insert("1.0","合成待核事项");self.root.update()
  self.assertFalse(a.confirm_var.get())
  before=h(self.src);a.convert_btn.invoke();self.root.update();self.assertFalse(self.stage.exists())
  a.confirm_var.set(True);a.convert_btn.invoke();self.root.update();self.assertEqual(h(self.src),before)
  return roles
 def exercise(self,project):
  roles=self.create_gui_case(project)
  self.assertTrue(self.stage.exists(),self.msg)
  checked=self.cli("case-stage","check",self.stage)
  self.assertEqual(checked["subjects"],len(roles));self.assertFalse(checked["verified"])
  self.cli("case-stage","import",self.stage,self.project,"--fingerprint",checked["fingerprint"],"--confirm")
  tasks=workflow.snapshot(self.project)
  self.assertEqual({t["subject"]["role"] for t in tasks.values()},{x[1] for x in roles})
  self.assertTrue(all(t["status"]=="pending" and not t["evidence"] and not t["plan"]["authorized"] and t["plan"]["legal_conclusion"] is None for t in tasks.values()))
  self.assertTrue(any(t["plan"]["suggestions"] for t in tasks.values()))
  self.assertTrue(all(r["project"]==project and r["status"]=="PENDING_REVIEW" for t in tasks.values() for r in t["plan"]["suggestions"]))
  byrole={t["subject"]["role"]:k for k,t in tasks.items()}
  primary=tasks[byrole[pr.primary_role(project)]]["subject"]["subject_id"]
  for t in tasks.values():
   if t["subject"]["role"]!=pr.primary_role(project):self.assertEqual(t["subject"]["parent_id"],primary)
  # No widened legacy single-document capture permission for a new root/person.
  workflow.update(self.project,byrole[pr.primary_role(project)],"approve","synthetic scope confirmation")
  expected=dict(official_host="bureau.example",official_url="https://bureau.example/public/synth.pdf",entity_identifier="DEMO-I01",identity_source="reviewed_project_record",category="Synthetic penalty",document_no="SYNTH-1",decision_date="2025-10-01",source_verification_note="SYNTHETIC example only")
  with self.assertRaises(mp.Refused) as er:mp.prepare(self.project,byrole[pr.primary_role(project)],expected,confirm=True,synthetic=True)
  self.assertEqual(str(er.exception),"CORPORATE_ONLY")
  before=h(self.project/"workflow.db")
  prev=self.p/"preview.json";self.cli("project-map","preview",self.project,prev);data=pm.read_preview(prev)
  rows=data["rows"];self.assertTrue(all(r["project_type"]==project for r in rows))
  maps=sum((["--map",f"{r['row_id']}:3:4"] for r in rows),[])
  out=self.p/"out";self.cli("project-map","export",self.project,prev,out,*maps,"--confirm")
  self.verify(out,project)
  refused=self.p/"old-layout";bad=self.cli("project-map","export",self.project,prev,refused,*maps,"--historical",self.src,"--confirm",success=False)
  self.assertEqual(bad["error"],"HISTORICAL_LAYOUT_SCOPE_UNSUPPORTED_USE_GENERIC");self.assertFalse(refused.exists())
  app=MappingWindow(self.root,self.project,notify=lambda *v:self.msg.append(v),confirm=self.confirm)
  self.root.update();self.assertTrue(app.rows)
  app.tree.selection_set(list(app.rows));app.dest.set(next(k for k,v in app.choices.items() if v==(3,4)));app.assign_button.invoke();self.root.update()
  dst=self.p/"gui"
  with patch("tkinter.filedialog.askdirectory",return_value=str(self.p)),patch("tkinter.simpledialog.askstring",return_value=dst.name),patch("tkinter.filedialog.askopenfilename",side_effect=AssertionError("wrong historical picker")):
   app.export_button.invoke();self.root.update()
  self.assertTrue(dst.exists(),self.msg);self.verify(dst,project)
  self.assertEqual(before,h(self.project/"workflow.db"))
 def verify(self,path,project):
  profile=pr.layout_profile(project);wb=load_workbook(path/"wide.xlsx")
  self.assertEqual(wb.sheetnames,wide.view_names(profile))
  self.assertFalse(any(c.hyperlink for w in wb for row in w.iter_rows() for c in row));wb.close()
  au=json.loads((path/"project-mapping.json").read_text(encoding="utf8"));self.assertEqual(au["project_type"],project)
  self.assertEqual(au["layout_profile"],profile);self.assertFalse(au["verified"]);self.assertIsNone(au["legal_conclusion"])
  ledger=json.loads((path/"ledger.json").read_text(encoding="utf8"))
  self.assertTrue(all(not x["verified"] and x["status"] in ("pending","blocked","partial") and not x["evidence"] for x in ledger["records"]))
  self.assertEqual(layout.check_tree(path,[],h(path/"manifest.json"))["files"],0)
 def test_convertible_gui_stage_and_four_sheet(self):self.exercise(pr.CONVERTIBLE)
 def test_equity_incentive_gui_stage_and_four_sheet(self):self.exercise(pr.INCENTIVE)
 def test_unverified_scope_or_role_refuse(self):
  self.create_gui_case(pr.CONVERTIBLE,board="北交所");self.assertFalse(self.stage.exists());self.assertEqual(self.msg[-1][0],"error")
  a=self.p/"s.csv";m=self.p/"m.csv"
  workflow.csv_out(a,[workflow.SUBJECTS,["B","bond_issuer","合成主体","",""],["P","supervisor","合成个人","B",""]])
  workflow.csv_out(m,[workflow.MATTERS,*[[f"M{ix}",k,pr.CONVERTIBLE,"沪市主板","2024-01-01","2025-12-31","待核"]for ix,k in enumerate(["B","P"],1)]])
  with self.assertRaises(ValueError):workflow.build(a,m)
  self.assertFalse(scope.suggest("普通股权收购","发行人")["suggestions"])
  self.assertFalse(scope.suggest(pr.INCENTIVE,"董事")["suggestions"])
  self.assertFalse(scope.suggest(pr.CONVERTIBLE,"发行人")["suggestions"])
 def test_incentive_candidate_cannot_import_company_identifier(self):
  self.create_gui_case(pr.INCENTIVE,bad="personal_id");self.assertFalse(self.stage.exists());self.assertEqual(self.msg[-1][0],"error")
 def test_board_gate_applies_in_direct_cli_ledger_and_scope_pin(self):
  a=self.p/"s.csv";m=self.p/"m.csv";workflow.csv_out(a,[workflow.SUBJECTS,["L","listed_company","合成主体","",""]])
  workflow.csv_out(m,[workflow.MATTERS,["M01","L",pr.INCENTIVE,"北交所","2024-01-01","2025-12-31","待核"]])
  with self.assertRaises(ValueError):workflow.build(a,m)
  self.assertEqual(len(scope.catalog()),38)
  self.assertEqual(len([x for x in scope.catalog() if x["project"] in (*pr.LEGACY,pr.RESTRUCTURING)]),22)
if __name__=="__main__":unittest.main(verbosity=2)

