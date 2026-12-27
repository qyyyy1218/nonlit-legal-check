"""Windows real sharing-denial regressions; synthetic private fixture only."""
import contextlib,ctypes as c,hashlib,io,json,os,tempfile,time,unittest
from ctypes import wintypes as wt
from pathlib import Path
from unittest.mock import patch
from lztcore import workflow,project_mapping as pm,layout

def H(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def hold(path,base,directory=False,share=3):
    p=path.resolve()
    assert p.is_relative_to(base.resolve()) and p!=base.resolve()
    k=c.WinDLL("kernel32",use_last_error=True)
    k.CreateFileW.argtypes=[wt.LPCWSTR,wt.DWORD,wt.DWORD,wt.LPVOID,wt.DWORD,wt.DWORD,wt.HANDLE]
    k.CreateFileW.restype=wt.HANDLE
    k.CloseHandle.argtypes=[wt.HANDLE];k.CloseHandle.restype=wt.BOOL
    h=k.CreateFileW(str(p),0x80000000,share,None,3,0x02000000 if directory else 0,None)
    assert h not in (None,c.c_void_p(-1).value),c.WinError(c.get_last_error())
    def close():
        assert k.CloseHandle(h),c.WinError(c.get_last_error())
    return close
@unittest.skipUnless(os.name=="nt","Windows real NT sharing test")
class ExportPermissionTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix="r176-fictional-")
        self.addCleanup(self.tmp.cleanup);self.base=Path(self.tmp.name).resolve()
        s=self.base/"subjects.csv";m=self.base/"matters.csv";self.root=self.base/"project"
        workflow.csv_out(s,[workflow.SUBJECTS,["I01","issuer","Fictional Issuer","",""]])
        workflow.csv_out(m,[workflow.MATTERS,["M01","I01","IPO","board","2024-01-01","2025-12-31","Synthetic pending"]])
        workflow.initialize(self.root,s,m)
        self.prev=self.base/"preview.json";self.saved=pm.write_preview(self.root,self.prev)
        self.maps=sum((["--map",f'{r["row_id"]}:1:1'] for r in self.saved["rows"]),[])
        self.out=self.base/"result";self.pin=(H(self.root/"workflow.db"),H(self.prev))
        self.fault=[];self.handles=[]
    def sha_unchanged(self):
        self.assertEqual(self.pin,(H(self.root/"workflow.db"),H(self.prev)))
    def stages(self):
        return list(self.base.glob("lzt-wide-mapped-*"))
    def close_handles(self):
        for close in self.handles:close()
        self.handles.clear()
    @contextlib.contextmanager
    def real_lock_at_rename(self,kind):
        original=Path.rename
        def wrapped(src,dest):
            if Path(dest)!=self.out or src.name!="export":return original(src,dest)
            self.assertTrue(src.resolve().is_relative_to(self.base))
            if kind=="before":
                close=hold(src/"wide.xlsx",self.base)
                try:
                    try:return original(src,dest)
                    except PermissionError as exc:
                        self.fault.append((exc.errno,getattr(exc,"winerror",None)));raise
                finally:close()
            result=original(src,dest)
            if kind=="cleanup":self.handles.append(hold(src.parent/"source",self.base,directory=True))
            return result
        try:
            with patch.object(Path,"rename",wrapped):yield
        finally:self.close_handles()
    def cli(self):
        buf=io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc=pm.main(["export",str(self.root),str(self.prev),str(self.out),*self.maps,"--confirm"])
        return rc,json.loads(buf.getvalue()),buf.getvalue()
    def verify_output(self):
        manifest=json.loads((self.out/"manifest.json").read_text("utf8"))
        for name,digest in manifest["sha256"].items():self.assertEqual(H(self.out/name),digest)
        self.assertEqual(layout.check_tree(self.out,[],H(self.out/"manifest.json"))["files"],0)
    def assert_failure(self,rc,payload,raw,state):
        self.assertEqual(rc,2);self.assertEqual(payload["error"],"PERMISSIONERROR")
        self.assertFalse(payload["verified"]);self.assertEqual(payload["output_state"],state)
        self.assertEqual(payload["guidance"],pm.PERMISSION_FEEDBACK[state])
        self.assertNotIn(str(self.base),raw);self.assertNotIn(str(self.root),raw)
        self.sha_unchanged()
    def test_real_nt_rename_permission_not_published(self):
        with self.real_lock_at_rename("before"):rc,payload,raw=self.cli()
        self.assert_failure(rc,payload,raw,"OUTPUT_NOT_PUBLISHED_ABSENT_AT_CHECK")
        self.assertTrue(self.fault);self.assertFalse(self.out.exists());self.assertFalse(self.stages())
    def test_real_nt_cleanup_permission_after_rename(self):
        with self.real_lock_at_rename("cleanup"):rc,payload,raw=self.cli()
        self.assert_failure(rc,payload,raw,"PUBLISHED_CLEANUP_FAILED_REVIEW_REQUIRED")
        self.assertTrue(self.out.is_dir());self.assertEqual(len(self.stages()),1)
        self.verify_output()
    def test_real_nt_preview_read_denied_unknown_no_path_disclosed(self):
        close=hold(self.prev,self.base,share=0)
        try:rc,payload,raw=self.cli()
        finally:close()
        self.assert_failure(rc,payload,raw,"OUTPUT_STATE_UNCONFIRMED")
        self.assertFalse(self.out.exists());self.assertFalse(self.stages())
    def test_normal_publication_still_returns_zero_and_no_overwrite(self):
        rc,payload,raw=self.cli()
        self.assertEqual(rc,0);self.assertFalse(payload["verified"]);self.assertNotIn("output_state",payload)
        self.assertTrue(self.out.is_dir());self.verify_output();self.sha_unchanged()
        manifest=H(self.out/"manifest.json")
        rc,payload,raw=self.cli()
        self.assertEqual(rc,2);self.assertEqual(payload["error"],"NEW_EXTERNAL_OUTPUT_REQUIRED")
        self.assertEqual(H(self.out/"manifest.json"),manifest)
    def exercise_ui(self,kind,background,state):
        import tkinter as tk
        from lztcore.project_mapping_ui import MappingWindow
        root=tk.Tk();root.withdraw();self.addCleanup(root.destroy)
        notices=[]
        w=MappingWindow(root,self.root,notify=lambda *a:notices.append(a),confirm=lambda *_:True,background=background)
        def pump():
            deadline=time.monotonic()+40
            while w._active and time.monotonic()<deadline:root.update();time.sleep(.01)
            self.assertIsNone(w._active)
        if background:pump()
        self.assertIsNotNone(w.data)
        w.tree.selection_set(list(w.rows));w.dest.set(next(iter(w.choices)));w.assign_button.invoke();root.update()
        with self.real_lock_at_rename(kind):
            w.export_to(self.out);pump()
        self.assertIsNone(w.last_result);self.assertEqual(w.last_error,state)
        self.assertIsNone(w.data);self.assertEqual(str(w.export_button.cget("state")),"disabled")
        self.assertEqual(notices[-1],("导出结果未确认",pm.PERMISSION_FEEDBACK[state]))
        self.assertNotIn(str(self.base),notices[-1][1]);self.sha_unchanged()
        if kind=="cleanup":self.verify_output()
        else:self.assertFalse(self.out.exists())
    def test_actual_sync_desktop_permission_notice_and_refresh_gate(self):
        self.exercise_ui("before",False,"OUTPUT_NOT_PUBLISHED_ABSENT_AT_CHECK")
    def test_actual_background_desktop_cleanup_notice_and_refresh_gate(self):
        self.exercise_ui("cleanup",True,"PUBLISHED_CLEANUP_FAILED_REVIEW_REQUIRED")
if __name__=="__main__":unittest.main(verbosity=2)

