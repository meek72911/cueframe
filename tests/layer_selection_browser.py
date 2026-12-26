#!/usr/bin/env python3
"""Real local UI -> native typed selection -> native pixels, atomic undo and portable v4."""
import copy,hashlib,json,os,pathlib,queue,re,subprocess,sys,threading
from urllib.parse import urlsplit
from PIL import Image
from playwright.sync_api import sync_playwright,expect
R=pathlib.Path(__file__).resolve().parents[1];B=pathlib.Path(sys.argv[1]).resolve();D=pathlib.Path(sys.argv[2]).resolve();D.mkdir(parents=True,exist_ok=True);HOST=R/('target/release/cueframe.exe' if os.name=='nt' else 'target/release/cueframe');p=subprocess.Popen([str(HOST),'blood-preview',str(B),'--headless'],stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,stdin=subprocess.DEVNULL,text=True);checks=[]
def gate(label,ok):assert ok,label;checks.append(label)
def sha(b):return hashlib.sha256(b).hexdigest()
def oracle(dx,dy):
 out=bytearray()
 for y in range(72):
  for x in range(128):
   a,b=x-dx,y-dy
   if 82<=a<108 and 42<=b<62:
    sx=(a-82)*16//26;sy=(b-42)*12//20;out.extend([18+sy*4%60,154+sx*2%60,161,255])
   elif 0<=a<128 and 0<=b<72:
    sx=a*32//128;sy=b*24//72;out.extend([17+sx*2,26+sy*2,45+(sx+sy)//2,255])
   else:out.extend((0,0,0,0))
 return bytes(out)
try:
 q=queue.Queue();threading.Thread(target=lambda:q.put(p.stdout.readline()),daemon=True).start();url=q.get(timeout=10).strip();u=urlsplit(url);assert u.hostname=='127.0.0.1';headers={'Origin':f'http://{u.netloc}','Content-Type':'application/json','X-Cueframe':'1'}
 with sync_playwright() as pw:
  br=pw.chromium.launch(executable_path=os.environ['CHROMIUM_EXECUTABLE'],headless=True,args=['--no-sandbox'] if os.name!='nt' else []);page=br.new_page(viewport={'width':1440,'height':1050},accept_downloads=True);errors=[];requests=[];page.on('pageerror',lambda e:errors.append(str(e)));page.on('request',lambda r:requests.append(r.url));page.goto(url)
  L=lambda x:page.locator('#'+x)
  def ready(n):expect(L('status')).to_have_text(re.compile(f'Scene {n}.*Blood'),timeout=15000)
  def count(route):return sum(x==url+route for x in requests)
  def digest(n):return L(n).evaluate("""async e=>{let a=e.getContext('2d').getImageData(0,0,e.width,e.height).data;return Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',a)),x=>x.toString(16).padStart(2,'0')).join('')}""")
  def cap():return json.loads(L('project').input_value())
  def project(v):return v['import']['project'] if 'workspace_version' in v else v
  def layer(v,i):return next(x for x in project(v)['layers'] if x['id']==i)
  def selected(i):return page.locator(f'[data-group-layer="{i}"]')
  def move(dx,dy):L('groupDx').fill(str(dx));L('groupDy').fill(str(dy));L('groupMove').click();expect(L('groupMoveInfo')).to_contain_text('native Preview accepted');ready(project(cap())['preview']);expect(L('groupUndo')).to_be_enabled()
  def request(v,ids,dx=4,dy=3,h=None,scene=1):return page.request.post(url+'move-layer-selection',data=json.dumps({'import':{'expected_revision':0,'project':project(v)},'scene':scene,'ids':ids,'dx':dx,'dy':dy},separators=(',',':')),headers={**headers,**(h or {})})
  ready(1);original=cap();L('take').click();expect(L('programStatus')).to_have_text(re.compile('Take 1.*Blood'));old=digest('program');gate('initial native Program independent fixture oracle exact',old==sha(oracle(0,0)))
  L('groupToggle').click();gate('initial selection empty and move disabled',L('groupMove').is_disabled() and count('move-layer-selection')==0);selected(20).check();gate('one selected layer cannot move',L('groupMove').is_disabled());selected(21).check();expect(L('groupMove')).to_be_enabled();n=count('move-layer-selection');move(4,3);moved=cap();expected=copy.deepcopy(original)
  for i in (20,21):layer(expected,i)['rect']['x']+=4;layer(expected,i)['rect']['y']+=3
  gate('one native transaction moves both, other fields and scene exact',count('move-layer-selection')==n+1 and moved==expected);gate('actual native Blood moved Preview full independent pixels and frozen Program',digest('frame')==sha(oracle(4,3)) and digest('program')==old);page.screenshot(path=D/'actual-atomic-selection-move.png')
  L('groupUndo').click();expect(L('groupMoveInfo')).to_contain_text('Undo accepted');ready(1);gate('one guarded inverse native transaction restores exact capsule and every Preview pixel',count('move-layer-selection')==n+2 and cap()==original and digest('frame')==old and digest('program')==old and L('groupUndo').is_disabled())
  L('groupDx').fill('0');L('groupDy').fill('0');gate('zero vector refused by UI before native request',L('groupMove').is_disabled());L('groupDx').fill('4');L('groupDy').fill('3');L('groupDx').fill('16385');gate('overcap numeric field blocked',L('groupMove').is_disabled());L('groupDx').fill('4')
  page.locator('[data-layer-id="21"]').click();L('lockLayer').click();ready(1);locked=cap();gate('locked selected member blocks entire UI batch',21 in locked['locked_layers'] and L('groupMove').is_disabled());r=request(locked,[20,21]);gate('direct native endpoint lock refusal returns no partial positions',r.status==400 and r.json()['code']=='locked' and r.json()['positions']==[] and cap()==locked and digest('program')==old)
  r=request(locked,[20,22]);gate('cross scene denied by native endpoint',r.status==400 and r.json()['code']=='invalid');r=request(locked,[20,20]);gate('duplicate denied by native endpoint',r.status==400 and r.json()['code']=='duplicate');r=request(locked,[20,21],h={'Origin':'http://invalid.local'});gate('cross origin endpoint denied',r.status==404)
  L('lockLayer').click();ready(1);expect(L('groupMove')).to_be_enabled();move(-4,2);next_=cap();gate('move accepts negative and positive delta',digest('frame')==sha(oracle(-4,2)) and digest('program')==old);L('viewProject').click()
  with page.expect_download(timeout=10000) as d:L('saveProjectFile').click()
  portable=D/'moved-portable.json';d.value.save_as(portable);gate('ordinary portable project contains exact moved accepted positions and no fake group field',json.loads(portable.read_text())==next_ and 'groups' not in next_)
  L('viewStudio').click();L('scene2').click();ready(2);gate('scene change clears selection and disables stale undo',L('groupMove').is_disabled() and L('groupUndo').is_disabled());L('viewProject').click();L('projectFile').set_input_files(str(portable));ready(1);gate('saved moved portable reopens exact capsule and native pixels, Program untouched',cap()==next_ and digest('frame')==sha(oracle(-4,2)) and digest('program')==old);L('viewStudio').click()
  # Hold actual native response delivery while staging another scene; no stale result may apply.
  page.evaluate("""()=>{const original=window.fetch;window.__release=null;window.__hold=true;window.fetch=async(...args)=>{const r=await original(...args);if(window.__hold&&String(args[0])==='./move-layer-selection'){window.__hold=false;await new Promise(resolve=>window.__release=resolve)}return r}}""");selected(20).check();selected(21).check();L('groupDx').fill('5');L('groupDy').fill('5');L('groupMove').click();page.wait_for_function('()=>window.__release!==null');L('scene2').click();ready(2);page.evaluate('window.__release();window.__release=null');expect(L('groupMoveInfo')).to_contain_text('stale');gate('actual in-flight native receipt stale after scene switch is discarded',project(cap())['preview']==2 and layer(cap(),20)==layer(next_,20) and layer(cap(),21)==layer(next_,21) and digest('program')==old)
  # Actual high v4 workspace and selected local image, asset bytes unchanged on move/undo.
  art=Image.new('RGB',(8,6),(50,100,150));ap=D/'synthetic-selection-image.png';art.save(ap);L('assetInput').set_input_files(str(ap));expect(L('assetInfo')).to_have_text(re.compile('8 × 6'));ready(2);L('sourceChoice').select_option('100');L('addLayer').click();ready(2);media=cap();assert media['workspace_version']==4;mid=next(l['id'] for l in project(media)['layers'] if l['source']==100);before=digest('frame');selected(22).check();selected(mid).check();move(3,2);media_moved=cap();expected=copy.deepcopy(media)
  for i in (22,mid):layer(expected,i)['rect']['x']+=3;layer(expected,i)['rect']['y']+=2
  gate('v4 accepted asset bytes and all non-position project fields exact',media_moved==expected and digest('frame')!=before and digest('program')==old);L('groupUndo').click();expect(L('groupMoveInfo')).to_contain_text('Undo accepted');ready(2);gate('v4 inverse restores exact capsule and native frame',cap()==media and digest('frame')==before and digest('program')==old)
  page.set_viewport_size({'width':390,'height':844});L('groupMovePanel').screenshot(path=D/'actual-selection-mobile.png');gate('actual mobile no horizontal overflow',page.evaluate('document.documentElement.scrollWidth<=innerWidth'));gate('owned local requests only, no JS errors',not errors and all(x.startswith(url) or x.startswith('blob:http://127.0.0.1:') for x in requests));br.close()
 (D/'layer-selection-browser.json').write_text(json.dumps({'passed':len(checks),'checks':checks,'before_sha256':old,'positive_move_sha256':sha(oracle(4,3)),'negative_move_sha256':sha(oracle(-4,2)),'scope':'actual native typed selection transaction, local native rendered pixels, guarded inverse/portable/v4; no persistent group node, capture, Windows or live'},indent=2));print(len(checks),'PASS')
finally:
 if p.poll() is None:p.terminate()
 try:p.wait(timeout=10)
 except subprocess.TimeoutExpired:p.kill();p.wait(timeout=5)
