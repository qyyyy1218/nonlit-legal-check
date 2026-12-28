from datetime import date
from urllib.parse import urlencode
import unittest
from lztcore.sse_candidate import *
CODE="600999";START="2026-12-01";END="2026-12-28";TODAY=date(2026,12,28)
def link(**over):
    q={"isPagination":"true","pageHelp.pageSize":"25","pageHelp.pageNo":"1","pageHelp.beginPage":"1","pageHelp.endPage":"1","sqlId":"BS_KCB_GGLL_NEW","siteId":"28","channelId":"10007,10008,10009,10010","type":"","stockcode":CODE,"extTeacher":"","extWTFL":"","createTime":START+" 00:00:00","createTimeEnd":END+" 23:59:59","order":"createTime|desc,stockcode|asc"};q.update(over)
    return "https://query.sse.com.cn/commonSoaQuery.do?"+urlencode(q)
def row(**over):
    vals=[CODE,"合成样本","监管工作函","关于合成公司的监管事项","上市公司","2026-12-15"]
    for k,v in over.items():vals[int(k)]=v
    return vals
def snap(rows=None,**over):
    args=dict(headers=HEADERS,rows=[row()] if rows is None else rows,code=CODE,start=START,end=END,visible_code=CODE,visible_dates=START+" - "+END,visible_board="全部板块",visible_type="全部",visible_target="",visible_total=None)
    args.update(over);return validate_snapshot(**args)
class T(unittest.TestCase):
    def test_scope(self): self.assertEqual(scope(CODE,START,END,TODAY)[0],date(2026,12,1))
    def test_scope_wrong_month(self):
        with self.assertRaises(Stop):scope(CODE,"2026-11-01",END,TODAY)
    def test_scope_future(self):
        with self.assertRaises(Stop):scope(CODE,START,"2026-12-29",TODAY)
    def test_scope_name(self):
        with self.assertRaises(Stop):scope("合成公司",START,END,TODAY)
    def test_scope_code(self):
        with self.assertRaises(Stop):scope("60099",START,END,TODAY)
    def test_response(self): self.assertTrue(request_matches(link(),"GET",CODE,START,END))
    def test_post(self): self.assertFalse(request_matches(link(),"POST",CODE,START,END))
    def test_wrong_code(self): self.assertFalse(request_matches(link(stockcode="600991"),"GET",CODE,START,END))
    def test_wrong_date(self):self.assertFalse(request_matches(link(createTime="2026-11-01 00:00:00"),"GET",CODE,START,END))
    def test_wrong_page(self):self.assertFalse(request_matches(link(**{"pageHelp.pageNo":"2"}),"GET",CODE,START,END))
    def test_duplicate(self):self.assertFalse(request_matches(link()+"&stockcode="+CODE,"GET",CODE,START,END))
    def test_host(self):self.assertFalse(request_matches(link().replace("query.sse.com.cn","query.sse.com.cn.invalid.test"),"GET",CODE,START,END))
    def test_path(self):self.assertFalse(request_matches(link().replace("commonSoaQuery.do","other.do"),"GET",CODE,START,END))
    def test_credentials(self):self.assertFalse(request_matches(link().replace("query.sse.com.cn","x@query.sse.com.cn"),"GET",CODE,START,END))
    def test_port(self):self.assertFalse(request_matches(link().replace("query.sse.com.cn","query.sse.com.cn:445"),"GET",CODE,START,END))
    def test_http(self):self.assertFalse(request_matches(link().replace("https:","http:"),"GET",CODE,START,END))
    def test_partial(self):self.assertEqual(snap()["visible_count"],1);self.assertIsNone(snap()["visible_total"]);self.assertIsNone(snap()["legal_conclusion"])
    def test_header(self):
        with self.assertRaises(Stop):snap(headers=HEADERS[::-1])
    def test_visible_date(self):
        with self.assertRaises(Stop):snap(visible_dates="")
    def test_visible_code(self):
        with self.assertRaises(Stop):snap(visible_code="600991")
    def test_visible_board(self):
        with self.assertRaises(Stop):snap(visible_board="主板")
    def test_visible_type(self):
        with self.assertRaises(Stop):snap(visible_type="公开谴责")
    def test_visible_target(self):
        with self.assertRaises(Stop):snap(visible_target="合成人员")
    def test_row_code(self):
        with self.assertRaises(Stop):snap(rows=[row(**{"0":"600991"})])
    def test_row_date(self):
        with self.assertRaises(Stop):snap(rows=[row(**{"5":"2025-12-15"})])
    def test_count_conflict(self):
        with self.assertRaises(Stop):snap(visible_total=2)
    def test_count_bool(self):
        with self.assertRaises(Stop):snap(visible_total=True)
    def test_duplicate_row(self):
        with self.assertRaises(Stop):snap(rows=[row(),row()])
    def test_row_control(self):
        with self.assertRaises(Stop):snap(rows=[row(**{"3":"合成\x00标题"})])
    def test_zero_no_legal(self):self.assertIsNone(snap(rows=[],visible_total=0)["legal_conclusion"])
if __name__=="__main__":unittest.main()