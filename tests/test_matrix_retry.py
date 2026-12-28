from lztcore import matrix_auto as a
from lztcore import quick_import as q
from pathlib import Path
import unittest
class RetryTests(unittest.TestCase):
 def setUp(self):
  self.d={"subjects":[{"id":"s"}],"channels":[{"id":"c","name":"巨潮资讯网"}],"tasks":[{"id":"one","subject":"s","channel":"c","status":q.STATUS_PENDING},{"id":"two","subject":"s","channel":"c","status":q.STATUS_PENDING}]}
  self.good={"status":a.STATUS_STOPPED,"notes":["打印PDF未包含当前页全部返回公告标题"],"query":"synthetic","downloaded":0,"artifacts":[]}
 def test_retry_does_not_clear_old_receipts(self):
  rr={"one":(self.good,None)}
  self.assertEqual([x[0]["id"] for x in a.batch_tasks(self.d,rr)],["two"])
  self.assertEqual([x[0]["id"] for x in a.batch_tasks(self.d,rr,retry=True)],["one"])
  self.assertIn("one",rr)
 def test_no_retry_access_or_ambiguous_scope(self):
  for msg in ("查询受限或失败，停止，不判查无","核查期间缺失或含糊，需确认明确起止日期","用户停止"):
   self.assertFalse(a.retryable_stopped(dict(self.good,notes=[msg])))
  self.assertFalse(a.retryable_stopped(dict(self.good,status=a.STATUS_PARTIAL)))
  self.assertFalse(a.retryable_stopped(dict(self.good,artifacts=[{}])))
  self.assertFalse(a.retryable_stopped(dict(self.good,notes=[])))
  x=dict(self.good);del x["query"];self.assertFalse(a.retryable_stopped(x))
  self.assertFalse(a.retryable_stopped(dict(self.good,notes=self.good["notes"]+["查询受限"])))
if __name__=="__main__":unittest.main()
