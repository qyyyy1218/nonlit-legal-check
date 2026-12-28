"""R210 integrated inspector: no live access; synthetic local checklist only."""
import tempfile,unittest,tkinter as tk
from pathlib import Path
from unittest.mock import patch
import openpyxl
from lztcore import quick_import as q,case_import as c,matrix_auto as m
from lztcore.quick_import_ui import MatrixView

class Inspector(unittest.TestCase):
    def test_route_actions_and_true_coverage(self):
        with tempfile.TemporaryDirectory() as tmp:
            base=Path(tmp);src=base/"synthetic.xlsx";w=openpyxl.Workbook();t=w.active
            t.append(["查询对象","身份","核查期间","巨潮资讯网","信用江苏","上海证券交易所","信用中国"])
            t.append(["虚构公司甲","发行人","最近一年",None,None,None,"/"])
            t.append(["虚构人员乙","董事","最近一年",None,None,None,None]);w.save(src);w.close()
            data,sha=c.read_source(src);tabs,links=c.workbook(src,data);doc=q.read(tabs,sha,links,src.name);q.confirm_exclusions(doc)
            root=q.save(base/"project",doc,src);before=q.snapshot_hash(doc)
            r=tk.Tk();r.attributes("-alpha",0);self.addCleanup(r.destroy);v=MatrixView(r,doc,root=root);r.update()
            self.assertIn("0/7",v.summary_text.get());self.assertIn("2 可自动执行",v.auto_scope.get())
            v.tree.selection_set("R00002-C5");v.select();self.assertEqual(str(v.assist_btn.cget("state")),"normal");self.assertIn("可辅助核查",v.detail_state.get());self.assertEqual(str(v.sse_btn.cget("state")),"disabled")
            v.tree.selection_set("R00002-C6");v.select();self.assertEqual(str(v.sse_btn.cget("state")),"normal");self.assertEqual(str(v.sse_view_btn.cget("state")),"disabled")
            v.tree.selection_set("R00003-C6");v.select();self.assertEqual(str(v.sse_btn.cget("state")),"disabled")
            v.filter.set("全部");r.update();v.tree.selection_set("R00002-C7");v.select();self.assertEqual(str(v.assist_btn.cget("state")),"disabled")
            self.assertEqual(str(v.site_btn.cget("state")),"disabled");self.assertEqual(q.snapshot_hash(q.load(root)),before)
            v.filter.set("可辅助核查");r.update();self.assertEqual(len(v.tree.get_children()),3)
            self.assertIn("0/7",v.summary_text.get());self.assertTrue(q.is_pinned(root))

if __name__=="__main__":unittest.main()

