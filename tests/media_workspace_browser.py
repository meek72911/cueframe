#!/usr/bin/env python3
"""Actual local 320x180 PNG/JPEG source, portable compact media, exact native high and frozen recording."""
import base64,hashlib,io,json,math,os,pathlib,queue,re,struct,subprocess,sys,threading,time,zlib
from PIL import Image,ImageDraw
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
from scaled_preview_native import composite,W,H
from workspace_sans_native import oracle
R=pathlib.Path(__file__).resolve().parents[1];B=pathlib.Path(sys.argv[1]).resolve();D=pathlib.Path(sys.argv[2]).resolve();D.mkdir(parents=True,exist_ok=True);HOST=R/('target/release/cueframe.exe' if os.name=='nt' else 'target/release/cueframe');FF=os.environ.get('FFMPEG_EXECUTABLE','/usr/bin/ffmpeg');temp=D/'owned-temp';temp.mkdir();env=os.environ.copy();env.update(TMPDIR=str(temp),TEMP=str(temp),TMP=str(temp));p=subprocess.Popen([str(HOST),'blood-preview',str(B),'--headless','--fixture-ffmpeg',FF],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,stdin=subprocess.DEVNULL,text=True,env=env);checks=[];N=W*H*4

def gate(label,ok):assert ok,label;checks.append(label)
def sha(v):return hashlib.sha256(v).hexdigest()
def art(color):
 # Original deterministic synthetic art fixture, not an external photograph.
 img=Image.new('RGB',(320,180));d=img.load()
 for y in range(180):
  for x in range(320):
   wave=math.sin(x*.042+y*.06)+math.cos(y*.07-x*.025);r=math.hypot(x-160,y-90);d[x,y]=tuple(max(0,min(255,int(v+22*wave+40*(1-r/220)))) for v in color)
 draw=ImageDraw.Draw(img);draw.ellipse((95,22,225,152),outline=(215,222,209),width=2);draw.ellipse((117,44,203,130),outline=(215,222,209),width=1)
 for i in range(16):draw.line((20+i*18,163,22+i*18,155),fill=(190,210,203),width=1)
 draw.rectangle((16,15,64,42),fill=(225,211,169));draw.line((18,18,62,39),fill=(45,59,64),width=2);return img

def high_expected(w):
 asset=w['assets'][0];raw=base64.b64decode(asset['rgba_b64'],validate=True);project=w['import']['project'];layer=next(l for l in project['layers'] if l['source']==100 and l['scene']==project['preview']);target=composite(raw,asset['size']['width'],asset['size']['height'],bytearray(N),layer['rect'])
 if w['texts']:
  t=w['texts'][0];glyph=oracle(''.join(map(chr,t['codes'])),t['font_size'],t['weight'],t['width'],t['alignment'],t['rgba'],5);r=next(l['rect'] for l in project['layers'] if l['source']==101 and l['scene']==project['preview']);target=composite(glyph,t['width']*5,33*5,target,r)
 return bytes(target)
try:
 q=queue.Queue();threading.Thread(target=lambda:q.put(p.stdout.readline()),daemon=True).start();url=q.get(timeout=10).strip();u=urlsplit(url);assert u.hostname=='127.0.0.1';headers={'Origin':f'http://{u.netloc}','Content-Type':'application/json','X-Cueframe':'1'}
 with sync_playwright() as pw:
  br=pw.chromium.launch(executable_path=os.environ['CHROMIUM_EXECUTABLE'],headless=True,args=['--no-sandbox'] if os.name!='nt' else []);page=br.new_page(viewport={'width':1440,'height':1000},accept_downloads=True);requests=[];errors=[];page.on('request',lambda r:requests.append(r.url));page.on('pageerror',lambda e:errors.append(str(e)));page.goto(url)
  def ready(n=3):expect(page.locator('#status')).to_have_text(re.compile(f'Scene {n}.*Blood'),timeout=20000)
  def cap():return json.loads(page.locator('#project').input_value())
  def ch(id):return page.locator('#'+id).evaluate("""async e=>{let a=e.getContext('2d').getImageData(0,0,e.width,e.height).data;const h=await crypto.subtle.digest('SHA-256',a);return Array.from(new Uint8Array(h),x=>x.toString(16).padStart(2,'0')).join('')}""")
  def rawhd(obj,gen=None):
   r=page.request.get(url+f'program-hd/{gen}',headers=headers) if gen else page.request.post(url+'render-hd',data=json.dumps(obj,separators=(',',':')),headers=headers);assert r.ok,(r.status,r.text() if not r.ok else '');raw=r.body();assert len(raw)==N+18;return raw[18:]
  ready(1);page.locator('#addScene').click();ready();gate('default high photo picker available',page.locator('#assetQuality').input_value()=='high');page.locator('#assetSampling').select_option('nearest');png=art((24,70,89));file=D/'actual-source.png';png.save(file);raw=png.convert('RGBA').tobytes();page.locator('#assetInput').set_input_files(str(file));expect(page.locator('#assetInfo')).to_have_text(re.compile('320 × 180'));ready();w=cap();stored=base64.b64decode(w['assets'][0]['rgba_b64'],validate=True);gate('actual PNG retains all230400 RGBA bytes in v4 compact canonical source',w['workspace_version']==4 and stored==raw and w['text_mode']=='none' and len(w['assets'][0]['rgba_b64'])==307200)
  page.locator('#sourceChoice').select_option('100');page.locator('#addLayer').click();ready();w=cap();layer=next(l for l in w['import']['project']['layers'] if l['source']==100);gate('default actual photo layer respects natural 16:9 aspect',layer['rect']['width']==114 and layer['rect']['height']==64);old=high_expected(w);page.locator('#hdMode').click();expect(page.locator('#frameHD')).to_be_visible(timeout=20000);gate('actual high native PNG pixels match independent full-size source geometry',rawhd(w)==old and ch('frameHD')==sha(old));page.locator('#take').click();expect(page.locator('#programStatus')).to_have_text(re.compile('Take 1.*Blood'));expect(page.locator('#programHD')).to_be_visible(timeout=20000);gate('actual high frozen PNG Program exact',rawhd(w,1)==old and ch('programHD')==sha(old));page.locator('#viewProject').click()
  with page.expect_download(timeout=15000) as d:page.locator('#saveProjectFile').click()
  save=D/'media-v4-workspace.json';d.value.save_as(save);gate('actual large portable v4 saved exact and bounded',json.loads(save.read_bytes())==w and 300000<save.stat().st_size<=393216);page.locator('#viewStudio').click();page.evaluate('window.scrollTo(0,0)');page.screenshot(path=D/'actual-high-photo-png.png')
  jpeg=art((96,46,52));jf=D/'actual-source.jpg';jpeg.save(jf,quality=94,subsampling=0);page.locator('#assetInput').set_input_files(str(jf));page.wait_for_function("old=>{try{return JSON.parse(document.getElementById('project').value).assets[0].rgba_b64!==old}catch(_){return false}}",arg=w['assets'][0]['rgba_b64'],timeout=20000);ready();expect(page.locator('#assetInfo')).to_have_text(re.compile('Compact RGBA'));expect(page.locator('#frameHD')).to_be_visible(timeout=20000);w2=cap();jraw=base64.b64decode(w2['assets'][0]['rgba_b64'],validate=True);pil=Image.open(jf).convert('RGBA').tobytes();mae=sum(abs(a-b) for a,b in zip(jraw,pil))/len(pil);gate('actual local JPEG decode retained high source and close independent decoder agreement',len(jraw)==230400 and jraw!=raw and mae<2);new=high_expected(w2);gate('native actual JPEG source pixels exact and prior Program frozen',rawhd(w2)==new and ch('frameHD')==sha(new) and rawhd(w2,1)==old and ch('programHD')==sha(old));
  # A native high recording of the previous PNG uses frozen large portable payload, not current JPEG.
  page.locator('#viewOutput').click();page.locator('#fixtureProfile').select_option('program_still_640');page.locator('#fixtureConfirm').check();page.locator('#fixtureStart').click();expect(page.locator('#fixtureDownload')).to_be_visible(timeout=30000)
  with page.expect_download(timeout=15000) as d:page.locator('#fixtureDownload').click()
  clip=D/'actual-frozen-high-photo.mkv';d.value.save_as(clip);dec=subprocess.Popen([FF,'-v','error','-i',str(clip),'-map','0:v:0','-an','-fps_mode','passthrough','-f','rawvideo','-pix_fmt','rgba','pipe:1'],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL);digest=hashlib.sha256()
  try:
   for i in range(30):
    f=dec.stdout.read(N);assert f==old,(i,len(f));digest.update(f)
   assert not dec.stdout.read(1) and dec.wait(timeout=20)==0
  finally:
   if dec.poll() is None:dec.kill();dec.wait(timeout=5)
  gate('actual frozen PNG high recording all30 decoded exact after JPEG edit',digest.hexdigest()==sha(old*30));page.locator('#fixtureClose').click();expect(page.locator('#fixtureBadge')).to_have_text('Not enabled');gate('private cleanup retains downloaded high photo recording',not list(temp.iterdir()) and clip.is_file())
  page.locator('#viewStudio').click();page.locator('#textInput').fill('Live now');page.locator('#textSize').fill('16');page.locator('#textColor').fill('#ffffff');page.locator('#applyText').click();expect(page.locator('#textInfo')).to_have_text(re.compile('Cueframe Sans'));ready();page.locator('#sourceChoice').select_option('101');page.locator('#addLayer').click();ready();expect(page.locator('#frameHD')).to_be_visible(timeout=20000);mixed=cap();combined=high_expected(mixed);gate('v4 high photo and native outline actual painter composition exact',mixed['text_mode']=='sans' and rawhd(mixed)==combined and ch('programHD')==sha(old));page.evaluate('window.scrollTo(0,0)');page.screenshot(path=D/'actual-high-photo-text.png');
  page.locator('#assetInput').set_input_files({'name':'bad.jpg','mimeType':'image/jpeg','buffer':b'\xff\xd8'+b'x'*30});expect(page.locator('#error')).to_have_text(re.compile('JPEG'));gate('invalid JPEG refusal leaves current accepted media and Program intact',cap()==mixed and ch('programHD')==sha(old));page.locator('#viewProject').click();bad=json.dumps(w).replace('"rgba_b64":','"rgba_b64":"AAAA","rgba_b64":',1);page.locator('#project').fill(bad);page.locator('#renderProject').click();expect(page.locator('#error')).to_have_text(re.compile('Blood rejected'));gate('raw duplicate compact asset rejected, frozen Program intact',ch('programHD')==sha(old) and page.locator('#saveProjectFile').is_disabled());page.locator('#projectFile').set_input_files(str(save));ready();expect(page.locator('#frameHD')).to_be_visible(timeout=20000);gate('actual large v4 portable reopen exact original source and native pixels',cap()==w and ch('frameHD')==sha(old));page.locator('#project').fill(json.dumps(mixed,separators=(',',':')));page.locator('#renderProject').click();ready();page.locator('#viewStudio').click();expect(page.locator('#frameHD')).to_be_visible(timeout=20000);expect(page.locator('#fadeTake')).to_be_enabled();page.locator('#fadeSteps').select_option('6');page.locator('#fadeTake').click();expect(page.locator('#programStatus')).to_have_text(re.compile('Fade committed.*2'),timeout=20000);gate('actual large v4 high fade commit exact mixed native photo and text',rawhd(mixed,2)==combined);page.set_viewport_size({'width':390,'height':844});gate('actual high source mobile no overflow',page.evaluate('document.documentElement.scrollWidth<=innerWidth'));page.screenshot(path=D/'actual-high-photo-mobile.png',full_page=True);gate('no external requests or script errors',not errors and all(x.startswith(url) or x.startswith('blob:http://127.0.0.1:') for x in requests));br.close()
 (D/'media-browser.json').write_text(json.dumps({'passed':len(checks),'checks':checks,'png_rgba_sha256':sha(raw),'jpeg_rgba_sha256':sha(jraw),'jpeg_PIL_mean_absolute_error':mae,'portable_bytes':save.stat().st_size,'native_png_sha256':sha(old),'native_jpeg_sha256':sha(new),'native_mixed_sha256':sha(combined),'decoded_recording_sha256':digest.hexdigest(),'scope':'actual selected synthetic PNG/JPEG high source, exact native 640 render and portable immutable recording. No external image/cloud/live/windows'},indent=2));print(len(checks),'PASS')
finally:
 if p.poll() is None:p.terminate()
 try:p.wait(timeout=10)
 except subprocess.TimeoutExpired:p.kill();p.wait(timeout=5)
