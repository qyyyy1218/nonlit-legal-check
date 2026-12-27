"""Synthetic popup glue test with real Chromium DOM + PNG + download.
Chrome APIs are explicitly stubbed only for this harness; actual activeTab toolbar
permission/captureVisibleTab cannot be exercised in headless automation.
"""
from pathlib import Path
import base64,hashlib,json,tempfile,subprocess,sys
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright
HERE=Path(__file__).resolve().parent
src=(HERE/"guard.js").read_text(encoding="utf-8").replace("export function inspectVisiblePage","function inspectVisiblePage",1)
guard="("+src+")"
html="""<html><head><style>
body{font:16px sans-serif;margin:20px}table{border-collapse:collapse}td,th{padding:8px;border:1px solid #aaa}
</style></head><body><h1>Synthetic portal result</h1><table>
<tr><th>Document</th><th>Company</th></tr><tr><td id=selected>Fictional-001</td><td>Fictional company</td></tr>
</table></body></html>"""
files={"popup.html":"text/html","popup.css":"text/css","popup.js":"text/javascript",
       "capture-core.js":"text/javascript","guard.js":"text/javascript"}
expected={"matter_id":"M01","subject_id":"I01","name":"Fictional company","category":"Administrative decision",
          "start_date":"2024-01-01","end_date":"2025-12-31","site":"office.example","run_id":"R01","entity_identifier":"DEMO-I01"}
expected_raw=json.dumps(expected).encode("utf-8")
with tempfile.TemporaryDirectory(prefix="lzt-popup-glue-") as tmp, sync_playwright() as p:
    browser=p.chromium.launch(channel="chromium",headless=True,args=["--disable-background-networking","--disable-component-update","--disable-sync"])
    context=browser.new_context(accept_downloads=True,viewport={"width":1000,"height":760})
    def route(r):
        u=urlsplit(r.request.url)
        if u.scheme=="https" and u.hostname=="popup.example" and u.path[1:] in files:
            name=u.path[1:];r.fulfill(status=200,content_type=files[name]+"; charset=utf-8",body=(HERE/name).read_text(encoding="utf-8-sig"))
        elif u.scheme=="https" and u.hostname=="office.example" and u.path=="/result":
            r.fulfill(status=200,content_type="text/html; charset=utf-8",body=html)
        elif u.scheme=="https" and u.hostname=="office.example" and u.path=="/blocked":
            r.fulfill(status=200,content_type="text/html; charset=utf-8",body="<html><body><input type=password></body></html>")
        else:r.abort()
    context.route("http**://**/*",route)
    fixture=context.new_page()
    target="https://office.example/result?token=SYNTHETIC_TEST_TOKEN#fixture"
    fixture.goto(target)
    fixture.evaluate("""()=>{const r=document.createRange();r.selectNodeContents(document.getElementById('selected'));const s=window.getSelection();s.removeAllRanges();s.addRange(r)}""")
    popup=context.new_page()
    # Pass no real browser data; only synthetic Page objects created here. Stub bridge calls
    # are fed by precomputed real DOM results and a Playwright screenshot from the fixture.
    # Avoid calling Playwright sync API inside another exposed callback.
    scan=fixture.evaluate(f"(mode)=>({guard})(mode)","table")
    probe=fixture.evaluate(f"(mode)=>({guard})(mode)","guard")
    raw=fixture.screenshot(type="png",full_page=False)
    dataurl="data:image/png;base64,"+base64.b64encode(raw).decode("ascii")
    stub={"url":target,"table":scan,"guard":probe,"png":dataurl}
    popup.add_init_script("""const fixtureConfig="""+json.dumps(stub)+""";
       globalThis.fixtureConfig=fixtureConfig;
       globalThis.chrome={tabs:{
         query:async()=>[{id:7,windowId:9,url:fixtureConfig.url}],
         captureVisibleTab:async()=>fixtureConfig.png
       },scripting:{executeScript:async({args})=>[{frameId:0,result:fixtureConfig[args[0]]}]}};
    """)
    popup.goto("https://popup.example/popup.html")
    popup.locator("#expected").set_input_files({"name":"expected.json","mimeType":"application/json","buffer":expected_raw})
    popup.locator("#binding").get_by_text("Fictional company",exact=True).wait_for()
    popup.locator("#state").select_option("results")
    popup.locator("#page").fill("1")
    popup.locator("#pages").fill("1")
    popup.locator("#total").fill("1")
    popup.locator("#scope").check();popup.locator("#privacy").check()
    popup.locator("#probe").click()
    popup.locator("#table-area").wait_for(state="visible")
    assert not popup.locator("#columns input").first.is_checked()
    assert not popup.locator("#table-wrap input").first.is_checked()
    # Explicitly choose only the first column and one data row.
    popup.locator("#columns input").first.check()
    popup.locator("#table-wrap input").nth(1).check()
    popup.locator("#make-tsv").click()
    assert popup.locator("#tsv").input_value()=="Fictional-001"
    popup.locator("#capture").click()
    popup.locator("#screen-area").wait_for(state="visible")
    assert popup.locator("#save-png").is_disabled()
    popup.locator("#screen-ok").check()
    assert popup.locator("#save-png").is_disabled() and popup.locator("#save-json").is_disabled()
    popup.locator("#source-ok").check()
    with popup.expect_download() as event:
        popup.locator("#save-png").click()
    png_download=event.value
    downloaded=Path(tmp)/"candidate.png";png_download.save_as(downloaded)
    assert downloaded.read_bytes()==raw
    with popup.expect_download() as event:
        popup.locator("#save-json").click()
    json_download=event.value
    sidecar=Path(tmp)/"candidate.json";json_download.save_as(sidecar)
    report=json.loads(sidecar.read_text(encoding="utf8"))
    assert report["status"]=="CANDIDATE_PENDING_HUMAN_REVIEW" and report["verified"] is False
    assert report["expected_sha256"]==hashlib.sha256(expected_raw).hexdigest()
    assert report["source"]["url"]=="https://office.example/result"
    assert "SYNTHETIC_TEST_TOKEN" not in json.dumps(report)
    assert report["table"]["rows"]==[{"candidate_row":2,"header":False,"cells":[{"column":1,"text":"Fictional-001"}]}]
    assert report["screenshot"]["sha256"]==hashlib.sha256(raw).hexdigest()
    assert report["screenshot"]["complete"] is False and report["screenshot"]["download_completion_verified"] is False
    expected_file=Path(tmp)/"expected.json";expected_file.write_bytes(expected_raw)
    def verify_png(path=None,code=3):
        argv=[sys.executable,"-B","-X","utf8",str(HERE/"check_sidecar.py"),str(expected_file),str(sidecar)]
        if path is not None:argv.extend(["--png",str(path)])
        completed=subprocess.run(argv,capture_output=True,encoding="utf8")
        assert completed.returncode==code,completed.stdout+completed.stderr
        return json.loads(completed.stdout)
    assert verify_png()["reason"]=="LOCAL_PNG_NOT_SELECTED"
    assert verify_png(downloaded)["png_hash_match"] is True
    changed=Path(tmp)/"changed.png";changed.write_bytes(raw[:-10]+b"changed")
    verify_png(changed,2)
    print("PASS actual popup callbacks + selected column/row + local PNG/JSON downloads using synthetic Chrome API stubs; SHA and source redaction verified")
    print("PASS local CLI sidecar/PNG check returns review only; missing and changed PNG distinguished")
    # Direct regression: imported unsafe old sidecar must fail local checks too.
    for unsafe in ("/public/13800000000", "/public/12345678901234567X", "/public/mail%40example.com", "/public/sessionidABC"):
        tampered=json.loads(json.dumps(report));tampered["source"]["url"]="https://office.example"+unsafe
        sidecar.write_text(json.dumps(tampered),encoding="utf8")
        verify_png(downloaded,2)
    # A new, synthetic URL containing a mobile-style path never appears in local export.
    popup.evaluate("()=>fixtureConfig.url='https://office.example/public/13800000000'")
    popup.locator("#probe").click()
    popup.wait_for_function("document.querySelector('#source-preview').textContent.includes('PATH_REDACTED_REVIEW')")
    assert "13800000000" not in popup.locator("#source-preview").text_content()
    assert popup.locator("#save-json").is_disabled()
    popup.locator("#source-ok").check()
    with popup.expect_download() as event:
        popup.locator("#save-json").click()
    event.value.save_as(sidecar)
    redacted=json.loads(sidecar.read_text("utf8"))
    assert redacted["source"]["url"] is None and redacted["source"]["path_omitted"] is True and redacted["verified"] is False
    assert "13800000000" not in sidecar.read_text("utf8")
    assert verify_png()["reason"]=="NO_SCREENSHOT_DECLARED"
    print("PASS mobile-style path redacts in popup + separate local source confirmation; CLI refuses tampered paths")
    # Guard preflight rejection during a new page attempt. No screenshot or metadata remains available.
    blocked=fixture.goto("https://office.example/blocked")
    b=fixture.evaluate(f"(mode)=>({guard})(mode)","guard")
    assert b["allowed"] is False
    popup.evaluate("(b)=>{fixtureConfig.guard=b;fixtureConfig.table=b}",b)
    popup.locator("#probe").click()
    popup.wait_for_function("document.querySelector('#status').textContent.includes('拒绝读取或截图')")
    assert popup.locator("#save-json").is_disabled() and popup.locator("#save-png").is_disabled()
    assert popup.locator("#screen-area").is_hidden() and popup.locator("#table-area").is_hidden()
    print("PASS auth-guard refusal invalidates earlier candidate in popup")
    context.close();browser.close()

