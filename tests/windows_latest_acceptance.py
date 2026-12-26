#!/usr/bin/env python3
"""Disposable CI only: actual owned native synthetic acceptance, no device/installer."""
import hashlib,json,os,pathlib,re,shutil,subprocess,sys,tempfile,time
ROOT=pathlib.Path(__file__).resolve().parents[1]
MAX_CLIP=100*1024*1024
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def clip_timing(ffmpeg,clip,frames=30):
    clip=pathlib.Path(clip)
    if not clip.is_file() or clip.is_symlink() or not 0<clip.stat().st_size<=MAX_CLIP:raise ValueError('Owned clip size/path invalid')
    cmd=[str(ffmpeg),'-hide_banner','-nostdin','-v','info','-i',str(clip),'-map','0:v:0','-an','-sn','-dn','-vf','showinfo','-f','null','-']
    r=subprocess.run(cmd,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,timeout=60,check=True)
    if len(r.stderr)>1_048_576:raise ValueError('Unexpected synthetic decoder receipt size')
    text=r.stderr.decode('utf-8','strict')
    input_block=text.split('Stream mapping:',1)[0]
    streams=[x for x in input_block.splitlines() if re.search(r'Stream #0:\d+',x)]
    if len(streams)!=1 or 'Video: ffv1' not in streams[0]:raise ValueError('Expected exactly one FFV1 video stream without audio')
    found=[]
    for line in text.splitlines():
        if 'showinfo' not in line:continue
        m=re.search(r'\bn:\s*(\d+)\s+pts:\s*(-?\d+)\s+pts_time:([0-9.eE+\-]+).*?\bs:(\d+)x(\d+)',line)
        if m:found.append((int(m[1]),int(m[2]),float(m[3]),int(m[4]),int(m[5])))
    if len(found)!=frames or [x[0] for x in found]!=list(range(frames)) or any(x[3:]!=(640,360) for x in found):raise ValueError('Actual decoded frame count/dimensions differ')
    if any(found[i][1]<=found[i-1][1] or found[i][2]<=found[i-1][2] for i in range(1,len(found))):raise ValueError('Non-monotonic decoded PTS')
    err=max(abs(x[2]-i/30)*1000 for i,x in enumerate(found))
    if err>1.001:raise ValueError('Actual decoded PTS differs from 30fps synthetic fixture')
    return {'scope':'actual independent FFmpeg decoded synthetic FFV1 timestamps; no physical capture or realtime claim','codec':'ffv1','audio_tracks':0,'frames':frames,'width':640,'height':360,'max_pts_error_ms':err,'file_sha256':sha(clip),'bytes':clip.stat().st_size}
def default_rtmp_refusal(core,host,temp):
    """No RTMP flags, no workers, only existing owned default local Preview."""
    import queue,threading
    from urllib.parse import urlsplit
    from playwright.sync_api import sync_playwright,expect
    temp.mkdir();env=os.environ.copy();env.update(TMPDIR=str(temp),TEMP=str(temp),TMP=str(temp))
    proc=subprocess.Popen([str(host),'blood-preview',str(core),'--headless'],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,stdin=subprocess.DEVNULL,text=True,env=env)
    try:
        q=queue.Queue();threading.Thread(target=lambda:q.put(proc.stdout.readline()),daemon=True).start()
        url=q.get(timeout=15).strip();u=urlsplit(url)
        assert u.scheme=='http' and u.hostname=='127.0.0.1' and u.port and re.fullmatch(r'/[0-9a-f]{40}/',u.path) and not u.username and not u.password and not u.query and not u.fragment
        headers={'Origin':f'http://{u.netloc}','Content-Type':'application/json','X-Cueframe':'1'}
        with sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.environ['CHROMIUM_EXECUTABLE'],headless=True,args=['--no-sandbox'] if os.name!='nt' else [])
            page=browser.new_page();requests=[];errors=[]
            page.on('request',lambda r:requests.append(r.url));page.on('pageerror',lambda e:errors.append(str(e)))
            page.goto(url);expect(page.locator('#status')).to_have_text(re.compile('Scene 1.*Blood'),timeout=20000)
            status=page.request.get(url+'local-rtmp-status',headers=headers)
            assert status.ok and status.json()=={'scope':'owned_loopback_program_diagnostic','available':False,'state':'unavailable','job':0,'generation':0,'remaining_jobs':0,'result':None}
            assert page.locator('#localRtmpPanel').is_hidden()
            for route,body in [('local-rtmp-start','{"expected_job":0,"expected_program":1,"confirm_local":true}'),('local-rtmp-cancel','{"job":0,"cancel":true}'),('local-rtmp-close','{"job":0,"close":true}')]:
                assert page.request.post(url+route,data=body,headers=headers).status==409
            assert page.request.get(url+'local-rtmp-download/0/fast',headers=headers).status==404
            assert not errors and all(x.startswith(url) or x.startswith('blob:http://127.0.0.1:') for x in requests)
            browser.close()
        assert not list(temp.iterdir())
    finally:
        if proc.poll() is None:proc.terminate()
        try:proc.wait(timeout=10)
        except subprocess.TimeoutExpired:proc.kill();proc.wait(timeout=5)
    return 7

def windows_rtmp_optin_refusal(core,host,ffmpeg,temp):
    """Windows only: real native startup must refuse Linux-only capability before any diagnostic or listening server."""
    if os.name!='nt':raise RuntimeError('Windows runtime required')
    temp.mkdir();env=os.environ.copy();env.update(TMPDIR=str(temp),TEMP=str(temp),TMP=str(temp))
    # The constructor must refuse before executing any executable. The Python
    # path in both diagnostic options is an inert existing executable here.
    cmd=[str(host),'blood-preview',str(core),'--headless','--fixture-ffmpeg',str(ffmpeg),'--local-rtmp-python',sys.executable,'--local-rtmp-ffprobe',sys.executable]
    r=subprocess.run(cmd,stdin=subprocess.DEVNULL,capture_output=True,timeout=15,env=env)
    assert r.returncode!=0 and not r.stdout and b'Owned loopback diagnostic is Linux-only' in r.stderr and not list(temp.iterdir())
    return 1

def require_ci():
    if os.name!='nt' or os.environ.get('GITHUB_ACTIONS')!='true' or os.environ.get('GITHUB_REF')!='refs/heads/blood-control-port':raise SystemExit('Disposable approved Windows branch CI required')
def main():
    require_ci()
    out=pathlib.Path(sys.argv[1]).resolve();runner=pathlib.Path(os.environ['RUNNER_TEMP']).resolve()
    if not out.is_dir() or out.is_symlink() or out.parent!=runner or out.name!='cueframe-blood-proof':raise SystemExit('Unexpected private proof directory')
    core=pathlib.Path(os.environ['CUEFRAME_CORE_BIN']).resolve();host=(ROOT/'target/release/cueframe.exe').resolve();ffmpeg=pathlib.Path(os.environ['FFMPEG_EXECUTABLE']).resolve()
    if core!=out/'cueframe-core.exe' or sha(host)!=sha(out/'cueframe.exe') or not ffmpeg.is_file():raise SystemExit('Expected exact checked build binaries')
    # All test arguments and copy destinations are fixed, disposable runner owned.
    tests=[];start=time.monotonic()
    report={'scope':'actual Windows runner own synthetic local-only verification; no real capture, upstream installer, provider/account, GPU or realtime claim','upstream_runtime_tested':False,'unix_only_contract_applicable':False,'status':'RUNNING','checks':tests}
    def save(): (out/'latest-smoke.json').write_text(json.dumps(report,indent=2),encoding='utf-8')
    save()
    def run(name,args,expected,receipt=None):
        begin=time.monotonic();result=subprocess.Popen([sys.executable,str(ROOT/'tests'/name),*map(str,args)],cwd=ROOT,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        try:stdout,stderr=result.communicate(timeout=150)
        except subprocess.TimeoutExpired:
            subprocess.run(['taskkill','/PID',str(result.pid),'/T','/F'],stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,timeout=10,check=False);result.kill();result.communicate(timeout=10)
            raise RuntimeError('Owned acceptance process timed out: '+name)
        if result.returncode!=0 or len(stdout)>1_048_576 or len(stderr)>1_048_576:
            # Report only a bounded, non-sensitive diagnostic from owned fixture tests.
            detail={'test':name,'exit_code':result.returncode,'stdout_bytes':len(stdout),'stderr_bytes':len(stderr)}
            if len(stderr)<=1_048_576:
                trace=stderr.decode('utf-8','replace')
                known={'ModuleNotFoundError','ImportError','AssertionError','ValueError','RuntimeError','OSError','FileNotFoundError','TimeoutError','TimeoutExpired','CalledProcessError','PermissionError','JSONDecodeError','UnicodeDecodeError','TypeError','AttributeError','KeyError','IndexError'}
                klass=re.findall(r'(?m)^([A-Za-z][A-Za-z0-9]{0,63})(?::|\r?$)',trace)
                if klass and klass[-1] in known:detail['error_type']=klass[-1]
                frames=re.findall(r'File "[^"\r\n]*[\\/]([A-Za-z0-9_]+\.py)", line (\d+)',trace)
                owned=[(file,int(line)) for file,line in frames if (ROOT/'tests'/file).is_file()]
                if owned:detail['test_file'],detail['test_line']=owned[-1]
            report['failure']=detail;save()
            raise RuntimeError('Acceptance failed: '+name)
        if receipt:
            data=json.loads(pathlib.Path(receipt).read_text(encoding='utf-8'))
        else:data=json.loads(stdout)
        if data.get('passed')!=expected:raise RuntimeError('Unexpected check count: '+name)
        tests.append({'test':name,'passed':expected,'elapsed_ms':round((time.monotonic()-begin)*1000,2),'status':'PASS'});save()
    def export(path,name):
        if not path.is_file() or path.is_symlink() or not 0<path.stat().st_size<=MAX_CLIP:raise RuntimeError('Missing/big synthetic evidence: '+name)
        dest=out/name
        with path.open('rb') as f,dest.open('xb') as g:shutil.copyfileobj(f,g)
        if sha(path)!=sha(dest):raise RuntimeError('Synthetic evidence copy mismatch')
    try:
        with tempfile.TemporaryDirectory(prefix='cueframe-owned-smoke-',dir=runner) as tmp:
            d=pathlib.Path(tmp)
            for label,gate in [('default_rtmp_disabled',lambda:default_rtmp_refusal(core,host,d/'default-rtmp')),('windows_rtmp_optin_refused',lambda:windows_rtmp_optin_refusal(core,host,ffmpeg,d/'windows-refusal'))]:
                begin=time.monotonic();n=gate();tests.append({'test':label,'passed':n,'elapsed_ms':round((time.monotonic()-begin)*1000,2),'status':'PASS'});save()
            run('layer_selection_native.py',[core],21)
            run('collection_native.py',[core],26);run('collection_mcp.py',[],8);run('layer_lock_mcp.py',[],21);run('local_studio_mcp.py',[],26)
            run('wipe_native.py',[core],42);run('orientation_native.py',[core],71);run('chroma_native.py',[core],32);run('media_linear_native.py',[core],20)
            col=d/'collections';run('collection_browser.py',[core,col],22,col/'collection-browser.json');run('collection_restart.py',[core,col],14)
            lock=d/'lock';run('layer_lock_browser.py',[core,lock],17,lock/'layer-lock-browser.json')
            media=d/'media';run('media_workspace_browser.py',[core,media],17,media/'media-browser.json')
            wipe=d/'wipe';run('wipe_browser.py',[core,wipe],14,wipe/'wipe-browser.json')
            mv=d/'multiview';run('multiview_browser.py',[core,mv],18,mv/'multiview-browser.json')
            shortcut=d/'shortcuts';run('shortcut_browser.py',[core,shortcut],22,shortcut/'shortcut-browser.json')
            selection=d/'selection';run('layer_selection_browser.py',[core,selection],22,selection/'layer-selection-browser.json')
            clip=media/'actual-frozen-high-photo.mkv';timing=clip_timing(ffmpeg,clip,30)
            (out/'latest-synthetic-timing.json').write_text(json.dumps(timing,indent=2),encoding='utf-8')
            export(col/'actual-named-collections.png','latest-collections.png');export(lock/'actual-locked-layer.png','latest-locked.png');export(media/'actual-high-photo-png.png','latest-native-photo.png');export(wipe/'actual-high-wipe-intermediate.png','latest-wipe.png');export(clip,'latest-synthetic-program.mkv')
            report['status']='PASS';report['elapsed_ms']=round((time.monotonic()-start)*1000,2);save()
    except Exception:
        report['status']='FAILED';report['elapsed_ms']=round((time.monotonic()-start)*1000,2);save();raise
if __name__=='__main__':main()
