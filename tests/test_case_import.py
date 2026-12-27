import csv
import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
try:
    import openpyxl
except ImportError:
    raise unittest.SkipTest("optional openpyxl unavailable")

BASE=Path(__file__).resolve().parent
if (BASE.parent/"lztcore"/"case_import.py").is_file():
    from lztcore.case_import import USCC_ALPHABET,USCC_WEIGHTS
    A4=BASE.parent
    CLI=A4/"lztcore"/"case_import.py"
else:
    from case_import import USCC_ALPHABET,USCC_WEIGHTS
    A4=BASE.parent/"round29-dot-integration"/"candidate"
    CLI=BASE/"case_import.py"

def code(prefix):
    assert len(prefix)==17
    return prefix+USCC_ALPHABET[(31-sum(USCC_ALPHABET.index(c)*w for c,w in zip(prefix,USCC_WEIGHTS))%31)%31]
CODE1=code("91310000ABCDEFGHJ")
CODE2=code("91310000ABCDEFGHK")

def load(path): return json.loads(path.read_text(encoding="utf-8"))
def dump(path,obj): path.write_text(json.dumps(obj,ensure_ascii=False),encoding="utf-8")
def readcsv(path):
    with path.open(encoding="utf-8-sig",newline="") as f:return list(csv.DictReader(f))
def run(*args,cwd=None):
    r=subprocess.run([sys.executable,"-B","-X","utf8",*map(str,args)],cwd=cwd,capture_output=True,encoding="utf-8")
    return r

class CaseTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.p=Path(self.tmp.name);self.xlsx=self.p/"synthetic.xlsx";self.map=self.p/"proposed.json";self.out=self.p/"out"
        self.make_book()
    def tearDown(self):self.tmp.cleanup()
    def make_book(self):
        wb=openpyxl.Workbook();i=wb.active;i.title="发行人"
        i.merge_cells("A1:D1");i["A1"]="演练项目"
        i.append(["主体编号","企业名称","统一社会信用代码","未识别字段"])
        i.append(["ISS","虚构甲股份有限公司",CODE1,"不展示的合成备注XYZ"])
        p=wb.create_sheet("董监高")
        p.append(["主体编号","姓名","职务","所属主体编号","报告期起始日","报告期截止日"])
        p.append(["D01","虚构同名","董事","ISS",datetime(2024,1,1),datetime(2026,1,1)])
        p.append(["S01","虚构同名","监事","ISS","2024/2/1","2025年12月31日"])
        c=wb.create_sheet("子公司")
        c.append(["主体编号","公司名称","所属企业","持股比例（%）","统一社会信用代码"])
        c.append(["SUB1","虚构乙公司","虚构甲股份有限公司",.25,CODE2])
        c["D2"].number_format="0.00%"
        c.append(["SUB2","虚构丙公司","虚构乙公司","未知",None])
        c.append(["SUB3","虚构丁公司","虚构甲股份有限公司","0%",None])
        extra=wb.create_sheet("虚构秘密标题ABC");extra.append(["虚构私人字段DEF"]);extra.append(["绝不展示合成内容XYZ"])
        wb.save(self.xlsx)
    def test_grouped_hidden_map(self):
        self.mutate(lambda w:w.worksheets[0].column_dimensions.group("B","D",hidden=True))
        plan=self.prep()
        self.assertEqual(plan["sheets"][0]["hidden_columns"],[2,3,4])
        plan["sheets"][0].update(include_hidden=True,hidden_columns=[])
        dump(self.map,plan)
        self.assertIn("隐藏",self.convert(3).stderr)
        self.assertFalse(self.out.exists())

    def test_unmapped_hidden_column(self):
        self.mutate(lambda w:setattr(w.worksheets[0].column_dimensions["D"],"hidden",True))
        self.prep()
        self.convert()

    def test_hidden_header(self):
        self.mutate(lambda w:setattr(w.worksheets[0].row_dimensions[2],"hidden",True))
        plan=self.prep()
        self.convert(3)
        plan["sheets"][0]["include_hidden"]=True
        dump(self.map,plan)
        self.convert()

    def prep(self):
        result=run(CLI,"inspect",self.xlsx,self.map)
        self.assertEqual(result.returncode,0,result.stderr)
        raw=self.map.read_text(encoding="utf8")
        self.assertNotIn("虚构同名",raw);self.assertNotIn("合成备注XYZ",raw)
        self.assertNotIn("虚构秘密标题ABC",raw);self.assertNotIn("虚构私人字段DEF",raw)
        plan=load(self.map);self.assertFalse(plan["confirmed"])
        self.assertEqual(plan["sheets"][0]["header_row"],2)
        plan["confirmed"]=True
        plan["project"]={"project_type":"IPO","board":"主板","start_date":"2024-01-01","end_date":"2026-12-31"}
        for n,s in enumerate(plan["sheets"]):
            if n==3: continue
            s["include"]=True
            s["fixed_matters"]=["主体基础"] if n==0 else ["任职核查"] if n==1 else ["许可核查","信用核查"]
        dump(self.map,plan)
        return plan
    def convert(self,expect=0):
        r=run(CLI,"convert",self.xlsx,self.map,self.out,"--confirm")
        self.assertEqual(r.returncode,expect,r.stderr)
        self.assertNotIn("虚构同名",r.stdout+r.stderr)
        return r
    def mutate(self,func):
        wb=openpyxl.load_workbook(self.xlsx);func(wb);wb.save(self.xlsx)
    def test_real_cli_and_a4_workflow(self):
        sha=hashlib.sha256(self.xlsx.read_bytes()).hexdigest()
        plan=self.prep();self.assertEqual(plan["sheets"][2]["types_below_header"]["percent_styled"],1);res=self.convert();summary=json.loads(res.stdout)
        self.assertEqual(summary["subjects"],6);self.assertEqual(summary["matters"],9)
        self.assertFalse(summary["verified"]);self.assertEqual(sha,hashlib.sha256(self.xlsx.read_bytes()).hexdigest())
        sub={x["subject_id"]:x for x in readcsv(self.out/"subjects.csv")}
        self.assertEqual(sub["SUB1"]["holding_pct"],"25")
        self.assertEqual(sub["SUB2"]["holding_pct"],"");self.assertEqual(sub["SUB2"]["parent_id"],"SUB1")
        self.assertEqual(sub["SUB3"]["holding_pct"],"0")
        self.assertEqual(sub["D01"]["name"],sub["S01"]["name"])
        aud=load(self.out/"import-review.json")
        self.assertEqual(aud["excluded_sheet_indices"],[4]);self.assertFalse(aud["verified"])
        self.assertTrue(any(x["reason"]=="same_name_distinct_internal_id_review" for x in aud["issues"]))
        self.assertTrue(any(x["reason"]=="holding_percentage_unknown" for x in aud["issues"]))
        self.assertEqual(readcsv(self.out/"identity_candidates.csv")[0]["company_code"],CODE1)
        for f,h in aud["outputs_sha256"].items():self.assertEqual(hashlib.sha256((self.out/f).read_bytes()).hexdigest(),h)
        self.assertTrue(A4.is_dir())
        root=self.p/"project"
        r=run("-m","lztcore","workflow","import",root,self.out/"subjects.csv",self.out/"matters.csv",cwd=A4)
        self.assertEqual(r.returncode,0,r.stderr)
        r=run("-m","lztcore","workflow","list",root,cwd=A4);self.assertEqual(r.returncode,0,r.stderr)
        data=json.loads(r.stdout);self.assertEqual(len(data),9)
        self.assertTrue(all(t["status"]=="pending" and not t["history"] for t in data.values()))
        self.assertEqual(sum("同名，按 ID 辨识" in t["flags"] for t in data.values()),2)
    def test_confirm_hash_and_no_replace(self):
        self.prep()
        r=run(CLI,"convert",self.xlsx,self.map,self.out)
        self.assertEqual(r.returncode,3)
        self.convert();old=(self.out/"subjects.csv").read_bytes();self.convert(2)
        self.assertEqual(old,(self.out/"subjects.csv").read_bytes())
        self.mutate(lambda b:setattr(b["发行人"]["D3"],"value","另一合成备注"))
        r=run(CLI,"convert",self.xlsx,self.map,self.p/"new","--confirm");self.assertEqual(r.returncode,2);self.assertFalse((self.p/"new").exists())
    def test_formulas_in_mapped_cell_block(self):
        self.mutate(lambda w:setattr(w["董监高"]["B2"],"value",'=1+1'))
        self.prep();self.convert(2);self.assertFalse(self.out.exists())
    def test_unknown_numeric_percentage_requires_explicit_mode(self):
        def edit(w):
            w["子公司"]["D2"].number_format="General";w["子公司"]["D2"]=.25
        self.mutate(edit);plan=self.prep();self.convert(2)
        plan["sheets"][2]["percentage_mode"]="fraction";dump(self.map,plan);self.convert()
        self.assertEqual(readcsv(self.out/"subjects.csv")[3]["holding_pct"],"25")
    def test_merged_data_rejected(self):
        self.mutate(lambda w:w["董监高"].merge_cells("B2:B3"))
        self.prep();self.convert(2)
    def test_hidden_data_gate(self):
        def edit(w):w["董监高"].row_dimensions[2].hidden=True
        self.mutate(edit);p=self.prep();self.convert(3)
        p["sheets"][1]["include_hidden"]=True;dump(self.map,p);self.convert()
    def test_ambiguous_role_rejected(self):
        self.mutate(lambda w:setattr(w["董监高"]["C2"],"value","董监高"))
        self.prep();self.convert(2)
    def test_date_ambiguity_rejected(self):
        self.mutate(lambda w:setattr(w["董监高"]["E2"],"value","01/02/2024"))
        self.prep();self.convert(2)
    def test_bad_code_rejected(self):
        self.mutate(lambda w:setattr(w["发行人"]["C3"],"value","91310000ABCDEFGH0Z"))
        self.prep();self.convert(2)
    def test_csv_generated_ids_and_explicit_issuer_parent(self):
        path=self.p/"simple.csv";mapping=self.p/"csv.json";out=self.p/"csvout"
        path.write_text("名称,角色,所属企业,持股比例,核查事项\n虚构甲,发行人,,,基础核查\n虚构乙,子公司,虚构甲,30%,许可核查\n",encoding="utf-8-sig")
        r=run(CLI,"inspect",path,mapping);self.assertEqual(r.returncode,0,r.stderr)
        p=load(mapping);p["confirmed"]=True;p["project"]={"project_type":"再融资","board":"主板","start_date":"2024-01-01","end_date":"2025-12-31"}
        s=p["sheets"][0];s["include"]=True;dump(mapping,p)
        r=run(CLI,"convert",path,mapping,out,"--confirm");self.assertEqual(r.returncode,0,r.stderr)
        rows=readcsv(out/"subjects.csv");self.assertEqual(rows[1]["parent_id"],rows[0]["subject_id"])
        self.assertEqual(rows[1]["holding_pct"],"30")
        self.assertEqual(rows[0]["subject_id"],"S01R000002")
    def test_duplicate_company_code_and_same_parent_name_ambiguity(self):
        def edit(w):w["子公司"]["E3"]=CODE2
        self.mutate(edit);self.prep();self.convert(2)
    def test_external_links_rejected(self):
        import zipfile
        with zipfile.ZipFile(self.xlsx,"a") as z:z.writestr("xl/externalLinks/externalLink1.xml","<synthetic/>")
        p=self.prep();self.assertTrue(p["external_links_detected"]);self.convert(3)
    def test_explicit_header_override_duplicates_not_auto_mapped(self):
        def edit(w):w["发行人"]["D2"]="企业名称"
        self.mutate(edit)
        r=run(CLI,"inspect",self.xlsx,self.map,"--header","1:2");self.assertEqual(r.returncode,0,r.stderr)
        x=load(self.map)["sheets"][0];self.assertEqual(x["ambiguous_header_candidates"]["name"],[2,4]);self.assertNotIn("name",x["columns"])

    def test_truncated_data_requires_reason(self):
        plan=self.prep();plan["sheets"][2]["last_data_row"]=3;dump(self.map,plan)
        self.convert(3)
        plan["sheets"][2]["allow_truncated_rows"]=True;dump(self.map,plan);self.convert(2)
        plan["sheets"][2]["exclusion_reason"]="合成演练手工排除";dump(self.map,plan);self.convert()
        aud=load(self.out/"import-review.json")
        self.assertEqual(aud["sheets_review"][2]["excluded_nonempty_mapped_rows"],[4])
    def test_numeric_id_display_zero_padding_rejected(self):
        def edit(w):
            c=w["董监高"]["A2"];c.value=1;c.number_format="0000"
        self.mutate(edit);self.prep();self.convert(2)
    def test_same_parent_name_requires_stable_id(self):
        def edit(w):
            w["子公司"]["B4"]="虚构乙公司"
        self.mutate(edit);self.prep();self.convert(2)
    def test_unknown_only_unmapped_row_flagged(self):
        self.mutate(lambda w:setattr(w["发行人"]["D4"],"value","合成待人工备注"))
        self.prep();self.convert()
        aud=load(self.out/"import-review.json")
        self.assertEqual(aud["sheets_review"][0]["empty_mapped_rows_with_unmapped_content"],[4])
        self.assertIn("unmapped_content_without_subject_review",[x["reason"] for x in aud["issues"]])

if __name__=="__main__":unittest.main(verbosity=2)
