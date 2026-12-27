import copy,unittest
from datetime import datetime,timezone,timedelta
from lztcore.public_zero import validate, ROUTE,SCOPE

class Tests(unittest.TestCase):
    def setUp(self):
        self.name="虚构企业测试"
        self.code="SYNTHETIC"
        self.identity="https://www.shanghai.gov.cn/public/demo"
        now=datetime.now(timezone(timedelta(hours=8))).replace(microsecond=0)
        self.s={"status":"PUBLIC_LIST_EXPLICIT_ZERO_SCOPED","scope":SCOPE,"entry":ROUTE,
         "exact_entered_name":self.name,"sample_uscc":self.code,"sample_identity_source":self.identity,
         "query_field":"#title 文书号或相对人名称（本轮完整相对人名称；非USCC）",
         "date_filter_controls_visible":False,"pagination_controls_visible":False,
         "submission_count":1,"screen_visual_verified":True,"first_pdf_page_checked":True,
         "explicit_displayed_total":0,"display_cap":200,"displayed_no_data":"--没有查询到数据--",
         "displayed_count_text":"（共0条 最多显示200条 其余信息请在查询框搜索查询）",
         "historical_clearance":False,"legal_conclusion":None,"submitted_at":(now-timedelta(seconds=20)).isoformat(),
         "captured_at":now.isoformat(),"pdf_page_count":2}
        self.text="行政相对人名称 行政处罚决定书文号\n"+self.s["displayed_no_data"]+"\n"+self.s["displayed_count_text"]+"\n"+self.name+" 查 询\n"+now.strftime("%Y/%m/%d %H:%M")+" "+ROUTE
    def check(self,s=None,t=None,name=None):
        return validate(s or self.s,[self.text if t is None else t,"footer"],name or self.name,self.code,self.identity)
    def test_valid_review_only(self):
        x=self.check();self.assertFalse(x["verified"]);self.assertFalse(x["historical_clearance"]);self.assertIsNone(x["date_filter"]);self.assertFalse(x["entity_identifier_is_query"])
    def test_reject_bad_status(self):
        for key,value in [("submission_count",0),("query_field","USCC"),("date_filter_controls_visible",True),
                          ("explicit_displayed_total",1),("screen_visual_verified",False),("historical_clearance",True),
                          ("legal_conclusion","查无"),("entry",ROUTE+"&token=x"),("exact_entered_name","他人"),("sample_uscc","WRONG")]:
            s=copy.deepcopy(self.s);s[key]=value
            with self.subTest(key=key),self.assertRaises(ValueError):self.check(s=s)
    def test_reject_conflicting_pdf(self):
        for t in (self.text+" 共1条",self.text.replace(self.name,"其他企业"),self.text.replace("--没有查询到数据--",""),
                  self.text+" 请输入验证码",self.text.replace(ROUTE,"https://wrong.example"),"","初始空白"):
            with self.subTest(t=t),self.assertRaises(ValueError):self.check(t=t)

if __name__=="__main__":unittest.main()
