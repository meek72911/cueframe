#!/usr/bin/env python3
"""Actual opt-in Linux local diagnostic UI: default unavailable, owned group cancel/cleanup, successful RTMP receipts/download and unchanged Program."""
import hashlib,json,math,os,pathlib,queue,re,subprocess,sys,threading,time
from urllib.parse import urlsplit
import psutil
from playwright.sync_api import sync_playwright,expect
R=pathlib.Path(__file__).resolve().parents[1];B=pathlib.Path(sys.argv[1]).resolve();D=pathlib.Path(sys.argv[2]).resolve();D.mkdir(parents=True,exist_ok=True,mode=0o700);HOST=R/'target/release/cueframe';FF=pathlib.Path(os.environ.get('FFMPEG_EXECUTABLE','/usr/bin/ffmpeg')).resolve();FP=pathlib.Path(os.environ.get('FFPROBE_EXECUTABLE','/usr/bin/ffprobe')).resolve();PY=pathlib.Path(sys.executable).resolve();temp=D/'owned-temp';temp.mkdir(exist_ok=True);assert not list(temp.iterdir());env=os.environ.copy();env.update(TMPDIR=str(temp),TEMP=str(temp),TMP=str(temp));checks=[];N=128*72*4
assert sys.platform.startswith('linux')
def gate(label,ok):assert ok,label;checks.append(label)
def sha(data):return hashlib.sha256(data).hexdigest()
def launch(extra):
 p=subprocess.Popen([HOST,'blood-preview',B,'--headless',*extra],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,stdin=subprocess.DEVNULL,text=True,env=env);q=queue.Queue();threading.Thread(target=lambda:q.put(p.stdout.readline()),daemon=True).start();url=q.get(timeout=15).strip();assert urlsplit(url).hostname=='127.0.0.1';return p,url
def stop(p):
 if p.poll() is None:p.terminate()
 try:p.wait(timeout=10)
 except subprocess.TimeoutExpired:p.kill();p.wait(timeout=5)
def background():
 out=bytearray()
 for y in range(72):
  for x in range(128):
   if 82<=x<108 and 42<=y<62:a=(x-82)*16//26;b=(y-42)*12//20;out.extend([18+b*4%60,154+a*2%60,161,255])
   else:a=x*32//128;b=y*24//72;out.extend([17+a*2,26+b*2,45+(a+b)//2,255])
 return bytes(out)
def pip(raw):
 out=bytearray(background())
 for y in range(40,67):
  for x in range(80,128):a=((y-40)*72//27*128+(x-80)*128//48)*4;b=(y*128+x)*4;out[b:b+4]=raw[a:a+4]
 return bytes(out)
def decode(f,scaled=False):
 args=[FF,'-v','error','-nostdin','-protocol_whitelist','file,pipe','-i',f,'-map','0:v:0','-an','-sn','-dn'];args+=['-vf','scale=128:72:flags=neighbor'] if scaled else [];return subprocess.check_output(args+['-pix_fmt','rgba','-fps_mode','passthrough','-f','rawvideo','-'],timeout=30)
def pts(f):
 d=json.loads(subprocess.check_output([FP,'-v','error','-show_streams','-show_frames','-show_entries','stream=codec_type,codec_name,width,height:frame=best_effort_timestamp_time','-of','json',f],timeout=20));s=d['streams'];t=[float(x['best_effort_timestamp_time']) for x in d['frames']];assert len(s)==1 and s[0]['codec_type']=='video' and s[0]['codec_name']=='h264' and (s[0]['width'],s[0]['height'])==(128,72) and len(t)==30 and all(b>a for a,b in zip(t,t[1:]));return t
p=None
try:
 with sync_playwright() as pw:
  br=pw.chromium.launch(executable_path=os.environ['CHROMIUM_EXECUTABLE'],headless=True,args=['--no-sandbox']);page=br.new_page(viewport={'width':1440,'height':1050},accept_downloads=True);errors=[];requests=[];page.on('pageerror',lambda e:errors.append(str(e)));page.on('request',lambda r:requests.append(r.url))
  default,du=launch([])
  try:
   page.goto(du);expect(page.locator('#status')).to_have_text(re.compile('Scene 1.*Blood'));h={'Origin':f'http://{urlsplit(du).netloc}','Content-Type':'application/json','X-Cueframe':'1'};v=page.request.get(du+'local-rtmp-status',headers=h).json();r=page.request.post(du+'local-rtmp-start',data='{"expected_job":0,"expected_program":1,"confirm_local":true}',headers=h);gate('default host transport unavailable, hidden UI and start refused without opt-in',v['available'] is False and page.locator('#localRtmpPanel').is_hidden() and r.status==409 and not list(temp.iterdir()))
  finally:stop(default)
  page.close();page=br.new_page(viewport={'width':1440,'height':1050},accept_downloads=True);page.on('pageerror',lambda e:errors.append(str(e)));page.on('request',lambda r:requests.append(r.url));p,url=launch(['--fixture-ffmpeg',FF,'--local-rtmp-python',PY,'--local-rtmp-ffprobe',FP]);u=urlsplit(url);headers={'Origin':f'http://{u.netloc}','Content-Type':'application/json','X-Cueframe':'1'};page.goto(url);L=lambda x:page.locator('#'+x)
  def ready(n):expect(L('status')).to_have_text(re.compile(f'Scene {n}.*Blood'),timeout=20000)
  def state():return page.request.get(url+'local-rtmp-status',headers=headers).json()
  def active():r=page.request.get(url+'clip-program-frames/2',headers=headers);assert r.ok;return r.body()
  def post(route,body,h=None):return page.request.post(url+route,data=json.dumps(body,separators=(',',':')),headers={**headers,**(h or {})})
  def poll_job(job,phase):page.wait_for_function("args=>fetch('./local-rtmp-status',{headers:{'X-Cueframe':'1'}}).then(r=>r.json()).then(x=>x.job===args[0]&&x.state===args[1])",arg=[job,phase],timeout=50000)
  ready(1);expect(L('take')).to_be_enabled();L('take').click();expect(L('programStatus')).to_have_text(re.compile('Take 1.*Blood'));L('viewOutput').click();L('fixtureConfirm').check();L('fixtureProfile').select_option('lossless_720');L('fixtureSeconds').select_option('1');L('fixtureStart').click();expect(L('fixtureDownload')).to_be_visible(timeout=40000)
  with page.expect_download(timeout=15000) as d:L('fixtureDownload').click()
  source=D/'actual-owned-source-720.mkv';d.value.save_as(source);raw=decode(source,True);assert len(raw)==30*N;expected=b''.join(pip(raw[i*N:(i+1)*N]) for i in range(30));digest=sha(expected);L('reviewLoad').click();expect(L('reviewPanel')).to_be_visible(timeout=30000);L('clipCount').fill('30');L('clipLayout').select_option('pip');L('clipRender').click();expect(L('clipCompositeStatus')).to_have_text(re.compile('30 complete native composite frames.*'),timeout=40000);L('clipProgramConfirm').check();L('clipProgramTake').click();expect(L('programStatus')).to_have_text(re.compile('Clip Program 2 · frame.*'),timeout=40000);expect(L('localRtmpPanel')).to_be_visible();gate('actual active immutable Program, opt-in diagnostic available but unchecked/disabled',active()==expected and state()['available'] and L('rtmpStart').is_disabled())
  body={'expected_job':0,'expected_program':2,'confirm_local':True};gate('unconfirmed/stale/cross-origin diagnostic Start refuses without output or state change',post('local-rtmp-start',{**body,'confirm_local':False}).status==409 and post('local-rtmp-start',{**body,'expected_program':1}).status==409 and post('local-rtmp-start',body,{'Origin':'http://invalid.local'}).status==404 and state()['job']==0)
  L('rtmpConfirm').check();expect(L('rtmpStart')).to_be_enabled();L('rtmpStart').click();expect(L('rtmpStatus')).to_contain_text('Running actual owned loopback',timeout=15000);gate('actual running job gates resolution/other clip recording in UI and host',L('programClipFreeze').is_disabled() and L('programClipCancel').is_disabled() and L('programClipRecord').is_disabled() and post('clip-program-freeze',{'generation':2,'index':0,'confirm_local':True}).status==409 and post('fixture-clip-start',{'expected_job':1,'expected_program':2,'confirm_local':True}).status==409)
  # Observe actual owned Python leader and descendants without reading command-line/session capability.
  until=time.monotonic()+12;group=None;child_count=0
  while time.monotonic()<until:
   try:
    direct=psutil.Process(p.pid).children();leaders=[x for x in direct if pathlib.Path(x.exe()).resolve()==PY];
    if leaders:
     leader=leaders[0];group=os.getpgid(leader.pid);child_count=len(leader.children(recursive=True));
     if group==leader.pid and group!=os.getpgid(p.pid) and child_count>=2:break
   except (psutil.NoSuchProcess,ProcessLookupError):pass
   time.sleep(.03)
  gate('actual isolated owned worker process group and at least two child processes observed',group is not None and child_count>=2 and group!=os.getpgid(p.pid));L('rtmpCancel').click();expect(L('rtmpStatus')).to_contain_text('Cancelled · owned processes and incomplete job cleaned up',timeout=15000);v=state();gate('actual Cancel terminal and no verified downloads',v['state']=='cancelled' and v['job']==1 and v['result'] is None and page.request.get(url+'local-rtmp-download/1/fast',headers=headers).status==404)
  gone=False
  try:os.killpg(group,0)
  except ProcessLookupError:gone=True
  roots=list(temp.glob('cueframe-rtmp-local-*'));assert len(roots)==1;root=roots[0];gate('cancelled owned process group gone and cancelled job directory removed',gone and not (root/'job-1').exists() and not psutil.Process(p.pid).children(recursive=True));gate('Cancel preserves full immutable Program and unlocks resolution',active()==expected and L('programClipFreeze').is_enabled())
  L('rtmpConfirm').check();L('rtmpStart').click();expect(L('rtmpStatus')).to_contain_text('Running actual owned loopback',timeout=15000);L('scene2').click();ready(2);expect(L('rtmpStatus')).to_contain_text('Verified both owned receivers',timeout=70000);v=state();a=v['result'];gate('actual completion receipt generation-bound, both complete receiver results, intentional partial transfer',v['state']=='complete' and v['job']==2 and v['generation']==2 and a['native_sha256']==digest and a['slow_receiver_frames_before_failure']>=1 and len(a['receivers'])==2 and a['frames']==30 and a['rgb_psnr_db']>=25 and a['minimum_frame_psnr_db']>=24);gate('Preview edit allowed during rehearsal, immutable Program unchanged',json.loads(L('project').input_value())['preview']==2 and active()==expected and L('programClipFreeze').is_enabled() and url not in json.dumps(v) and str(root) not in json.dumps(v));page.screenshot(path=D/'actual-local-rtmp-ui.png');L('localRtmpPanel').screenshot(path=D/'actual-local-rtmp-ui-desktop-panel.png')
  # Verified download via UI for both receiver jobs; compare independently decoded pixels/PTS.
  files=[]
  for i,row in enumerate(a['receivers']):
   with page.expect_download(timeout=15000) as d:page.get_by_role('button',name='Download verified silent MKV').nth(i).click()
   f=D/(row['id']+'-receiver.mkv');d.value.save_as(f);assert sha(f.read_bytes())==row['sha256'] and f.stat().st_size==row['bytes'];files.append(f)
  decoded=[decode(f) for f in files];times=[pts(f) for f in files];gate('actual verified downloads independently decode all30 same encoded receiver pixels and PTS',len(decoded[0])==30*N and decoded[0]==decoded[1] and sha(decoded[0])==a['encoded_decoded_sha256'] and max(abs((x-times[0][0])-(y-times[1][0]))*1000 for x,y in zip(*times))<=1.1)
  # Only synthetic private owned fixture: same-size mutation must fail closed, then restore bytes.
  owned=root/'job-2'/'receivers'/'fast-owner-received.mkv';before=owned.read_bytes();changed=bytearray(before);changed[-1]^=1;owned.write_bytes(changed);gate('same-size owned receiver mutation refuses download',page.request.get(url+'local-rtmp-download/2/fast',headers=headers).status==404);owned.write_bytes(before);r=page.request.get(url+'local-rtmp-download/2/fast',headers=headers);gate('restored exact owned receiver bytes accepted',r.ok and r.body()==before)
  page.set_viewport_size({'width':390,'height':844});gate('actual mobile diagnostic panel no horizontal overflow',page.evaluate('document.documentElement.scrollWidth<=innerWidth'));L('localRtmpPanel').screenshot(path=D/'actual-local-rtmp-ui-mobile.png');page.set_viewport_size({'width':1440,'height':1050});L('programClipCancel').click();expect(L('programStatus')).to_have_text(re.compile('Clip cancelled.*native Program 3'));r=page.request.get(url+'program-low/3',headers=headers);gate('ordinary Program cancel after diagnostic restores exact prior still',r.ok and bytes(r.json()['rgba'])==background())
  L('rtmpClose').click();expect(L('localRtmpPanel')).to_be_hidden();gate('explicit diagnostic close removes owned root, downloaded MKVs survive, default unavailable again',not root.exists() and state()['available'] is False and all(f.is_file() for f in files));L('viewOutput').click();L('fixtureClose').click();expect(L('fixtureBadge')).to_have_text('Not enabled');gate('explicit fixture close also removes own temp, no browser errors or external requests',not list(temp.iterdir()) and not errors and all(x.startswith(url) or x.startswith(du) or x.startswith('blob:http://127.0.0.1:') for x in requests));br.close()
 (D/'local-rtmp-ui.json').write_text(json.dumps({'passed':len(checks),'checks':checks,'source_file_sha256':sha(source.read_bytes()),'native_program_sha256':digest,'owned_worker_children_observed_at_cancel':child_count,'owned_group_gone_after_cancel':gone,'actual_receivers':a,'receiver_files':[{'name':f.name,'sha256':sha(f.read_bytes())} for f in files],'scope':'Linux-only explicitly opted owned-loopback UI worker, exact embedded CLI, real cancellation/process group cleanup, actual verified H264 receiver downloads, source Program unchanged, no live/app backend/Windows'},indent=2));print(len(checks),'PASS')
finally:
 if p is not None:stop(p)
