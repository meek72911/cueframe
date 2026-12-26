#!/usr/bin/env python3
"""Actual accepted native Program snapshot recording, stale revision and exact decode."""
import hashlib,http.client,json,os,pathlib,queue,re,subprocess,sys,threading,time
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
R=pathlib.Path(__file__).resolve().parents[1];B=pathlib.Path(sys.argv[1]).resolve();D=pathlib.Path(sys.argv[2]).resolve();D.mkdir(parents=True,exist_ok=True)
H=pathlib.Path(os.environ.get("CUEFRAME_BIN",R/("target/release/cueframe.exe" if os.name=="nt" else "target/release/cueframe"))).resolve()
FF=pathlib.Path(os.environ.get("FFMPEG_EXECUTABLE","/usr/bin/ffmpeg")).resolve();FP=os.environ.get("FFPROBE_EXECUTABLE","ffprobe")
temp=D/"owned-temp";temp.mkdir(exist_ok=True);assert not list(temp.iterdir())
env=os.environ.copy();env.update(TMPDIR=str(temp),TEMP=str(temp),TMP=str(temp))
p=subprocess.Popen([H,"blood-preview",B,"--headless","--fixture-ffmpeg",FF],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,stdin=subprocess.DEVNULL,text=True,env=env)
checks=[]
def gate(n,x):assert x,n;checks.append(n)
try:
    q=queue.Queue();threading.Thread(target=lambda:q.put(p.stdout.readline()),daemon=True).start();url=q.get(timeout=10).strip();u=urlsplit(url);assert u.hostname=="127.0.0.1"
    def request(route,method="GET",body=None):
        c=http.client.HTTPConnection(u.hostname,u.port,timeout=10);h={"Content-Type":"application/json","X-Cueframe":"1","Origin":f"http://{u.netloc}"}
        c.request(method,u.path+route,body=json.dumps(body,separators=(",",":")) if body is not None else None,headers=h);res=c.getresponse();status=res.status;data=res.read();c.close();return status,data
    def job(j,pg,seconds=1):return dict(expected_job=j,expected_program=pg,plan=dict(profile="program_still",seconds=seconds,confirm_local=True))
    def stat():return json.loads(request("fixture-status")[1])
    gate("reject still recording without native accepted take",request("fixture-start","POST",job(0,1))[0]==400)
    with sync_playwright() as pw:
        br=pw.chromium.launch(executable_path=os.environ["CHROMIUM_EXECUTABLE"],headless=True,args=["--no-sandbox"]);page=br.new_page(viewport={"width":1440,"height":1000},device_scale_factor=1,accept_downloads=True)
        errors=[];requests=[];taken=[];page.on("pageerror",lambda e:errors.append(str(e)));page.on("request",lambda r:requests.append(r.url));page.on("response",lambda r:taken.append(r) if r.url.endswith("/take") else None)
        page.goto(url);page.locator("#viewAll").click();expect(page.locator("#status")).to_have_text(re.compile("Scene 1.*Blood"))
        expect(page.locator("#fixtureBadge")).to_have_text(re.compile("Local only.*idle"))
        page.locator("#fixtureConfirm").check();page.locator("#fixtureProfile").select_option("program_still")
        gate("UI disables Program still before first accepted take",page.locator("#fixtureStart").is_disabled())
        pix=lambda name:bytes(page.locator("#"+name).evaluate("e=>Array.from(e.getContext('2d').getImageData(0,0,128,72).data)"))
        page.locator("#take").click();expect(page.locator("#programStatus")).to_have_text(re.compile("Take 1.*Blood"))
        a=pix("program");first=taken[-1].json()["studio_program_generation"];assert first==1
        page.locator("#scene2").click();expect(page.locator("#status")).to_have_text(re.compile("Scene 2.*Blood"))
        gate("preview change doesn't alter accepted Program",pix("frame")!=a and pix("program")==a)
        page.locator("#fixtureSeconds").select_option("4");page.locator("#fixtureStart").click()
        expect(page.locator("#fixtureBadge")).to_have_text(re.compile("running"),timeout=5000)
        # Take next native preview while recording, then verify the old copied
        # source is immutable. Record whether concurrent state observed.
        page.locator("#take").click();expect(page.locator("#programStatus")).to_have_text(re.compile("Take 2.*Blood"))
        current_state=stat()["state"];b=pix("program");second=taken[-1].json()["studio_program_generation"]
        gate("new accepted native Program generation differs",second==2 and a!=b)
        expect(page.locator("#fixtureStatus")).to_have_text(re.compile("Verified frozen Program snapshot 1.*120 frames"),timeout=20000)
        first_stat=stat()
        gate("actual recorded generation 1 not new Program",first_stat["native_program_snapshot_recorded"] and first_stat["recorded_program_generation"]==1 and first_stat["receipt"]["audio"] is False and first_stat["receipt"]["still"] is True)
        def download(name):
            path=D/name
            with page.expect_download(timeout=10000) as d:page.locator("#fixtureDownload").click()
            d.value.save_as(str(path));return path
        def decode(path,frame,n):
            raw=subprocess.check_output([FF,"-v","error","-i",path,"-map","0:v","-f","rawvideo","-pix_fmt","rgba","-fps_mode","passthrough","-"],timeout=15)
            streams=json.loads(subprocess.check_output([FP,"-v","error","-show_entries","stream=codec_type,codec_name","-of","json",path],timeout=15))["streams"]
            assert raw==frame*n and streams==[dict(codec_name="ffv1",codec_type="video")]
            return hashlib.sha256(raw).hexdigest()
        path_a=download("program-snapshot-1.mkv");a_sha=hashlib.sha256(path_a.read_bytes()).hexdigest();a_raw=decode(path_a,a,120)
        gate("every generation-1 recorded frame equals old accepted native Program and no audio",True)
        gate("stale Program generation rejected after later take",request("fixture-start","POST",job(1,1))[0]==400)
        page.locator("#fixtureSeconds").select_option("1");page.locator("#fixtureStart").click()
        expect(page.locator("#fixtureStatus")).to_have_text(re.compile("Verified frozen Program snapshot 2.*30 frames"),timeout=20000)
        path_b=download("program-snapshot-2.mkv");b_raw=decode(path_b,b,30)
        gate("generation-2 recorded frames equal new native take, different from old",a!=b and a_raw!=b_raw and hashlib.sha256(path_a.read_bytes()).hexdigest()==a_sha)
        gate("stale job download and stale close refused",request("fixture-download/1")[0]==404 and request("fixture-close","POST",dict(job=1,close=True))[0]==400)
        page.get_by_role("region",name="Synthetic recording lab").screenshot(path=D/"frozen-program-panel.png")
        page.screenshot(path=D/"frozen-program-desktop.png",full_page=True)
        page.set_viewport_size({"width":390,"height":844});gate("mobile width fits",page.evaluate("document.documentElement.scrollWidth<=innerWidth"))
        page.screenshot(path=D/"frozen-program-mobile.png",full_page=True)
        code,data=request("fixture-start","POST",job(2,2,4));assert code==200 and json.loads(data)["state"]=="running"
        code,_=request("fixture-cancel","POST",dict(job=3,cancel=True));assert code==200
        deadline=time.monotonic()+20;cancel_state=stat()
        while cancel_state["state"] in ("running","cancelling") and time.monotonic()<deadline:
            time.sleep(.02);cancel_state=stat()
        gate("actual frozen Program cancel publishes no final",cancel_state["state"]=="cancelled" and request("fixture-download/3")[0]==404 and not cancel_state["native_program_snapshot_recorded"])
        # Page status had earlier job; reload status via the existing poll by
        # close using exact current token, without stale-page side effects.
        gate("explicit close after cancelled third job",request("fixture-close","POST",dict(job=3,close=True))[0]==200)
        page.reload()
        page.locator("#fixtureClose").count()
        expect(page.locator("#fixtureBadge")).to_have_text("Not enabled")
        gate("only owned temp removed; both downloaded snapshots preserved",not list(temp.iterdir()) and path_a.is_file() and path_b.is_file())
        gate("no external requests or errors",not errors and all(x.startswith(url) for x in requests))
        br.close()
    report=dict(passed=len(checks),checks=checks,generation1_frames=120,generation2_frames=30,generation1_decoded_sha256=a_raw,generation2_decoded_sha256=b_raw,retake_observed_while_job_running=current_state in ("running","cancelling"),state_after_retake=current_state,output1_sha256=a_sha,output2_sha256=hashlib.sha256(path_b.read_bytes()).hexdigest(),scope="actual accepted native generated Program still snapshots, independent exact FFV1 silent decoded video; not live OS capture, audio or arbitrary media")
    (D/"frozen-program.json").write_text(json.dumps(report,indent=2));print(json.dumps(report))
finally:
    if p.poll() is None:p.terminate()
    try:p.wait(timeout=10)
    except subprocess.TimeoutExpired:p.kill();p.wait(timeout=5)
