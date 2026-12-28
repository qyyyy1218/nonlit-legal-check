import tempfile, unittest, json, csv, hashlib
from pathlib import Path
from unittest.mock import patch
import openpyxl
from lztcore import quick_import as q, case_import as c, matrix_auto
from test_generic_import import write

def parse(p, tokens=None):
    b,sha=c.read_source(p);tabs,links=c.workbook(p,b);return q.read(tabs,sha,links,p.name,exclusion_markers=tokens)

class Markers(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.p=Path(self.temp.name)/"fake.xlsx"

    def test_matrix_exact_marker_vs_result_date_url(self):
        marks=["-","—","--","——","/"," ／ "," 不适用 "," N/a "]
        notes=["2025/12/01","A/B","https://example.com/a","不适用（待确认）","查无","无","/备注","-1","--说明","／／","2025-01-01",0]
        write(self.p,[["查询对象","信用中国"]]+[["虚构主体",v] for v in marks+[None,"   "]+notes])
        d=parse(self.p)
        self.assertEqual([t["status"] for t in d["tasks"]],[q.STATUS_MARKER]*len(marks)+[q.STATUS_PENDING]*2+[q.STATUS_ANNOTATED]*len(notes))
        self.assertFalse(any("查无" in t["status"] for t in d["tasks"]))
        self.assertEqual(q.counts(d)[q.STATUS_NA],0)

    def test_long_exact_marker_configuration_roundtrip(self):
        write(self.p,[["查询对象","网站","查询期间","核查结果"],["虚构主体","信用中国","2024/05/01","/"],["虚构主体","信用中国","2024/05/01","N/A"],["虚构主体","信用中国","2024/05/01","无需核查"],["虚构主体","信用中国","2024/05/01",None]])
        d=parse(self.p,["／","无需核查"])
        self.assertEqual(d["exclusion_markers"],["/","无需核查"])
        self.assertEqual([t["status"] for t in d["tasks"]],[q.STATUS_MARKER,q.STATUS_ANNOTATED,q.STATUS_MARKER,q.STATUS_PENDING])
        q.confirm_exclusions(d)
        self.assertEqual([t["status"] for t in d["tasks"]],[q.STATUS_NA,q.STATUS_ANNOTATED,q.STATUS_NA,q.STATUS_PENDING])
        root=q.save(self.p.parent/"out",d,self.p)
        self.assertEqual(q.load(root),d);self.assertTrue(q.is_pinned(root));self.assertEqual(q.snapshot_hash(q.load(root)),q.snapshot_hash(d))
        with (root/"checklist-tasks.csv").open(encoding="utf-8-sig") as f:rows=list(csv.reader(f))
        self.assertEqual(rows[1][4],"无需核查 · 本人确认");self.assertNotIn("查无",rows[1][4]);self.assertEqual(rows[-1][4],q.STATUS_PENDING)
        self.assertEqual(len(matrix_auto.pending_for(d)),0) # unsupported route, no mark promoted to executable

    def test_legacy_snapshot_not_rewritten(self):
        write(self.p,[["查询对象","信用中国"],["虚构主体","-"]]);d=parse(self.p);del d["exclusion_markers"]
        d["notice"]="旧版";root=q.save(self.p.parent/"old",d,self.p);before=(root/q.FILE).read_bytes()
        self.assertEqual(q.load(root),d);self.assertEqual(q.snapshot_hash(q.load(root)),q.snapshot_hash(d));self.assertTrue(q.is_pinned(root));self.assertEqual((root/q.FILE).read_bytes(),before)
        self.assertEqual(q.display_status(d["tasks"][0]["status"]),"排除标记 · 待确认")

    def test_bad_tokens_and_empty_selection(self):
        for token in ("查无","无","https://example.com/x","2025/01/01","00000020000101000X","=1+1","√","", "未知"):
            with self.assertRaises(c.InputError):q.marker_tokens([token])
        write(self.p,[["查询对象","信用中国"],["虚构主体","/"]]);d=parse(self.p,[])
        self.assertEqual(d["tasks"][0]["status"],q.STATUS_ANNOTATED)

    def test_ui_config_resets_confirmation_and_exports_only_confirmed(self):
        import tkinter as tk
        from lztcore.quick_import_ui import MatrixView
        write(self.p,[["查询对象","信用中国"],["虚构主体","/"],["虚构主体","N/A"],["虚构主体","无需核查"],["虚构主体",None]])
        root=tk.Tk();root.attributes("-alpha",0);self.addCleanup(root.destroy)
        v=MatrixView(root,parse(self.p),source=self.p);root.update()
        self.assertIn("2 排除标记",v.summary_text.get());v.mark_na.set(True)
        with patch("lztcore.quick_import_ui.simpledialog.askstring",return_value="/,无需核查"):v.configure_markers()
        self.assertFalse(v.mark_na.get());self.assertIn("2 排除标记",v.summary_text.get());self.assertIn("无需核查",v.marker_caption.get())
        v.mark_na.set(True)
        with patch("lztcore.quick_import_ui.filedialog.askdirectory",return_value=str(self.p.parent)):v.accept()
        root.update();dest=self.p.parent/"fake-网核项目";d=q.load(dest)
        self.assertEqual([t["status"] for t in d["tasks"]],[q.STATUS_NA,q.STATUS_ANNOTATED,q.STATUS_NA,q.STATUS_PENDING])
        v=next(x for x in root.winfo_children() if isinstance(x,MatrixView));v.filter.set(q.display_status(q.STATUS_NA));root.update()
        self.assertEqual(len(v.tree.get_children()),2)
        self.assertTrue(all(v.tree.item(i,"values")[-1]=="无需核查 · 本人确认" for i in v.tree.get_children()))

if __name__=="__main__":unittest.main()
