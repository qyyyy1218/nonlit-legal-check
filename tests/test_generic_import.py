"""Generic matrix/long checklist acceptance; all records are fictional, offline."""
import csv,json,tempfile,unittest,subprocess,sys,re
from datetime import date
from pathlib import Path
import openpyxl
from lztcore import case_import as c,quick_import as q

def write(path,rows,*,modify=None):
 w=openpyxl.Workbook();t=w.active;t.title="虚构清单"
 for r in rows:t.append(r)
 if modify:modify(w,t)
 w.save(path);w.close()
def parse(path):
 raw,sha=c.read_source(path);tabs,links=c.workbook(path,raw);return q.read(tabs,sha,links,path.name)
def verify_roundtrip(test,path,doc):
 before=path.read_bytes();root=q.save(path.parent/"out",doc,path);test.assertEqual(q.load(root),doc);test.assertEqual(path.read_bytes(),before)
 return root
class TestGenericImport(unittest.TestCase):
 def setUp(self):
  self.t=tempfile.TemporaryDirectory();self.addCleanup(self.t.cleanup);self.p=Path(self.t.name)/"fixture.xlsx"
 def test_reordered_matrix_title_aliases_and_source_coordinates(self):
  rows=[["虚构标题"],["仅虚构说明"],["中国裁判文书网","身份证号码","企业名称","报告期间","国家企业信用信息公示系统","主体角色","联系电话","其他待确认栏目","备注"],
   ["—","SYNTHETIC_ID","虚构公司甲","2025年度",None,"发行人","SYNTHETIC_PHONE","原表事项",None],
   [None,"00000020000101000X","虚构公司乙","最近三年","查无",None,"SYNTHETIC_PHONE",None,None]]
  def mod(w,t):t.merge_cells("A1:D1")
  write(self.p,rows,modify=mod);d=parse(self.p)
  self.assertEqual(d["header_row"],3);self.assertEqual([x["column"] for x in d["channels"]],[1,5,8]);self.assertEqual(len(d["tasks"]),6)
  self.assertEqual(d["subjects"][0]["role"],"发行人");self.assertEqual(d["subjects"][1]["role"],"")
  self.assertEqual(d["subjects"][0]["row"],4);self.assertEqual((d["tasks"][0]["row"],d["tasks"][0]["column"]),(4,1))
  self.assertEqual(q.counts(d),{q.STATUS_PENDING:3,q.STATUS_MARKER:1,q.STATUS_ANNOTATED:2,q.STATUS_NA:0})
  self.assertTrue(any("待确认渠道" in w for w in d["warnings"]));self.assertTrue(any("身份未填" in w for w in d["warnings"]))
  root=verify_roundtrip(self,self.p,d);txt=(root/q.FILE).read_text(encoding="utf8")+(root/"checklist-tasks.csv").read_text(encoding="utf-8-sig")
  for v in ("SYNTHETIC_ID","SYNTHETIC_PHONE","00000020000101000X"):self.assertNotIn(v,txt)
  self.assertNotIn("查无",(root/"checklist-tasks.csv").read_text(encoding="utf-8-sig"));self.assertTrue(all("查无" not in t["status"] for t in d["tasks"]))
 def test_long_table_one_task_per_row_no_implicit_merging(self):
  write(self.p,[["虚构说明"],["核查结果","查询网址","查询主体","核查平台","职务","查询期限","证件号码"],
   ["—","https://example.com/a","虚构人员甲","信用中国","董事","2024年至2025年","SYNTHETIC_ONLY"],
   ["查无","https://example.com/b","虚构人员甲","信用中国","总经理","",None],
   [None,"https://example.com/c","虚构公司甲","中国执行信息公开网",None,"最近一年",None]])
  d=parse(self.p);self.assertEqual(d["header_row"],2);self.assertEqual(len(d["subjects"]),3);self.assertEqual(len({x["id"] for x in d["subjects"]}),3);self.assertEqual(len(d["tasks"]),3);self.assertEqual(len(d["channels"]),2)
  self.assertEqual(d["channels"][0]["url"],"");self.assertEqual(d["channels"][1]["url"],"https://example.com/c")
  self.assertEqual([x["column"] for x in d["tasks"]],[1,1,1]);self.assertEqual([x["row"] for x in d["tasks"]],[3,4,5])
  self.assertEqual([x["status"] for x in d["tasks"]],[q.STATUS_MARKER,q.STATUS_ANNOTATED,q.STATUS_PENDING])
  self.assertTrue(all(re.fullmatch(r"R\d{5}-C\d{1,3}",x["id"]) for x in d["tasks"]))
  self.assertEqual(d["subjects"][1]["period"],"");self.assertEqual(d["subjects"][2]["role"],"");self.assertTrue(any("多种" in x for x in d["warnings"]))
  root=verify_roundtrip(self,self.p,d);self.assertNotIn("SYNTHETIC_ONLY",(root/q.FILE).read_text(encoding="utf8"))
 def test_missing_role_period_and_blank_result_not_zero(self):
  write(self.p,[["姓名","信用中国","中国执行信息公开网"],["虚构乙",None,"--"]])
  d=parse(self.p);self.assertEqual(d["subjects"][0]["role"],"");self.assertEqual(d["subjects"][0]["period"],"");self.assertEqual(len(d["warnings"]),2)
  self.assertEqual([x["status"] for x in d["tasks"]],[q.STATUS_PENDING,q.STATUS_MARKER]);verify_roundtrip(self,self.p,d)
 def test_split_dates_typed_no_date_guess(self):
  write(self.p,[["核查对象","截止日期","网站","起始日期","角色"],["虚构甲",date(2025,12,31),"信用中国",date(2025,1,1),"发行人"],["虚构乙",None,"裁判文书网","2025-02-01",None]])
  d=parse(self.p);self.assertEqual(d["subjects"][0]["period"],"起始：2025-01-01；截止：2025-12-31");self.assertEqual(d["subjects"][1]["period"],"起始：2025-02-01")
  self.assertTrue(any("缺少起始或截止" in w for w in d["warnings"]));self.assertEqual([x["status"] for x in d["tasks"]],[q.STATUS_PENDING,q.STATUS_PENDING]);self.assertEqual([x["column"] for x in d["tasks"]],[3,3])
  verify_roundtrip(self,self.p,d)
 def test_csv_long_aliases_and_header_late(self):
  p=self.p.with_suffix(".csv")
  with p.open("w",encoding="utf-8-sig",newline="") as f:
   w=csv.writer(f);w.writerows([["虚构标题"],["虚构说明"],["status","website","entity_name","check_period","role","id_number"],["-","credit china","虚构甲","2025","董事","IGNORE_ONLY"],["","中国裁判文书网","虚构乙","",None,None]])
  d=parse(p);self.assertEqual(d["header_row"],3);self.assertEqual(len(d["tasks"]),2);self.assertEqual(d["sheet_name"],"CSV");self.assertEqual(d["tasks"][0]["status"],q.STATUS_MARKER);verify_roundtrip(self,p,d)
 def test_generic_matrix_unknown_channel_preserved_for_review(self):
  write(self.p,[["查询对象","身份","自定义核查栏目","核查期间","其他未知栏目"],["虚构甲","发行人",None,"2025",None]])
  d=parse(self.p);self.assertEqual(len(d["tasks"]),2);self.assertTrue(all(x["status"]==q.STATUS_PENDING for x in d["tasks"]));self.assertEqual(len([w for w in d["warnings"] if "待确认渠道" in w]),2)
 def test_unrelated_roster_not_misclassified(self):
  write(self.p,[["姓名","职务","起始日期","所属公司","持股比例"],["虚构甲","董事","2025-01-01","虚构乙",0.5]])
  raw,sha=c.read_source(self.p);tabs,links=c.workbook(self.p,raw);self.assertEqual(q.detect(tabs),[])
 def test_ambiguous_and_missing_headers(self):
  bad=[
   ([["查询对象","姓名","信用中国"],["虚构甲","虚构乙",None]],"多个候选列"),
   ([["查询对象","身份","职务","信用中国"],["虚构甲","董事","经理",None]],"多个候选列"),
   ([["查询对象","核查期间","开始日期","网站"],["虚构甲","2025","2025-01-01","信用中国"]],"同时存在期间"),
   ([["查询对象","网站","信用中国"],["虚构甲","信用中国",None]],"同时存在长表"),
   ([["核查期间","网站"],["2025","信用中国"]],"未识别唯一查询对象"),
   ([["查询对象","网站"],["虚构甲",None]],"缺失"),
   ([["查询对象","信用中国",None],["虚构甲",None,"有未标数据"]],"缺少表头"),
  ]
  for i,(rows,msg) in enumerate(bad):
   with self.subTest(i=i):
    write(self.p,rows)
    with self.assertRaisesRegex(c.InputError,msg):parse(self.p)
 def test_all_selected_sheet_formula_hidden_even_ignored_metadata_rejected(self):
  rows=[["查询对象","身份证号码","信用中国","备注"],["虚构甲","SYNTHETIC_ONLY",None,"备注"]]
  variants=[lambda w,t:setattr(t["D2"],"value","=1+1"),lambda w,t:setattr(t.column_dimensions["B"],"hidden",True),lambda w,t:setattr(t.row_dimensions[2],"hidden",True),lambda w,t:setattr(t["D2"],"number_format",";;;")]
  for i,modify in enumerate(variants):
   with self.subTest(i=i):
    write(self.p,rows,modify=modify)
    with self.assertRaises(c.InputError):parse(self.p)
 def test_private_shape_accidentally_in_copied_field_rejected(self):
  for cidx in (0,1,2):
   values=["虚构名称","发行人","2025",None];values[cidx]="00000020000101000X"
   write(self.p,[["查询对象","身份","核查期间","信用中国"],values])
   with self.assertRaisesRegex(c.InputError,"疑似个人标识"):parse(self.p)
 def test_unsafe_url_never_retained(self):
  for url in ("https://example.com/a?token=SYNTHETIC","http://192.168.1.1/a","https://example.com/00000020000101000X"):
   write(self.p,[["核查对象","网站","网址"],["虚构甲","信用中国",url]])
   d=parse(self.p);self.assertEqual(d["channels"][0]["url"],"");self.assertNotIn(url,json.dumps(d,ensure_ascii=False))
 def test_multiple_clear_tables_stop(self):
  def mod(w,t):
   x=w.create_sheet("第二虚构表");x.append(["查询对象","网站"]);x.append(["虚构另一个","信用中国"])
  write(self.p,[["查询对象","信用中国"],["虚构甲",None]],modify=mod)
  with self.assertRaisesRegex(c.InputError,"多个核查清单"):parse(self.p)
 def test_repeated_header_stop(self):
  write(self.p,[["查询对象","网站"],["虚构甲","信用中国"],["查询对象","网站"],["虚构乙","信用中国"]])
  with self.assertRaisesRegex(c.InputError,"重复表头"):parse(self.p)
 def test_long_channel_cap_and_combined_channels_stop(self):
  write(self.p,[["查询对象","网站"],["虚构甲","信用中国、中国裁判文书网"]])
  with self.assertRaisesRegex(c.InputError,"每行一个网站"):parse(self.p)
  write(self.p,[["查询对象","网站"]]+[["虚构甲",f"虚构渠道{i}"] for i in range(1,1001)])
  with self.assertRaisesRegex(c.InputError,"999项"):parse(self.p)
 def test_reversed_split_dates_preserved_with_warning(self):
  write(self.p,[["查询对象","起始日期","截止日期","网站"],["虚构甲","2025-12-31","2025-01-01","信用中国"]])
  d=parse(self.p);self.assertEqual(d["subjects"][0]["period"],"起始：2025-12-31；截止：2025-01-01");self.assertTrue(any("起止顺序异常" in w for w in d["warnings"]));self.assertEqual(d["tasks"][0]["status"],q.STATUS_PENDING)

class TestGenericImportUI(unittest.TestCase):
 def test_main_long_table_import_reopen(self):
  import tkinter as tk
  from tkinter import messagebox
  from unittest.mock import patch
  from lztcore.desktop import Workbench
  with tempfile.TemporaryDirectory() as td:
   p=Path(td)/"synthetic-00000020000101000X.xlsx"
   write(p,[["虚构表头说明"],["核查状态","查询主体","核查网站","查询期间"],[None,"虚构甲","信用中国","2025年度"],["--","虚构甲","中国执行信息公开网","2025年度"]],modify=lambda w,t:setattr(t,"title","虚构00000020000101000X"))
   root=tk.Tk();root.attributes("-alpha",0.0);self.addCleanup(root.destroy)
   orig=tk.Toplevel.__init__
   def transparent(w,*a,**kw):orig(w,*a,**kw);w.attributes("-alpha",0.0)
   with patch.object(tk.Toplevel,"__init__",transparent),patch.object(messagebox,"showerror",side_effect=AssertionError("unexpected dialog")),patch.object(messagebox,"showwarning",side_effect=AssertionError("unexpected dialog")):
    app=Workbench(root);app.home.primary.invoke();root.update()
    wizard=app.case_window;wizard.source_var.set(str(p));wizard.inspect_btn.invoke();root.update();v=wizard.matrix_view
    self.assertTrue(v.winfo_ismapped());self.assertEqual(len(v.tree.get_children()),2)
    with patch("lztcore.quick_import_ui.filedialog.askdirectory",return_value=td):v.import_btn.invoke();root.update()
    dest=Path(td)/"原始清单（文件名待核）-网核项目";doc=q.load(dest);self.assertNotIn("00000020000101000X",json.dumps(doc,ensure_ascii=False));self.assertEqual(len(doc["tasks"]),2);self.assertEqual([t["row"] for t in doc["tasks"]],[3,4]);self.assertEqual([t["column"] for t in doc["tasks"]],[1,1])
    app.open_project(dest);root.update();v=app.matrix_window;self.assertEqual(len(v.tree.get_children()),1)
    v.filter.set("全部");root.update();self.assertEqual(len(v.tree.get_children()),2)
if __name__=="__main__":unittest.main()

