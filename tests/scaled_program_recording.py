#!/usr/bin/env python3
"""Actual 640x360 immutable native Program still recording, no live capture; exact independent decode."""
import hashlib,json,os,pathlib,queue,re,subprocess,sys,threading,time
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
from workspace_sans_native import oracle
from scaled_preview_native import composite,W,H
R=pathlib.Path(__file__).resolve().parents[1];B=pathlib.Path(sys.argv[1]).resolve();D=pathlib.Path(sys.argv[2]).resolve();D.mkdir(parents=True,exist_ok=True);HST=R/('target/release/cueframe.exe' if os.name=='nt' else 'target/release/cueframe');FF=os.environ.get('FFMPEG_EXECUTABLE','/usr/bin/ffmpeg');FP=os.environ.get('FFPROBE_EXECUTABLE','ffprobe');temp=D/'owned-temp';temp.mkdir();env=os.environ.copy();env.update(TMPDIR=str(temp),TEMP=str(temp),TMP=str(temp));p=subprocess.Popen([str(HST),'blood-preview',str(B),'--headless','--fixture-ffmpeg',FF],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,stdin=subprocess.DEVNULL,text=True,env=env);checks=[];records=[];N=W*H*4

def gate(label,ok):assert ok,label;checks.append(label)
def sha(v):return hashlib.sha256(v).hexdigest()
def expected(w):
 t=w['texts'][0];data=oracle(''.join(map(chr,t['codes'])),t['font_size'],t['weight'],t['width'],t['alignment'],t['rgba'],5);r=next(l['rect'] for l in w['import']['project']['layers'] if l['source']==101);return bytes(composite(data,t['width']*5,33*5,bytearray(N),r))
def verify(file,frame,count):
 start=time.perf_counter();h=hashlib.sha256();dec=subprocess.Popen([FF,'-v','error','-i',str(file),'-map','0:v:0','-an','-sn','-dn','-fps_mode','passthrough','-f','rawvideo','-pix_fmt','rgba','pipe:1'],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL);assert dec.stdout
 try:
  for i in range(count):
   b=dec.stdout.read(N);assert len(b)==N and b==frame,(file.name,i,len(b));h.update(b)
  assert not dec.stdout.read(1) and dec.wait(timeout=20)==0
 finally:
  if dec.poll() is None:dec.kill();dec.wait(timeout=5)
 probe=json.loads(subprocess.check_output([FP,'-v','error','-show_streams','-show_frames','-show_entries','stream=codec_type,width,height,codec_name:frame=best_effort_timestamp_time','-of','json',str(file)],timeout=20));stream=probe['streams'];pts=[float(f['best_effort_timestamp_time']) for f in probe['frames']];err=max(abs(v-i/30)*1000 for i,v in enumerate(pts));assert len(pts)==count and err<=1.001 and len(stream)==1 and stream[0]['codec_type']=='video' and stream[0]['codec_name']=='ffv1' and (stream[0]['width'],stream[0]['height'])==(W,H)
 return {'encoded_sha256':sha(file.read_bytes()),'decoded_sha256':h.hexdigest(),'frames':count,'width':W,'height':H,'max_pts_error_ms':err,'bytes':file.stat().st_size,'independent_decode_ms':(time.perf_counter()-start)*1000}
try:
 q=queue.Queue();threading.Thread(target=lambda:q.put(p.stdout.readline()),daemon=True).start();url=q.get(timeout=10).strip();u=urlsplit(url);assert u.hostname=='127.0.0.1';headers={'Origin':f'http://{u.netloc}','Content-Type':'application/json','X-Cueframe':'1'}
 with sync_playwright() as pw:
  br=pw.chromium.launch(executable_path=os.environ['CHROMIUM_EXECUTABLE'],headless=True,args=['--no-sandbox'] if os.name!='nt' else []);page=br.new_page(viewport={'width':1440,'height':1000},accept_downloads=True);errors=[];requests=[];page.on('pageerror',lambda e:errors.append(str(e)));page.on('request',lambda r:requests.append(r.url));page.goto(url)
  def ready(n):expect(page.locator('#status')).to_have_text(re.compile(f'Scene {n}.*Blood'),timeout=15000)
  def state():return page.request.get(url+'fixture-status').json()
  def completed(jobid):
   deadline=time.monotonic()+30
   while time.monotonic()<deadline:
    v=state()
    if v['job']==jobid and v['state']=='complete':return v
    if v['job']==jobid and v['state'] in ['failed','cancelled']:raise AssertionError(v)
    time.sleep(.05)
   raise AssertionError('owned job not complete')
  def job(j,g,seconds=1,confirm=True):return page.request.post(url+'fixture-start',data=json.dumps({'expected_job':j,'expected_program':g,'plan':{'profile':'program_still_640','seconds':seconds,'confirm_local':confirm}},separators=(',',':')),headers=headers)
  def current_hd(gen):
   r=page.request.get(url+f'program-hd/{gen}',headers=headers);assert r.ok and len(r.body())==N+18;return r.body()[18:]
  def download(name):
   with page.expect_download(timeout=20000) as d:page.locator('#fixtureDownload').click()
   f=D/name;d.value.save_as(f);return f
  ready(1);page.locator('#viewOutput').click();page.locator('#fixtureProfile').select_option('program_still_640');page.locator('#fixtureConfirm').check();gate('actual high still start disabled before accepted Program',page.locator('#fixtureStart').is_disabled() and job(0,0).status==400);page.locator('#viewStudio').click();page.locator('#addScene').click();ready(3);page.locator('#textInput').fill('Live now');page.locator('#textSize').fill('20');page.locator('#textWeight').select_option('700');page.locator('#textBox').fill('96');page.locator('#textColor').fill('#ffffff');page.locator('#applyText').click();expect(page.locator('#textInfo')).to_have_text(re.compile('Cueframe Sans 20px'));ready(3);page.locator('#sourceChoice').select_option('101');page.locator('#addLayer').click();ready(3);one=json.loads(page.locator('#project').input_value());old=expected(one);page.locator('#take').click();expect(page.locator('#programStatus')).to_have_text(re.compile('Take 1.*Blood'));gate('actual frozen640 snapshot matches independent outline oracle',current_hd(1)==old);page.locator('#viewOutput').click();page.locator('#fixtureSeconds').select_option('4');gate('wrong generation and false local consent rejected',job(0,2).status==400 and job(0,1,1,False).status==400);page.locator('#fixtureStart').click();expect(page.locator('#fixtureBadge')).to_have_text(re.compile('running'));gate('actual owner recording starts with exact selected profile',state()['state']=='running' and state()['job']==1 and job(1,1).status==400)
  # Retake a different native Program while the first recording owns the old exact frame.
  page.locator('#viewStudio').click();page.locator('#textInput').fill('Next scene');page.locator('#textSize').fill('16');page.locator('#textWeight').select_option('400');page.locator('#textColor').fill('#f0c75b');page.locator('#applyText').click();expect(page.locator('#textInfo')).to_have_text(re.compile('Cueframe Sans 16px'));ready(3);two=json.loads(page.locator('#project').input_value());new=expected(two);page.locator('#take').click();expect(page.locator('#programStatus')).to_have_text(re.compile('Take 2.*Blood'));retake_state=state()['state'];gate('retake changes actual high native Program while old job runs',retake_state=='running' and current_hd(2)==new and old!=new);page.locator('#viewOutput').click();expect(page.locator('#fixtureDownload')).to_be_visible(timeout=30000);s1=completed(1);gate('native first receipt frozen generation1 actual640 silent',s1['recorded_program_generation']==1 and s1['receipt']['width']==640 and s1['receipt']['height']==360 and s1['receipt']['frames']==120 and not s1['receipt']['audio']);f1=download('program-generation1-640.mkv');a=verify(f1,old,120);gate('all 120 decoded actual original-resolution old still pixels and PTS passed',a['encoded_sha256']==s1['receipt']['sha256']);a.update(native_elapsed_ms=s1['receipt']['elapsed_ms']);records.append(a)
  page.locator('#reviewLoad').click();expect(page.locator('#reviewPanel')).to_be_visible(timeout=15000);raw128=subprocess.check_output([FF,'-v','error','-i',str(f1),'-map','0:v:0','-an','-sn','-dn','-vf','scale=128:72:flags=neighbor','-fps_mode','passthrough','-pix_fmt','rgba','-f','rawvideo','-'],timeout=20);r=page.request.get(url+'fixture-review/1',headers=headers);gate('actual 640 recording review native downsample exact independent',r.ok and r.body()==raw128 and len(raw128)==120*128*72*4)
  page.locator('#excerptStart').fill('3');page.locator('#excerptEnd').fill('8');page.locator('#excerptConfirm').check();with_dl=page.expect_download(timeout=30000)
  with with_dl as d:page.locator('#excerptExport').click()
  clip=D/'program-generation1-640-excerpt.mkv';d.value.save_as(clip);e=verify(clip,old,6);gate('actual excerpt six 640 frames exact, video-only original preserved',sha(f1.read_bytes())==a['encoded_sha256']);records.append(e);page.get_by_label('Actual completed recording preview').screenshot(path=D/'actual-scaled-recording-review.png')
  page.locator('#fixtureSeconds').select_option('1');gate('stale native generation no new recording',job(1,1).status==400);page.locator('#fixtureStart').click();expect(page.locator('#fixtureDownload')).to_be_visible(timeout=30000);s2=completed(2);f2=download('program-generation2-640.mkv');b=verify(f2,new,30);gate('actual second 30-frame generation2 exact and different from first',s2['recorded_program_generation']==2 and b['encoded_sha256']==s2['receipt']['sha256']);b.update(native_elapsed_ms=s2['receipt']['elapsed_ms']);records.append(b);gate('stale job blocked',page.request.get(url+'fixture-download/1').status==404)
  page.locator('#fixtureSeconds').select_option('4');page.locator('#fixtureStart').click();expect(page.locator('#fixtureBadge')).to_have_text(re.compile('running'));page.locator('#fixtureCancel').click();expect(page.locator('#fixtureBadge')).to_have_text(re.compile('cancelled'),timeout=30000);gate('actual cancelled high still no final download',state()['state']=='cancelled' and page.request.get(url+'fixture-download/3').status==404);page.locator('#fixtureClose').click();expect(page.locator('#fixtureBadge')).to_have_text('Not enabled');gate('explicit close cleans owned temp only, keeps original downloaded clips',not list(temp.iterdir()) and all(f.is_file() for f in (f1,f2,clip)));gate('own loopback only and no JS errors',not errors and all(x.startswith(url) or x.startswith('blob:http://127.0.0.1:') for x in requests));br.close()
 (D/'scaled-program-recording.json').write_text(json.dumps({'passed':len(checks),'checks':checks,'retake_state':retake_state,'records':records,'first_frame_sha256':sha(old),'second_frame_sha256':sha(new),'scope':'actual native immutable Program still recording at 640x360, FFV1 silent, no motion/capture/live/device/Windows'},indent=2));print(len(checks),'PASS')
finally:
 if p.poll() is None:p.terminate()
 try:p.wait(timeout=10)
 except subprocess.TimeoutExpired:p.kill();p.wait(timeout=5)
