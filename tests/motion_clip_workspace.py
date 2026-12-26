#!/usr/bin/env python3
"""Actual committed native high fade export with exact sequence, PTS, generation isolation and local guards."""
import hashlib,json,os,pathlib,queue,re,subprocess,sys,threading,time
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
from workspace_sans_native import oracle
from scaled_preview_native import composite,W,H,rect
R=pathlib.Path(__file__).resolve().parents[1];B=pathlib.Path(sys.argv[1]).resolve();D=pathlib.Path(sys.argv[2]).resolve();D.mkdir(parents=True,exist_ok=True);HOST=R/('target/release/cueframe.exe' if os.name=='nt' else 'target/release/cueframe');FF=os.environ.get('FFMPEG_EXECUTABLE','/usr/bin/ffmpeg');FP=os.environ.get('FFPROBE_EXECUTABLE','ffprobe');temp=D/'owned-temp';temp.mkdir();env=os.environ.copy();env.update(TMPDIR=str(temp),TEMP=str(temp),TMP=str(temp));p=subprocess.Popen([str(HOST),'blood-preview',str(B),'--headless','--fixture-ffmpeg',FF],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,stdin=subprocess.DEVNULL,text=True,env=env);checks=[];N=W*H*4

def gate(label,ok):assert ok,label;checks.append(label)
def sha(v):return hashlib.sha256(v).hexdigest()
def workspace(label,bg,weight=700,align=1):
 project={'schema_version':1,'scenes':[1],'sources':[{'id':100,'source_kind':'image','gain_centidb':0,'muted':False},{'id':101,'source_kind':'text','gain_centidb':0,'muted':False}],'layers':[{'id':1,'scene':1,'source':100,'order':1,'rect':rect(0,0,128,72),'visible':True},{'id':2,'scene':1,'source':101,'order':2,'rect':rect(16,20,96,33),'visible':True}],'preview':1};return {'workspace_version':3,'import':{'expected_revision':0,'project':project},'assets':[{'id':100,'size':{'width':1,'height':1},'rgba':bg}],'texts':[{'id':101,'codes':list(map(ord,label)),'font_size':18,'weight':weight,'width':96,'alignment':align,'rgba':[255,255,255,255]}]}
def expect_frame(w):
 t=w['texts'][0];glyph=oracle(''.join(map(chr,t['codes'])),t['font_size'],t['weight'],t['width'],t['alignment'],t['rgba'],5);return bytes(composite(glyph,t['width']*5,33*5,bytearray(bytes(w['assets'][0]['rgba'])*(W*H)),w['import']['project']['layers'][1]['rect']))
def transition(a,b,steps):
 pairs=[(a[k:k+4],b[k:k+4]) for k in range(0,N,4)];unique=set(pairs);assert all(x[0][3]==255 and x[1][3]==255 for x in unique);out=[]
 for i in range(steps+1):
  t=i*1000//steps;u=1000-t;lut={p:bytes([(p[0][j]*u+p[1][j]*t+500)//1000 for j in range(3)]+[255]) for p in unique};out.append(b''.join(lut[p] for p in pairs))
 return out

def verify(file,frames):
 start=time.perf_counter();h=hashlib.sha256();dec=subprocess.Popen([FF,'-v','error','-i',str(file),'-map','0:v:0','-an','-sn','-dn','-fps_mode','passthrough','-f','rawvideo','-pix_fmt','rgba','pipe:1'],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL)
 try:
  for i,f in enumerate(frames):
   b=dec.stdout.read(N);assert b==f,(i,len(b));h.update(b)
  assert not dec.stdout.read(1) and dec.wait(timeout=20)==0
 finally:
  if dec.poll() is None:dec.kill();dec.wait(timeout=5)
 probe=json.loads(subprocess.check_output([FP,'-v','error','-show_streams','-show_frames','-show_entries','stream=codec_type,width,height,codec_name:frame=best_effort_timestamp_time','-of','json',str(file)],timeout=20));stream=probe['streams'];pts=[float(f['best_effort_timestamp_time']) for f in probe['frames']];err=max(abs(v-i/30)*1000 for i,v in enumerate(pts));assert len(pts)==len(frames) and err<=1.001 and len(stream)==1 and stream[0]['codec_type']=='video' and stream[0]['codec_name']=='ffv1' and (stream[0]['width'],stream[0]['height'])==(W,H)
 return {'encoded_sha256':sha(file.read_bytes()),'decoded_sha256':h.hexdigest(),'frames':len(frames),'max_pts_error_ms':err,'bytes':file.stat().st_size,'independent_decode_ms':(time.perf_counter()-start)*1000}
try:
 q=queue.Queue();threading.Thread(target=lambda:q.put(p.stdout.readline()),daemon=True).start();url=q.get(timeout=10).strip();u=urlsplit(url);assert u.hostname=='127.0.0.1';headers={'Origin':f'http://{u.netloc}','Content-Type':'application/json','X-Cueframe':'1'}
 with sync_playwright() as pw:
  br=pw.chromium.launch(executable_path=os.environ['CHROMIUM_EXECUTABLE'],headless=True,args=['--no-sandbox'] if os.name!='nt' else []);page=br.new_page(viewport={'width':1440,'height':1000},accept_downloads=True);errors=[];requests=[];page.on('pageerror',lambda e:errors.append(str(e)));page.on('request',lambda r:requests.append(r.url));page.goto(url)
  def ready():expect(page.locator('#status')).to_have_text(re.compile('Scene 1.*Blood'),timeout=15000)
  def state():return page.request.get(url+'fixture-status').json()
  def completed(j):
   deadline=time.monotonic()+30
   while time.monotonic()<deadline:
    s=state()
    if s['job']==j and s['state']=='complete':return s
    if s['job']==j and s['state'] in ['cancelled','failed']:raise AssertionError(s)
    time.sleep(.05)
   raise AssertionError('motion job not complete')
  def import_(w):page.locator('#viewProject').click();page.locator('#project').fill(json.dumps(w,separators=(',',':')));page.locator('#renderProject').click();ready();page.locator('#viewStudio').click()
  def job(j,g,steps,confirm=True,extra=None,hdr=None):return page.request.post(url+'fixture-transition-start',data=json.dumps({'expected_job':j,'expected_program':g,'steps':steps,'confirm_local':confirm,**(extra or {})},separators=(',',':')),headers={**headers,**(hdr or {})})
  def download(name):
   with page.expect_download(timeout=20000) as d:page.locator('#fixtureDownload').click()
   f=D/name;d.value.save_as(f);return f
  ready();page.locator('#viewOutput').click();gate('before committed high fade export disabled and refused',page.locator('#transitionExport').is_disabled() and job(0,1,15).status==400);one=workspace('Studio',[23,44,61,255]);two=workspace('Live now',[102,51,33,255],400,2);a=expect_frame(one);b=expect_frame(two);frames=transition(a,b,15);digest=sha(b''.join(frames));import_(one);page.locator('#hdMode').click();expect(page.locator('#frameHD')).to_be_visible(timeout=15000);page.locator('#take').click();expect(page.locator('#programStatus')).to_have_text(re.compile('Take 1.*Blood'));expect(page.locator('#programHD')).to_be_visible(timeout=15000);import_(two);expect(page.locator('#frameHD')).to_be_visible(timeout=15000);expect(page.locator('#fadeTake')).to_be_enabled();page.evaluate("""()=>{const f=window.fetch;window.fetch=async(...a)=>{let r=await f(...a);if(r.ok&&r.url.endsWith('/fade-prepare-hd')){const bytes=await r.clone().arrayBuffer();const digest=await crypto.subtle.digest('SHA-256',bytes);window.preparedMotionDigest=Array.from(new Uint8Array(digest),x=>x.toString(16).padStart(2,'0')).join('')}return r}}""");page.locator('#fadeSteps').select_option('15');page.locator('#fadeTake').click();expect(page.locator('#programStatus')).to_have_text(re.compile('Fade committed.*2'),timeout=15000);gate('actual browser prepared motion full native bytes equal independent 16-frame oracle',page.evaluate('window.preparedMotionDigest')==digest);page.locator('#viewOutput').click();expect(page.locator('#transitionExportStatus')).to_have_text(re.compile('Program 2.*16 frames'));gate('separate local motion confirmation required',page.locator('#transitionExport').is_disabled() and job(0,2,15,False).status==400);gate('wrong generation/steps/external fields/Origin refused',job(0,1,15).status==400 and job(0,2,6).status==400 and job(0,2,15,extra={'path':'bad'}).status==400 and job(0,2,15,hdr={'Origin':'http://invalid.local'}).status==404);pending=page.request.post(url+'fade-prepare-hd',data=json.dumps(one,separators=(',',':')),headers={**headers,'X-Cueframe-Program':'2','X-Cueframe-Fade-Steps':'6'});assert pending.ok;ticket_id=int(pending.headers['x-cueframe-fade-ticket']);gate('pending next fade refuses even prior current committed export',not state()['transition_export_available'] and job(0,2,15).status==400);assert page.request.post(url+'fade-cancel',data=json.dumps({'ticket':ticket_id,'expected_program':2},separators=(',',':')),headers=headers).ok;page.locator('#transitionConfirm').check();expect(page.locator('#transitionExport')).to_be_enabled();page.locator('#transitionExport').click();expect(page.locator('#fixtureBadge')).to_have_text(re.compile('running'),timeout=15000);gate('actual motion export owns native sequence and separate job',state()['job']==1 and job(1,2,15).status==400)
  # A later cut must not change the already-owned motion sequence. It may
  # complete quickly: generation invalidation and output parity are the gate.
  page.locator('#viewStudio').click();import_(one);page.locator('#take').click();expect(page.locator('#programStatus')).to_have_text(re.compile('Take 3.*Blood'));page.locator('#viewOutput').click();s=completed(1);expect(page.locator('#fixtureDownload')).to_be_visible(timeout=15000);gate('completed receipt matches original committed fade despite new Program',s['receipt']['scope']=='frozen_native_transition_clip' and s['receipt']['program_generation']==2 and s['receipt']['transition_steps']==15 and s['receipt']['frames']==16 and s['receipt']['verified_decoded_pixels']==True and not s['transition_export_available']);f=download('actual-native-high-transition.mkv');proof=verify(f,frames);gate('all 16 decoded moving frames exactly original prepared bytes and PTS',proof['decoded_sha256']==digest and proof['encoded_sha256']==s['receipt']['sha256']);proof['native_elapsed_ms']=s['receipt']['elapsed_ms'];gate('cut invalidates old export permission',page.locator('#transitionExport').is_disabled() and job(1,2,15).status==400)
  page.locator('#reviewLoad').click();expect(page.locator('#reviewPanel')).to_be_visible(timeout=15000);review=page.request.get(url+'fixture-review/1',headers=headers);raw=subprocess.check_output([FF,'-v','error','-i',str(f),'-map','0:v:0','-an','-sn','-dn','-vf','scale=128:72:flags=neighbor','-fps_mode','passthrough','-pix_fmt','rgba','-f','rawvideo','-'],timeout=20);gate('actual motion clip review exact 16 downsampled original frames',review.ok and review.body()==raw and len(raw)==16*128*72*4);page.locator('#reviewScrub').fill('8');page.get_by_label('Actual completed recording preview').screenshot(path=D/'actual-motion-review.png');page.locator('#excerptStart').fill('4');page.locator('#excerptEnd').fill('8');page.locator('#excerptConfirm').check()
  with page.expect_download(timeout=30000) as d:page.locator('#excerptExport').click()
  clip=D/'actual-native-motion-excerpt.mkv';d.value.save_as(clip);excerpt=verify(clip,frames[3:8]);gate('actual selected five moving 640 frames exact original preserved',sha(f.read_bytes())==proof['encoded_sha256']);page.locator('#viewStudio').click();import_(two);expect(page.locator('#fadeTake')).to_be_enabled();page.locator('#fadeSteps').select_option('30');page.locator('#fadeTake').click();expect(page.locator('#programStatus')).to_have_text(re.compile('Fade committed.*4'),timeout=15000);page.locator('#viewOutput').click();expect(page.locator('#transitionExportStatus')).to_have_text(re.compile('Program 4.*31 frames'));page.locator('#transitionConfirm').check();page.locator('#transitionExport').click();expect(page.locator('#fixtureBadge')).to_have_text(re.compile('running'),timeout=15000);page.locator('#fixtureCancel').click();expect(page.locator('#fixtureBadge')).to_have_text(re.compile('cancelled'),timeout=30000);gate('actual motion clip cancellation has no final download',state()['job']==2 and state()['state']=='cancelled' and page.request.get(url+'fixture-download/2').status==404);page.locator('#fixtureClose').click();expect(page.locator('#fixtureBadge')).to_have_text('Not enabled');gate('explicit private cleanup preserves both actual downloads',not list(temp.iterdir()) and f.is_file() and clip.is_file());gate('only own local requests/no JS errors',not errors and all(x.startswith(url) or x.startswith('blob:http://127.0.0.1:') for x in requests));br.close()
 (D/'motion-clip.json').write_text(json.dumps({'passed':len(checks),'checks':checks,'prepared_motion_sha256':digest,'record':proof,'excerpt':excerpt,'scope':'actual committed native 640 motion clip, independent exact decoded sequence/PTS; not live/capture/windows'},indent=2));print(len(checks),'PASS')
finally:
 if p.poll() is None:p.terminate()
 try:p.wait(timeout=10)
 except subprocess.TimeoutExpired:p.kill();p.wait(timeout=5)
