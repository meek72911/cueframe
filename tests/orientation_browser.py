#!/usr/bin/env python3
"""Actual local native orientation, immutable Program and portable source, synthetic only."""
import base64,copy,hashlib,json,os,pathlib,queue,re,subprocess,sys,threading
from PIL import Image,ImageDraw
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
from scaled_preview_native import composite,rect,W,H
from orientation_native import expected as orientation_expected
from media_linear_native import linear
R=pathlib.Path(__file__).resolve().parents[1];B=pathlib.Path(sys.argv[1]).resolve();D=pathlib.Path(sys.argv[2]).resolve();D.mkdir(parents=True,exist_ok=True);HOST=R/('target/release/cueframe.exe' if os.name=='nt' else 'target/release/cueframe');FF=os.environ.get('FFMPEG_EXECUTABLE','/usr/bin/ffmpeg');temp=D/'owned-temp';temp.mkdir();env=os.environ.copy();env.update(TMPDIR=str(temp),TEMP=str(temp),TMP=str(temp));p=subprocess.Popen([str(HOST),'blood-preview',str(B),'--headless','--fixture-ffmpeg',FF],env=env,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,stdin=subprocess.DEVNULL,text=True);checks=[];N=W*H*4
def gate(label,ok):assert ok,label;checks.append(label)
def sha(v):return hashlib.sha256(v).hexdigest()
def fixture():
 im=Image.new('RGB',(160,90),(18,52,72));d=ImageDraw.Draw(im)
 d.rounded_rectangle((4,4,155,85),radius=7,outline=(160,205,209),width=2)
 d.rectangle((18,18,46,41),fill=(217,161,87));d.ellipse((114,14,145,45),fill=(106,211,179));d.polygon([(18,73),(60,36),(92,58),(120,31),(147,74)],fill=(70,111,132));d.line((9,78,150,78),fill=(204,225,213),width=2);d.line((28,32,145,50),fill=(245,220,140),width=1);return im
def overlay(w,bg,orientation):
 a=w['assets'][0];src=base64.b64decode(a['rgba_b64'],validate=True);rr=next(l['rect'] for l in w['import']['project']['layers'] if l['source']==100 and l['scene']==w['import']['project']['preview']);fg=orientation_expected(src,a['size']['width'],a['size']['height'],rr,orientation,'linear',5) if orientation else linear(src,a['size']['width'],a['size']['height'],rr,5);return bytes(composite(fg,W,H,bytearray(bg),rect(0,0,128,72)))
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
  im=fixture();path=D/'synthetic-orientation-source.png';im.save(path);src=im.convert('RGBA').tobytes();page.locator('#assetInput').set_input_files(str(path));expect(page.locator('#assetInfo')).to_have_text(re.compile('160 × 90.*smooth linear'));ready();page.locator('#sourceChoice').select_option('100');page.locator('#addLayer').click();ready();expect(page.locator('#frameHD')).to_be_visible(timeout=20000);original=cap();raw=base64.b64decode(original['assets'][0]['rgba_b64']);old=overlay(original,bg,None);gate('unchanged exact raw source and original independent full frame',raw==src and rawhd(original)==old and ch('frameHD')==sha(old));page.locator('#take').click();expect(page.locator('#programStatus')).to_have_text(re.compile('Take 1.*Blood'));expect(page.locator('#programHD')).to_be_visible(timeout=20000)
  page.locator('#orientationPanel summary').click();page.locator('#orientationTurns').select_option('1');page.locator('#orientationFlipX').check();page.locator('#orientationApply').click();expect(page.locator('#orientationInfo')).to_have_text(re.compile('Native 90°.*H flip.*aspect-fit'));ready();expect(page.locator('#frameHD')).to_be_visible(timeout=20000);keyed=cap();k=keyed['assets'][0]['orientation'];expected=overlay(keyed,bg,k);gate('actual 90° and horizontal flip, exact aspect containment with unchanged source',k=={'quarter_turns':1,'flip_x':True,'flip_y':False,'fit':'contain'} and keyed['assets'][0]['rgba_b64']==original['assets'][0]['rgba_b64'] and rawhd(keyed)==expected and ch('frameHD')==sha(expected));gate('prior unoriented Program remains unchanged',rawhd(original,1)==old and ch('programHD')==sha(old) and expected!=old)
  page.evaluate('window.scrollTo(0,0)');page.screenshot(path=D/'actual-oriented-preview-vs-original-program.png',full_page=True);Image.frombytes('RGBA',(W,H),expected).save(D/'native-oriented-foreground.png')
  page.locator('#viewProject').click()
  with page.expect_download(timeout=10000) as d:page.locator('#saveProjectFile').click()
  portable=D/'oriented-workspace.json';d.value.save_as(portable);gate('portable source orientation persisted exact',json.loads(portable.read_bytes())==keyed);page.locator('#viewStudio').click();page.locator('#take').click();expect(page.locator('#programStatus')).to_have_text(re.compile('Take 2.*Blood'));expect(page.locator('#programHD')).to_be_visible(timeout=20000);gate('explicit current Take freezes oriented Program',rawhd(keyed,2)==expected and ch('programHD')==sha(expected));page.locator('#orientationClear').click();expect(page.locator('#orientationInfo')).to_have_text(re.compile('Original orientation'));ready();expect(page.locator('#frameHD')).to_be_visible(timeout=20000);gate('clear orientation restores original exact while oriented Program frozen',cap()==original and rawhd(original)==old and ch('frameHD')==sha(old) and ch('programHD')==sha(expected))
  page.locator('#viewOutput').click();page.locator('#fixtureProfile').select_option('program_still_640');page.locator('#fixtureConfirm').check();page.locator('#fixtureStart').click();expect(page.locator('#fixtureDownload')).to_be_visible(timeout=30000)
  with page.expect_download(timeout=15000) as d:page.locator('#fixtureDownload').click()
  clip=D/'frozen-oriented-30.mkv';d.value.save_as(clip);dec=subprocess.Popen([FF,'-v','error','-i',str(clip),'-map','0:v:0','-an','-fps_mode','passthrough','-f','rawvideo','-pix_fmt','rgba','pipe:1'],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL);digest=hashlib.sha256()
  try:
   for i in range(30):
    f=dec.stdout.read(N);assert f==expected,(i,len(f));digest.update(f)
   assert not dec.stdout.read(1) and dec.wait(timeout=20)==0
  finally:
   if dec.poll() is None:dec.kill();dec.wait(timeout=5)
  gate('all30 actual frozen oriented decoded FFV1 frames independently exact after clear',digest.hexdigest()==sha(expected*30));page.locator('#fixtureClose').click();expect(page.locator('#fixtureBadge')).to_have_text('Not enabled');gate('owned cleanup retains downloaded clip',not list(temp.iterdir()) and clip.is_file())
  page.locator('#viewProject').click();bad=json.dumps(keyed).replace('"quarter_turns": 1','"quarter_turns": 4');page.locator('#project').fill(bad);page.locator('#renderProject').click();expect(page.locator('#error')).to_have_text(re.compile('Blood rejected'));gate('unknown invalid orientation refuses preserving both native monitors',ch('frameHD')==sha(old) and ch('programHD')==sha(expected));page.locator('#projectFile').set_input_files(str(portable));ready();expect(page.locator('#frameHD')).to_be_visible(timeout=20000);gate('actual portable reopened exact orientation and underlying raw source',cap()==keyed and ch('frameHD')==sha(expected));page.locator('#viewStudio').click();page.set_viewport_size({'width':390,'height':844});gate('mobile no horizontal overflow',page.evaluate('document.documentElement.scrollWidth<=innerWidth'));page.screenshot(path=D/'actual-oriented-mobile.png',full_page=True);gate('own local requests/no JS errors',not errors and all(x.startswith(url) or x.startswith('blob:http://127.0.0.1:') for x in requests));br.close()
 (D/'orientation-browser.json').write_text(json.dumps({'passed':len(checks),'checks':checks,'source_sha256':sha(src),'backdrop_sha256':sha(bg),'original_sha256':sha(old),'oriented_sha256':sha(expected),'decoded_recording_sha256':digest.hexdigest(),'scope':'actual native local synthetic still orientation and containment. No camera/live/device/Windows.'},indent=2));print(len(checks),'PASS')
finally:
 if p.poll() is None:p.terminate()
 try:p.wait(timeout=10)
 except subprocess.TimeoutExpired:p.kill();p.wait(timeout=5)
