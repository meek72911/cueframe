#!/usr/bin/env python3
"""Actual high native fade UI, exact frames, cancellation and atomic generation commit."""
import hashlib,json,os,pathlib,queue,re,subprocess,sys,threading,time,copy
from functools import lru_cache
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
from workspace_sans_native import oracle
from scaled_preview_native import composite,W,H,rect
R=pathlib.Path(__file__).resolve().parents[1];B=pathlib.Path(sys.argv[1]).resolve();D=pathlib.Path(sys.argv[2]).resolve();D.mkdir(parents=True,exist_ok=True);HOST=R/('target/release/cueframe.exe' if os.name=='nt' else 'target/release/cueframe');p=subprocess.Popen([str(HOST),'blood-preview',str(B),'--headless'],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,stdin=subprocess.DEVNULL,text=True);checks=[];N=W*H*4

def gate(label,ok):assert ok,label;checks.append(label)
def sha(v):return hashlib.sha256(v).hexdigest()
def workspace(label,bg,weight=700,align=1):
 project={'schema_version':1,'scenes':[1],'sources':[{'id':100,'source_kind':'image','gain_centidb':0,'muted':False},{'id':101,'source_kind':'text','gain_centidb':0,'muted':False}],'layers':[{'id':1,'scene':1,'source':100,'order':1,'rect':rect(0,0,128,72),'visible':True},{'id':2,'scene':1,'source':101,'order':2,'rect':rect(16,20,96,33),'visible':True}],'preview':1};return {'workspace_version':3,'import':{'expected_revision':0,'project':project},'assets':[{'id':100,'size':{'width':1,'height':1},'rgba':bg}],'texts':[{'id':101,'codes':list(map(ord,label)),'font_size':18,'weight':weight,'width':96,'alignment':align,'rgba':[255,255,255,255]}]}
def expect_frame(w):
 t=w['texts'][0];glyph=oracle(''.join(map(chr,t['codes'])),t['font_size'],t['weight'],t['width'],t['alignment'],t['rgba'],5);return bytes(composite(glyph,t['width']*5,33*5,bytearray(bytes(w['assets'][0]['rgba'])*(W*H)),w['import']['project']['layers'][1]['rect']))
def frames_hash(a,b,steps,raw=None):
 # All actual UI fixture pixels opaque. Independent integer premultiplied blend.
 pairs=[(a[k:k+4],b[k:k+4]) for k in range(0,N,4)];unique=set(pairs);assert all(x[0][3]==255 and x[1][3]==255 for x in unique);hashes=[]
 for i in range(steps+1):
  t=i*1000//steps;u=1000-t;lut={p:bytes([(p[0][j]*u+p[1][j]*t+500)//1000 for j in range(3)]+[255]) for p in unique};f=b''.join(lut[p] for p in pairs);assert len(f)==N
  if raw is not None:assert raw[i*N:(i+1)*N]==f,(steps,i)
  hashes.append(sha(f))
 return hashes
try:
 q=queue.Queue();threading.Thread(target=lambda:q.put(p.stdout.readline()),daemon=True).start();url=q.get(timeout=10).strip();u=urlsplit(url);assert u.hostname=='127.0.0.1';headers={'Origin':f'http://{u.netloc}','Content-Type':'application/json','X-Cueframe':'1'}
 with sync_playwright() as pw:
  br=pw.chromium.launch(executable_path=os.environ['CHROMIUM_EXECUTABLE'],headless=True,args=['--no-sandbox'] if os.name!='nt' else []);page=br.new_page(viewport={'width':1440,'height':1000});errors=[];requests=[];page.on('pageerror',lambda e:errors.append(str(e)));page.on('request',lambda r:requests.append(r.url));page.goto(url)
  def ready():expect(page.locator('#status')).to_have_text(re.compile('Scene 1.*Blood'),timeout=15000)
  def ch(id):return page.locator('#'+id).evaluate("""async e=>{const a=e.getContext('2d').getImageData(0,0,e.width,e.height).data;const h=await crypto.subtle.digest('SHA-256',a);return Array.from(new Uint8Array(h),x=>x.toString(16).padStart(2,'0')).join('')}""")
  def import_(w):page.locator('#viewProject').click();page.locator('#project').fill(json.dumps(w,separators=(',',':')));page.locator('#renderProject').click();ready();page.locator('#viewStudio').click()
  def prep(w,gen=1,steps=6,hdr=None):return page.request.post(url+'fade-prepare-hd',data=json.dumps(w,separators=(',',':')),headers={**headers,'X-Cueframe-Program':str(gen),'X-Cueframe-Fade-Steps':str(steps),**(hdr or {})})
  def ticket(route,t,g=1):return page.request.post(url+'fade-'+route,data=json.dumps({'ticket':t,'expected_program':g},separators=(',',':')),headers=headers)
  def program(g):return page.request.get(url+f'program-hd/{g}',headers=headers)
  ready();one=workspace('Studio',[23,44,61,255]);two=workspace('Live now',[102,51,33,255],400,2);a=expect_frame(one);b=expect_frame(two);assert a!=b;import_(one);page.locator('#hdMode').click();expect(page.locator('#frameHD')).to_be_visible(timeout=15000);assert ch('frameHD')==sha(a);page.locator('#take').click();expect(page.locator('#programStatus')).to_have_text(re.compile('Take 1.*Blood'));expect(page.locator('#programHD')).to_be_visible(timeout=15000);gate('actual high frozen first Program exact',program(1).body()[18:]==a and ch('programHD')==sha(a));import_(two);expect(page.locator('#frameHD')).to_be_visible(timeout=15000);expect(page.locator('#fadeTake')).to_be_enabled();gate('actual target native pixels exact, previous Program retained',ch('frameHD')==sha(b) and ch('programHD')==sha(a));gate('cross origin stale and invalid step refused',prep(two,hdr={'Origin':'http://invalid.local'}).status==404 and prep(two,2).status==400 and prep(two,steps=31).status==400)
  r=prep(two);assert r.ok;raw=r.body();t=int(r.headers['x-cueframe-fade-ticket']);gate('actual raw high prepare header and bounded bytes',r.headers['x-cueframe-fade-width']=='640' and r.headers['x-cueframe-fade-height']=='360' and len(raw)==7*N);hashes=frames_hash(a,b,6,raw);gate('all seven actual high server fade frames independent exact',len(hashes)==7);gate('pending high prevents second prepare/current stable view until resolved',prep(two).status==400 and program(1).status==404);gate('cancel returns unchanged original Program, stale finish refused',ticket('cancel',t).status==200 and ticket('finish',t).status==400 and program(1).body()[18:]==a)
  # Actual browser playback of native frames, no browser interpolation.
  mid=frames_hash(a,b,30);page.locator('#fadeSteps').select_option('30');page.locator('#fadeTake').click();expect(page.locator('#programStatus')).to_have_text(re.compile('Native fade [1-9][0-9]?/30'),timeout=15000);middle=ch('programHD');gate('actual high intermediate canvas is one of exact independent native frames',middle in mid[1:-1]);page.screenshot(path=D/'actual-high-fade-intermediate.png');page.locator('#fadeCancel').click();expect(page.locator('#programStatus')).to_have_text(re.compile('Fade cancelled'),timeout=15000);gate('actual high cancellation restores exact previous native pixels and generation',ch('programHD')==sha(a) and program(1).body()[18:]==a)
  page.locator('#fadeSteps').select_option('6');page.locator('#fadeTake').click();expect(page.locator('#programStatus')).to_have_text(re.compile('Fade committed'),timeout=15000);gate('actual high commit exact new frozen Program and stale old refused',ch('programHD')==sha(b) and program(2).body()[18:]==b and program(1).status==404);page.screenshot(path=D/'actual-high-fade-committed.png')
  # Reduced motion is still the exact native endpoint, not CSS transition.
  page.emulate_media(reduced_motion='reduce');import_(one);expect(page.locator('#frameHD')).to_be_visible(timeout=15000);expect(page.locator('#fadeTake')).to_be_enabled();page.locator('#fadeTake').click();expect(page.locator('#programStatus')).to_have_text(re.compile('Fade committed'),timeout=15000);gate('actual reduced motion high native endpoint and generation',ch('programHD')==sha(a) and program(3).body()[18:]==a)
  page.locator('#hdMode').click();gate('reference mode restored without changing native high frozen Program',page.locator('#program').is_visible() and program(3).body()[18:]==a);page.set_viewport_size({'width':390,'height':844});gate('mobile no overflow',page.evaluate('document.documentElement.scrollWidth<=innerWidth'));gate('local-only no JS errors',not errors and all(r.startswith(url) for r in requests));br.close()
 (D/'scaled-transition-browser.json').write_text(json.dumps({'passed':len(checks),'checks':checks,'from_sha256':sha(a),'to_sha256':sha(b),'native_7_frames_sha256':hashes,'displayed_middle_hash':middle,'scope':'actual high native RGBA frames, atomic local generation, reduced-motion/cancel; no physical capture, Windows or display FPS'},indent=2));print(len(checks),'PASS')
finally:
 if p.poll() is None:p.terminate()
 try:p.wait(timeout=10)
 except subprocess.TimeoutExpired:p.kill();p.wait(timeout=5)
