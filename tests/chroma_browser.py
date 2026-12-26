#!/usr/bin/env python3
"""Actual local native matte, immutable Program and portable source, synthetic only."""
import base64,copy,hashlib,json,os,pathlib,queue,re,subprocess,sys,threading
from PIL import Image,ImageDraw
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
from scaled_preview_native import composite,rect,W,H
from chroma_native import matte
from media_linear_native import linear
R=pathlib.Path(__file__).resolve().parents[1];B=pathlib.Path(sys.argv[1]).resolve();D=pathlib.Path(sys.argv[2]).resolve();D.mkdir(parents=True,exist_ok=True);HOST=R/('target/release/cueframe.exe' if os.name=='nt' else 'target/release/cueframe');FF=os.environ.get('FFMPEG_EXECUTABLE','/usr/bin/ffmpeg');temp=D/'owned-temp';temp.mkdir();env=os.environ.copy();env.update(TMPDIR=str(temp),TEMP=str(temp),TMP=str(temp));p=subprocess.Popen([str(HOST),'blood-preview',str(B),'--headless','--fixture-ffmpeg',FF],env=env,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,stdin=subprocess.DEVNULL,text=True);checks=[];N=W*H*4
def gate(label,ok):assert ok,label;checks.append(label)
def sha(v):return hashlib.sha256(v).hexdigest()
def fixture():
 # Original synthetic host silhouette on a screen. Geometry is illustrative,
 # not a real photograph, camera feed or third-party asset.
 im=Image.new('RGB',(160,90),(23,203,35));d=ImageDraw.Draw(im)
 d.rounded_rectangle((44,44,116,89),radius=20,fill=(15,39,58))
 d.ellipse((60,10,100,55),fill=(211,161,130));d.pieslice((58,7,102,45),180,355,fill=(44,22,20));d.rectangle((75,48,86,61),fill=(211,161,130));d.ellipse((69,30,73,34),fill=(20,28,30));d.ellipse((87,30,91,34),fill=(20,28,30));d.arc((75,35,87,44),0,180,fill=(90,49,50),width=2);d.polygon([(44,86),(80,60),(116,86),(115,89),(44,89)],fill=(63,105,129))
 # Exact green dominance shoulder edge to demonstrate partial matte.
 d.line((44,61,44,86),fill=(56,116,56),width=1);return im
def overlay(w,bg,key):
 a=w['assets'][0];src=base64.b64decode(a['rgba_b64'],validate=True);rr=next(l['rect'] for l in w['import']['project']['layers'] if l['source']==100 and l['scene']==w['import']['project']['preview']);fg=linear(matte(src,key) if key else src,a['size']['width'],a['size']['height'],rr,5);return bytes(composite(fg,W,H,bytearray(bg),rect(0,0,128,72)))
try:
 q=queue.Queue();threading.Thread(target=lambda:q.put(p.stdout.readline()),daemon=True).start();url=q.get(timeout=10).strip();u=urlsplit(url);assert u.hostname=='127.0.0.1';headers={'Origin':f'http://{u.netloc}','Content-Type':'application/json','X-Cueframe':'1'}
 with sync_playwright() as pw:
  br=pw.chromium.launch(executable_path=os.environ['CHROMIUM_EXECUTABLE'],headless=True,args=['--no-sandbox'] if os.name!='nt' else []);page=br.new_page(viewport={'width':1440,'height':1080},accept_downloads=True);errors=[];requests=[];page.on('pageerror',lambda e:errors.append(str(e)));page.on('request',lambda r:requests.append(r.url));page.goto(url)
  def ready(n=3):expect(page.locator('#status')).to_have_text(re.compile(f'Scene {n}.*Blood'),timeout=20000)
  def cap():return json.loads(page.locator('#project').input_value())
  def ch(id):return page.locator('#'+id).evaluate("""async e=>{let a=e.getContext('2d').getImageData(0,0,e.width,e.height).data;return Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',a)),x=>x.toString(16).padStart(2,'0')).join('')}""")
  def rawhd(w,gen=None):
   r=page.request.get(url+f'program-hd/{gen}',headers=headers) if gen else page.request.post(url+'render-hd',data=json.dumps(w,separators=(',',':')),headers=headers);assert r.ok,(r.status,r.body()[:100]);assert len(r.body())==N+18;return r.body()[18:]
  ready(1);page.locator('#addScene').click();ready();page.locator('#sourceChoice').select_option('10');page.locator('#addLayer').click();ready();back=cap();next(l for l in back['layers'] if l['source']==10 and l['scene']==3)['rect']=rect(0,0,128,72);page.locator('#viewProject').click();page.locator('#project').fill(json.dumps(back,separators=(',',':')));page.locator('#renderProject').click();ready();page.locator('#viewStudio').click();page.locator('#hdMode').click();expect(page.locator('#frameHD')).to_be_visible(timeout=20000);base=cap();bg=rawhd(base);gate('native full opaque backdrop accepted, exact canvas readback',set(bg[3::4])=={255} and ch('frameHD')==sha(bg));(D/'backdrop.rgba').write_bytes(bg)
  im=fixture();path=D/'synthetic-green-screen.png';im.save(path);src=im.convert('RGBA').tobytes();page.locator('#assetInput').set_input_files(str(path));expect(page.locator('#assetInfo')).to_have_text(re.compile('160 × 90.*smooth linear'));ready();page.locator('#sourceChoice').select_option('100');page.locator('#addLayer').click();ready();expect(page.locator('#frameHD')).to_be_visible(timeout=20000);original=cap();raw=base64.b64decode(original['assets'][0]['rgba_b64']);old=overlay(original,bg,None);gate('unchanged exact raw source and unkeyed independent full frame',raw==src and rawhd(original)==old and ch('frameHD')==sha(old));page.locator('#take').click();expect(page.locator('#programStatus')).to_have_text(re.compile('Take 1.*Blood'));expect(page.locator('#programHD')).to_be_visible(timeout=20000)
  page.locator('#chromaPanel summary').click();page.locator('#chromaApply').click();expect(page.locator('#chromaInfo')).to_have_text(re.compile('Native green key'));ready();expect(page.locator('#frameHD')).to_be_visible(timeout=20000);keyed=cap();k=keyed['assets'][0]['chroma'];expected=overlay(keyed,bg,k);gate('actual green key typed with exact original source and independent full matte composite',k=={'channel':'green','threshold':40,'softness':40,'spill_permille':1000} and keyed['assets'][0]['rgba_b64']==original['assets'][0]['rgba_b64'] and rawhd(keyed)==expected and ch('frameHD')==sha(expected));gate('prior unkeyed Program remains unchanged',rawhd(original,1)==old and ch('programHD')==sha(old) and expected!=old)
  page.evaluate('window.scrollTo(0,0)');page.screenshot(path=D/'actual-keyed-preview-vs-original-program.png',full_page=True);Image.frombytes('RGBA',(W,H),expected).save(D/'native-keyed-foreground.png')
  page.locator('#viewProject').click()
  with page.expect_download(timeout=10000) as d:page.locator('#saveProjectFile').click()
  portable=D/'keyed-workspace.json';d.value.save_as(portable);gate('portable source key persisted exact',json.loads(portable.read_bytes())==keyed);page.locator('#viewStudio').click();page.locator('#take').click();expect(page.locator('#programStatus')).to_have_text(re.compile('Take 2.*Blood'));expect(page.locator('#programHD')).to_be_visible(timeout=20000);gate('explicit current Take freezes keyed Program',rawhd(keyed,2)==expected and ch('programHD')==sha(expected));page.locator('#chromaClear').click();expect(page.locator('#chromaInfo')).to_have_text(re.compile('No key applied'));ready();expect(page.locator('#frameHD')).to_be_visible(timeout=20000);gate('clear key restores original exact while keyed Program frozen',cap()==original and rawhd(original)==old and ch('frameHD')==sha(old) and ch('programHD')==sha(expected))
  page.locator('#viewOutput').click();page.locator('#fixtureProfile').select_option('program_still_640');page.locator('#fixtureConfirm').check();page.locator('#fixtureStart').click();expect(page.locator('#fixtureDownload')).to_be_visible(timeout=30000)
  with page.expect_download(timeout=15000) as d:page.locator('#fixtureDownload').click()
  clip=D/'frozen-keyed-30.mkv';d.value.save_as(clip);dec=subprocess.Popen([FF,'-v','error','-i',str(clip),'-map','0:v:0','-an','-fps_mode','passthrough','-f','rawvideo','-pix_fmt','rgba','pipe:1'],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL);digest=hashlib.sha256()
  try:
   for i in range(30):
    f=dec.stdout.read(N);assert f==expected,(i,len(f));digest.update(f)
   assert not dec.stdout.read(1) and dec.wait(timeout=20)==0
  finally:
   if dec.poll() is None:dec.kill();dec.wait(timeout=5)
  gate('all30 actual frozen keyed decoded FFV1 frames independently exact after clear',digest.hexdigest()==sha(expected*30));page.locator('#fixtureClose').click();expect(page.locator('#fixtureBadge')).to_have_text('Not enabled');gate('owned cleanup retains downloaded clip',not list(temp.iterdir()) and clip.is_file())
  page.locator('#viewProject').click();bad=json.dumps(keyed).replace('"threshold": 40','"threshold": 0');page.locator('#project').fill(bad);page.locator('#renderProject').click();expect(page.locator('#error')).to_have_text(re.compile('Blood rejected'));gate('unknown invalid key refuses preserving both native monitors',ch('frameHD')==sha(old) and ch('programHD')==sha(expected));page.locator('#projectFile').set_input_files(str(portable));ready();expect(page.locator('#frameHD')).to_be_visible(timeout=20000);gate('actual portable reopened exact key and underlying raw source',cap()==keyed and ch('frameHD')==sha(expected));page.locator('#viewStudio').click();page.set_viewport_size({'width':390,'height':844});gate('mobile no horizontal overflow',page.evaluate('document.documentElement.scrollWidth<=innerWidth'));page.screenshot(path=D/'actual-keyed-mobile.png',full_page=True);gate('own local requests/no JS errors',not errors and all(x.startswith(url) or x.startswith('blob:http://127.0.0.1:') for x in requests));br.close()
 (D/'chroma-browser.json').write_text(json.dumps({'passed':len(checks),'checks':checks,'source_sha256':sha(src),'backdrop_sha256':sha(bg),'original_sha256':sha(old),'keyed_sha256':sha(expected),'decoded_recording_sha256':digest.hexdigest(),'scope':'actual native local synthetic still matte. No camera/live/device/Windows.'},indent=2));print(len(checks),'PASS')
finally:
 if p.poll() is None:p.terminate()
 try:p.wait(timeout=10)
 except subprocess.TimeoutExpired:p.kill();p.wait(timeout=5)
