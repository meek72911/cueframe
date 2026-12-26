#!/usr/bin/env python3
"""Actual native high photo sampling mode switch, portable/frozen exactness, no host fallback."""
import base64,hashlib,json,math,os,pathlib,queue,re,subprocess,sys,threading
from PIL import Image,ImageDraw
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
from scaled_preview_native import composite,W,H
from media_linear_native import linear
R=pathlib.Path(__file__).resolve().parents[1];B=pathlib.Path(sys.argv[1]).resolve();D=pathlib.Path(sys.argv[2]).resolve();D.mkdir(parents=True,exist_ok=True);HOST=R/('target/release/cueframe.exe' if os.name=='nt' else 'target/release/cueframe');FF=os.environ.get('FFMPEG_EXECUTABLE','/usr/bin/ffmpeg');temp=D/'owned-temp';temp.mkdir();env=os.environ.copy();env.update(TMPDIR=str(temp),TEMP=str(temp),TMP=str(temp));p=subprocess.Popen([str(HOST),'blood-preview',str(B),'--headless','--fixture-ffmpeg',FF],env=env,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,stdin=subprocess.DEVNULL,text=True);checks=[];N=W*H*4

def gate(label,ok):assert ok,label;checks.append(label)
def sha(v):return hashlib.sha256(v).hexdigest()
def art():
 # Deliberately small original local source to expose real sample differences.
 img=Image.new('RGB',(80,45));d=img.load()
 for y in range(45):
  for x in range(80):
   z=math.sin(x*.09+y*.13);r=math.hypot(x-40,y-22);d[x,y]=(int(18+12*z+15*(1-r/60)),int(45+12*z+25*(1-r/60)),int(68+16*z+25*(1-r/60)))
 draw=ImageDraw.Draw(img);draw.ellipse((25,6,55,36),fill=(226,191,122));draw.ellipse((32,13,48,29),fill=(28,64,84));draw.line((13,36,64,8),fill=(231,228,200),width=1);draw.rectangle((5,6,17,14),fill=(152,182,180));return img

def expected(w,mode):
 a=w['assets'][0];src=base64.b64decode(a['rgba_b64'],validate=True);r=next(l['rect'] for l in w['import']['project']['layers'] if l['source']==100 and l['scene']==w['import']['project']['preview']);return linear(src,a['size']['width'],a['size']['height'],r,5) if mode=='linear' else bytes(composite(src,a['size']['width'],a['size']['height'],bytearray(N),r))
try:
 q=queue.Queue();threading.Thread(target=lambda:q.put(p.stdout.readline()),daemon=True).start();url=q.get(timeout=10).strip();u=urlsplit(url);assert u.hostname=='127.0.0.1';headers={'Origin':f'http://{u.netloc}','Content-Type':'application/json','X-Cueframe':'1'}
 with sync_playwright() as pw:
  br=pw.chromium.launch(executable_path=os.environ['CHROMIUM_EXECUTABLE'],headless=True,args=['--no-sandbox'] if os.name!='nt' else []);page=br.new_page(viewport={'width':1440,'height':1000},accept_downloads=True);errors=[];requests=[];page.on('pageerror',lambda e:errors.append(str(e)));page.on('request',lambda r:requests.append(r.url));page.goto(url)
  def ready(n=3):expect(page.locator('#status')).to_have_text(re.compile(f'Scene {n}.*Blood'),timeout=20000)
  def cap():return json.loads(page.locator('#project').input_value())
  def ch(id):return page.locator('#'+id).evaluate("""async e=>{const a=e.getContext('2d').getImageData(0,0,e.width,e.height).data;return Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',a)),x=>x.toString(16).padStart(2,'0')).join('')}""")
  def rawhd(w,gen=None):
   r=page.request.get(url+f'program-hd/{gen}',headers=headers) if gen else page.request.post(url+'render-hd',data=json.dumps(w,separators=(',',':')),headers=headers);assert r.ok and len(r.body())==N+18;return r.body()[18:]
  ready(1);page.locator('#addScene').click();ready();gate('new high assets explicitly default smooth native sampling',page.locator('#assetQuality').input_value()=='high' and page.locator('#assetSampling').input_value()=='linear');img=art();source=D/'synthetic-resampling-source.png';img.save(source);raw=img.convert('RGBA').tobytes();page.locator('#assetInput').set_input_files(str(source));expect(page.locator('#assetInfo')).to_have_text(re.compile('80 × 45.*smooth linear'));ready();w=cap();gate('actual high source compact RGBA unchanged, explicit linear typed',base64.b64decode(w['assets'][0]['rgba_b64'])==raw and w['assets'][0]['sampling']=='linear');page.locator('#sourceChoice').select_option('100');page.locator('#addLayer').click();ready();w=cap();smooth=expected(w,'linear');sharp=expected(w,'nearest');gate('independent exact nearest vs smooth visibly different samples',smooth!=sharp and sum(x!=y for x,y in zip(smooth,sharp))>10000);page.locator('#hdMode').click();expect(page.locator('#frameHD')).to_be_visible(timeout=20000);gate('actual native smooth pixels exact independent, not browser scaled nearest',rawhd(w)==smooth and ch('frameHD')==sha(smooth));page.locator('#take').click();expect(page.locator('#programStatus')).to_have_text(re.compile('Take 1.*Blood'));expect(page.locator('#programHD')).to_be_visible(timeout=20000);gate('actual frozen current native linear Program exact',rawhd(w,1)==smooth and ch('programHD')==sha(smooth));page.locator('#viewProject').click()
  with page.expect_download(timeout=10000) as d:page.locator('#saveProjectFile').click()
  portable=D/'linear-photo-workspace.json';d.value.save_as(portable);gate('portable exact current linear sampler saved',json.loads(portable.read_bytes())==w);page.locator('#viewStudio').click();page.locator('#assetSampling').select_option('nearest');expect(page.locator('#assetInfo')).to_have_text(re.compile('pixel sharp'));ready();expect(page.locator('#frameHD')).to_be_visible(timeout=20000);other=cap();gate('actual explicit nearest mode same source bytes and native exact',other['assets'][0]['rgba_b64']==w['assets'][0]['rgba_b64'] and other['assets'][0]['sampling']=='nearest' and rawhd(other)==sharp and ch('frameHD')==sha(sharp));gate('native prior smooth Program frozen while nearest preview shown',ch('programHD')==sha(smooth) and rawhd(w,1)==smooth);page.evaluate('window.scrollTo(0,0)');page.screenshot(path=D/'actual-native-nearest-vs-linear.png')
  Image.frombytes('RGBA',(W,H),smooth).save(D/'linear-native-frame.png');Image.frombytes('RGBA',(W,H),sharp).save(D/'nearest-native-frame.png')
  page.locator('#viewOutput').click();page.locator('#fixtureProfile').select_option('program_still_640');page.locator('#fixtureConfirm').check();page.locator('#fixtureStart').click();expect(page.locator('#fixtureDownload')).to_be_visible(timeout=30000)
  with page.expect_download(timeout=15000) as d:page.locator('#fixtureDownload').click()
  clip=D/'frozen-linear-30.mkv';d.value.save_as(clip);dec=subprocess.Popen([FF,'-v','error','-i',str(clip),'-map','0:v:0','-an','-fps_mode','passthrough','-f','rawvideo','-pix_fmt','rgba','pipe:1'],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL);digest=hashlib.sha256()
  try:
   for i in range(30):
    f=dec.stdout.read(N);assert f==smooth,(i,len(f));digest.update(f)
   assert not dec.stdout.read(1) and dec.wait(timeout=20)==0
  finally:
   if dec.poll() is None:dec.kill();dec.wait(timeout=5)
  gate('all30 actual frozen linear FFV1 recording frames independently exact after nearest edit',digest.hexdigest()==sha(smooth*30));page.locator('#fixtureClose').click();expect(page.locator('#fixtureBadge')).to_have_text('Not enabled');gate('owned cleanup retains exported clip',not list(temp.iterdir()) and clip.is_file())
  page.locator('#viewProject').click();bad=json.dumps(w).replace('"sampling": "linear"','"sampling": "bad"');page.locator('#project').fill(bad);page.locator('#renderProject').click();expect(page.locator('#error')).to_have_text(re.compile('Blood rejected'));gate('invalid sampler no silent fallback preserves accepted/native Program',ch('frameHD')==sha(sharp) and ch('programHD')==sha(smooth));page.locator('#projectFile').set_input_files(str(portable));ready();expect(page.locator('#frameHD')).to_be_visible(timeout=20000);gate('actual portable exact linear reopened restoring same native frame',cap()==w and ch('frameHD')==sha(smooth));page.locator('#viewStudio').click();expect(page.locator('#assetSampling')).to_have_value('linear');page.set_viewport_size({'width':390,'height':844});gate('mobile no horizontal overflow',page.evaluate('document.documentElement.scrollWidth<=innerWidth'));page.screenshot(path=D/'actual-native-linear-mobile.png',full_page=True);gate('own local requests/no JS errors',not errors and all(x.startswith(url) or x.startswith('blob:http://127.0.0.1:') for x in requests));br.close()
 (D/'media-linear-browser.json').write_text(json.dumps({'passed':len(checks),'checks':checks,'smooth_sha256':sha(smooth),'nearest_sha256':sha(sharp),'different_bytes':sum(a!=b for a,b in zip(smooth,sharp)),'source_sha256':sha(raw),'decoded_recording_sha256':digest.hexdigest(),'scope':'actual local high native Q16 premultiplied photo filter, source unchanged; both actual preview and frozen Program; no external/capture/windows'},indent=2));print(len(checks),'PASS')
finally:
 if p.poll() is None:p.terminate()
 try:p.wait(timeout=10)
 except subprocess.TimeoutExpired:p.kill();p.wait(timeout=5)
