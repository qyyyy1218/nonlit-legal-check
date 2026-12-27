"""Two narrow local-official-document profiles; fictional fixtures, no URL access."""
from pathlib import Path
from datetime import datetime,timezone
import tempfile,json,unittest,importlib.util,subprocess,sys
from unittest.mock import patch
from lztcore import manual_public as mp,workflow,proof,intake,bridge,project_mapping as pm

def code(prefix):
    return prefix+proof.USCC_ALPHABET[(31-sum(proof.USCC_ALPHABET.index(c)*w for c,w in zip(prefix,proof.USCC_WEIGHTS))%31)%31]
CODE=code("91440300123456789")
OTHER=code("91440300123456788")
NAME="虚构甲有限公司"
ROUTES={
    "zhanjiang_eia_approval_pdf":("www.zhanjiang.gov.cn","/attachment/0/1/2/3.pdf","项目环境影响报告表的批复","湛开环建〔2025〕99号","EIA_ZHANJIANG_ORIGINAL"),
    "sse_disciplinary_pdf":("www.sse.com.cn","/disclosure/credibility/supervision/measures/ident/c/123/files/"+"a"*32+".pdf","纪律处分决定书","〔2025〕99号","SSE_DISCIPLINARY_ORIGINAL")
}

def expected(route):
    host,path,cat,doc,profile=ROUTES[route]
    return dict(official_host=host,official_url="https://"+host+path,entity_identifier=CODE,identity_source="reviewed_project_record",category=cat,document_no=doc,decision_date="2025-10-01",source_verification_note="Fictional fixture only; no real source or network.")

def lines(route,*,party=NAME,date="2025 年 10 月 1 日",code_value=None,wrong_doc=False,extra=()):
    if route=="zhanjiang_eia_approval_pdf":
        out=["湛开环建〔2025〕99号" if not wrong_doc else "湛开环建〔2025〕98号","关于虚构建设","项目环境影响报告表的批复",party+"：","经研究，批复如下：","仅虚构测试材料，不是官方文书。"]
        signer="湛江市生态环境局"
    else:
        out=["上海证券交易所","纪律处分决定书","〔2025〕99号" if not wrong_doc else "〔2025〕98号","────────",
            "关于对"+NAME+"及","有关责任人予以公开谴责的决定","当事人：",
            party+"，A 股证券简称：虚构","虚构，A 股证券代码：000000；",
            "本所作出如下纪律处分决定：","对"+party+"及相关责任人予以公开谴责。","仅虚构测试材料，不是官方文书。"]
        signer="上海证券交易所"
    if code_value:out.append("统一社会信用代码："+code_value)
    out.extend(extra);out.extend([signer,date]);return out

def pdf(path,ls):
    from reportlab.pdfgen import canvas
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"));c=canvas.Canvas(str(path))
    c.setFont("STSong-Light",12)
    for i,line in enumerate(ls):c.drawString(40,780-20*i,line)
    c.save()

class LocalFixture(unittest.TestCase):
    def setUp(self):
        self.t=tempfile.TemporaryDirectory(prefix="r109-fictional-");self.addCleanup(self.t.cleanup);self.root=Path(self.t.name)
    def case(self,role="listed_company",approve=True):
        p=self.root/("p"+str(len(list(self.root.iterdir()))));s=p.with_suffix(".s.csv");m=p.with_suffix(".m.csv")
        rows=[["L01","listed_company",NAME,"",""]] if role=="listed_company" else [["L01","listed_company","虚构主主体","",""],["T01",role,NAME,"L01",""]]
        workflow.csv_out(s,[workflow.SUBJECTS,*rows]);workflow.csv_out(m,[workflow.MATTERS,*[["M01" if r[2]==NAME else "M00",r[0],"重大资产重组","沪市主板","2024-01-01","2025-12-31","虚构单篇范围"] for r in rows]])
        workflow.initialize(p,s,m)
        if approve:workflow.update(p,"M01","approve","Fictional scope")
        return p
    def grant(self,p,route,e=None):
        return mp.approve_corporate(p,"M01",e or expected(route),route,"Fictional independent source review",confirm=True)["approval_id"]

class RouteGateTests(LocalFixture):
    def test_narrow_routes_not_site_catalog_or_legacy(self):
        for route,(host,path,cat,doc,profile) in ROUTES.items():
            url="https://"+host+path
            self.assertEqual(mp.single_document_source_gate(route,host,url,cat),profile)
            self.assertNotIn(route,bridge.sites())
            with self.assertRaises(Exception):bridge.route(route)
            for bad in (url+"?x=1",url+"#x",url.replace("https:","http:"),url.replace(host,host+".example"),url.replace(host,"user@"+host),
                        "https://"+host+"/other.pdf",url.replace(".pdf",".PDF")):
                with self.assertRaises(Exception):mp.single_document_source_gate(route,host,bad,cat)
            with self.assertRaises(mp.Refused):mp.single_document_source_gate(route,host,url,"行政处罚")
        with self.assertRaises(mp.Refused):mp.source_url("www.sse.com.cn",expected("sse_disciplinary_pdf")["official_url"],False)
        self.assertIn("zj_license",bridge.sites())
        self.assertEqual(bridge.sites()["zj_license"]["url"],"https://credit.zhanjiang.gov.cn/creditPublic/xzxk.html")
    def test_current_approval_role_period_and_exact_binding(self):
        route="sse_disciplinary_pdf";e=expected(route)
        p=self.case(approve=False)
        with self.assertRaises(mp.Refused):self.grant(p,route)
        workflow.update(p,"M01","approve","Fictional")
        with self.assertRaises(mp.Refused):mp.prepare(p,"M01",e,confirm=True)
        with self.assertRaises(Exception):self.grant(p,route,dict(e,entity_identifier="911111111111111111"))
        with self.assertRaises(mp.Refused):self.grant(p,route,dict(e,decision_date="2026-01-01"))
        with self.assertRaises(mp.Refused):self.grant(p,route,dict(e,category="行政处罚"))
        a=self.grant(p,route);k=mp.prepare(p,"M01",e,approval_id=a,confirm=True)["binding_id"]
        with self.assertRaises(mp.Refused):mp.prepare(p,"M01",dict(e,document_no="〔2025〕98号"),approval_id=a,confirm=True)
        with self.assertRaises(mp.Refused):self.grant(self.case("director"),route)
        with self.assertRaises(mp.Refused):mp.prepare(self.case(), "M01",e,approval_id=a,confirm=True)
        snapshot=workflow.snapshot(p)
        with self.assertRaises(mp.Refused):mp.approve_corporate(p,"M01",e,route,"Fictional",confirm=True,synthetic=True)
        self.assertEqual(snapshot,workflow.snapshot(p))
        preview=mp.preview_correction(p,"M01",OTHER,"reviewed_project_record","Fictional correction")
        mp.correct_corporate(p,"M01",OTHER,"reviewed_project_record","Fictional correction",preview["fingerprint"],confirm=True)
        with self.assertRaises(mp.Refused):mp.load(p,k)

    def test_actual_cli_and_tk_source_only_approval(self):
        route="sse_disciplinary_pdf";p=self.case();e=expected(route);form=p/"expected.json";form.write_text(json.dumps(e,ensure_ascii=False),encoding="utf8")
        r=subprocess.run([sys.executable,"-B","-X","utf8","-m","lztcore","manual-public","approve-corporate",str(p),"M01","expected.json","--site",route,"--note","Fictional review only","--confirm"],capture_output=True,encoding="utf8",timeout=30)
        self.assertEqual(r.returncode,0,r.stderr);a=json.loads(r.stdout);self.assertFalse(a["verified"])
        import tkinter as tk
        from lztcore.manual_desktop import ManualWindow
        root=tk.Tk();root.withdraw()
        try:
            q=self.case();w=ManualWindow(root,q,"M01")
            for key,v in e.items():w.expected[key].set(v)
            w.approval_site.set(route);w.approval_note.set("Fictional review only");w.consent.set(True)
            with patch("lztcore.manual_desktop.messagebox.askyesno",return_value=True):w.buttons["approve_corporate"].invoke()
            self.assertEqual(len(w.approval_id.get()),64)
            w.consent.set(True);w.buttons["prepare"].invoke()
            self.assertEqual(len(w.binding.get()),32)
            self.assertFalse((q/"queueplan.db").exists())
            w.window.destroy()
        finally:root.destroy()

@unittest.skipUnless(all(importlib.util.find_spec(n) for n in ("reportlab","pypdf")),"optional Chinese PDF fixture parser unavailable")
class ProfilePDFTests(LocalFixture):
    def obs(self,e,f,kind="ORIGINAL_PDF"):
        o={k:e[k] for k in ("official_url","entity_identifier","category","document_no","decision_date")}
        o.update(name=NAME,date_basis="decision",publication_date="",captured_at=datetime.now(timezone.utc).isoformat(),declared_document_pages=1,prior_review=False,prior_reason="",files=[dict(path=str(f),kind=kind,page_from=1,page_to=1)])
        return o
    def test_exact_title_party_date_valid_and_mismatches(self):
        for route,(_,_,_,_,profile) in ROUTES.items():
            e=expected(route);h=dict(name=NAME,entity_identifier=CODE,document_no=e["document_no"],_missing_identifier_candidate=True,_official_single_profile=profile,_profile_decision_date=e["decision_date"])
            fixtures=[("correct",lines(route),True),("wrong-party",lines(route,party="虚构乙有限公司",extra=("附带提及"+NAME,)),False),
                       ("wrong-doc",lines(route,wrong_doc=True,extra=("附带引用"+e["document_no"],)),False),
                       ("wrong-date",lines(route,date="2025 年 10 月 2 日"),False),
                       ("conflict-name",lines(route,extra=("Subject Name: 虚构乙有限公司",)),False),
                       ("wrong-code",lines(route,code_value=OTHER),False)]
            for label,ls,ok in fixtures:
                f=self.root/(route+"-"+label+".pdf");pdf(f,ls)
                d=intake.inspect_pdf(f,h)
                detail=d["official_single_profile_detail"];missing=d["missing_identifier_candidate_detail"]
                actual=(detail["direct_party_document_category_date_anchors"] and not detail["conflicting_labeled_value_detected"] and
                        missing["exact_name_line_or_label"] and missing["exact_document_line_or_label"] and not missing["identifier_like_text_detected"])
                self.assertEqual(actual,ok,(route,label,d))
                if route=="sse_disciplinary_pdf" and label=="correct":
                    # The precise SSE interpretation cannot relax the old generic missing-USCC gate.
                    generic=intake.inspect_pdf(f,{k:v for k,v in h.items() if not k.startswith("_official") and k!="_profile_decision_date"})
                    self.assertTrue(generic["missing_identifier_candidate_detail"]["conflicting_labeled_value_detected"])
    def test_profile_capture_positive_pending_and_original_only(self):
        for route in ROUTES:
            p=self.case();e=expected(route);a=self.grant(p,route);k=mp.prepare(p,"M01",e,approval_id=a,confirm=True)["binding_id"]
            f=self.root/(route+".pdf");pdf(f,lines(route))
            with self.assertRaisesRegex(mp.Refused,"SINGLE_DOCUMENT_ORIGINAL_ONLY"):
                mp.capture(p,k,self.obs(e,f,"PRINTED_PDF"),confirm=True)
            cap=mp.capture(p,k,self.obs(e,f),confirm=True,allow_missing_identifier=True)
            self.assertTrue(cap["can_register_candidate"],cap);self.assertIn(mp.MISSING_IDENTIFIER_FLAG,cap["flags"])
            result=mp.register(p,k,cap["capture_id"],confirm=True)
            self.assertFalse(result["verified"]);self.assertFalse(result["official_origin_bytes_verified"])
            r=pm.preview(p);ev=[e for row in r["rows"] for e in row["evidence"]]
            self.assertEqual(len(ev),1);self.assertEqual(ev[0]["source_metadata"]["identity_evidence_state"],"EMBEDDED_USCC_NOT_FOUND_CANDIDATE_ONLY")
    def test_strict_profile_with_present_valid_code(self):
        route="zhanjiang_eia_approval_pdf";p=self.case();e=expected(route);a=self.grant(p,route);k=mp.prepare(p,"M01",e,approval_id=a,confirm=True)["binding_id"]
        f=self.root/"valid-code.pdf";pdf(f,lines(route,code_value=CODE))
        cap=mp.capture(p,k,self.obs(e,f),confirm=True)
        self.assertTrue(cap["can_register_candidate"],cap);self.assertNotIn(mp.MISSING_IDENTIFIER_FLAG,cap["flags"])
        self.assertFalse(mp.register(p,k,cap["capture_id"],confirm=True)["verified"])
    def test_wrong_type_or_date_even_with_valid_code(self):
        route="sse_disciplinary_pdf";p=self.case();e=expected(route);a=self.grant(p,route);k=mp.prepare(p,"M01",e,approval_id=a,confirm=True)["binding_id"]
        f=self.root/"wrong-date.pdf";pdf(f,lines(route,date="2025 年 10 月 2 日",code_value=CODE))
        cap=mp.capture(p,k,self.obs(e,f),confirm=True)
        self.assertFalse(cap["can_register_candidate"]);self.assertIn("SINGLE_DOCUMENT_PROFILE_ANCHORS_REQUIRE_REVIEW",cap["flags"])
        with self.assertRaises(mp.Refused):mp.register(p,k,cap["capture_id"],confirm=True)

if __name__=="__main__":unittest.main()
