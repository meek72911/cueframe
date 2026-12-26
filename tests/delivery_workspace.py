#!/usr/bin/env python3
"""Actual native Studio delivery draft/rehearsal, no live action."""
import hashlib,http.client,json,os,pathlib,queue,re,subprocess,sys,threading
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
root=pathlib.Path(__file__).resolve().parents[1];core=pathlib.Path(sys.argv[1]).resolve();out=pathlib.Path(sys.argv[2]).resolve();out.mkdir(parents=True,exist_ok=True)
host=pathlib.Path(os.environ.get("CUEFRAME_BIN",root/("target/release/cueframe.exe" if os.name=="nt" else "target/release/cueframe"))).resolve()
p=subprocess.Popen([str(host),"blood-preview",str(core),"--headless"],stdout=subprocess.PIPE,stdin=subprocess.DEVNULL,stderr=subprocess.DEVNULL,text=True)
checks=[]
def gate(n,t):assert t,n;checks.append(n)
try:
    lines=queue.Queue();threading.Thread(target=lambda:lines.put(p.stdout.readline()),daemon=True).start()
    url=lines.get(timeout=10).strip();parsed=urlsplit(url);gate("owned loopback",parsed.hostname=="127.0.0.1")
    def post(payload,origin=True):
        c=http.client.HTTPConnection(parsed.hostname,parsed.port,timeout=10)
        h={"Content-Type":"application/json","X-Cueframe":"1"}
        if origin:h["Origin"]=f"http://{parsed.netloc}"
        c.request("POST",parsed.path+"delivery",body=payload,headers=h);r=c.getresponse();code=r.status;r.read();c.close();return code
    draft=dict(id=1,target="custom",transport="rtmps",height=720,fps=30,bitrate_kbps=2500,audio_kbps=128,keyframe_seconds=2)
    base=dict(profiles=[draft],selected=1,rehearse=False)
    gate("origin guard",post(json.dumps(base),False)==404)
    gate("raw duplicate key refuses",post(json.dumps(base).replace('"id": 1','"id": 1,"id": 1',1))==400)
    gate("stream key and endpoint refused",post(json.dumps(dict(base,stream_key="fake")))==400 and post(json.dumps(dict(base,url="https://bad.invalid")))==400)
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.environ["CHROMIUM_EXECUTABLE"],headless=True,args=["--no-sandbox"])
        page=browser.new_page(viewport={"width":1440,"height":1000},device_scale_factor=1)
        errors=[];requests=[];responses=[]
        page.on("pageerror",lambda e:errors.append(str(e)));page.on("request",lambda r:requests.append(r.url));page.on("response",lambda r:responses.append(r) if r.url.endswith("/delivery") else None)
        page.goto(url);page.locator("#viewAll").click();expect(page.locator("#status")).to_have_text(re.compile("Scene 1.*Blood"))
        page.locator("#take").click();expect(page.locator("#programStatus")).to_have_text(re.compile("Take 1.*Blood"))
        canvas=lambda:page.locator("#program").evaluate("el=>Array.from(el.getContext('2d').getImageData(0,0,128,72).data)")
        initial=canvas()
        gate("no live/start or secret controls in delivery panel",not page.get_by_role("region",name="Offline destination profiles").get_by_text(re.compile("Go Live|Stream key"),exact=True).count())
        page.locator("#deliveryValidate").click();expect(page.locator("#deliveryStatus")).to_have_text(re.compile("Native validation accepted.*Not connected"))
        d=responses[-1].json();gate("actual native validation retains no connection",d["rehearsal"] is None and d["provider_connected"] is False and d["external_effects"] is False)
        page.locator("#deliveryAdd").click();page.locator("#deliveryTarget").select_option("youtube");page.locator("#deliveryTransport").select_option("rtmps");page.locator("#deliveryHeight").select_option("1080");page.locator("#deliveryBitrate").fill("4500")
        expect(page.locator("#deliveryStatus")).to_have_text(re.compile("Draft changed"))
        page.locator("#deliveryRehearse").click();expect(page.locator("#deliveryStatus")).to_have_text(re.compile("2 simulated sent, 1 dropped.*Not connected"))
        d=responses[-1].json();gate("native selected second draft and exact metadata rehearsal",d["provider_guidance"]["below_h264_min"] and "Below H.264 minimum" in page.locator("#deliveryGuidance").inner_text() and d["profiles"]==2 and d["selected"]==2 and d["height"]==1080 and d["rehearsal"]["generation"]==2 and not d["external_effects"])
        page.locator("#deliveryChoice").select_option("1");gate("draft selection independent",page.locator("#deliveryHeight").input_value()=="720" and page.locator("#deliveryBitrate").input_value()=="2500")
        page.locator("#deliveryAdd").click();page.locator("#deliveryTarget").select_option("kick");page.locator("#deliveryAdd").click();gate("max four draft profiles enforced",page.locator("#deliveryAdd").is_disabled())
        page.locator("#deliveryRemove").click();gate("remove selected draft",page.locator("#deliveryAdd").is_enabled() and page.locator("#deliveryChoice option").count()==3)
        page.locator("#deliveryBitrate").fill("9000");page.locator("#deliveryValidate").click();expect(page.locator("#deliveryStatus")).to_have_text(re.compile("Refused.*not connected"))
        gate("invalid native bitrate refused",responses[-1].status==400)
        page.locator("#deliveryBitrate").fill("2500");page.locator("#deliveryChoice").select_option("2");page.locator("#deliveryRehearse").click();expect(page.locator("#deliveryStatus")).to_have_text(re.compile("2 simulated sent, 1 dropped"))
        gate("Program pixels unchanged",canvas()==initial)
        gate("desktop fits",page.evaluate("document.documentElement.scrollWidth<=innerWidth"));page.screenshot(path=out/"delivery-desktop.png",full_page=True);page.get_by_role("region",name="Offline destination profiles").screenshot(path=out/"delivery-panel.png")
        page.set_viewport_size({"width":390,"height":844});gate("mobile fits",page.evaluate("document.documentElement.scrollWidth<=innerWidth"));page.screenshot(path=out/"delivery-mobile.png",full_page=True)
        gate("only own loopback requests, zero script errors",not errors and all(r.startswith(url) for r in requests))
        browser.close()
    rep=dict(passed=len(checks),checks=checks,desktop_sha256=hashlib.sha256((out/"delivery-desktop.png").read_bytes()).hexdigest(),mobile_sha256=hashlib.sha256((out/"delivery-mobile.png").read_bytes()).hexdigest(),panel_sha256=hashlib.sha256((out/"delivery-panel.png").read_bytes()).hexdigest(),scope="actual native profile validation and metadata rehearsal in Studio, no provider integration or external effects")
    (out/"delivery-workspace.json").write_text(json.dumps(rep,indent=2));print(json.dumps(rep))
finally:
    p.terminate()
    try:p.wait(timeout=10)
    except subprocess.TimeoutExpired:p.kill();p.wait(timeout=5)
