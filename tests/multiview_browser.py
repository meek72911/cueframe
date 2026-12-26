#!/usr/bin/env python3
"""Own loopback host, actual Blood scene stills, independent fixture oracle, no capture."""
import hashlib,json,os,pathlib,queue,re,subprocess,sys,threading,time
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
from PIL import Image
R=pathlib.Path(__file__).resolve().parents[1];B=pathlib.Path(sys.argv[1]).resolve();D=pathlib.Path(sys.argv[2]).resolve();D.mkdir(parents=True,exist_ok=True);HOST=R/('target/release/cueframe.exe' if os.name=='nt' else 'target/release/cueframe');p=subprocess.Popen([str(HOST),'blood-preview',str(B),'--headless'],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,stdin=subprocess.DEVNULL,text=True);checks=[]
def gate(label,ok):assert ok,label;checks.append(label)
def sha(b):return hashlib.sha256(b).hexdigest()
def sample(i,x,y):
 if i==10:return [17+x*2,26+y*2,45+(x+y)//2,255]
 if i==11:return [18+(y*4)%60,154+(x*2)%60,161,255]
 return [100+x*2,55+y*2,133,255]
def oracle(scene):
 a=bytearray()
 for y in range(72):
  for x in range(128):
   if scene==1:
    if 82<=x<108 and 42<=y<62:a.extend(sample(11,(x-82)*16//26,(y-42)*12//20))
    else:a.extend(sample(10,x*32//128,y*24//72))
   elif scene==2:a.extend(sample(12,x*32//128,y*24//72))
   else:a.extend((0,0,0,0))
 return bytes(a)
try:
 q=queue.Queue();threading.Thread(target=lambda:q.put(p.stdout.readline()),daemon=True).start();url=q.get(timeout=10).strip();u=urlsplit(url);assert u.hostname=='127.0.0.1';headers={'Origin':f'http://{u.netloc}','Content-Type':'application/json','X-Cueframe':'1'}
 with sync_playwright() as pw:
  br=pw.chromium.launch(executable_path=os.environ['CHROMIUM_EXECUTABLE'],headless=True,args=['--no-sandbox'] if os.name!='nt' else []);page=br.new_page(viewport={'width':1440,'height':1050});errors=[];requests=[];page.on('pageerror',lambda e:errors.append(str(e)));page.on('request',lambda r:requests.append(r.url));page.goto(url)
  def ready(n):expect(page.locator('#status')).to_have_text(re.compile(f'Scene {n}.*Blood'),timeout=20000)
  def count():return sum(x==url+'render' for x in requests)
  def cap():return json.loads(page.locator('#project').input_value())
  def digest(locator):return locator.evaluate("""async e=>{let a=e.getContext('2d').getImageData(0,0,e.width,e.height).data;return Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',a)),x=>x.toString(16).padStart(2,'0')).join('')}""")
  def native(scene):
   body=cap();target=body['import']['project'] if 'workspace_version' in body else body;target['preview']=scene;r=page.request.post(url+'render',data=json.dumps(body,separators=(',',':')),headers=headers);assert r.ok;return bytes(r.json()['rgba'])
  def still(scene):return page.locator(f'#multiviewGrid [data-scene="{scene}"] canvas')
  def start():page.locator('#multiviewRefresh').click()
  def done(n):expect(page.locator('#multiviewStatus')).to_have_text(re.compile(f'{n} native stills.*'),timeout=20000)
  ready(1);raw=cap();page.locator('#take').click();expect(page.locator('#programStatus')).to_have_text(re.compile('Take 1.*Blood'));old=digest(page.locator('#program'));gate('first native Program matches independent fixture pixel oracle',old==sha(oracle(1)))
  n=count();page.locator('#multiviewToggle').click();page.wait_for_timeout(200);gate('opening multiview performs no render and leaves accepted raw',count()==n and cap()==raw)
  start();done(2);gate('exact two fresh native requests',count()==n+2);gate('both actual stills equal independently calculated full RGBA',all(digest(still(i))==sha(oracle(i)) for i in (1,2)));gate('actual host native renderer independently returns same bytes',all(native(i)==oracle(i) for i in (1,2)));gate('multiview render preserves both Preview and Program',cap()==raw and digest(page.locator('#frame'))==old and digest(page.locator('#program'))==old)
  page.screenshot(path=D/'actual-multiview-desktop.png');page.locator('#multiviewGrid [data-scene="2"]').click();ready(2);gate('tile only stages Preview; old Program unchanged',digest(page.locator('#frame'))==sha(oracle(2)) and digest(page.locator('#program'))==old and cap()['preview']==2);gate('previous stills immediately invalid after staging',page.locator('#multiviewGrid [data-scene="1"]').is_disabled());page.locator('#take').click();expect(page.locator('#programStatus')).to_have_text(re.compile('Take 2.*Blood'));frozen=digest(page.locator('#program'));gate('only explicit Take updates Program',frozen==sha(oracle(2)))
  # Actual native render response, held only at delivery to reproduce a cancellation race deterministically.
  page.evaluate("""()=>{const original=window.fetch;window.__hold=false;window.__release=null;window.fetch=async(...args)=>{const r=await original(...args);if(window.__hold&&String(args[0])==='./render'){window.__hold=false;await new Promise(resolve=>window.__release=resolve)}return r}}""")
  page.evaluate('window.__hold=true');start();page.wait_for_function('()=>window.__release!==null');page.locator('#multiviewCancel').click();page.evaluate('window.__release();window.__release=null');expect(page.locator('#multiviewStatus')).to_contain_text('Cancelled or stale');gate('cancel discards complete in-flight native response, no partial cards, Program unchanged',page.locator('#multiviewGrid button').count()==0 and digest(page.locator('#program'))==frozen)
  page.evaluate('window.__hold=true');start();page.wait_for_function('()=>window.__release!==null');page.locator('#scene1').click();ready(1);page.evaluate('window.__release();window.__release=null');expect(page.locator('#multiviewStatus')).to_contain_text('Cancelled or stale');gate('changing accepted scene during real render cancels stale cards',page.locator('#multiviewGrid button').count()==0 and cap()['preview']==1 and digest(page.locator('#program'))==frozen)
  for i in range(3,9):page.locator('#addScene').click();ready(i)
  gate('eight scene project bounded with no add beyond supported cap',len(cap()['scenes'])==8 and page.locator('#addScene').is_disabled());n=count();start();done(8);gate('eight sequential native requests and all eight full exact scene images',count()==n+8 and all(digest(still(i))==sha(oracle(i)) for i in range(1,9)));gate('rendering scenes with empty layers retains frozen Program',digest(page.locator('#program'))==frozen and cap()['preview']==8)
  page.locator('#multiviewPanel').scroll_into_view_if_needed();page.screenshot(path=D/'actual-eight-multiview-desktop.png');page.set_viewport_size({'width':390,'height':844});gate('mobile no horizontal overflow and all scene tiles available',page.evaluate('document.documentElement.scrollWidth<=innerWidth') and page.locator('#multiviewGrid button').count()==8);page.locator('#multiviewPanel').scroll_into_view_if_needed();page.locator('#multiviewPanel').screenshot(path=D/'actual-multiview-mobile.png')
  page.locator('#scene2').click();ready(2);art=Image.new('RGB',(8,6),(50,100,150));img=D/'synthetic-multiview.png';art.save(img);page.locator('#assetInput').set_input_files(str(img));expect(page.locator('#assetInfo')).to_have_text(re.compile('8 × 6'));ready(2);page.locator('#sourceChoice').select_option('100');page.locator('#addLayer').click();ready(2);media=cap();assert media['workspace_version']==4;start();done(8);gate('v4 portable media multiview uses exact accepted asset and leaves raw unchanged',cap()==media and digest(still(2))==sha(native(2)) and digest(page.locator('#frame'))==sha(native(2)) and digest(page.locator('#program'))==frozen)
  n=count();page.locator('#multiviewToggle').click();page.wait_for_timeout(200);gate('closing releases cards and performs no background renders',page.locator('#multiviewGrid button').count()==0 and count()==n);gate('local only, no browser errors',not errors and all(x.startswith(url) or x.startswith('blob:http://127.0.0.1:') for x in requests));br.close()
 (D/'multiview-browser.json').write_text(json.dumps({'passed':len(checks),'checks':checks,'scene_oracle_sha256':[sha(oracle(i)) for i in range(1,9)],'rgba_bytes_per_scene':128*72*4,'scope':'actual native Blood stills with independent full-frame fixture oracle and real local browser staging. No device/live/Windows.'},indent=2));print(len(checks),'PASS')
finally:
 if p.poll() is None:p.terminate()
 try:p.wait(timeout=10)
 except subprocess.TimeoutExpired:p.kill();p.wait(timeout=5)
