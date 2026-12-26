#!/usr/bin/env python3
"""Actual native fade frames in local Studio, commit/cancel/stale/reduced motion."""
import hashlib,http.client,json,os,pathlib,queue,re,subprocess,sys,threading
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
R=pathlib.Path(__file__).resolve().parents[1];B=pathlib.Path(sys.argv[1]).resolve();D=pathlib.Path(sys.argv[2]).resolve();D.mkdir(parents=True,exist_ok=True)
HOST=pathlib.Path(os.environ.get("CUEFRAME_BIN",R/("target/release/cueframe.exe" if os.name=="nt" else "target/release/cueframe"))).resolve()
p=subprocess.Popen([HOST,"blood-preview",B,"--headless"],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,stdin=subprocess.DEVNULL,text=True)
checks=[];N=128*72*4
def gate(n,v):assert v,n;checks.append(n)
def oracle(a,b,t):
    if t==0:return a
    if t==1000:return b
    out=bytearray(N)
    for i in range(0,N,4):
        aa=a[i+3]*(1000-t);bb=b[i+3]*t;alpha=aa+bb
        if alpha<500:continue
        for j in range(3):out[i+j]=(a[i+j]*aa+b[i+j]*bb+alpha//2)//alpha
        out[i+3]=(alpha+500)//1000
    return bytes(out)
def frames_check(data,a,b,steps):
    assert len(data)==N*(steps+1)
    for i in range(steps+1):assert data[i*N:(i+1)*N]==oracle(a,b,i*1000//steps)
    return hashlib.sha256(data).hexdigest()
try:
    q=queue.Queue();threading.Thread(target=lambda:q.put(p.stdout.readline()),daemon=True).start();url=q.get(timeout=10).strip();u=urlsplit(url);assert u.hostname=="127.0.0.1"
    def request(route,body,g=None,steps=None,origin=True):
        c=http.client.HTTPConnection(u.hostname,u.port,timeout=10);h={"Content-Type":"application/json","X-Cueframe":"1"}
        if origin:h["Origin"]=f"http://{u.netloc}"
        if g is not None:h["X-Cueframe-Program"]=str(g)
        if steps is not None:h["X-Cueframe-Fade-Steps"]=str(steps)
        payload=json.dumps(body,separators=(",",":")) if not isinstance(body,str) else body
        c.request("POST",u.path+route,body=payload,headers=h);res=c.getresponse();status=res.status;headers={k.lower():v for k,v in res.getheaders()};data=res.read();c.close();return status,headers,data
    with sync_playwright() as pw:
        br=pw.chromium.launch(executable_path=os.environ["CHROMIUM_EXECUTABLE"],headless=True,args=["--no-sandbox"]);page=br.new_page(viewport={"width":1440,"height":1000},device_scale_factor=1)
        errors=[];requests=[];takes=[];prepared=[]
        def watch(r):
            if r.url.endswith("/take"):takes.append(r)
            if r.url.endswith("/fade-prepare"):prepared.append(r)
        page.on("response",watch);page.on("pageerror",lambda e:errors.append(str(e)));page.on("request",lambda r:requests.append(r.url))
        page.goto(url);page.locator("#viewAll").click();expect(page.locator("#status")).to_have_text(re.compile("Scene 1.*Blood"))
        project=lambda:json.loads(page.locator("#project").input_value())
        pixels=lambda name:bytes(page.locator("#"+name).evaluate("e=>Array.from(e.getContext('2d').getImageData(0,0,128,72).data)"))
        gate("no Program disables native fade",page.locator("#fadeTake").is_disabled() and request("fade-prepare",project(),0,30)[0]==400)
        page.locator("#take").click();expect(page.locator("#programStatus")).to_have_text(re.compile("Take 1.*Blood"))
        first=takes[-1].json()["studio_program_generation"];a=pixels("program");assert first==1
        page.locator("#scene2").click();expect(page.locator("#status")).to_have_text(re.compile("Scene 2.*Blood"));b=pixels("frame");assert a!=b and pixels("program")==a
        gate("origin, duration and stale prepare refused",request("fade-prepare",project(),1,30,False)[0]==404 and request("fade-prepare",project(),1,0)[0]==400 and request("fade-prepare",project(),99,30)[0]==400)
        page.locator("#fadeSteps").select_option("30");page.locator("#fadeTake").click()
        expect(page.locator("#programStatus")).to_have_text(re.compile("Native fade [0-9]+/30.*uncommitted"),timeout=10000)
        response=prepared[-1];data=response.body();ticket=int(response.headers["x-cueframe-fade-ticket"])
        mid=pixels("program");gate("actual displayed intermediate is an exact native frame",any(mid==data[i*N:(i+1)*N] for i in range(1,30)))
        page.get_by_role("region",name="Preview and local program").screenshot(path=D/"fade-mid-panel.png")
        page.locator("#fadeCancel").click();expect(page.locator("#programStatus")).to_have_text(re.compile("Fade cancelled"))
        exact_hash=frames_check(data,a,b,30)
        gate("cancel restored previous Program and stale finish refused",pixels("program")==a and request("fade-finish",dict(ticket=ticket,expected_program=1))[0]==400)
        page.locator("#fadeSteps").select_option("15");page.locator("#fadeTake").click()
        expect(page.locator("#programStatus")).to_have_text("Fade committed · native Program 2",timeout=10000)
        response=prepared[-1];second_hash=frames_check(response.body(),a,b,15)
        gate("actual 16-frame fade commits only exact target",pixels("program")==b and request("fade-prepare",project(),1,15)[0]==400)
        # Actual regular cut supersedes an explicitly prepared native transition.
        page.locator("#scene1").click();expect(page.locator("#status")).to_have_text(re.compile("Scene 1.*Blood"))
        code,h,pending=request("fade-prepare",project(),2,6);assert code==200
        frames_check(pending,b,a,6);t=int(h["x-cueframe-fade-ticket"])
        gate("pending fade refuses another prepare",request("fade-prepare",project(),2,6)[0]==400)
        page.locator("#take").click();expect(page.locator("#programStatus")).to_have_text(re.compile("Take 3.*Blood"))
        gate("cut supersedes pending fade, stale commit cannot change new Program",pixels("program")==a and request("fade-finish",dict(ticket=t,expected_program=2))[0]==400)
        # Reduced-motion actual browser profile uses same native frames but
        # commits end without rendering intermediate animation.
        page.emulate_media(reduced_motion="reduce")
        page.locator("#scene2").click();expect(page.locator("#status")).to_have_text(re.compile("Scene 2.*Blood"))
        page.locator("#fadeSteps").select_option("6");page.locator("#fadeTake").click()
        expect(page.locator("#programStatus")).to_have_text("Fade committed · native Program 4",timeout=10000)
        reduced=frames_check(prepared[-1].body(),a,b,6)
        gate("reduced-motion still native endpoint/atomic commit",pixels("program")==b)
        page.screenshot(path=D/"fade-desktop.png",full_page=True)
        page.set_viewport_size({"width":390,"height":844});gate("mobile no overflow",page.evaluate("document.documentElement.scrollWidth<=innerWidth"));page.screenshot(path=D/"fade-mobile.png",full_page=True)
        gate("only loopback requests and no JS errors",not errors and all(x.startswith(url) for x in requests))
        br.close()
    report=dict(passed=len(checks),checks=checks,first_native_fade_hash=exact_hash,second_native_fade_hash=second_hash,reduced_motion_native_hash=reduced,mid_panel_sha256=hashlib.sha256((D/"fade-mid-panel.png").read_bytes()).hexdigest(),scope="actual native Blood RGBA fade visualization and exact atomic Program snapshot commit/cancel; no hardware FPS, audio transition, capture or live")
    (D/"transition-workspace.json").write_text(json.dumps(report,indent=2));print(json.dumps(report))
finally:
    if p.poll() is None:p.terminate()
    try:p.wait(timeout=10)
    except subprocess.TimeoutExpired:p.kill();p.wait(timeout=5)
