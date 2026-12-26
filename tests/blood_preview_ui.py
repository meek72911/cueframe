#!/usr/bin/env python3
"""Actual optional Cueframe local browser preview and native Blood IPC proof."""
import hashlib,http.client,json,os,pathlib,re,subprocess,sys,queue,threading
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
R=pathlib.Path(__file__).resolve().parents[1]
CORE=pathlib.Path(sys.argv[1]).resolve()
OUT=pathlib.Path(sys.argv[2]).resolve()
BROWSER=os.environ["CHROMIUM_EXECUTABLE"]
HOST=pathlib.Path(os.environ.get("CUEFRAME_BIN",R/("target/release/cueframe.exe" if os.name=="nt" else "target/release/cueframe"))).resolve()
assert HOST.is_file() and CORE.is_file()
p=subprocess.Popen([str(HOST),"blood-preview",str(CORE),"--headless"],stdout=subprocess.PIPE,stdin=subprocess.DEVNULL,stderr=subprocess.DEVNULL,text=True)
try:
    lines=queue.Queue(maxsize=1)
    threading.Thread(target=lambda:lines.put(p.stdout.readline()),daemon=True).start()
    try:url=lines.get(timeout=20).strip()
    except queue.Empty:raise RuntimeError("Native preview did not emit loopback URL") from None
    u=urlsplit(url)
    assert u.scheme=="http" and u.hostname=="127.0.0.1" and u.port and re.fullmatch(r"/[0-9a-f]{40}/",u.path),"Invalid loopback preview endpoint"
    # Host and Origin are required, no alternate path or cross-origin action.
    for path,headers in [(u.path+"render",{}),("/wrong/render",{"Origin":f"http://{u.netloc}","X-Cueframe":"1","Content-Type":"application/json"})]:
        conn=http.client.HTTPConnection("127.0.0.1",u.port,timeout=2)
        conn.request("POST",path,"{}",headers)
        assert conn.getresponse().status==404
        conn.close()
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=BROWSER,headless=True,args=[] if os.name=="nt" else ["--no-sandbox","--disable-dev-shm-usage"])
        page=browser.new_page(viewport={"width":1366,"height":900},device_scale_factor=1)
        reqs=[];errors=[]
        page.on("request",lambda r:reqs.append(r.url))
        page.on("pageerror",lambda e:errors.append(str(e)))
        page.goto(url);page.locator("#viewAll").click()
        expect(page.locator("#status")).to_have_text(re.compile("Scene 1.*Blood"),timeout=15000)
        def pixel(x,y):
            return page.evaluate("([x,y])=>Array.from(document.getElementById('frame').getContext('2d').getImageData(x,y,1,1).data)",[x,y])
        assert pixel(0,0)==[17,26,45,255] and pixel(82,42)==[18,154,161,255]
        page.locator("#x").fill("10")
        page.locator("#y").fill("10")
        page.locator("#opacity").fill("500")
        page.locator("#render").click()
        expect(page.locator("#status")).to_have_text(re.compile("Scene 1.*Blood"))
        assert pixel(10,10)==[19,93,104,255]
        assert pixel(82,42)!=[18,154,161,255]
        page.locator("#visible").uncheck();page.locator("#render").click()
        expect(page.locator("#status")).to_have_text(re.compile("Scene 1.*Blood"))
        assert pixel(10,10)==[21,32,47,255]
        page.locator("#scene2").click()
        expect(page.locator("#status")).to_have_text(re.compile("Scene 2.*Blood"))
        assert pixel(0,0)==[100,55,133,255]
        capsule=json.loads(page.locator("#project").input_value())
        capsule["preview"]=1
        capsule["layers"][1]["visible"]=True
        page.locator("#project").fill(json.dumps(capsule));page.locator("#renderProject").click()
        expect(page.locator("#status")).to_have_text(re.compile("Scene 1.*Blood"))
        assert pixel(10,10)==[19,93,104,255]
        previous=pixel(10,10)
        # Raw duplicate fields must reach the strict Blood parser, not be
        # silently normalized away by the Rust HTTP envelope.
        duplicate=json.dumps(capsule).replace('"schema_version": 1','"schema_version": 1, "schema_version": 1',1)
        denied=page.request.post(url+"render",data=duplicate,headers={"Origin":f"http://{u.netloc}","X-Cueframe":"1","Content-Type":"application/json"})
        assert denied.status==400
        capsule["layers"][1]["source"]=999
        page.locator("#project").fill(json.dumps(capsule));page.locator("#renderProject").click()
        expect(page.locator("#error")).to_have_text(re.compile("Blood rejected"))
        assert pixel(10,10)==previous
        # Rapid scene change must end on final queued scene.
        page.evaluate("()=>{document.getElementById('scene2').click();document.getElementById('scene1').click()}")
        expect(page.locator("#status")).to_have_text(re.compile("Scene 1.*Blood"))
        assert pixel(0,0)==[17,26,45,255]
        page.locator("#reset").click()
        expect(page.locator("#status")).to_have_text(re.compile("Scene 1.*Blood"))
        assert pixel(82,42)==[18,154,161,255]
        page.evaluate("window.scrollTo(0,0)")
        page.screenshot(path=OUT,full_page=True)
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        page.set_viewport_size({"width":390,"height":844})
        expect(page.locator("#render")).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
        page.screenshot(path=OUT.with_name("blood-preview-mobile.png"),full_page=True)
        assert not errors,"Preview page error"
        assert all(r.startswith(url) for r in reqs),"Unexpected external preview request"
        browser.close()
    print(json.dumps({"actual_browser_interaction":True,"scope":"native Blood rendered fixture pixels only","desktop_sha256":hashlib.sha256(OUT.read_bytes()).hexdigest(),"mobile_sha256":hashlib.sha256(OUT.with_name("blood-preview-mobile.png").read_bytes()).hexdigest(),"desktop":"1366x900","mobile":"390x844 full page","origin_guards":True,"no_external_resources":True}))
finally:
    if p.poll() is None:p.terminate()
    try:p.wait(timeout=10)
    except subprocess.TimeoutExpired:p.kill();p.wait(timeout=5)
