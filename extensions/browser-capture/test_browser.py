"""Real headless Chromium DOM guard test + temp-profile unpacked extension smoke.
No actual site/network, no owner browser installation. HTTPS page requests fulfilled locally.
"""
from pathlib import Path
import tempfile
import json
import base64
from playwright.sync_api import sync_playwright

HERE=Path(__file__).resolve().parent
src=(HERE/"guard.js").read_text(encoding="utf-8-sig").replace("export function inspectVisiblePage","function inspectVisiblePage",1)
script="("+src+")"
table="""<!doctype html><html><head><style>
body{font:16px sans-serif;margin:20px}table{border-collapse:collapse}td,th{padding:8px;border:1px solid #aaa}
</style></head><body><h1>Official fictional result</h1>
<table id=records><tr><th>Document</th><th>Entity</th><th>Note</th></tr>
<tr><td id=selected>Fictional-001</td><td>SYNTHETIC ENTITY<span style="display:none">HIDDEN_SECRET_NEVER_READ</span></td><td>Shown text</td></tr>
<tr><td>Fictional-002</td><td>Synthetic company</td><td>example@example.test</td></tr>
<tr style="display:none"><td>HIDDEN_ROW</td><td>hidden</td><td>hidden</td></tr>
</table><p>End of visible sample.</p></body></html>"""
fixtures={
 "/result":table,
 "/blank":"<html><body><h1>查询</h1><p>暂无数据</p></body></html>",
 "/zero":"<html><body><h1>查询结果</h1><div role=status>共 0 条记录</div></body></html>",
 "/error":"<html><body><h1>系统异常，请稍后重试</h1></body></html>",
 "/bad-login":"<html><body><h1>账号登录</h1><input type=text><input type=password></body></html>",
 "/hidden-otp":"<html><body><h1>Fixture</h1><input style='display:none' autocomplete=one-time-code></body></html>",
 "/field-test":"<html><body><h1>查询</h1><input placeholder='请输入图形验证码'></body></html>",
 "/heading-test":"<html><body><h1>请完成安全验证</h1></body></html>",
 "/frame":"<html><body><iframe srcdoc='&lt;div&gt;Synthetic nested frame&lt;/div&gt;' style='width:200px;height:200px'></iframe></body></html>",
 "/login/main":"<html><body><h1>Fixture</h1></body></html>",
}
expected={ "matter_id":"M01","subject_id":"I01","name":"Fictional company","category":"Administrative decision",
 "start_date":"2024-01-01","end_date":"2025-12-31","site":"office.example","run_id":"R01","entity_identifier":"DEMO-I01" }
with tempfile.TemporaryDirectory(prefix="lzt-browser-ext-test-") as tmp:
  profile=Path(tmp)/"chromium-private-profile"
  with sync_playwright() as p:
    context=p.chromium.launch_persistent_context(str(profile),channel="chromium",headless=True,
       args=[f"--disable-extensions-except={HERE}",f"--load-extension={HERE}",
        "--disable-background-networking","--disable-component-update","--disable-sync",
        "--no-first-run","--no-default-browser-check","--disable-features=OptimizationHints,MediaRouter,Translate"],
       viewport={"width":1000,"height":760},accept_downloads=True)
    def route(r):
      from urllib.parse import urlsplit
      u=urlsplit(r.request.url)
      if u.scheme=="https" and u.hostname=="office.example" and u.path in fixtures:
        r.fulfill(status=200,content_type="text/html; charset=utf-8",body=fixtures[u.path])
      else:
        r.abort()
    context.route("http**://**/*",route)
    page=context.new_page()
    def inspect(path,mode="guard",select=False):
      page.goto("https://office.example"+path)
      if select:
        page.evaluate("""()=>{const r=document.createRange();r.selectNodeContents(document.getElementById('selected'));const s=window.getSelection();s.removeAllRanges();s.addRange(r)}""")
      return page.evaluate(f"(mode)=>({script})(mode)",mode)
    r=inspect("/result","table",True)
    print("REAL DOM result:",json.dumps(r,ensure_ascii=False))
    assert r["allowed"] and r["table"]["rows"]
    flat=json.dumps(r,ensure_ascii=False)
    assert "Fictional-001" in flat and "SYNTHETIC ENTITY" in flat
    assert "HIDDEN_SECRET_NEVER_READ" not in flat and "HIDDEN_ROW" not in flat and "example@example.test" not in flat
    assert r["table"]["complete"] is False and r["table"]["omitted_cells"]>=1
    assert inspect("/result","table",False)["table"] is None
    for path in ("/bad-login","/hidden-otp","/field-test","/heading-test","/frame","/login/main"):
      result=inspect(path,"table")
      print("BLOCK",path,result["reason"])
      assert not result["allowed"] and "table" not in result
    assert not inspect("/blank")["zero_indicator"]
    assert inspect("/zero")["zero_indicator"]
    assert inspect("/error")["visible_error"]
    # Unpacked extension smoke: independently launch installed Chromium temporary profile.
    # Headless Playwright cannot perform toolbar click to grant activeTab; direct popup must fail closed.
    ext=context.new_page();ext.goto("chrome://extensions/")
    items=ext.locator("extensions-item")
    ext.wait_for_timeout(1000)
    ids=[]
    for i in range(items.count()):
      item=items.nth(i)
      details=item.evaluate("(e)=>({id:e.id||e.data?.id||null,name:e.data?.name||null,visibleName:e.shadowRoot?.querySelector('#name')?.textContent||null})")
      print("ISOLATED EXTENSION ITEM",json.dumps(details,ensure_ascii=False))
      if "非诉网核助手" in (details["name"] or details["visibleName"] or ""): ids.append(details["id"])
    assert len(ids)==1 and ids[0],f"Unpacked extension missing: {items.count()} items"
    popup=context.new_page()
    popup.goto(f"chrome-extension://{ids[0]}/popup.html")
    popup.locator("#expected").set_input_files({"name":"expected.json","mimeType":"application/json","buffer":json.dumps(expected).encode("utf-8")})
    popup.locator("#binding").get_by_text("Fictional company",exact=True).wait_for()
    popup.locator("#scope").check();popup.locator("#privacy").check()
    popup.locator("#probe").click()
    popup.wait_for_function("document.querySelector('#status').textContent.includes('未取得候选')")
    assert popup.locator("#save-json").is_disabled() and popup.locator("#screen-area").is_hidden()
    print("PASS unpacked extension loaded in fresh Chromium profile; real popup local binding and activeTab-without-toolbar fail-closed")
    context.close()
print("PASS all synthetic DOM + isolated temporary-profile checks; no real government site or actual user browser modified")

