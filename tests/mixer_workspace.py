#!/usr/bin/env python3
"""Actual native PCM Studio control/feedback, same fixture immutable Program."""
import hashlib,http.client,json,os,pathlib,queue,re,subprocess,sys,threading
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
root=pathlib.Path(__file__).resolve().parents[1]
core=pathlib.Path(sys.argv[1]).resolve()
out=pathlib.Path(sys.argv[2]).resolve();out.mkdir(parents=True,exist_ok=True)
host=pathlib.Path(os.environ.get("CUEFRAME_BIN",root/("target/release/cueframe.exe" if os.name=="nt" else "target/release/cueframe"))).resolve()
p=subprocess.Popen([str(host),"blood-preview",str(core),"--headless"],stdout=subprocess.PIPE,stdin=subprocess.DEVNULL,stderr=subprocess.DEVNULL,text=True)
checks=[]
def gate(n,t):assert t,n;checks.append(n)
try:
    lines=queue.Queue();threading.Thread(target=lambda:lines.put(p.stdout.readline()),daemon=True).start()
    url=lines.get(timeout=10).strip();parsed=urlsplit(url)
    gate("loopback native host",parsed.hostname=="127.0.0.1")
    def request(raw,origin=True):
        connection=http.client.HTTPConnection(parsed.hostname,parsed.port,timeout=10)
        h={"Content-Type":"application/json","X-Cueframe":"1"}
        if origin:h["Origin"]=f"http://{parsed.netloc}"
        connection.request("POST",parsed.path+"mix",body=raw,headers=h)
        r=connection.getresponse();status=r.status;data=r.read();connection.close();return status,data
    channels=[dict(gain_q15=32768,balance_q15=0,muted=False,solo=False)]*4
    valid=dict(samples=[100,200]*4,channels=channels,master=dict(gain_q15=32768,muted=False))
    gate("native mix origin required",request(json.dumps(valid),False)[0]==404)
    code,data=request(json.dumps(valid));got=json.loads(data)
    gate("native response exact independent mix",code==200 and got["pcm16le_interleaved"]==[400,800] and got["source_peaks"]==[100,200]*4)
    duplicated=json.dumps(valid).replace('"gain_q15": 32768','"gain_q15": 0, "gain_q15": 32768',1)
    gate("duplicate raw control rejected",request(duplicated)[0]==400)
    gate("extra device field rejected",request(json.dumps(dict(valid,device="bad")))[0]==400)
    gate("multiline and oversized request refused",request(json.dumps(valid,indent=2))[0]==400 and request("x"*16385)[0]==413)
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.environ["CHROMIUM_EXECUTABLE"],headless=True,args=["--no-sandbox"])
        page=browser.new_page(viewport={"width":1440,"height":1000},device_scale_factor=1)
        errors=[];requests=[];responses=[]
        page.on("pageerror",lambda e:errors.append(str(e)))
        page.on("request",lambda r:requests.append(r.url))
        page.on("response",lambda r:responses.append(r) if r.url.endswith("/mix") else None)
        page.goto(url);page.locator("#viewAll").click()
        expect(page.locator("#status")).to_have_text(re.compile("Scene 1.*Blood"))
        page.locator("#take").click()
        expect(page.locator("#programStatus")).to_have_text(re.compile("Take 1.*Blood"))
        pg=lambda:page.locator("#program").evaluate("el=>Array.from(el.getContext('2d').getImageData(0,0,128,72).data)")
        initial=pg()
        def measure():
            page.locator("#busMeasure").click()
            expect(page.locator("#busStatus")).to_have_text(re.compile("128 frames.*clipped samples"))
            return responses[-1].json()
        first=measure()
        gate("actual four-source response and left/right meters",first["scope"]=="offline_four_source_pcm16" and all(int(page.locator(f"#bus{s}{i}v").inner_text())==first["source_peaks"][i*2+j] for i in range(4) for j,s in enumerate("LR")))
        page.locator("#busG0").fill("16384")
        half=measure()
        gate("per-source gain halves own two peak values",half["source_peaks"][:2]==[n//2 for n in first["source_peaks"][:2]])
        page.locator("#busG0").fill("32768")
        page.locator("#busM0").check()
        expect(page.locator("#busL0v")).to_have_text("—")
        muted=measure()
        gate("per-source mute zeros own meter and changes PCM",muted["source_peaks"][:2]==[0,0] and muted["pcm16le_interleaved"]!=first["pcm16le_interleaved"])
        page.locator("#busS1").check()
        solo=measure()
        gate("solo excludes other sources",solo["source_peaks"][:2]==[0,0] and solo["source_peaks"][4:]==[0,0,0,0] and solo["source_peaks"][2]>0)
        page.locator("#busP1").fill("32768")
        pan=measure()
        gate("right balance actually zeros left PCM",pan["source_peaks"][2]==0 and pan["source_peaks"][3]>0 and all(x==0 for x in pan["pcm16le_interleaved"][::2]))
        page.locator("#busMasterMute").check()
        master=measure()
        gate("master mute zeros output preserves pre-master meters",all(x==0 for x in master["pcm16le_interleaved"]) and master["source_peaks"]==pan["source_peaks"] and master["peak_out_left"]==0 and master["peak_out_right"]==0 and page.locator("#busMasterLv").inner_text()=="0" and page.locator("#busMasterRv").inner_text()=="0")
        gate("Program pixels unaffected by audio test",pg()==initial)
        page.locator("#busMasterMute").uncheck();page.locator("#busM0").uncheck();page.locator("#busS1").uncheck();page.locator("#busP1").fill("0")
        for i in range(4):page.locator(f"#busG{i}").fill("65536")
        page.locator("#busMasterGain").fill("65536")
        clipped=measure()
        gate("real clipped count and visible warning",clipped["clipped_samples"]>0 and page.locator("#busStatus").get_attribute("data-clipping")=="true")
        page.screenshot(path=out/"mixer-desktop.png",full_page=True)
        gate("desktop fits",page.evaluate("document.documentElement.scrollWidth<=innerWidth"))
        page.set_viewport_size({"width":390,"height":844})
        gate("mobile fits",page.evaluate("document.documentElement.scrollWidth<=innerWidth"))
        page.screenshot(path=out/"mixer-mobile.png",full_page=True)
        gate("no errors and exact loopback requests",not errors and all(r.startswith(url) for r in requests))
        browser.close()
    report=dict(passed=len(checks),checks=checks,desktop_sha256=hashlib.sha256((out/"mixer-desktop.png").read_bytes()).hexdigest(),mobile_sha256=hashlib.sha256((out/"mixer-mobile.png").read_bytes()).hexdigest(),scope="native Blood four-source offline PCM fixture controls and returned meters; no playback, capture, device, Program audio or live actions")
    (out/"mixer-workspace.json").write_text(json.dumps(report,indent=2));print(json.dumps(report))
finally:
    p.terminate()
    try:p.wait(timeout=10)
    except subprocess.TimeoutExpired:p.kill();p.wait(timeout=5)
