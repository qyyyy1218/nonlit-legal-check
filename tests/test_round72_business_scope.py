"""Local corporate-only acquisition / sponsor supervision scope acceptance."""
import json,hashlib,subprocess,sys,tempfile,unittest,sqlite3
from pathlib import Path
from unittest.mock import patch
from contextlib import closing
from lztcore import workflow,scope,project_roles as pr,project_mapping as pm,manual_public as mp,layout,wide
from lztcore.case_import_ui import open_window
from lztcore.project_mapping_ui import MappingWindow
import tkinter as tk
from openpyxl import Workbook,load_workbook
BASE=Path(__file__).resolve().parent.parent
def H(p):return hashlib.sha256(p.read_bytes()).hexdigest()
class R72(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.p=Path(self.temp.name)
  self.src=self.p/"case.xlsx";self.stage=self.p/"stage";self.project=self.p/"project"
  self.root=tk.Tk();self.root.withdraw();self.addCleanup(self.root.destroy)
  self.msg=[];self.confirmations=[]
 def confirm(self,*args):self.confirmations.append(args);return True
 def cli(self,*args,success=True):
  r=subprocess.run([sys.executable,"-B","-X","utf8","-m","lztcore",*map(str,args)],cwd=BASE,capture_output=True,encoding="utf8",timeout=75)
  self.assertEqual(r.returncode,0 if success else 2,(args,r.stdout,r.stderr))
  return json.loads(r.stdout) if r.stdout else None
 def fixture(self,project,board="沪市主板",bad=None):
  roles=[("被收购上市公司","acquired_company","合成上市目标"),("企业收购人","acquirer_company","合成企业收购方"),("子公司","subsidiary","合成目标子公司")] if project==pr.ACQUISITION else [("受持续督导上市公司","supervised_company","合成受督导企业"),("保荐机构","sponsor_company","合成保荐机构"),("子公司","subsidiary","合成受督导子公司")]
  wb=Workbook();wb.remove(wb.active)
  for ix,(title,role,name) in enumerate(roles):
   a=wb.create_sheet(title)
   if ix==2:a.append(["名称","所属企业"]);a.append([name,roles[0][2]])
   elif bad=="affiliate" and ix==1:a.append(["名称","所属企业"]);a.append([name,roles[0][2]])
   else:a.append(["名称"]);a.append([name])
  wb.save(self.src);wb.close()
  w=open_window(self.root,notify=lambda *a:self.msg.append(a),confirm=self.confirm)
  w.window.withdraw();self.root.update();w.source_var.set(str(self.src));w.output_var.set(str(self.stage));w.inspect_btn.invoke();self.root.update()
  self.assertIsNotNone(w.plan)
  for k,v in {"project_type":project,"board":board,"start_date":"2024-01-01","end_date":"2025-12-31"}.items():w.project_vars[k].set(v)
  for ix,(title,role,name) in enumerate(roles,1):
   w.tree.selection_set(str(ix));self.root.update();self.assertEqual(w.current,ix)
   w.include_var.set(not (bad=="missing" and ix==2));w.fixed_role_var.set("director" if bad=="role" and ix==2 else role)
   w.parent_var.set("column_name" if ix==3 or (bad=="affiliate" and ix==2) else "none")
   w.matters_text.delete("1.0","end");w.matters_text.insert("1.0","合成待核事项");self.root.update()
  self.assertFalse(w.confirm_var.get());before=H(self.src);w.convert_btn.invoke();self.root.update();self.assertFalse(self.stage.exists())
  w.confirm_var.set(True);w.convert_btn.invoke();self.root.update();self.assertEqual(before,H(self.src))
  return roles
 def verify_output(self,p,project):
  profile=pr.layout_profile(project);wb=load_workbook(p/"wide.xlsx");self.assertEqual(wb.sheetnames,wide.view_names(profile))
  self.assertFalse(any(c.hyperlink for w in wb for row in w for c in row));wb.close()
  audit=json.loads((p/"project-mapping.json").read_text(encoding="utf8"));self.assertEqual(audit["project_type"],project)
  self.assertEqual(audit["layout_profile"],profile);self.assertFalse(audit["verified"]);self.assertIsNone(audit["legal_conclusion"])
  ledger=json.loads((p/"ledger.json").read_text(encoding="utf8"))
  self.assertTrue(all(not r["verified"] and r["status"] in ("pending","blocked","partial") and not r["evidence"] for r in ledger["records"]))
  self.assertEqual(layout.check_tree(p,[],H(p/"manifest.json"))["files"],0)
 def exercise(self,project):
  roles=self.fixture(project);self.assertTrue(self.stage.exists(),self.msg)
  stage=self.cli("case-stage","check",self.stage);self.assertFalse(stage["verified"]);self.assertEqual(stage["subjects"],3)
  self.cli("case-stage","import",self.stage,self.project,"--fingerprint",stage["fingerprint"],"--confirm")
  tasks=workflow.snapshot(self.project);self.assertEqual({t["subject"]["role"] for t in tasks.values()},{r[1] for r in roles})
  self.assertTrue(all(t["status"]=="pending" and t["plan"]["authorized"] is False and t["plan"]["legal_conclusion"] is None and not t["evidence"] for t in tasks.values()))
  self.assertTrue(all(r["project"]==project and r["status"]=="PENDING_REVIEW" for t in tasks.values() for r in t["plan"]["suggestions"]))
  self.assertEqual(sum(bool(t["plan"]["suggestions"]) for t in tasks.values()),2)
  roots=[t["subject"]for t in tasks.values() if t["subject"]["role"] in pr.root_roles(project)]
  self.assertEqual(len(roots),2);self.assertTrue(all(not r["parent_id"] for r in roots));self.assertNotEqual(roots[0]["subject_id"],roots[1]["subject_id"])
  self.assertFalse((self.project/"queueplan.db").exists()) # no automation initialized
  primary=next(k for k,t in tasks.items()if t["subject"]["role"]==pr.primary_role(project))
  workflow.update(self.project,primary,"approve","synthetic explicit matter approval")
  expected=dict(official_host="bureau.example",official_url="https://bureau.example/public/synth.pdf",entity_identifier="DEMO-I01",identity_source="reviewed_project_record",category="Synthetic penalty",document_no="SYNTH-1",decision_date="2025-10-01",source_verification_note="SYNTHETIC fixture only")
  with self.assertRaises(mp.Refused) as err:mp.prepare(self.project,primary,expected,confirm=True,synthetic=True)
  self.assertEqual(str(err.exception),"CORPORATE_ONLY")
  sha=H(self.project/"workflow.db");prev=self.p/"preview.json";self.cli("project-map","preview",self.project,prev)
  data=pm.read_preview(prev);self.assertTrue(all(r["project_type"]==project for r in data["rows"]))
  maps=sum((["--map",f"{r['row_id']}:3:4"] for r in data["rows"]),[])
  dest=self.p/"result";self.cli("project-map","export",self.project,prev,dest,*maps,"--confirm");self.verify_output(dest,project)
  bad=self.p/"historical";ret=self.cli("project-map","export",self.project,prev,bad,*maps,"--historical",self.src,"--confirm",success=False)
  self.assertEqual(ret["error"],"HISTORICAL_LAYOUT_SCOPE_UNSUPPORTED_USE_GENERIC");self.assertFalse(bad.exists())
  app=MappingWindow(self.root,self.project,notify=lambda *a:self.msg.append(a),confirm=self.confirm)
  self.root.update();self.assertTrue(app.rows)
  app.tree.selection_set(list(app.rows));app.dest.set(next(k for k,v in app.choices.items()if v==(3,4)));app.assign_button.invoke();self.root.update()
  out=self.p/"gui"
  with patch("tkinter.filedialog.askdirectory",return_value=str(self.p)),patch("tkinter.simpledialog.askstring",return_value=out.name),patch("tkinter.filedialog.askopenfilename",side_effect=AssertionError("historical picker unexpectedly invoked")):
   app.export_button.invoke();self.root.update()
  self.assertTrue(out.exists(),self.msg);self.verify_output(out,project);self.assertEqual(sha,H(self.project/"workflow.db"));self.assertFalse((self.project/"queueplan.db").exists())
 def test_listed_acquisition_gui_stage_mapping(self):self.exercise(pr.ACQUISITION)
 def test_sponsor_supervision_gui_stage_mapping(self):self.exercise(pr.SUPERVISION)
 def test_missing_acquirer_refuses_actual_GUI(self):
  self.fixture(pr.ACQUISITION,bad="missing");self.assertFalse(self.stage.exists());self.assertEqual(self.msg[-1][0],"error")
 def test_sponsor_cannot_fake_parent(self):
  self.fixture(pr.SUPERVISION,bad="affiliate");self.assertFalse(self.stage.exists());self.assertEqual(self.msg[-1][0],"error")
 def test_unsupported_board_or_individual_role_and_matching_scope(self):
  self.fixture(pr.ACQUISITION,board="北交所");self.assertFalse(self.stage.exists());self.assertEqual(self.msg[-1][0],"error")
  subject=self.p/"s.csv";matter=self.p/"m.csv"
  workflow.csv_out(subject,[workflow.SUBJECTS,["A","acquired_company","合成目标","",""],["P","director","合成人员","A",""]])
  workflow.csv_out(matter,[workflow.MATTERS,["M1","A",pr.ACQUISITION,"沪市主板","2024-01-01","2025-12-31","待核"],["M2","P",pr.ACQUISITION,"沪市主板","2024-01-01","2025-12-31","待核"]])
  with self.assertRaises(ValueError):workflow.build(subject,matter)
  self.assertFalse(scope.suggest("普通未上市股权收购","收购人（企业，待身份确认）")["suggestions"])
  self.assertFalse(scope.suggest(pr.SUPERVISION,"发行人")["suggestions"])
  self.assertFalse(scope.suggest(pr.ACQUISITION,"标的企业")["suggestions"])
  self.assertFalse(pr.independent_roots_valid(pr.ACQUISITION,[("same","acquired_company"),("same","acquirer_company")]))
  self.assertFalse(pr.independent_roots_valid(pr.SUPERVISION,[("one","supervised_company")]))
  self.assertEqual(len(scope.catalog()),38)
if __name__=="__main__":unittest.main(verbosity=2)

