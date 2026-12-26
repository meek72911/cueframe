#!/usr/bin/env python3
"""Real native synthetic recorder opt-in UI, cancel, verified download, cleanup."""
import hashlib,http.client,json,os,pathlib,queue,re,struct,subprocess,sys,threading,time
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
R=pathlib.Path(__file__).resolve().parents[1];B=pathlib.Path(sys.argv[1]).resolve();D=pathlib.Path(sys.argv[2]).resolve();D.mkdir(parents=True,exist_ok=True)
HOST=pathlib.Path(os.environ.get("CUEFRAME_BIN",R/("target/release/cueframe.exe" if os.name=="nt" else "target/release/cueframe"))).resolve()
FF=pathlib.Path(os.environ.get("FFMPEG_EXECUTABLE","/usr/bin/ffmpeg")).resolve();checks=[]
temp=D/"owned-temp";temp.mkdir(exist_ok=True);assert not list(temp.iterdir())
def gate(n,x):assert x,n;checks.append(n)
def launch(enabled):
    cmd=[HOST,"blood-preview",B,"--headless"]+([ "--fixture-ffmpeg",FF] if enabled else [])
    env=os.environ.copy();env.update(TMPDIR=str(temp),TEMP=str(temp),TMP=str(temp))
    p=subprocess.Popen(cmd,stdout=subprocess.PIPE,stdin=subprocess.DEVNULL,stderr=subprocess.DEVNULL,text=True,env=env)
    lines=queue.Queue();threading.Thread(target=lambda:lines.put(p.stdout.readline()),daemon=True).start()
    url=lines.get(timeout=10).strip();assert urlsplit(url).hostname=="127.0.0.1";return p,url
def stop(p):
    if p.poll() is None:p.terminate()
    try:p.wait(timeout=10)
    except subprocess.TimeoutExpired:p.kill();p.wait(timeout=5)
def request(url,route,method="GET",body=None,origin=True):
    u=urlsplit(url);c=http.client.HTTPConnection(u.hostname,u.port,timeout=10)
    h={"Content-Type":"application/json","X-Cueframe":"1"}
    if origin:h["Origin"]=f"http://{u.netloc}"
    c.request(method,u.path+route,body=body,headers=h);r=c.getresponse();status=r.status;data=r.read();c.close();return status,data
plan=dict(profile="unified_av",seconds=1,confirm_local=True);valid=dict(expected_job=0,expected_program=0,plan=plan)
p,url=launch(False)
try:
    code,data=request(url,"fixture-status");gate("default session recorder disabled",code==200 and json.loads(data)["available"] is False)
    gate("default refuses start/download",request(url,"fixture-start","POST",json.dumps(valid))[0]==403 and request(url,"fixture-download/0")[0]==404)
finally:stop(p)
p,url=launch(True)
try:
    gate("trusted explicit FFmpeg enables private fixture lab",json.loads(request(url,"fixture-status")[1])["available"] is True and len(list(temp.iterdir()))==1)
    gate("missing origin, false confirmation, arbitrary path and raw duplicate refused",request(url,"fixture-start","POST",json.dumps(valid),origin=False)[0]==404 and request(url,"fixture-start","POST",json.dumps(dict(valid,plan=dict(plan,confirm_local=False))))[0]==400 and request(url,"fixture-start","POST",json.dumps(dict(valid,plan=dict(plan,path="bad"))))[0]==400 and request(url,"fixture-start","POST",'{"expected_job":0,"expected_program":0,"plan":{"profile":"unified_av","seconds":1,"seconds":1,"confirm_local":true}}')[0]==400)
    with sync_playwright() as pw:
        br=pw.chromium.launch(executable_path=os.environ["CHROMIUM_EXECUTABLE"],headless=True,args=["--no-sandbox"]);page=br.new_page(viewport={"width":1440,"height":1000},device_scale_factor=1,accept_downloads=True)
        errors=[];requests=[];page.on("pageerror",lambda e:errors.append(str(e)));page.on("request",lambda r:requests.append(r.url))
        page.goto(url);page.locator("#viewAll").click()
        expect(page.locator("#status")).to_have_text(re.compile("Scene 1.*Blood"))
        page.locator("#take").click();expect(page.locator("#programStatus")).to_have_text(re.compile("Take 1.*Blood"))
        snapshot=lambda:page.locator("#program").evaluate("e=>Array.from(e.getContext('2d').getImageData(0,0,128,72).data)")
        original=snapshot()
        expect(page.locator("#fixtureBadge")).to_have_text(re.compile("Local only.*idle"))
        gate("explicit local checkbox required",page.locator("#fixtureStart").is_disabled())
        page.locator("#fixtureConfirm").check();page.locator("#fixtureStart").click()
        expect(page.locator("#fixtureStatus")).to_have_text(re.compile("Verified local fixture.*30 frames"),timeout=20000)
        status=json.loads(request(url,"fixture-status")[1])
        gate("real verified native output, not current Program",status["state"]=="complete" and status["receipt"]["verified_decoded_pixels"] and status["receipt"]["verified_decoded_audio"] and status["current_program_recorded"] is False)
        path=D/"recording-ui-fixture.mkv"
        with page.expect_download(timeout=10000) as download:page.locator("#fixtureDownload").click()
        download.value.save_as(str(path));gate("actual downloadable verified MKV",path.is_file() and path.stat().st_size==status["receipt"]["bytes"])
        gate("Program pixels unchanged",snapshot()==original)
        video_decoded=subprocess.check_output([FF,"-v","error","-i",path,"-map","0:v","-f","rawvideo","-pix_fmt","rgba","-fps_mode","passthrough","-"],timeout=15)
        audio_decoded=subprocess.check_output([FF,"-v","error","-i",path,"-map","0:a","-f","s16le","-acodec","pcm_s16le","-"],timeout=15)
        vp=[];ap=[]
        def trunc(v):return (-1 if v<0 else 1)*(abs(v)//2)
        for f in range(30):
            bg=bytes([24+f%40,32,70,255]);fg=bytes([210,80+f%100,120,255]);x=f*3%(128-24+1);y=f*2%(72-16+1)
            row=bg*128;patch=bg*x+fg*24+bg*(128-x-24);vp.append(row*y+patch*16+row*(72-y-16))
            for j in range(1600):
                sample=f*1600+j
                for side in range(2):
                    ap.append(trunc(sum(((sample*83+i*701)%12000)-6000 if side==0 else ((sample*151+i*913)%16000)-8000 for i in range(4) if not(i==1 and f>=15))))
        gate("download independently decodes exact synthetic pixels/PCM",video_decoded==b"".join(vp) and audio_decoded==struct.pack("<"+"h"*len(ap),*ap))
        page.get_by_role("region",name="Synthetic recording lab").screenshot(path=D/"recording-panel.png")
        page.screenshot(path=D/"recording-desktop.png",full_page=True)
        page.locator("#fixtureProfile").select_option("h264_1080");page.locator("#fixtureSeconds").select_option("4");page.locator("#fixtureStart").click()
        expect(page.locator("#fixtureBadge")).to_have_text(re.compile("running"),timeout=5000)
        gate("busy job rejects second start",request(url,"fixture-start","POST",json.dumps(dict(valid,expected_job=2)))[0]==400)
        gate("stale job start/cancel/download refused",request(url,"fixture-start","POST",json.dumps(valid))[0]==400 and request(url,"fixture-cancel","POST",'{"job":1,"cancel":true}')[0]==400 and request(url,"fixture-download/1")[0]==404)
        gate("cannot close active recording",request(url,"fixture-close","POST",'{"job":2,"close":true}')[0]==409)
        page.locator("#fixtureCancel").click();expect(page.locator("#fixtureStatus")).to_have_text(re.compile("Cancelled"),timeout=30000)
        gate("actual cancellation no final download",request(url,"fixture-download/2")[0]==404 and page.locator("#fixtureDownload").is_hidden())
        page.set_viewport_size({"width":390,"height":844});gate("mobile fits",page.evaluate("document.documentElement.scrollWidth<=innerWidth"));page.screenshot(path=D/"recording-mobile.png",full_page=True)
        page.locator("#fixtureClose").click();expect(page.locator("#fixtureBadge")).to_have_text("Not enabled")
        gate("explicit close removes owned temp, keeps downloaded copy",not list(temp.iterdir()) and path.is_file())
        gate("no external requests or script errors",not errors and all(r.startswith(url) for r in requests))
        br.close()
    report=dict(passed=len(checks),checks=checks,download_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),panel_sha256=hashlib.sha256((D/"recording-panel.png").read_bytes()).hexdigest(),scope="actual local approved generated fixture recorder UI; native fixed plan, verified file download, no current Program or real capture/live")
    (D/"recording-workspace.json").write_text(json.dumps(report,indent=2));print(json.dumps(report))
finally:stop(p)
