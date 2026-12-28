from datetime import date
from copy import deepcopy
import unittest
from unittest.mock import patch
from lztcore import sse_option as option,quick_import as matrix
from lztcore.sse_candidate import Stop
class Test(unittest.TestCase):
    def setUp(self):
        self.t={"id":"R00001-C1","subject":"S1","channel":"C1","status":matrix.STATUS_PENDING}
        self.a={"id":"S1","name":"合成上市公司"}
        self.c={"id":"C1","name":"上海证券交易所"}
        self.doc={"tasks":[self.t],"subjects":[self.a],"channels":[self.c],"source_sha256":"a"*64}
        self.start=date.today().replace(day=1).isoformat();self.end=date.today().isoformat()
    def make(self,code="600999",confirmed=True):
        with patch.object(matrix,"snapshot_hash",return_value="b"*64):return option.approve(self.t,self.a,self.c,self.doc,code,self.start,self.end,confirmed)
    def test_eligible(self):self.assertTrue(option.eligible(self.t,self.a,self.c,self.doc))
    def test_explicit(self):self.assertEqual(self.make()["stock_code"],"600999");self.assertEqual(self.make()["scope"],"上交所监管措施首屏")
    def test_missing_confirm(self):
        with self.assertRaises(Stop):self.make(confirmed=False)
    def test_no_guess(self):
        with self.assertRaises(Stop):self.make(code="合成上市公司")
    def test_wrong_channel(self):
        self.c["name"]="证监会"
        with self.assertRaises(Stop):self.make()
    def test_wrong_subject(self):
        self.t["subject"]="S2"
        with self.assertRaises(Stop):self.make()
    def test_natural_person_role(self):
        self.a["role"]="董事"
        with self.assertRaises(Stop):self.make()
    def test_wrong_status(self):
        self.t["status"]="已完成"
        with self.assertRaises(Stop):self.make()
    def test_period(self):
        self.start="2020-01-01"
        with self.assertRaises(Stop):self.make()
    def test_current_broad_not_changed(self):
        before=deepcopy(self.doc);self.make();self.assertEqual(before,self.doc)
    def test_stopped_no_artifacts(self):
        option.validate_capture({"status":option.sse.STOPPED,"downloaded":0,"legal_conclusion":None,"artifacts":[]},None,self.make())
    def test_stopped_fake_artifact(self):
        with self.assertRaises(Stop):option.validate_capture({"status":option.sse.STOPPED,"downloaded":0,"legal_conclusion":None,"artifacts":[{}]},None,self.make())
    def test_full_conclusion_rejected(self):
        with self.assertRaises(Stop):option.validate_capture({"status":"已取证","downloaded":0,"legal_conclusion":None},None,self.make())
    def test_wrong_scope_rejected(self):
        with self.assertRaises(Stop):option.validate_capture({"status":option.sse.PARTIAL,"downloaded":0,"legal_conclusion":None,"scope":{"route":"上交所监管措施","stock_code":"600111","legal_conclusion":None}},None,self.make())
    def test_wrong_period_rejected(self):
        with self.assertRaises(Stop):option.validate_capture({"status":option.sse.PARTIAL,"downloaded":0,"legal_conclusion":None,"scope":{"route":"上交所监管措施","stock_code":"600999","legal_conclusion":None,"observed_start":"2020-01-01"}},None,self.make())
    def test_download_rejected(self):
        with self.assertRaises(Stop):option.validate_capture({"status":option.sse.PARTIAL,"downloaded":1,"legal_conclusion":None},None,self.make())
if __name__=="__main__":unittest.main()